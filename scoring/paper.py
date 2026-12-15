"""Paper log for the frozen puck-line fade. No real bets.

The rules were copied from the confirmation study on 2 December 2026.
Do not change them because a later week looks good or bad.

- One market per game: the home team's -1.5 if it is listed, otherwise
  the away team's. Do not switch to whichever side is priced higher.
- Flat $1 on No. That is a bet the listed team does not win by 2 or more.
- The price is the last trade at or before 24 hours before the scheduled
  puck drop. A later trade is not the entry, even if this job runs late.
- Log the bet only while the game has not started. A game that is already
  live or final is missed, not backfilled.
- The same rule is logged on Polymarket and on Kalshi.
- The close is the last trade before the scheduled puck drop. It is filled
  in after the game starts, and it is only used for closing-line value.
- A cover is the final score, including overtime and the shootout.
- Skip a price outside 5 to 95 cents. Charge the published taker fee.
  Ignore maker rebates.
- The first day is 2 December 2026. The 24-hour moment has to fall on
  that day or later.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import json
import os
from datetime import datetime, timedelta, timezone

import cache
import evaluate
import fetch
import kalshi
import lines
import polymarket
import strategies

# The clock that makes a game eligible. Not a number that was fit.
TRACK_FROM = datetime(2026, 12, 2, tzinfo=timezone.utc)
ENTRY_SECONDS = 24 * 3600
# The preview page reads web/paper.json. PAPER_LOG is set when the
# scheduled job on main writes the log outside the site directory.
LOG_PATH = cache.REPO_ROOT / os.environ.get("PAPER_LOG", "web/paper.json")
SEED = 6300

# Slug letters on Polymarket's NHL series, read off the live series on
# 2 December 2026. This is how we find the page. It does not pick a side.
SLUG_CODE = {
    "WSH": "wsh",
    "TBL": "tb",
    "LAK": "lak",
    "NJD": "nj",
    "SJS": "sj",
    "VGK": "las",
    "CGY": "cal",
    "NSH": "nsh",
    "MTL": "mon",
    "UTA": "utah",
}

RULES_PLAIN = (
    "Flat $1 against the home team's -1.5, at the last trade 24 hours before puck drop, "
    "on Polymarket and on Kalshi. If the home team has no -1.5, use the away team's. "
    "The side does not depend on a model, and it is not retuned. "
    "Tracking starts 2 December 2026. Games already started are not backfilled."
)


def slug_code(abbrev: str) -> str:
    return SLUG_CODE.get(abbrev, abbrev.lower())


def last_price(points: list[tuple[int, float]], cutoff: int):
    """Last trade at or before `cutoff`. A later trade is ignored."""
    last = None
    for stamp, price in points:
        if stamp <= cutoff:
            last = price
        elif stamp > cutoff:
            break
    return last


def should_open(puck: int, now: int, started: bool, already: bool, track_from: datetime = TRACK_FROM) -> bool:
    """True when the 24-hour price exists and the game has not started."""
    if already or started:
        return False
    if now < puck - ENTRY_SECONDS or now >= puck:
        return False
    moment = datetime.fromtimestamp(puck - ENTRY_SECONDS, timezone.utc)
    return moment >= track_from


# Kept beside the frozen rule. The entry price does not change. A later
# trade is still not the bet. This only names why a live game has no ticket.
NO_TRADE_REASON = "No trade at or before 24 hours before puck drop, so the bet was not logged."
KALSHI_MARK_REASON = "no trade at the 24h mark"
KALSHI_NONE_REASON = "no Kalshi -1.5"
KALSHI_BAND_REASON = "outside 5 to 95 cents"
KALSHI_LATE_REASON = "The 24-hour Kalshi price was not logged before puck drop."
STARTED_REASON = "The game had already started, so the 24-hour bet was not backfilled."


def miss_reason(had_entry: bool) -> str:
    """Why a game that is already live was not given a ticket.

    The 24-hour price is unchanged. If that price was there, the job
    missed the window and the game is not backfilled. If it was not,
    the miss is the missing trade, not a late job.
    """
    if had_entry:
        return STARTED_REASON
    return NO_TRADE_REASON


def kalshi_call(window_open: bool, bet, reason: str | None):
    """Kalshi uses the same pre-puck window as Polymarket.

    A missing market or trade is retried until puck drop. A price outside
    the band is the 24-hour price, so it is final. After the window the
    ticket is not backfilled, and the reason never says the game had
    already started.
    """
    if reason and "already started" in reason.lower():
        reason = KALSHI_MARK_REASON
    if window_open and bet is not None:
        return "open", None
    if window_open and reason == KALSHI_BAND_REASON:
        return "miss", KALSHI_BAND_REASON
    if window_open:
        return "wait", None
    if bet is not None:
        return "miss", KALSHI_LATE_REASON
    return "miss", reason or KALSHI_MARK_REASON


def covered(home_goals: int, away_goals: int, side: str) -> bool:
    """True when the team laying -1.5 won by 2 or more."""
    if side == "home":
        return home_goals - away_goals >= 2
    return away_goals - home_goals >= 2


def _unix(text: str) -> int:
    moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return int(moment.timestamp())


def _stamp(date: str, away: str, home: str) -> str:
    return lines._stamp({"date": date, "away": away, "home": home})


def _open_dates(bets: list[dict]) -> list[str]:
    """Slate dates that still have a ticket with no result."""
    found = []
    for bet in bets:
        if bet.get("profit") is not None:
            continue
        day = bet.get("date") or ""
        if len(day) == 10 and day[4] == "-" and day[7] == "-" and day not in found:
            found.append(day)
    return found


def _schedule_days(today: datetime, extra_dates: list[str] | None = None) -> list[dict]:
    """Regular-season games for new tickets, plus any slate that is still open.

    The NHL week feed starts on the day you ask for and drops the previous
    slate. Finished games stay settleable because their ticket dates are
    requested too. The $1 fade rules are unchanged.
    """
    games = []
    seen = set()
    days: list[str] = []
    for shift in (-1, 0, 7):
        day = (today + timedelta(days=shift)).date().isoformat()
        if day not in days:
            days.append(day)
    for day in extra_dates or []:
        if day and day not in days:
            days.append(day)
    for day in days:
        payload = fetch.fetch_json(f"https://api-web.nhle.com/v1/schedule/{day}", "NHL")
        for block in payload.get("gameWeek") or []:
            for game in block.get("games") or []:
                if game.get("gameType") != 2 or game.get("season") != 20262027:
                    continue
                if game["id"] in seen:
                    continue
                seen.add(game["id"])
                # The week feed dates the slate on the day, not on the game.
                if not game.get("gameDate") and block.get("date"):
                    game = dict(game)
                    game["gameDate"] = block["date"]
                games.append(game)
    return games


def _label(team: dict, key: str) -> str:
    value = team.get(key) or {}
    if isinstance(value, dict):
        return value.get("default") or ""
    return str(value)


def _names(team: dict) -> list[str]:
    found = []
    for key in ("commonName", "placeName"):
        value = _label(team, key)
        if value and value not in found:
            found.append(value)
    return found


def _choose_line(markets: list, home_team: dict, away_team: dict):
    """Home -1.5 when the page uses either the club name or the city."""
    found = []
    for home_name in _names(home_team):
        for away_name in _names(away_team):
            side, market = lines.choose_puck_line(markets, home_name, away_name)
            if side and market:
                found.append((side, market))
    for side, market in found:
        if side == "home":
            return side, market
    if found:
        return found[0]
    return None, None


def _poly_event(game: dict) -> dict | None:
    away = game["awayTeam"]["abbrev"]
    home = game["homeTeam"]["abbrev"]
    local_day = game.get("gameDate") or (game.get("startTimeUTC") or "")[:10]
    utc_day = (game.get("startTimeUTC") or "")[:10]
    for day in (local_day, utc_day):
        if not day:
            continue
        slug = f"nhl-{slug_code(away)}-{slug_code(home)}-{day}"
        event = polymarket.fetch_event_by_slug(slug)
        if event and (event.get("markets") or []):
            return event
    return None


def _poly_points(token: str, start: int, end: int) -> list[tuple[int, float]]:
    relative = f"paper/poly/{token}-{start}-{end}.json"
    cached = cache.load_json(relative)
    fetched = 0 if cached is None else (cached.get("fetched") or 0)
    saved = [] if cached is None else (cached.get("history") or [])
    # A fetch made before puck drop does not yet contain the closing trade.
    # An empty file is not a history. The retired endpoint saved those
    # while it was down, and a market can still print after an empty read.
    if cached is None or fetched < end or not saved:
        try:
            history = polymarket.fetch_price_history(token, start, end, fidelity=1)
        except RuntimeError:
            history = saved
        cache.save_json(
            relative,
            {"history": history, "fetched": int(datetime.now(timezone.utc).timestamp())},
            pretty=False,
        )
    else:
        history = saved
    points = []
    for item in history:
        if item.get("t") is None or item.get("p") is None:
            continue
        points.append((int(item["t"]), float(item["p"])))
    points.sort()
    return points


def _kalshi_points(ticker: str, start: int, end: int) -> list[tuple[int, float]]:
    relative = f"paper/kalshi/{ticker}-{start}-{end}.json"
    cached = cache.load_json(relative)
    fetched = 0 if cached is None else (cached.get("fetched") or 0)
    if cached is None or fetched < end:
        payload = kalshi._candles(ticker, start, end)
        candles = (payload or {}).get("candlesticks") or []
        cache.save_json(
            relative,
            {"candlesticks": candles, "fetched": int(datetime.now(timezone.utc).timestamp())},
            pretty=False,
        )
    else:
        candles = cached.get("candlesticks") or []
    candles = sorted(candles, key=lambda candle: candle.get("end_period_ts") or 0)
    points = []
    for candle in candles:
        stamp = candle.get("end_period_ts")
        if stamp is None:
            continue
        traded = candle.get("price") or {}
        raw = traded.get("close")
        if raw is None:
            raw = traded.get("previous")
        if raw is None:
            continue
        points.append((int(stamp), float(raw)))
    return points


def _trade_yes(ticker: str, cutoff: int):
    """Last yes trade at or before `cutoff` from Kalshi's public trades.

    Open markets have no candlesticks. The trades route does. One page
    is the newest trades at or before the cutoff.
    """
    import urllib.parse

    quoted = urllib.parse.quote(ticker)
    url = f"{kalshi.BASE}/markets/trades?ticker={quoted}&limit=1000&max_ts={cutoff}"
    payload = kalshi._get(url) or {}
    best = None
    best_ts = None
    for trade in payload.get("trades") or []:
        raw = trade.get("yes_price_dollars")
        text = trade.get("created_time")
        if raw is None or not text:
            continue
        stamp = _unix(text)
        if stamp <= cutoff and (best_ts is None or stamp > best_ts):
            best_ts = stamp
            best = float(raw)
    return best


def _kalshi_yes(ticker: str, start: int, end: int, cutoff: int):
    """Candle price when the history exists, otherwise the trades route."""
    price = last_price(_kalshi_points(ticker, start, end), cutoff)
    if price is not None:
        return price
    return _trade_yes(ticker, cutoff)


def _fee_poly(market: dict, price: float) -> float:
    rate = lines._fee_rate(market)
    return strategies._poly_fee(price, rate)


def _fee_kalshi(price: float, multiplier: float) -> float:
    if not multiplier:
        return 0.0
    return kalshi.taker_fee_on_stake(price, multiplier)


def _summarize(bets: list[dict], seed: int) -> dict:
    settled = [bet for bet in bets if bet.get("profit") is not None]
    profits = [bet["profit"] for bet in settled]
    clv_bets = [bet for bet in settled if bet.get("clv") is not None]
    clvs = [bet["clv"] for bet in clv_bets]
    money = strategies._money(profits, clvs if clvs else None, seed)
    if clvs and len(clvs) != len(profits):
        band = None
        if len(clvs) >= 20:
            import timing
            band = timing._bootstrap(clvs, seed + 1)
        money["mean_clv"] = round(sum(clvs) / len(clvs), 4)
        money["clv_low"] = None if band is None else band["low"]
        money["clv_high"] = None if band is None else band["high"]
        money["clv_bets"] = len(clvs)
    else:
        money["clv_bets"] = len(clvs)
    money["logged"] = len(bets)
    money["open"] = len(bets) - len(settled)
    money["settled"] = len(settled)
    return money


def _blank() -> dict:
    return {
        "frozen_on": TRACK_FROM.date().isoformat(),
        "rules": RULES_PLAIN,
        "bets": [],
        "missed": [],
        "runs": [],
    }


def _load() -> dict:
    if not LOG_PATH.exists():
        return _blank()
    payload = json.loads(LOG_PATH.read_text(encoding="utf-8"))
    payload.setdefault("bets", [])
    payload.setdefault("missed", [])
    payload.setdefault("runs", [])
    payload.setdefault("travel", [])
    payload.setdefault("intermission", [])
    payload.setdefault("power_play", [])
    payload.setdefault("road_b2b", [])
    payload.setdefault("home_dog", [])
    payload.setdefault("rested_visitor", [])
    payload.setdefault("sunday_home", [])
    payload.setdefault("wednesday_visitor", [])
    payload.setdefault("friday_visitor", [])
    payload["rules"] = RULES_PLAIN
    payload["frozen_on"] = TRACK_FROM.date().isoformat()
    return payload


def _public_bet(bet: dict) -> dict:
    """The fields the page needs. Raw tokens stay out of the log's summary."""
    keep = (
        "id", "book", "date", "away", "home", "side", "question",
        "puck", "entry_yes", "entry_no", "fee", "close_yes",
        "home_goals", "away_goals", "covered", "profit", "clv", "status",
    )
    row = {key: bet.get(key) for key in keep}
    for key in (
        "fair", "fair_source", "fair_reason",
        "liquidity", "liquidity_source", "liquidity_reason",
    ):
        if key in bet:
            row[key] = bet.get(key)
    return row


def fade_fair(home_price: float, side: str) -> float:
    """No-side fair price at the opening faceoff. Logging only.

    The ticket is still a flat $1 on No. This is the live model's chance
    that the listed team does not win by 2 or more. The moneyline at the
    same 24-hour mark sets the rate tilt. It does not pick the side.
    """
    import live
    import paper_lines

    strength = live.strength_for(float(home_price))
    home_cover, away_cover = paper_lines.cover_probs(strength, 0, 0, 60.0, "1551")
    cover = home_cover if side == "home" else away_cover
    return round(1.0 - cover, 4)


def entry_liquidity(trades, price, cutoff: int):
    """Dollars printed within a cent of `price` in the hour before `cutoff`.

    When that hour is empty, the size of the last matching print at or
    before the cutoff is used. Returns (dollars, source) or (None, None).
    """
    if price is None:
        return None, None
    hour = 0.0
    hour_hit = False
    last = None
    for trade in trades or []:
        stamp = trade.get("t")
        if stamp is None and trade.get("timestamp") is not None:
            try:
                stamp = int(trade["timestamp"])
            except (TypeError, ValueError):
                stamp = None
        if stamp is None and trade.get("created_time"):
            try:
                stamp = _unix(str(trade["created_time"]))
            except (TypeError, ValueError):
                stamp = None
        if stamp is None or int(stamp) > cutoff:
            continue
        stamp = int(stamp)
        raw = trade.get("price")
        if raw is None:
            raw = trade.get("yes_price_dollars")
        if raw is None:
            raw = trade.get("p")
        try:
            px = float(raw)
        except (TypeError, ValueError):
            continue
        if abs(px - float(price)) > 0.01 + 1e-9:
            continue
        size = trade.get("size")
        if size is None:
            size = trade.get("count_fp")
        if size is None:
            size = trade.get("count")
        if size is None:
            size = trade.get("s")
        try:
            dollars = float(size) * px
        except (TypeError, ValueError):
            continue
        if stamp > cutoff - 3600:
            hour += dollars
            hour_hit = True
        if last is None or stamp >= last[0]:
            last = (stamp, dollars)
    if hour_hit:
        return round(hour, 2), "volume"
    if last:
        return round(last[1], 2), "last trade size"
    return None, None


def _moneyline_price(game, cutoff: int):
    """Home moneyline at or before the 24-hour mark. (price, reason)."""
    event = _poly_event(game)
    if event:
        market = polymarket.moneyline(event)
        if market:
            import download
            home_name = (game.get("homeTeam") or {}).get("commonName", {}).get("default") or ""
            away_name = (game.get("awayTeam") or {}).get("commonName", {}).get("default") or ""
            token = download.home_token(market, home_name, away_name)
            if token:
                points = _poly_points(token, cutoff - 12 * 3600, cutoff + 60)
                price = last_price(points, cutoff)
                if price is not None:
                    return price, None
    date = game.get("gameDate") or ""
    away = (game.get("awayTeam") or {}).get("abbrev")
    home = (game.get("homeTeam") or {}).get("abbrev")
    if date and away and home:
        ticker = kalshi.ticker(date, away, home, home)
        try:
            price = _kalshi_yes(ticker, cutoff - 36 * 3600, cutoff + 60, cutoff)
        except RuntimeError as error:
            return None, str(error)[:160]
        if price is not None:
            return price, None
    return None, "no moneyline at the 24-hour mark"


def _spread_prints(game, bet, cutoff: int) -> list:
    """Yes prints on the puck line. Empty when that book has none."""
    if bet.get("book") == "kalshi":
        import urllib.parse

        team = bet["home"] if bet.get("side") == "home" else bet["away"]
        ticker = f"KXNHLSPREAD-{_stamp(bet['date'], bet['away'], bet['home'])}-{kalshi.team_code(team)}2"
        quoted = urllib.parse.quote(ticker)
        payload = kalshi._get(
            f"{kalshi.BASE}/markets/trades?ticker={quoted}&limit=1000&max_ts={cutoff}"
        ) or {}
        return [
            {
                "created_time": trade.get("created_time"),
                "price": trade.get("yes_price_dollars"),
                "size": trade.get("count_fp") if trade.get("count_fp") is not None else trade.get("count"),
            }
            for trade in payload.get("trades") or []
        ]
    event = _poly_event(game)
    if not event:
        return []
    side, market = _choose_line(event.get("markets") or [], game["homeTeam"], game["awayTeam"])
    if not market or side != bet.get("side"):
        return []
    condition = market.get("conditionId")
    token = lines._token(market)
    if not condition:
        return []
    payload = _read_json(
        f"https://data-api.polymarket.com/v2/trades?condition={condition}&limit=200"
    )
    if not isinstance(payload, dict) or payload.get("error"):
        detail = payload.get("error") if isinstance(payload, dict) else "trade list failed"
        raise RuntimeError(str(detail))
    rows = []
    for trade in payload.get("data") or []:
        price = trade.get("price")
        traded = str(trade.get("token_id") or "")
        if token and traded and traded != str(token):
            try:
                price = round(1.0 - float(price), 4)
            except (TypeError, ValueError):
                continue
        rows.append({"t": trade.get("timestamp"), "price": price, "size": trade.get("size")})
    return rows


def _read_json(url: str):
    import webhook
    return webhook._read_json(url)


def _stamp_fade(bet, game, puck: int) -> None:
    """Write the model fair and the entry liquidity. The ticket is unchanged."""
    cutoff = int(puck) - ENTRY_SECONDS
    if bet.get("fair") is None and not bet.get("fair_reason"):
        try:
            price, why = _moneyline_price(game, cutoff)
        except RuntimeError as error:
            text = str(error)
            if "HTTP" in text or "Could not reach" in text:
                price, why = None, None
            else:
                price, why = None, text[:160]
        if price is None:
            if why:
                bet["fair"] = None
                bet["fair_reason"] = why
        else:
            bet["fair"] = fade_fair(price, bet.get("side") or "home")
            bet["fair_source"] = "pregame cover model"
            bet.pop("fair_reason", None)
    if bet.get("liquidity") is None and not bet.get("liquidity_reason"):
        try:
            prints = _spread_prints(game, bet, cutoff)
        except RuntimeError as error:
            text = str(error)
            if "HTTP" in text or "Could not reach" in text or text in ("not found",):
                return
            bet["liquidity"] = None
            bet["liquidity_reason"] = text[:160]
            return
        dollars, source = entry_liquidity(prints, bet.get("entry_yes"), cutoff)
        if dollars is None:
            bet["liquidity"] = None
            bet["liquidity_reason"] = "no trades at the entry price before the cutoff"
        else:
            bet["liquidity"] = dollars
            bet["liquidity_source"] = source
            bet.pop("liquidity_reason", None)


def _maybe_stamp(bet, game, puck) -> None:
    if bet.get("fair") is not None and bet.get("liquidity") is not None:
        return
    if bet.get("fair_reason") and (bet.get("liquidity") is not None or bet.get("liquidity_reason")):
        return
    if bet.get("liquidity_reason") and (bet.get("fair") is not None or bet.get("fair_reason")):
        return
    try:
        _stamp_fade(bet, game, puck)
    except Exception as error:
        print(f"  fade quote failed: {error.__class__.__name__}", flush=True)


def run(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    now_ts = int(now.timestamp())
    log = _load()
    by_id = {bet["id"]: bet for bet in log["bets"]}
    missed_ids = {item["id"] for item in log["missed"]}
    open_dates = _open_dates(log["bets"])
    games = _schedule_days(now, open_dates)
    print(f"Schedule: {len(games)} regular-season games in view")
    if open_dates:
        print(f"Still settling: {', '.join(open_dates)}")
    try:
        spread_fee = lines._series_fee("KXNHLSPREAD")
        multiplier = spread_fee["fee_multiplier"] if (spread_fee.get("fee_type") or "").startswith("quadratic") else 0.0
    except RuntimeError as error:
        print(f"  Kalshi fee schedule unavailable: {error}")
        multiplier = 1.0

    opened = 0
    settled = 0
    missed_before = {item["id"] for item in log.get("missed") or []}
    opened_rows = []
    for game in games:
        away = game["awayTeam"]["abbrev"]
        home = game["homeTeam"]["abbrev"]
        start_text = game.get("startTimeUTC") or ""
        if not start_text:
            continue
        puck = _unix(start_text)
        state = game.get("gameState") or ""
        started = state not in ("FUT", "PRE")
        final = state in ("OFF", "FINAL", "OFFICIAL", "OVER")
        home_goals = game["homeTeam"].get("score")
        away_goals = game["awayTeam"].get("score")
        date = game.get("gameDate") or start_text[:10]
        moment = datetime.fromtimestamp(puck - ENTRY_SECONDS, timezone.utc)
        in_scope = moment >= TRACK_FROM

        for book in ("polymarket", "kalshi"):
            key = f"{game['id']}:{book}"
            existing = by_id.get(key)
            if existing is None:
                import stopped
                if book == "kalshi" and not stopped.opens("kalshi fade"):
                    continue
                if not in_scope:
                    continue
                window = should_open(puck, now_ts, started, False)
                if book == "kalshi":
                    # A miss already on the log stays. Past games are not backfilled.
                    if key in missed_ids or now_ts < puck - ENTRY_SECONDS:
                        continue
                    bet, why = _consider(
                        game, book, puck, away, home, date, multiplier, announce=window
                    )
                    action, reason = kalshi_call(window, bet, why)
                    if action == "wait":
                        continue
                    if action == "miss":
                        print(f"  missed {book} {away} at {home}: {reason}")
                        log["missed"].append({
                            "id": key,
                            "date": date,
                            "away": away,
                            "home": home,
                            "book": book,
                            "reason": reason,
                        })
                        missed_ids.add(key)
                        continue
                    log["bets"].append(bet)
                    opened_rows.append(bet)
                    by_id[key] = bet
                    opened += 1
                    existing = bet
                else:
                    if not window:
                        if key not in missed_ids and now_ts >= puck - ENTRY_SECONDS and started:
                            had_entry = _open_bet(
                                game, book, puck, away, home, date, multiplier, announce=False
                            ) is not None
                            reason = miss_reason(had_entry)
                            print(f"  missed {book} {away} at {home}: {reason}")
                            log["missed"].append({
                                "id": key,
                                "date": date,
                                "away": away,
                                "home": home,
                                "book": book,
                                "reason": reason,
                            })
                            missed_ids.add(key)
                        continue
                    bet = _open_bet(game, book, puck, away, home, date, multiplier)
                    if bet is None:
                        continue
                    log["bets"].append(bet)
                    opened_rows.append(bet)
                    by_id[key] = bet
                    opened += 1
                    existing = bet
            _maybe_stamp(existing, game, puck)
            if existing.get("profit") is None and final and home_goals is not None and away_goals is not None:
                _settle(existing, game, int(home_goals), int(away_goals), puck)
                settled += 1
                print(
                    f"  settled {book} {away} at {home}: "
                    f"away {int(away_goals)}, home {int(home_goals)}"
                )

    summary = {
        "polymarket": _summarize([bet for bet in log["bets"] if bet["book"] == "polymarket"], SEED),
        "kalshi": _summarize([bet for bet in log["bets"] if bet["book"] == "kalshi"], SEED + 10),
    }
    log["summary"] = summary
    try:
        import paper_collect
        paper_collect.travel_on_fade(log, games, int(now.timestamp()))
    except Exception as exc:
        log["travel_error"] = str(exc)
        print(f"Stale travel paper failed: {exc}", flush=True)
    log["runs"] = (log.get("runs") or [])[-59:]
    log["runs"].append({
        "at": now.isoformat(),
        "runner": os.environ.get("PAPER_RUNNER") or "local",
        "opened": opened,
        "settled_now": settled,
        "logged": len(log["bets"]),
        "missed": len(log["missed"]),
    })
    saved = {
        "frozen_on": log["frozen_on"],
        "rules": log["rules"],
        "summary": summary,
        "runs": log["runs"],
        "missed": log["missed"],
        "bets": [_public_bet(bet) for bet in log["bets"]],
        "travel": log.get("travel") or [],
        "travel_summary": log.get("travel_summary") or {},
        "intermission": log.get("intermission") or [],
        "intermission_summary": log.get("intermission_summary") or {},
        "power_play": log.get("power_play") or [],
        "power_play_summary": log.get("power_play_summary") or {},
        "road_b2b": log.get("road_b2b") or [],
        "road_b2b_summary": log.get("road_b2b_summary") or {},
        "home_dog": log.get("home_dog") or [],
        "home_dog_summary": log.get("home_dog_summary") or {},
        "rested_visitor": log.get("rested_visitor") or [],
        "rested_visitor_summary": log.get("rested_visitor_summary") or {},
        "sunday_home": log.get("sunday_home") or [],
        "sunday_home_summary": log.get("sunday_home_summary") or {},
        "wednesday_visitor": log.get("wednesday_visitor") or [],
        "wednesday_visitor_summary": log.get("wednesday_visitor_summary") or {},
        "friday_visitor": log.get("friday_visitor") or [],
        "friday_visitor_summary": log.get("friday_visitor_summary") or {},
        "slate_visitor": log.get("slate_visitor") or [],
        "slate_visitor_summary": log.get("slate_visitor_summary") or {},
        "meeting_visitor": log.get("meeting_visitor") or [],
        "meeting_visitor_summary": log.get("meeting_visitor_summary") or {},
        "even_visitor": log.get("even_visitor") or [],
        "even_visitor_summary": log.get("even_visitor_summary") or {},
        "middle_visitor": log.get("middle_visitor") or [],
        "middle_visitor_summary": log.get("middle_visitor_summary") or {},
    }
    try:
        import paper_collect
        saved["collect_rules"] = {
            "intermission": paper_collect.INTERMISSION_TEXT,
            "stale travel": paper_collect.TRAVEL_TEXT,
            "power play": paper_collect.POWER_TEXT,
            "road b2b": paper_collect.ROAD_TEXT,
            "home dog": paper_collect.DOG_TEXT,
            "rested visitor": paper_collect.REST_TEXT,
            "sunday home": paper_collect.SUN_TEXT,
            "wednesday visitor": paper_collect.WED_TEXT,
            "friday visitor": paper_collect.FRI_TEXT,
            "slate visitor": paper_collect.SLATE_TEXT,
            "meeting visitor": paper_collect.MEET_TEXT,
            "even visitor": paper_collect.EVEN_TEXT,
            "middle visitor": paper_collect.MID_TEXT,
        }
    except Exception:
        if log.get("collect_rules"):
            saved["collect_rules"] = log["collect_rules"]
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOG_PATH.write_text(json.dumps(saved, indent=2) + "\n", encoding="utf-8")
    print(f"Opened {opened}, settled {settled}, log has {len(log['bets'])} bets")
    for book, money in summary.items():
        roi = "n/a" if money["roi"] is None else f"{money['roi'] * 100:+.1f}%"
        print(f"  {book}: logged {money['logged']}, settled {money['settled']}, ROI {roi}")
    try:
        import paper_collect
        paper_collect.report_travel(log)
    except Exception as exc:
        print(f"Stale travel paper failed: {exc}", flush=True)
    try:
        import webhook
        for row in opened_rows:
            webhook.bet({
                "strategy": "puck-line fade",
                "game": f"{row['away']}@{row['home']}",
                "market": f"{row['book']} {row['side']} -1.5",
                "side": "no",
                "price": row.get("entry_no"),
                "fair": row.get("fair"),
                "fair_reason": row.get("fair_reason"),
                "liquidity": row.get("liquidity"),
                "liquidity_reason": row.get("liquidity_reason"),
                "stake": 1,
            })
        webhook.fade_run(
            opened,
            settled,
            [item for item in log["missed"] if item["id"] not in missed_before],
        )
        webhook.flush()
    except Exception as error:
        print(f"webhook fade note failed: {error.__class__.__name__}", flush=True)
    return saved


def _open_bet(game, book, puck, away, home, date, multiplier, announce=True):
    bet, _reason = _consider(game, book, puck, away, home, date, multiplier, announce)
    return bet


def _consider(game, book, puck, away, home, date, multiplier, announce=True):
    """The ticket, or None plus why Kalshi did not price.

    Polymarket's reason is unused. Kalshi's reason is a specific miss,
    never the already-started sentence.
    """
    window_start = puck - 36 * 3600
    why = None
    if book == "polymarket":
        event = _poly_event(game)
        if not event:
            print(f"  no Polymarket page for {away} at {home}")
            return None, None
        side, market = _choose_line(event.get("markets") or [], game["homeTeam"], game["awayTeam"])
        if not side or not market:
            print(f"  no -1.5 for {away} at {home} on Polymarket")
            return None, None
        token = lines._token(market)
        if not token:
            return None, None
        points = _poly_points(token, window_start, puck)
        yes = last_price(points, puck - ENTRY_SECONDS)
        if yes is None:
            print(f"  no 24-hour Polymarket trade for {away} at {home}")
            return None, None
        no_price = 1.0 - yes
        if not 0.05 <= no_price <= 0.95:
            return None, None
        fee = _fee_poly(market, no_price)
        question = market.get("question") or ""
    else:
        side = "home"
        team = home
        ticker = f"KXNHLSPREAD-{_stamp(date, away, home)}-{kalshi.team_code(team)}2"
        payload = kalshi._get(f"{kalshi.BASE}/markets/{ticker}")
        if payload is None:
            team = away
            side = "away"
            ticker = f"KXNHLSPREAD-{_stamp(date, away, home)}-{kalshi.team_code(team)}2"
            payload = kalshi._get(f"{kalshi.BASE}/markets/{ticker}")
        if payload is None:
            print(f"  no Kalshi -1.5 for {away} at {home}")
            return None, KALSHI_NONE_REASON
        market = payload.get("market") or payload
        title = market.get("title") or ""
        if "1.5" not in title:
            return None, KALSHI_NONE_REASON
        yes = _kalshi_yes(ticker, window_start, puck, puck - ENTRY_SECONDS)
        if yes is None:
            print(f"  no 24-hour Kalshi trade for {away} at {home}")
            return None, KALSHI_MARK_REASON
        no_price = 1.0 - yes
        if not 0.05 <= no_price <= 0.95:
            return None, KALSHI_BAND_REASON
        fee = _fee_kalshi(no_price, multiplier)
        question = title
        why = None
    if announce:
        print(f"  {book} {away} at {home}: fade {side} -1.5 at {no_price:.3f}")
    return {
        "id": f"{game['id']}:{book}",
        "game_id": game["id"],
        "book": book,
        "date": date,
        "away": away,
        "home": home,
        "side": side,
        "question": question,
        "puck": puck,
        "entry_yes": round(yes, 4),
        "entry_no": round(no_price, 4),
        "fee": round(fee, 4),
        "close_yes": None,
        "home_goals": None,
        "away_goals": None,
        "covered": None,
        "profit": None,
        "clv": None,
        "status": "open",
    }, why


def _closing_yes(bet: dict, game: dict, puck: int):
    """Last yes trade before puck drop. Missing history leaves CLV blank."""
    window_start = puck - 36 * 3600
    try:
        if bet["book"] == "polymarket":
            event = _poly_event(game)
            if not event:
                return None
            side, market = _choose_line(event.get("markets") or [], game["homeTeam"], game["awayTeam"])
            token = lines._token(market) if market else None
            if not token or side != bet["side"]:
                return None
            return last_price(_poly_points(token, window_start, puck), puck - 1)
        team = game["homeTeam"]["abbrev"] if bet["side"] == "home" else game["awayTeam"]["abbrev"]
        ticker = f"KXNHLSPREAD-{_stamp(bet['date'], bet['away'], bet['home'])}-{kalshi.team_code(team)}2"
        return _kalshi_yes(ticker, window_start, puck, puck - 1)
    except RuntimeError as error:
        print(f"  no close for {bet['away']} at {bet['home']} on {bet['book']}: {error}")
        return None


def _settle(bet: dict, game: dict, home_goals: int, away_goals: int, puck: int) -> None:
    close = _closing_yes(bet, game, puck)
    did_cover = covered(home_goals, away_goals, bet["side"])
    won = not did_cover
    profit = evaluate._bet_profit(bet["entry_no"], won) - bet["fee"]
    clv = None
    if close is not None:
        clv = round(bet["entry_yes"] - close, 4)
    bet.update({
        "close_yes": None if close is None else round(close, 4),
        "home_goals": home_goals,
        "away_goals": away_goals,
        "covered": did_cover,
        "profit": round(profit, 4),
        "clv": clv,
        "status": "settled",
    })


def preview(now: datetime | None = None, dates: tuple[str, ...] = ()) -> list[dict]:
    """Both books for a slate, without writing the log or backfilling.

    A game with a Polymarket ticket has a Kalshi ticket or a miss reason
    that does not say the game had already started.
    """
    now = now or datetime.now(timezone.utc)
    now_ts = int(now.timestamp())
    games = _schedule_days(now, list(dates))
    try:
        spread_fee = lines._series_fee("KXNHLSPREAD")
        multiplier = spread_fee["fee_multiplier"] if (spread_fee.get("fee_type") or "").startswith("quadratic") else 0.0
    except RuntimeError:
        multiplier = 1.0
    rows = []
    for game in games:
        away = game["awayTeam"]["abbrev"]
        home = game["homeTeam"]["abbrev"]
        start_text = game.get("startTimeUTC") or ""
        if not start_text:
            continue
        date = game.get("gameDate") or start_text[:10]
        if dates and date not in dates:
            continue
        puck = _unix(start_text)
        state = game.get("gameState") or ""
        started = state not in ("FUT", "PRE")
        moment = datetime.fromtimestamp(puck - ENTRY_SECONDS, timezone.utc)
        if moment < TRACK_FROM or now_ts < puck - ENTRY_SECONDS:
            rows.append({
                "date": date,
                "away": away,
                "home": home,
                "state": state,
                "poly": "before the 24h window",
                "kalshi": "before the 24h window",
            })
            continue
        window = should_open(puck, now_ts, started, False)
        poly = _open_bet(game, "polymarket", puck, away, home, date, multiplier, announce=False) if window else None
        kalshi_bet, why = _consider(game, "kalshi", puck, away, home, date, multiplier, announce=False)
        action, reason = kalshi_call(window, kalshi_bet, why)
        if poly is not None:
            poly_text = f"ticket {poly['entry_no']}"
        elif window:
            poly_text = "no trade yet"
        else:
            poly_text = "window closed, not backfilled"
        if action == "open" and kalshi_bet is not None:
            kalshi_text = f"ticket {kalshi_bet['entry_no']}"
        elif action == "wait":
            kalshi_text = why or KALSHI_MARK_REASON
        else:
            kalshi_text = reason or KALSHI_MARK_REASON
        rows.append({
            "date": date,
            "away": away,
            "home": home,
            "state": state,
            "poly": poly_text,
            "kalshi": kalshi_text,
        })
    return rows


if __name__ == "__main__":
    run()
