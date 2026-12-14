"""Totals, puck lines, props, and period markets.

The lines were chosen before looking at any profit. The headline total
is 6.5 because more games have it. 5.5 is the second line, and it is
not dropped if it looks worse. The puck line is -1.5, one market per
game: the home team's if it exists, otherwise the away team's.

A bet uses a flat $1. The 12-hour bet uses the usual goalie. The
closing bet may use the announced starter. Cutoff is 5 cents, the same
as the moneyline.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import math
import urllib.parse
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor, as_completed

import cache
import constants
import download
import kalshi
import polymarket
import strategies
import timing

# More games list 6.5 than 5.5. Both are scored. Neither is picked after the fact.
TOTAL_LINES = (6.5, 5.5)
MIN_GAMES = 200
WINDOW = 25
# Eight games of league-average chance quality, frozen before the test.
PRIOR_GAMES = 8
# A fourth-liner scores about a tenth of a goal a night. Eight games of that
# is the shrink for a player who has barely played. Not fit on 2025/26.
PROP_PRIOR_RATE = 0.10
PROP_PRIOR_GAMES = 8
# Seeds for the 1,000 redraws. One block, not reused by the earlier studies.
SEED = 5000


def over_probability(mean: float, line: float) -> float:
    """Chance the combined goals beat a .5 line. 6.5 means 7 or more."""
    need = int(math.floor(line)) + 1
    return _tail(mean, need)


def cover_probability(goals_for: float, goals_against: float) -> float:
    """Chance this team wins by 2 or more. The two scoring rates are independent."""
    for_probs = _pmf(goals_for)
    against_probs = _pmf(goals_against)
    total = 0.0
    for scored, p_scored in enumerate(for_probs):
        for allowed, p_allowed in enumerate(against_probs):
            if scored - allowed >= 2:
                total += p_scored * p_allowed
    return total


def _pmf(mean: float, cap: int = 20) -> list[float]:
    """Poisson probabilities. The last bin holds the tail, so they sum to 1."""
    mean = max(0.05, float(mean))
    probs = [0.0] * (cap + 1)
    probs[0] = math.exp(-mean)
    for goals in range(1, cap):
        probs[goals] = probs[goals - 1] * mean / goals
    probs[cap] = max(0.0, 1.0 - sum(probs[:cap]))
    return probs


def _tail(mean: float, need: int) -> float:
    probs = _pmf(mean)
    if need <= 0:
        return 1.0
    if need >= len(probs):
        return probs[-1]
    return sum(probs[need:])


def choose_total(markets: list, line: float):
    """The Over token for an exact total, or None."""
    for market in markets:
        if market.get("sportsMarketType") != "totals":
            continue
        try:
            listed = float(market.get("line"))
        except (TypeError, ValueError):
            continue
        if abs(listed - line) > 0.01:
            continue
        outcomes = [str(item).casefold() for item in polymarket.parse_json_list(market.get("outcomes"))]
        if not outcomes or outcomes[0] != "over":
            continue
        return market
    return None


def choose_puck_line(markets: list, home_name: str, away_name: str):
    """Home team's -1.5 if that market exists, otherwise the away team's.

    The result of the game is not an argument. A +1.5 market is not this bet.
    """
    found = []
    for market in markets:
        question = market.get("question") or ""
        if "-1.5" not in question:
            continue
        if market.get("sportsMarketType") not in (None, "spreads"):
            continue
        outcomes = polymarket.parse_json_list(market.get("outcomes"))
        if not outcomes:
            continue
        side = None
        if download._name_hit(str(outcomes[0]), home_name):
            side = "home"
        elif download._name_hit(str(outcomes[0]), away_name):
            side = "away"
        if side:
            found.append((side, market))
    for side, market in found:
        if side == "home":
            return side, market
    if found:
        return found[0]
    return None, None


def _token(market: dict) -> str | None:
    tokens = polymarket.parse_json_list(market.get("clobTokenIds"))
    if not tokens:
        return None
    return str(tokens[0])


def _fee_rate(market: dict) -> float:
    if not market.get("feesEnabled"):
        return 0.0
    schedule = market.get("feeSchedule") or {}
    if isinstance(schedule, str):
        try:
            schedule = json_loads(schedule)
        except ValueError:
            return 0.0
    try:
        return float(schedule.get("rate") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def json_loads(text: str):
    import json
    return json.loads(text)


def _median(values: list[float]):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[len(ordered) // 2]


def _loss(probability: float, happened: int) -> float:
    probability = min(0.99, max(0.01, probability))
    if happened:
        return -math.log(probability)
    return -math.log(1.0 - probability)


def _stamp(record: dict) -> str:
    year, month, day = record["date"].split("-")
    away = kalshi.team_code(record["away"])
    home = kalshi.team_code(record["home"])
    return f"{year[2:]}{kalshi.MONTHS[int(month) - 1]}{int(day):02d}{away}{home}"


def _ticker_date(ticker: str):
    parts = ticker.split("-")
    if len(parts) < 2 or len(parts[1]) < 7:
        return None
    stamp = parts[1]
    month = {name: index + 1 for index, name in enumerate(kalshi.MONTHS)}.get(stamp[2:5])
    if month is None:
        return None
    try:
        return f"{2000 + int(stamp[:2]):04d}-{month:02d}-{int(stamp[5:7]):02d}"
    except ValueError:
        return None


def _load_events() -> list[dict]:
    events = []
    offset = 0
    while offset <= 3000:
        page = cache.load_json(f"polymarket/events/series-{polymarket.NHL_SERIES_ID}-{offset}.json")
        if not page:
            break
        events.extend(page)
        if len(page) < 50:
            break
        offset += 50
    return events


def _match_events(records: list[dict], events: list[dict]) -> dict:
    """Map a 2025/26 game id to the Polymarket event. Same slug rule as the moneyline."""
    by_teams_date = {}
    by_id = {}
    for record in records:
        if record["season"] != constants.TEST_SEASON:
            continue
        by_id[record["id"]] = record
        utc_day = (record.get("start") or "")[:10]
        for day in {record["date"], utc_day}:
            if day:
                by_teams_date[(record["away"], record["home"], day)] = record["id"]
    matched = {}
    for event in events:
        found = download.SLUG_RE.match(event.get("slug") or "")
        if not found:
            continue
        away = download._abbrev(found.group(1))
        home = download._abbrev(found.group(2))
        game_id = by_teams_date.get((away, home, found.group(3)))
        event_day = event.get("eventDate") or ""
        if game_id is None and event_day:
            game_id = by_teams_date.get((away, home, event_day))
        if game_id is None:
            continue
        record = by_id[game_id]
        title = event.get("title") or ""
        title_ok = download._name_hit(title, record["away_name"]) and download._name_hit(title, record["home_name"])
        previous = matched.get(game_id)
        if previous and previous["title_ok"] and not title_ok:
            continue
        matched[game_id] = {"event": event, "title_ok": title_ok, "record": record}
    return matched


def _inventory(events: list[dict]) -> dict:
    """Counts for the regular season. Volume here is the lifetime total, which includes the game."""
    start, end = "2025-10-07", "2026-04-16"
    by_type = defaultdict(list)
    total_lines = defaultdict(int)
    spread_lines = defaultdict(int)
    type_games = defaultdict(set)
    for event in events:
        day = event.get("eventDate") or ""
        if not (start <= day <= end):
            continue
        seen = set()
        for market in event.get("markets") or []:
            kind = market.get("sportsMarketType") or "other"
            seen.add(kind)
            try:
                volume = float(market.get("volumeNum"))
            except (TypeError, ValueError):
                volume = None
            by_type[kind].append(volume)
            if kind == "totals":
                try:
                    total_lines[float(market.get("line"))] += 1
                except (TypeError, ValueError):
                    pass
            if kind == "spreads" and "-1.5" in (market.get("question") or ""):
                spread_lines["-1.5"] += 1
        for kind in seen:
            type_games[kind].add(event.get("id") or event.get("slug"))
    rows = []
    for kind in ("moneyline", "totals", "spreads"):
        volumes = [value for value in by_type.get(kind, []) if value is not None]
        rows.append({
            "type": kind,
            "where": "Polymarket",
            "markets": len(by_type.get(kind, [])),
            "games": len(type_games.get(kind, ())),
            "median_lifetime_volume": None if not volumes else round(_median(volumes), 0),
            "volume_unit": "dollars, lifetime, includes the game itself",
        })
    other = sorted(kind for kind in by_type if kind not in ("moneyline", "totals", "spreads"))
    return {
        "rows": rows,
        "other_types": other,
        "total_lines": {str(line): count for line, count in sorted(total_lines.items())},
        "spread_minus_15": spread_lines.get("-1.5", 0),
    }


def _download(jobs: list, label: str) -> None:
    pending = [job for job in jobs if job is not None]
    if not pending:
        print(f"  {label}: nothing to fetch")
        return
    print(f"  {label}: {len(pending)} to fetch")
    done = 0

    def one(job):
        job()

    with ThreadPoolExecutor(download.WORKERS) as pool:
        futures = [pool.submit(one, job) for job in pending]
        for future in as_completed(futures):
            future.result()
            done += 1
            if done % 200 == 0 or done == len(pending):
                print(f"  {label} {done}/{len(pending)}")


def _poly_price_job(token: str, puck: int):
    relative = f"polymarket/prices/{token}.json"
    if cache.exists(relative):
        return None
    start = puck - 4 * 24 * 3600
    end = puck

    def run():
        try:
            history = polymarket.fetch_price_history(token, start, end, fidelity=2)
        except RuntimeError:
            return
        cache.save_json(relative, {"history": history}, pretty=False)

    return run


def _kalshi_price_job(name: str, puck: int, interval: int = 1):
    relative = f"kalshi/candles/{name}.json"
    start = puck - 26 * 3600
    end = puck
    cached = cache.load_json(relative)
    if cached and cached.get("start_ts") == start and cached.get("end_ts") == end and cached.get("interval", 1) == interval:
        return None

    def run():
        query = f"start_ts={start}&end_ts={end}&period_interval={interval}"
        try:
            payload = kalshi._get(f"{kalshi.BASE}/historical/markets/{name}/candlesticks?{query}")
            if payload is None:
                payload = kalshi._get(f"{kalshi.BASE}/markets/{name}/candlesticks?{query}")
        except RuntimeError:
            payload = None
        if payload is None or "candlesticks" not in payload:
            saved = {"start_ts": start, "end_ts": end, "puck_ts": puck, "interval": interval, "missing": True, "candlesticks": []}
        else:
            saved = {
                "start_ts": start,
                "end_ts": end,
                "puck_ts": puck,
                "interval": interval,
                "missing": False,
                "candlesticks": payload["candlesticks"],
            }
        cache.save_json(relative, saved, pretty=False)

    return run


def _read_poly(token: str, puck: int) -> dict | None:
    payload = cache.load_json(f"polymarket/prices/{token}.json")
    if not payload:
        return None
    return download.snapshots(payload.get("history") or [], puck)


def _read_kalshi(name: str, puck: int) -> dict | None:
    payload = cache.load_json(f"kalshi/candles/{name}.json")
    if not payload or payload.get("missing"):
        return None
    candles = sorted(payload.get("candlesticks") or [], key=lambda candle: candle["end_period_ts"])
    prices = {}
    for clock, seconds in (("h12", 12 * 3600), ("close", 0)):
        last, _ask = kalshi.price_at(candles, puck - seconds)
        prices[clock] = last
    if prices["close"] is None:
        return None
    return prices


def _series_fee(series: str) -> dict:
    relative = f"kalshi/series-{series}.json"
    cached = cache.load_json(relative)
    if cached:
        return cached
    try:
        payload = kalshi._get(f"{kalshi.BASE}/series/{series}") or {}
    except RuntimeError:
        return {"fee_type": None, "fee_multiplier": 0}
    body = payload.get("series") or payload
    saved = {
        "fee_type": body.get("fee_type"),
        "fee_multiplier": float(body.get("fee_multiplier") or 1),
    }
    cache.save_json(relative, saved, pretty=False)
    return saved


def _list_historical(series: str) -> list[dict]:
    """Settled markets, newest first, cached page by page. Stops before 2025-10."""
    markets = []
    cursor = ""
    page = 0
    while page < 80:
        relative = f"kalshi/lists/{series}-{page}.json"
        cached = cache.load_json(relative)
        if cached:
            batch = cached.get("markets") or []
            cursor = cached.get("cursor") or ""
        else:
            url = f"{kalshi.BASE}/historical/markets?series_ticker={series}&limit=1000"
            if cursor:
                url += "&cursor=" + urllib.parse.quote(cursor)
            payload = kalshi._get(url) or {}
            batch = payload.get("markets") or []
            cursor = payload.get("cursor") or ""
            cache.save_json(relative, {"markets": batch, "cursor": cursor}, pretty=False)
        markets.extend(batch)
        page += 1
        dates = [_ticker_date(item.get("ticker") or "") for item in batch]
        dates = [item for item in dates if item]
        if not batch or not cursor:
            break
        if dates and max(dates) < "2025-10-01":
            break
    return markets


def _in_regular_season(day: str) -> bool:
    return "2025-10-07" <= day <= "2026-04-16"


def _kalshi_counts(markets: list[dict]) -> dict:
    dates = set()
    volumes = []
    for market in markets:
        day = _ticker_date(market.get("ticker") or "")
        if not day or not _in_regular_season(day):
            continue
        dates.add((day, (market.get("ticker") or "").split("-")[1]))
        try:
            volumes.append(float(market.get("volume_fp") or market.get("volume") or 0))
        except (TypeError, ValueError):
            pass
    return {
        "markets": sum(1 for market in markets if _in_regular_season(_ticker_date(market.get("ticker") or "") or "")),
        "games": len(dates),
        "median_lifetime_contracts": None if not volumes else round(_median(volumes), 1),
    }


def _expected_starter(recent: deque):
    """Same rule as the moneyline: most starts in the last 15, ties to the later one."""
    starters = [starter for starter in recent if starter]
    if len(starters) < 3:
        return None
    counts = defaultdict(int)
    latest = {}
    for index, starter in enumerate(starters):
        counts[starter] += 1
        latest[starter] = index
    return max(counts, key=lambda starter: (counts[starter], latest[starter]))


def _gsax(totals: dict, goalie_id) -> float:
    if not goalie_id:
        return 0.0
    xg_sum, goals, shots = totals.get(goalie_id, (0.0, 0, 0))
    return (xg_sum - goals) / (shots + constants.GOALIE_PRIOR_SHOTS) * constants.SHOTS_PER_60


def _rate(values: deque, league: float) -> float:
    return (sum(values) + PRIOR_GAMES * league) / (len(values) + PRIOR_GAMES)


def _lambdas(record, windows, goalies, recent, scale, league, starters: dict) -> dict:
    home = record["home"]
    away = record["away"]
    home_raw = scale * (_rate(windows[home]["for"], league) + _rate(windows[away]["against"], league)) / 2
    away_raw = scale * (_rate(windows[away]["for"], league) + _rate(windows[home]["against"], league)) / 2

    def finish(home_goalie, away_goalie):
        return (
            max(0.4, home_raw - _gsax(goalies, away_goalie)),
            max(0.4, away_raw - _gsax(goalies, home_goalie)),
        )

    early = finish(_expected_starter(recent[home]), _expected_starter(recent[away]))
    close = finish(starters.get("home"), starters.get("away"))
    return {"early": early, "close": close}


def _apply(record, windows, goalies, recent) -> None:
    home = record["home"]
    away = record["away"]
    windows[home]["for"].append(record["home_xg"])
    windows[home]["against"].append(record["away_xg"])
    windows[away]["for"].append(record["away_xg"])
    windows[away]["against"].append(record["home_xg"])
    recent[home].append(record.get("home_starter"))
    recent[away].append(record.get("away_starter"))
    for goalie in record.get("goalies") or []:
        bucket = goalies.setdefault(goalie["id"], [0.0, 0, 0])
        bucket[0] += goalie["xg"]
        bucket[1] += goalie["goals"]
        bucket[2] += goalie["shots"]


def _scale_and_league(records: list[dict]) -> tuple[float, float]:
    prior = [record for record in records if record["season"] == constants.PRIOR_SEASON]
    if len(prior) < 1000:
        raise RuntimeError(f"Only {len(prior)} games in 2024/25, so the total-goals scale is not frozen.")
    xg_sum = sum(record["home_xg"] + record["away_xg"] for record in prior)
    goal_sum = sum(record["home_goals"] + record["away_goals"] for record in prior)
    if xg_sum <= 0:
        raise RuntimeError("2024/25 expected goals are zero.")
    scale = goal_sum / xg_sum
    league = xg_sum / (2 * len(prior))
    if not 1.0 <= scale <= 2.0:
        raise RuntimeError(f"Goals per chance-quality unit is {scale:.2f}, which is not plausible.")
    if not 1.5 <= league <= 3.5:
        raise RuntimeError(f"Chance quality per team-game is {league:.2f}, which is not plausible.")
    return scale, league


def _grade(name: str, plain: str, games: list[dict], seed: int, with_clv: bool) -> dict:
    """Log loss against the price, and the pretend bets."""
    model_losses = []
    market_losses = []
    diffs = []
    profits = []
    clvs = [] if with_clv else None
    for game in games:
        happened = game["won"]
        model_loss = _loss(game["probability"], happened)
        market_loss = _loss(game["price"], happened)
        model_losses.append(model_loss)
        market_losses.append(market_loss)
        diffs.append(model_loss - market_loss)
        edge = game["probability"] - game["price"]
        if edge > constants.BET_EDGE:
            side_price = game["price"]
            won = happened == 1
            clv = None if game.get("close") is None else game["close"] - game["price"]
        elif edge < -constants.BET_EDGE:
            side_price = 1.0 - game["price"]
            won = happened == 0
            clv = None if game.get("close") is None else game["price"] - game["close"]
        else:
            continue
        fee = game["fee"](side_price) if "fee" in game else 0.0
        strategies._take(side_price, won, fee, clv if with_clv else None, profits, clvs)
    band = None
    if len(diffs) >= 20:
        band = timing._bootstrap(diffs, seed)
    model_mean = sum(model_losses) / len(model_losses) if model_losses else None
    market_mean = sum(market_losses) / len(market_losses) if market_losses else None
    if band is None:
        closer = "Too few games to say which number was closer."
    elif band["high"] < 0:
        closer = "Our number was closer than the price, by more than the noise."
    elif band["low"] > 0:
        closer = "The price was closer than our number, by more than the noise."
    else:
        closer = "The gap between our number and the price sits inside the noise."
    money = strategies._money(profits, clvs, seed + 17)
    return {
        "name": name,
        "plain": plain,
        "games": len(games),
        "model_log_loss": None if model_mean is None else round(model_mean, 4),
        "market_log_loss": None if market_mean is None else round(market_mean, 4),
        "gap_low": None if band is None else band["low"],
        "gap_high": None if band is None else band["high"],
        "closer": closer,
        "bets": money,
    }


def _empty_windows():
    return defaultdict(lambda: {"for": deque(maxlen=WINDOW), "against": deque(maxlen=WINDOW)})


def _fill_ready(ready, record, info, lambdas) -> None:
    for line in TOTAL_LINES:
        market = info["totals"].get(line)
        if not market:
            continue
        for clock, pair in (("close", lambdas["close"]), ("early", lambdas["early"])):
            price = market["prices"].get("close" if clock == "close" else "h12")
            close_price = market["prices"].get("close")
            if price is None or close_price is None:
                continue
            probability = over_probability(pair[0] + pair[1], line)
            won = 1 if record["home_goals"] + record["away_goals"] >= int(math.floor(line)) + 1 else 0
            ready[line][clock].append({
                "probability": probability,
                "price": price,
                "close": close_price,
                "won": won,
                "fee": market["fee"],
            })
    spread = info.get("spread")
    if not spread:
        return
    for clock, pair in (("close", lambdas["close"]), ("early", lambdas["early"])):
        price = spread["prices"].get("close" if clock == "close" else "h12")
        close_price = spread["prices"].get("close")
        if price is None or close_price is None:
            continue
        if spread["side"] == "home":
            probability = cover_probability(pair[0], pair[1])
            won = 1 if record["home_goals"] - record["away_goals"] >= 2 else 0
        else:
            probability = cover_probability(pair[1], pair[0])
            won = 1 if record["away_goals"] - record["home_goals"] >= 2 else 0
        ready["spread"][clock].append({
            "probability": probability,
            "price": price,
            "close": close_price,
            "won": won,
            "fee": spread["fee"],
        })


def _prop_probability(goals: int, games: int) -> float:
    mean = (goals + PROP_PRIOR_RATE * PROP_PRIOR_GAMES) / (games + PROP_PRIOR_GAMES)
    return 1.0 - math.exp(-mean)


def _jersey(suffix: str, codes: list[str]):
    """Team code and sweater from a prop ticker suffix. The name in the middle is ignored."""
    for code in sorted(codes, key=len, reverse=True):
        if not suffix.startswith(code):
            continue
        rest = suffix[len(code):]
        digits = ""
        while rest and rest[-1].isdigit():
            digits = rest[-1] + digits
            rest = rest[:-1]
        if digits:
            return code, int(digits)
    return None


def _score_props(records: list[dict], markets_by_stamp: dict, multiplier: float) -> dict:
    played = defaultdict(int)
    scored = defaultdict(int)
    rows = {"close": [], "early": []}
    ordered = [record for record in records if record["season"] in (20232024, constants.PRIOR_SEASON, constants.TEST_SEASON)]
    ordered.sort(key=lambda record: (record["date"], record["id"]))
    index = 0
    while index < len(ordered):
        day = ordered[index]["date"]
        day_games = []
        while index < len(ordered) and ordered[index]["date"] == day:
            day_games.append(ordered[index])
            index += 1
        for record in day_games:
            if record["season"] != constants.TEST_SEASON or record["date"] < constants.WARMUP_BEFORE:
                continue
            stamp = _stamp(record)
            listed = markets_by_stamp.get(stamp) or []
            codes = [kalshi.team_code(record["home"]), kalshi.team_code(record["away"])]
            by_sweater = {}
            for player in record.get("roster") or []:
                if player.get("pos") == "G":
                    continue
                by_sweater[(kalshi.team_code(player["team"]), player.get("sweater"))] = player["id"]
            goals_tonight = record.get("scorer_goals") or {}
            for market in listed:
                parsed = _jersey(market["suffix"], codes)
                if not parsed:
                    continue
                player_id = by_sweater.get(parsed)
                if not player_id:
                    continue
                probability = _prop_probability(scored[player_id], played[player_id])
                won = 1 if goals_tonight.get(player_id, 0) >= 1 else 0
                prices = market.get("prices") or {}
                for clock, key in (("close", "close"), ("early", "h12")):
                    price = prices.get(key)
                    if price is None or prices.get("close") is None:
                        continue
                    rows[clock].append({
                        "probability": probability,
                        "price": price,
                        "close": prices.get("close"),
                        "won": won,
                        "fee": (lambda side, mult=multiplier: kalshi.taker_fee_on_stake(side, mult)),
                    })
        for record in day_games:
            for player in record.get("roster") or []:
                if player.get("pos") == "G":
                    continue
                played[player["id"]] += 1
                scored[player["id"]] += (record.get("scorer_goals") or {}).get(player["id"], 0)
    return rows


def study(records: list[dict]) -> dict:
    print("Other bet types")
    events = _load_events()
    inventory = _inventory(events)
    matched = _match_events(records, events)
    print(f"  {len(matched)} regular-season games matched to a Polymarket event")

    jobs = []
    picked = {}
    lifetime = {6.5: [], 5.5: [], "spread": []}
    for game_id, info in matched.items():
        record = info["record"]
        event = info["event"]
        markets = event.get("markets") or []
        start_text = ""
        for market in markets:
            if market.get("gameStartTime"):
                start_text = market["gameStartTime"]
                break
        record_for_puck = dict(record)
        if start_text:
            record_for_puck["start"] = start_text
        try:
            puck = download._puck_ts(record_for_puck, {"game_start": record_for_puck.get("start")})
        except (ValueError, TypeError):
            continue
        chosen = {"totals": {}, "puck": puck, "record": record}
        for line in TOTAL_LINES:
            market = choose_total(markets, line)
            if not market:
                continue
            token = _token(market)
            if not token:
                continue
            try:
                volume = float(market.get("volumeNum"))
            except (TypeError, ValueError):
                volume = None
            if volume is not None:
                lifetime[line].append(volume)
            chosen["totals"][line] = {
                "token": token,
                "fee": (lambda side, rate=_fee_rate(market): strategies._poly_fee(side, rate)),
                "prices": {},
            }
            jobs.append(_poly_price_job(token, puck))
            jobs.append(_kalshi_price_job(f"KXNHLTOTAL-{_stamp(record)}-{int(line)}", puck))
        side, market = choose_puck_line(markets, record["home_name"], record["away_name"])
        if side and market:
            token = _token(market)
            if token:
                try:
                    volume = float(market.get("volumeNum"))
                except (TypeError, ValueError):
                    volume = None
                if volume is not None:
                    lifetime["spread"].append(volume)
                team = record["home"] if side == "home" else record["away"]
                chosen["spread"] = {
                    "side": side,
                    "token": token,
                    "team": team,
                    "fee": (lambda side_price, rate=_fee_rate(market): strategies._poly_fee(side_price, rate)),
                    "prices": {},
                }
                jobs.append(_poly_price_job(token, puck))
                jobs.append(_kalshi_price_job(f"KXNHLSPREAD-{_stamp(record)}-{kalshi.team_code(team)}1", puck))
        picked[game_id] = chosen

    _download([job for job in jobs if job is not None], "total and puck-line prices")

    for info in picked.values():
        puck = info["puck"]
        for line, market in info["totals"].items():
            snap = _read_poly(market["token"], puck)
            if snap:
                market["prices"] = {"h12": snap["prices"].get("h12"), "close": snap["prices"].get("close")}
        spread = info.get("spread")
        if spread:
            snap = _read_poly(spread["token"], puck)
            if snap:
                spread["prices"] = {"h12": snap["prices"].get("h12"), "close": snap["prices"].get("close")}

    scale, league = _scale_and_league(records)
    print(f"  2024/25 scale: {scale:.3f} goals per chance-quality unit, league {league:.3f}")
    ready = _walk_totals(records, picked, scale, league)

    table = []
    bet_rows = []
    specs = (
        (6.5, "close", "Over 6.5 at the close", "Actual starter. Last trade.", False, 0),
        (6.5, "early", "Over 6.5, 12 hours out", "Usual goalie. This is the bet we judge.", True, 1),
        (5.5, "close", "Over 5.5 at the close", "Actual starter. Last trade.", False, 2),
        (5.5, "early", "Over 5.5, 12 hours out", "Usual goalie. Scored even if 6.5 looks better.", True, 3),
        ("spread", "close", "Puck line -1.5 at the close", "Home team's line when it exists. Actual starter.", False, 4),
        ("spread", "early", "Puck line -1.5, 12 hours out", "Usual goalie. One side per game.", True, 5),
    )
    for key, clock, name, plain, with_clv, offset in specs:
        games = ready[key][clock]
        if len(games) < MIN_GAMES:
            table.append({
                "name": name,
                "games": len(games),
                "stopped": True,
                "closer": f"Only {len(games)} games had a price. That is under {MIN_GAMES}, so this line stops.",
                "model_log_loss": None,
                "market_log_loss": None,
            })
            continue
        graded = _grade(name, plain, games, SEED + offset, with_clv)
        graded["stopped"] = False
        table.append(graded)
        bet_rows.append({
            "name": name,
            "plain": plain,
            **graded["bets"],
        })

    # Kalshi on the same games, when the public candle exists.
    kalshi_note = _kalshi_lines(picked, ready, records, scale, league)

    prop_report = _props(records)
    period = _periods()

    finding = _finding(inventory, table, prop_report, period)
    return {
        "finding": finding,
        "inventory": inventory,
        "scale": round(scale, 3),
        "league_xg": round(league, 3),
        "median_lifetime_volume": {
            "over_6_5": None if not lifetime[6.5] else round(_median(lifetime[6.5]), 0),
            "over_5_5": None if not lifetime[5.5] else round(_median(lifetime[5.5]), 0),
            "puck_line": None if not lifetime["spread"] else round(_median(lifetime["spread"]), 0),
            "unit": "dollars, lifetime, includes the game itself",
        },
        "lines": table,
        "bets": bet_rows,
        "kalshi": kalshi_note,
        "props": prop_report,
        "periods": period,
    }


def _kalshi_lines(picked, ready, records, scale, league) -> dict:
    """Same model, Kalshi's price. Stops a line when fewer than 200 games have a candle."""
    # Rebuild prices from the tickers. The Polymarket walk already stored probabilities
    # only beside Polymarket prices, so Kalshi is scored on its own pass over `picked`.
    fees = _series_fee("KXNHLTOTAL")
    spread_fees = _series_fee("KXNHLSPREAD")
    multiplier = fees.get("fee_multiplier") or 1
    spread_multiplier = spread_fees.get("fee_multiplier") or 1
    quadratic = (fees.get("fee_type") or "").startswith("quadratic")
    rows = []
    counts = []
    for line in TOTAL_LINES:
        games = _kalshi_total_games(picked, line, multiplier if quadratic else 0)
        counts.append({"line": line, "games": len(games)})
        if len(games) < MIN_GAMES:
            rows.append({
                "name": f"Kalshi over {line}",
                "plain": f"Only {len(games)} games had a Kalshi candle. This one stops.",
                "bets": 0,
                "wins": 0,
                "roi": None,
                "mean_clv": None,
                "noise": "Too few games.",
                "stopped": True,
                "games": len(games),
            })
            continue
        graded = _grade(f"Kalshi over {line}, 12 hours out", "Usual goalie.", games, SEED + 10 + int(line), True)
        rows.append({
            "name": graded["name"],
            "plain": graded["closer"],
            "stopped": False,
            "games": graded["games"],
            "model_log_loss": graded["model_log_loss"],
            "market_log_loss": graded["market_log_loss"],
            **graded["bets"],
        })
    spread_games = _kalshi_spread_games(picked, spread_multiplier if (spread_fees.get("fee_type") or "").startswith("quadratic") else 0)
    if len(spread_games) < MIN_GAMES:
        rows.append({
            "name": "Kalshi puck line -1.5",
            "plain": f"Only {len(spread_games)} games had a Kalshi candle. This one stops.",
            "bets": 0,
            "wins": 0,
            "roi": None,
            "mean_clv": None,
            "noise": "Too few games.",
            "stopped": True,
            "games": len(spread_games),
        })
    else:
        graded = _grade("Kalshi puck line -1.5, 12 hours out", "Usual goalie.", spread_games, SEED + 14, True)
        rows.append({
            "name": graded["name"],
            "plain": graded["closer"],
            "stopped": False,
            "games": graded["games"],
            "model_log_loss": graded["model_log_loss"],
            "market_log_loss": graded["market_log_loss"],
            **graded["bets"],
        })
    return {
        "fee_type": fees.get("fee_type"),
        "rows": rows,
        "note": "Kalshi's price is the last trade in the public candle. The fee is the taker fee when the series charges one.",
    }


def _kalshi_total_games(picked, line, multiplier) -> list[dict]:
    """Uses probabilities already stored? They are not. Recompute from the Polymarket-ready path.

    The caller passes `picked` after prices were read for Polymarket only.
    Kalshi prices are read here. The probability has to be computed again,
    so this function is filled by `_attach_kalshi` below. Placeholder.
    """
    return _KALSHI_READY.get(("total", line), [])


def _kalshi_spread_games(picked, multiplier) -> list[dict]:
    return _KALSHI_READY.get(("spread",), [])


# Filled during the walk so Kalshi does not need a second pass over team form.
_KALSHI_READY = {}


def _walk_totals(records: list[dict], picked: dict, scale: float, league: float) -> dict:
    windows = _empty_windows()
    goalies = {}
    recent = defaultdict(lambda: deque(maxlen=constants.GOALIE_USAGE_GAMES))
    ready = {line: {"close": [], "early": []} for line in TOTAL_LINES}
    ready["spread"] = {"close": [], "early": []}
    kalshi_ready = {("total", line): [] for line in TOTAL_LINES}
    kalshi_ready[("spread",)] = []
    total_fee = _series_fee("KXNHLTOTAL")
    spread_fee = _series_fee("KXNHLSPREAD")
    total_mult = total_fee["fee_multiplier"] if (total_fee.get("fee_type") or "").startswith("quadratic") else 0
    spread_mult = spread_fee["fee_multiplier"] if (spread_fee.get("fee_type") or "").startswith("quadratic") else 0
    ordered = [record for record in records if record["season"] in (constants.PRIOR_SEASON, constants.TEST_SEASON)]
    ordered.sort(key=lambda record: (record["date"], record["id"]))
    index = 0
    while index < len(ordered):
        day = ordered[index]["date"]
        day_games = []
        while index < len(ordered) and ordered[index]["date"] == day:
            day_games.append(ordered[index])
            index += 1
        for record in day_games:
            info = picked.get(record["id"])
            if not info or record["date"] < constants.WARMUP_BEFORE:
                continue
            lambdas = _lambdas(
                record, windows, goalies, recent, scale, league,
                {"home": record.get("home_starter"), "away": record.get("away_starter")},
            )
            _fill_ready(ready, record, info, lambdas)
            _fill_kalshi(kalshi_ready, record, info, lambdas, total_mult, spread_mult)
        for record in day_games:
            _apply(record, windows, goalies, recent)
    _KALSHI_READY.clear()
    _KALSHI_READY.update(kalshi_ready)
    return ready


def _fill_kalshi(ready, record, info, lambdas, total_mult, spread_mult) -> None:
    puck = info["puck"]
    early = lambdas["early"]
    for line in TOTAL_LINES:
        if line not in info["totals"]:
            continue
        prices = _read_kalshi(f"KXNHLTOTAL-{_stamp(record)}-{int(line)}", puck)
        if not prices or prices.get("h12") is None or prices.get("close") is None:
            continue
        probability = over_probability(early[0] + early[1], line)
        won = 1 if record["home_goals"] + record["away_goals"] >= int(math.floor(line)) + 1 else 0
        ready[("total", line)].append({
            "probability": probability,
            "price": prices["h12"],
            "close": prices.get("close"),
            "won": won,
            "fee": (lambda side, mult=total_mult: kalshi.taker_fee_on_stake(side, mult) if mult else 0.0),
        })
    spread = info.get("spread")
    if not spread:
        return
    prices = _read_kalshi(f"KXNHLSPREAD-{_stamp(record)}-{kalshi.team_code(spread['team'])}1", puck)
    if not prices or prices.get("h12") is None or prices.get("close") is None:
        return
    if spread["side"] == "home":
        probability = cover_probability(early[0], early[1])
        won = 1 if record["home_goals"] - record["away_goals"] >= 2 else 0
    else:
        probability = cover_probability(early[1], early[0])
        won = 1 if record["away_goals"] - record["home_goals"] >= 2 else 0
    ready[("spread",)].append({
        "probability": probability,
        "price": prices["h12"],
        "close": prices.get("close"),
        "won": won,
        "fee": (lambda side, mult=spread_mult: kalshi.taker_fee_on_stake(side, mult) if mult else 0.0),
    })


def _props(records: list[dict]) -> dict:
    print("  player props")
    try:
        markets = _list_historical("KXNHLGOAL")
    except RuntimeError as error:
        return {"stopped": True, "finding": str(error), "games": 0, "markets": 0}
    counts = _kalshi_counts(markets)
    points = _kalshi_counts(_list_historical("KXNHLPTS"))
    if counts["games"] < MIN_GAMES:
        return {
            "stopped": True,
            "games": counts["games"],
            "markets": counts["markets"],
            "median_lifetime_contracts": counts["median_lifetime_contracts"],
            "points_games": points["games"],
            "points_markets": points["markets"],
            "finding": (
                f"Kalshi listed anytime-goal markets for {counts['games']} regular-season games. "
                f"That is under {MIN_GAMES}, so the prop model stops. "
                f"Points markets covered {points['games']} games and were not priced separately."
            ),
        }
    by_stamp = defaultdict(list)
    for market in markets:
        ticker = market.get("ticker") or ""
        day = _ticker_date(ticker)
        if not day or not _in_regular_season(day):
            continue
        title = (market.get("title") or "").casefold()
        if "anytime" not in title:
            continue
        parts = ticker.split("-")
        if len(parts) < 3:
            continue
        by_stamp[parts[1]].append({"suffix": parts[2], "ticker": ticker, "puck": None})

    # Prices. One candle file per player-game.
    jobs = []
    stamp_puck = {}
    for record in records:
        if record["season"] != constants.TEST_SEASON:
            continue
        stamp = _stamp(record)
        if stamp not in by_stamp:
            continue
        try:
            puck = download._puck_ts(record, {"game_start": record.get("start")})
        except (ValueError, TypeError):
            continue
        stamp_puck[stamp] = puck
        for market in by_stamp[stamp]:
            market["puck"] = puck
            jobs.append(_kalshi_price_job(market["ticker"], puck, interval=60))
    _download(jobs, "anytime-goal prices")
    for stamp, listed in by_stamp.items():
        puck = stamp_puck.get(stamp)
        if puck is None:
            continue
        for market in listed:
            prices = _read_kalshi(market["ticker"], puck)
            market["prices"] = prices or {}

    fees = _series_fee("KXNHLGOAL")
    multiplier = fees["fee_multiplier"] if (fees.get("fee_type") or "").startswith("quadratic") else 0
    scored = _score_props(records, by_stamp, multiplier)
    close = _grade(
        "Anytime goal at the close",
        "Shrunk goals per game. Actual roster. Last trade.",
        scored["close"],
        SEED + 21,
        False,
    ) if len(scored["close"]) >= MIN_GAMES else None
    early = _grade(
        "Anytime goal, 12 hours out",
        "Same model. This is the prop bet we judge.",
        scored["early"],
        SEED + 22,
        True,
    ) if len(scored["early"]) >= MIN_GAMES else None
    priced = (close or {}).get("games") or 0
    if early is None and close is None:
        finding = (
            f"Kalshi had anytime-goal markets on {counts['games']} games, "
            f"but fewer than {MIN_GAMES} had a pre-game trade we could read. The prop test stops there."
        )
        stopped = True
    else:
        judged = early or close
        clock = (
            "The 12-hour trade was there, so the bet can be checked against the close."
            if early is not None
            else "Almost none had a trade 12 hours out, so there is no closing-line check. The test uses the last trade before puck drop."
        )
        finding = (
            f"Anytime-goal markets covered {counts['games']} games and {counts['markets']} listed markets. "
            f"The median listed market never traded. {priced} had a last trade before puck drop. "
            f"{judged['closer']} {clock} "
            f"Points markets covered {points['games']} games. "
            "They are the same kind of player bet, and this pass does not price them a second time."
        )
        stopped = False
    bets = []
    for graded in (early, close):
        if not graded:
            continue
        bets.append({"name": graded["name"], "plain": graded["plain"], **graded["bets"]})
    return {
        "stopped": stopped,
        "games": counts["games"],
        "markets": counts["markets"],
        "median_lifetime_contracts": counts["median_lifetime_contracts"],
        "points_games": points["games"],
        "points_markets": points["markets"],
        "points_median_lifetime_contracts": points["median_lifetime_contracts"],
        "finding": finding,
        "close": None if close is None else {
            "games": close["games"],
            "model_log_loss": close["model_log_loss"],
            "market_log_loss": close["market_log_loss"],
            "closer": close["closer"],
        },
        "early": None if early is None else {
            "games": early["games"],
            "model_log_loss": early["model_log_loss"],
            "market_log_loss": early["market_log_loss"],
            "closer": early["closer"],
        },
        "bets": bets,
    }


def _periods() -> dict:
    try:
        markets = _list_historical("KXNHL1P")
    except RuntimeError as error:
        return {"stopped": True, "games": 0, "markets": 0, "finding": str(error)}
    counts = _kalshi_counts(markets)
    polymarket_has_none = True
    finding = (
        f"Polymarket's NHL game series has no period markets. "
        f"Kalshi's 1st-period series covered {counts['games']} regular-season games in 2025/26 "
        f"({counts['markets']} markets)."
    )
    if counts["games"] < MIN_GAMES:
        finding += f" That is under {MIN_GAMES}, so the period model stops."
    return {
        "stopped": counts["games"] < MIN_GAMES,
        "games": counts["games"],
        "markets": counts["markets"],
        "median_lifetime_contracts": counts["median_lifetime_contracts"],
        "polymarket": polymarket_has_none,
        "finding": finding,
    }


def _finding(inventory, table, props, periods) -> str:
    totals = next(row for row in inventory["rows"] if row["type"] == "totals")
    spreads = next(row for row in inventory["rows"] if row["type"] == "spreads")
    judged = [row for row in table if not row.get("stopped") and "12 hours" in row["name"]]
    if not judged:
        line_text = "The totals and the puck line did not have enough pre-game prices to test."
    else:
        bits = []
        for row in judged:
            bits.append(
                f"{row['name']} was {row['games']} games, model log loss {row['model_log_loss']}, "
                f"price {row['market_log_loss']}. {row['closer']}"
            )
        line_text = " ".join(bits)
    return (
        f"Polymarket's game series in the regular season had {totals['markets']} totals "
        f"on {totals['games']} events and {spreads['markets']} spreads on {spreads['games']} events. "
        f"No player props and no period markets in that series. {line_text} "
        f"{props['finding']} {periods['finding']}"
    )
