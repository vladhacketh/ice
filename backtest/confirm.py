"""Confirm or kill the two leads from the totals study.

The rules below were written before any out-of-sample price was read.

Puck line. The old total model treated the two teams' goals as
independent Poissons. That puts too much weight on a tie and too
little on a three-goal win. The fix is three numbers, set on 2023/24
final scores only, not on a price and not on 2024/25 or 2025/26:

- Add 0.2 goals to each team. The rolling rates sit low of the total.
- Move 0.15 goals from the away team to the home team.
- Use a negative binomial with dispersion 4, so the variance is
  mean + mean^2/4 instead of just the mean.

The bet we judge is still the fade: flat $1 against the team laying
-1.5. One market per game, the home team's line when it exists.
The entry is 24 hours out when at least 200 games have that price,
otherwise 12 hours, otherwise the first trade. The close is only the
reference for closing-line value. A second season of prices would be
required to call the lead real. 2025/26 is the season the lead came from.

Anytime goals. Kalshi's public trades are the early price. The series
has no 2024/25 markets, so the check is a time split: the shrink target
is the goal rate on games before 1 February 2026, and the test is the
games on or after that date. The 8-game shrink stays. The same clock
rule picks 24 hours, 12 hours, or the first trade.
"""

import math
import urllib.parse
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

import cache
import constants
import download
import kalshi
import lines
import polymarket
import strategies
import timing

# Frozen on 2023/24 final scores. Do not refit these on a later season or on a price.
GOAL_BUMP = 0.2
HOME_EDGE = 0.15
DISPERSION = 4
# A first trade this close to puck drop is not an early price.
EARLY_GAP_SECONDS = 60 * 60
# Fit the prop rate before this day. Test on this day and after. Chosen as a round date.
PROP_SPLIT = "2026-02-01"
# Props did not exist for a prior season. This is the first listed day, checked against the feed.
PROP_FIRST_DAY = "2025-11-21"
SEED = 5200
MIN_BETS = lines.MIN_GAMES


def adjust_means(home_mean: float, away_mean: float) -> tuple[float, float]:
    """The frozen goal rates. Home gets the bump and the home edge."""
    home = max(0.4, home_mean + GOAL_BUMP + HOME_EDGE)
    away = max(0.4, away_mean + GOAL_BUMP - HOME_EDGE)
    return home, away


def nb_pmf(mean: float, dispersion: float = DISPERSION, cap: int = 16) -> list[float]:
    """Negative binomial. The last bin is the tail, so the list sums to 1."""
    mean = max(0.05, float(mean))
    success = dispersion / (dispersion + mean)
    probs = [0.0] * (cap + 1)
    probs[0] = success ** dispersion
    fail = 1.0 - success
    for goals in range(cap):
        probs[goals + 1] = probs[goals] * (goals + dispersion) / (goals + 1) * fail
    probs[cap] = max(0.0, 1.0 - sum(probs[:cap]))
    return probs


def cover_probability(goals_for: float, goals_against: float) -> float:
    """Chance this team wins by 2 or more. The rates are already adjusted."""
    for_probs = nb_pmf(goals_for)
    against_probs = nb_pmf(goals_against)
    total = 0.0
    for scored, p_scored in enumerate(for_probs):
        for allowed, p_allowed in enumerate(against_probs):
            if scored - allowed >= 2:
                total += p_scored * p_allowed
    return total


def blowout_probability(home_mean: float, away_mean: float) -> float:
    """Chance either team wins by 2 or more. Uses the raw rates plus the fix."""
    home, away = adjust_means(home_mean, away_mean)
    return cover_probability(home, away) + cover_probability(away, home)


def _choose_clock(counts: dict) -> str | None:
    """Earliest useful price. Counts only. Profit is not an input."""
    for name in ("h24", "h12", "open"):
        if counts.get(name, 0) >= MIN_BETS:
            return name
    return None


def fade_verdict(out_of_sample_games: int, money: dict) -> str:
    """Real needs a second season whose prices we had not already studied.

    A strong result on the discovery season is maybe. Anything else is noise.
    """
    if not money or money.get("bets", 0) < MIN_BETS:
        return "noise"
    roi_clears = money.get("roi_low") is not None and money["roi_low"] > 0
    clv_clears = money.get("clv_low") is not None and money["clv_low"] > 0
    if out_of_sample_games >= MIN_BETS and roi_clears and clv_clears:
        return "real"
    if roi_clears and clv_clears:
        return "maybe"
    return "noise"


def prop_verdict(money: dict, model_is_closer: bool) -> str:
    """The test half has to make money and the price has to move our way.

    If the closing price is still the better probability, it is not real.
    """
    if not money or money.get("bets", 0) < MIN_BETS:
        return "noise"
    roi_clears = money.get("roi_low") is not None and money["roi_low"] > 0
    clv_clears = money.get("clv_low") is not None and money["clv_low"] > 0
    if roi_clears and clv_clears and model_is_closer:
        return "real"
    if roi_clears or clv_clears:
        return "maybe"
    return "noise"


def _unix(text: str) -> int:
    return int(datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp())


def _download(jobs: list, label: str) -> None:
    pending = [job for job in jobs if job is not None]
    if not pending:
        print(f"  {label}: nothing to fetch")
        return
    print(f"  {label}: {len(pending)} to fetch")
    done = 0
    failures = []

    def one(job):
        try:
            job()
        except RuntimeError as error:
            failures.append(str(error)[:160])

    with ThreadPoolExecutor(download.WORKERS) as pool:
        futures = [pool.submit(one, job) for job in pending]
        for future in as_completed(futures):
            future.result()
            done += 1
            if done % 400 == 0 or done == len(pending):
                print(f"  {label} {done}/{len(pending)}")
    if failures:
        print(f"  {label}: {len(failures)} failed and were not cached. First: {failures[0]}")


def _points(history: list, puck: int) -> list[tuple[int, float]]:
    points = []
    for item in history or []:
        stamp = item.get("t")
        price = item.get("p")
        if stamp is None or price is None or int(stamp) >= puck:
            continue
        points.append((int(stamp), float(price)))
    points.sort()
    return points


def _at(points: list[tuple[int, float]], cutoff: int):
    last = None
    for stamp, price in points:
        if stamp <= cutoff:
            last = price
        else:
            break
    return last


def _poly_jobs(token: str, puck: int) -> list:
    """Fetch coarse history back to the first trade, in 13-day pieces."""
    fine_path = f"polymarket/prices/{token}.json"
    fine = cache.load_json(fine_path)
    jobs = []
    if fine is None:
        start = puck - 4 * 24 * 3600

        def fetch_fine(path=fine_path, token_id=token, start_ts=start, end_ts=puck):
            try:
                history = polymarket.fetch_price_history(token_id, start_ts, end_ts, fidelity=2)
            except RuntimeError:
                return
            cache.save_json(path, {"history": history}, pretty=False)

        jobs.append(fetch_fine)
        return jobs

    points = _points(fine.get("history") or [], puck)
    window_start = puck - 4 * 24 * 3600
    if points and points[0][0] - window_start >= 6 * 3600:
        return []
    end = window_start
    for step in range(4):
        start = end - download.LISTING_WINDOW_DAYS * 24 * 3600
        relative = f"polymarket/spread-open/{token}-{step}.json"
        cached = cache.load_json(relative)
        if cached is None:
            def fetch_open(path=relative, token_id=token, start_ts=start, end_ts=end):
                try:
                    history = polymarket.fetch_price_history(token_id, start_ts, end_ts, fidelity=60)
                except RuntimeError:
                    return
                cache.save_json(path, {"history": history, "start": start_ts, "end": end_ts}, pretty=False)

            jobs.append(fetch_open)
            break
        history = cached.get("history") or []
        if not history:
            break
        first = min(item["t"] for item in history if item.get("t") is not None)
        if first - start >= 6 * 3600:
            break
        end = start
    return jobs


def _poly_prices(token: str, puck: int) -> dict | None:
    points = []
    fine = cache.load_json(f"polymarket/prices/{token}.json")
    if fine:
        points.extend(_points(fine.get("history") or [], puck))
    for step in range(4):
        earlier = cache.load_json(f"polymarket/spread-open/{token}-{step}.json")
        if not earlier:
            break
        points.extend(_points(earlier.get("history") or [], puck))
    points.sort()
    if not points:
        return None
    # Drop duplicate stamps, keeping the later copy.
    cleaned = []
    for stamp, price in points:
        if cleaned and cleaned[-1][0] == stamp:
            cleaned[-1] = (stamp, price)
        else:
            cleaned.append((stamp, price))
    open_stamp, open_price = cleaned[0]
    return {
        "open": open_price if puck - open_stamp >= EARLY_GAP_SECONDS else None,
        "open_hours": (puck - open_stamp) / 3600.0,
        "h24": _at(cleaned, puck - 24 * 3600),
        "h12": _at(cleaned, puck - 12 * 3600),
        "close": cleaned[-1][1],
    }


def _kalshi_hour_job(ticker: str, puck: int):
    relative = f"kalshi/spread-hours/{ticker}.json"
    cached = cache.load_json(relative)
    if cached and cached.get("end_ts") == puck and cached.get("complete"):
        return None
    start = puck - 10 * 24 * 3600

    def run(name=ticker, start_ts=start, end_ts=puck, path=relative):
        query = f"start_ts={start_ts}&end_ts={end_ts}&period_interval=60"
        payload = kalshi._get(f"{kalshi.BASE}/historical/markets/{name}/candlesticks?{query}")
        if payload is None:
            payload = kalshi._get(f"{kalshi.BASE}/markets/{name}/candlesticks?{query}")
        candles = [] if payload is None else (payload.get("candlesticks") or [])
        cache.save_json(path, {
            "start_ts": start_ts,
            "end_ts": end_ts,
            "complete": True,
            "missing": payload is None,
            "candlesticks": candles,
        }, pretty=False)

    return run


def _kalshi_prices(ticker: str, puck: int) -> dict | None:
    payload = cache.load_json(f"kalshi/spread-hours/{ticker}.json")
    if not payload or payload.get("missing"):
        return None
    candles = sorted(payload.get("candlesticks") or [], key=lambda candle: candle["end_period_ts"])
    prices = {}
    for name, seconds in (("h24", 24 * 3600), ("h12", 12 * 3600), ("close", 0)):
        last, _ask = kalshi.price_at(candles, puck - seconds)
        prices[name] = last
    first = None
    first_stamp = None
    for candle in candles:
        if candle["end_period_ts"] > puck:
            break
        close = (candle.get("price") or {}).get("close")
        if close is not None:
            first = float(close)
            first_stamp = candle["end_period_ts"]
            break
    if first_stamp is None or puck - first_stamp < EARLY_GAP_SECONDS:
        prices["open"] = None
        prices["open_hours"] = None
    else:
        prices["open"] = first
        prices["open_hours"] = (puck - first_stamp) / 3600.0
    if prices["close"] is None:
        return None
    return prices


def _trade_job(ticker: str):
    relative = f"kalshi/trades/{ticker}.json"
    if cache.exists(relative):
        return None

    def run(name=ticker, path=relative):
        trades = []
        cursor = ""
        for _page in range(20):
            url = f"{kalshi.BASE}/historical/trades?ticker={name}&limit=1000"
            if cursor:
                url += "&cursor=" + urllib.parse.quote(cursor)
            payload = kalshi._get(url)
            if payload is None:
                live = f"{kalshi.BASE}/markets/trades?ticker={name}&limit=1000"
                if cursor:
                    live += "&cursor=" + urllib.parse.quote(cursor)
                payload = kalshi._get(live)
            if not payload:
                break
            batch = payload.get("trades") or []
            trades.extend(batch)
            cursor = payload.get("cursor") or ""
            if not cursor or not batch:
                break
        cache.save_json(path, {"trades": trades}, pretty=False)

    return run


def _trade_prices(ticker: str, puck: int) -> dict | None:
    payload = cache.load_json(f"kalshi/trades/{ticker}.json")
    if not payload:
        return None
    points = []
    for trade in payload.get("trades") or []:
        text = trade.get("created_time")
        raw = trade.get("yes_price_dollars")
        if text is None or raw is None:
            continue
        stamp = _unix(text)
        if stamp >= puck:
            continue
        points.append((stamp, float(raw)))
    points.sort()
    if not points:
        return None
    open_stamp, open_price = points[0]
    return {
        "open": open_price if puck - open_stamp >= EARLY_GAP_SECONDS else None,
        "open_hours": (puck - open_stamp) / 3600.0,
        "h24": _at(points, puck - 24 * 3600),
        "h12": _at(points, puck - 12 * 3600),
        "close": points[-1][1],
    }


def _older_spread_counts() -> dict:
    """How far back the free puck-line feeds go. Counts, not prices we would bet."""
    cached = cache.load_json("kalshi/spread-span.json")
    if not cached:
        cursor = ""
        oldest = None
        newest = None
        pages = 0
        while pages < 12:
            url = f"{kalshi.BASE}/historical/markets?series_ticker=KXNHLSPREAD&limit=1000"
            if cursor:
                url += "&cursor=" + cursor
            payload = kalshi._get(url) or {}
            batch = payload.get("markets") or []
            cursor = payload.get("cursor") or ""
            pages += 1
            if not batch:
                break
            newest = newest or batch[0].get("ticker")
            oldest = batch[-1].get("ticker")
            if not cursor:
                break
        cached = {"oldest": oldest, "newest": newest, "pages": pages}
        cache.save_json("kalshi/spread-span.json", cached, pretty=False)
    oldest = cached.get("oldest") or ""
    # A 2024/25 regular-season ticker starts 24OCT through 25APR.
    has_2024 = oldest.startswith("KXNHLSPREAD-24") or "-25APR" in oldest or "-25MAR" in oldest or "-25FEB" in oldest or "-25JAN" in oldest
    # Oct 2025 is 25OCT, which is the 2025/26 season, not 2024/25.
    if "25OCT" in oldest or "25NOV" in oldest or "25DEC" in oldest:
        has_2024 = False
    poly = cache.load_json("polymarket/older-nhl.json")
    if not poly:
        slug = "nhl-edm-tor-2024-12-14"
        try:
            event = polymarket.fetch_event_by_slug(slug)
        except RuntimeError:
            event = None
        dates = []
        offset = 0
        while offset <= 3000:
            page = cache.load_json(f"polymarket/events/series-{polymarket.NHL_SERIES_ID}-{offset}.json")
            if not page:
                break
            for item in page:
                if item.get("eventDate"):
                    dates.append(item["eventDate"])
            if len(page) < 50:
                break
            offset += 50
        poly = {
            "slug_2024_found": bool(event),
            "oldest_event": min(dates) if dates else None,
            "newest_event": max(dates) if dates else None,
        }
        cache.save_json("polymarket/older-nhl.json", poly, pretty=False)
    return {
        "kalshi_oldest": oldest,
        "kalshi_2024_season": has_2024,
        "polymarket_2024_slug": poly.get("slug_2024_found"),
        "polymarket_oldest": poly.get("oldest_event"),
    }


def _calibration(records: list[dict]) -> list[dict]:
    """Predicted blowout rate against the final score. No prices."""
    specs = (
        ("2023/24", {20232024}, 20232024, None),
        ("2024/25", {20232024, 20242025}, 20242025, None),
        ("2025/26", {20242025, 20252026}, 20252026, constants.WARMUP_BEFORE),
    )
    scale, league = lines._scale_and_league(records)
    rows_out = []
    for label, seasons, score_season, date_min in specs:
        windows = lines._empty_windows()
        goalies = {}
        recent = defaultdict(lambda: deque(maxlen=constants.GOALIE_USAGE_GAMES))
        ordered = [record for record in records if record["season"] in seasons]
        ordered.sort(key=lambda record: (record["date"], record["id"]))
        pred_blow = actual_blow = pred_goals = actual_goals = 0.0
        count = 0
        index = 0
        while index < len(ordered):
            day = ordered[index]["date"]
            day_games = []
            while index < len(ordered) and ordered[index]["date"] == day:
                day_games.append(ordered[index])
                index += 1
            for record in day_games:
                if record["season"] == score_season and (date_min is None or record["date"] >= date_min):
                    lam = lines._lambdas(
                        record, windows, goalies, recent, scale, league,
                        {"home": record.get("home_starter"), "away": record.get("away_starter")},
                    )
                    home, away = lam["close"]
                    pred_blow += blowout_probability(home, away)
                    actual_blow += 1 if abs(record["home_goals"] - record["away_goals"]) >= 2 else 0
                    adjusted = adjust_means(home, away)
                    pred_goals += adjusted[0] + adjusted[1]
                    actual_goals += record["home_goals"] + record["away_goals"]
                    count += 1
            for record in day_games:
                lines._apply(record, windows, goalies, recent)
        rows_out.append({
            "season": label,
            "games": count,
            "pred_blowout": round(pred_blow / count, 3) if count else None,
            "actual_blowout": round(actual_blow / count, 3) if count else None,
            "pred_goals": round(pred_goals / count, 3) if count else None,
            "actual_goals": round(actual_goals / count, 3) if count else None,
            "fit": label == "2023/24",
        })
    return rows_out


def _fade_money(games: list[dict], price_key: str, seed: int) -> dict:
    """Flat $1 against the -1.5 side. `price_key` is the yes price we sell into."""
    profits = []
    clvs = []
    for game in games:
        yes = game["prices"].get(price_key)
        close = game["prices"].get("close")
        if yes is None or close is None:
            continue
        no_price = 1.0 - yes
        if not 0.05 <= no_price <= 0.95:
            continue
        won = game["covered"] == 0
        fee = game["fee"](no_price)
        # Yes getting cheaper means the no we bought gained value.
        strategies._take(no_price, won, fee, yes - close, profits, clvs)
    return strategies._money(profits, clvs, seed)


def _edge_money(games: list[dict], price_key: str, seed: int) -> dict:
    """Bet the side the fixed model likes, when it disagrees by 5 cents."""
    profits = []
    clvs = []
    fades = 0
    for game in games:
        yes = game["prices"].get(price_key)
        close = game["prices"].get("close")
        if yes is None or close is None:
            continue
        edge = game["probability"] - yes
        if edge > constants.BET_EDGE:
            price = yes
            won = game["covered"] == 1
            clv = close - yes
        elif edge < -constants.BET_EDGE:
            price = 1.0 - yes
            won = game["covered"] == 0
            clv = yes - close
            fades += 1
        else:
            continue
        fee = game["fee"](price)
        before = len(profits)
        strategies._take(price, won, fee, clv, profits, clvs)
        if len(profits) == before and edge < -constants.BET_EDGE:
            fades -= 1
    money = strategies._money(profits, clvs, seed)
    money["fades"] = fades
    return money


def _clock_counts(games: list[dict]) -> dict:
    counts = {"open": 0, "h24": 0, "h12": 0, "close": 0}
    for game in games:
        for name in counts:
            if game["prices"].get(name) is not None and game["prices"].get("close") is not None:
                counts[name] += 1
    return counts


def _row(name: str, plain: str, money: dict, judged: bool) -> dict:
    return {"name": name, "plain": plain, "judged": judged, **money}


def _puck(records: list[dict]) -> dict:
    print("Puck-line fade, fixed margins")
    coverage = _older_spread_counts()
    print(
        f"  Kalshi spreads start at {coverage['kalshi_oldest']}. "
        f"Polymarket series starts {coverage['polymarket_oldest']}."
    )

    events = lines._load_events()
    matched = lines._match_events(records, events)
    picked = {}
    for game_id, info in matched.items():
        record = info["record"]
        markets = info["event"].get("markets") or []
        side, market = lines.choose_puck_line(markets, record["home_name"], record["away_name"])
        if not side or not market:
            continue
        token = lines._token(market)
        if not token:
            continue
        start_text = ""
        for item in markets:
            if item.get("gameStartTime"):
                start_text = item["gameStartTime"]
                break
        stamped = dict(record)
        if start_text:
            stamped["start"] = start_text
        try:
            puck = download._puck_ts(stamped, {"game_start": stamped.get("start")})
        except (ValueError, TypeError):
            continue
        team = record["home"] if side == "home" else record["away"]
        ticker = f"KXNHLSPREAD-{lines._stamp(record)}-{kalshi.team_code(team)}1"
        chosen = {
            "record": record,
            "side": side,
            "token": token,
            "ticker": ticker,
            "puck": puck,
            "fee_rate": lines._fee_rate(market),
        }
        picked[game_id] = chosen
    for _pass in range(4):
        jobs = []
        for info in picked.values():
            jobs.extend(_poly_jobs(info["token"], info["puck"]))
            jobs.append(_kalshi_hour_job(info["ticker"], info["puck"]))
        if not any(job is not None for job in jobs):
            break
        _download(jobs, f"puck-line early prices, pass {_pass + 1}")

    for info in picked.values():
        info["poly"] = _poly_prices(info["token"], info["puck"]) or {}
        info["kalshi"] = _kalshi_prices(info["ticker"], info["puck"]) or {}

    scale, league = lines._scale_and_league(records)
    windows = lines._empty_windows()
    goalies = {}
    recent = defaultdict(lambda: deque(maxlen=constants.GOALIE_USAGE_GAMES))
    ordered = [record for record in records if record["season"] in (constants.PRIOR_SEASON, constants.TEST_SEASON)]
    ordered.sort(key=lambda record: (record["date"], record["id"]))
    books = {"polymarket": [], "kalshi": []}
    spread_fee = lines._series_fee("KXNHLSPREAD")
    spread_mult = spread_fee["fee_multiplier"] if (spread_fee.get("fee_type") or "").startswith("quadratic") else 0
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
            lam = lines._lambdas(
                record, windows, goalies, recent, scale, league,
                {"home": record.get("home_starter"), "away": record.get("away_starter")},
            )
            home_mean, away_mean = adjust_means(*lam["early"])
            if info["side"] == "home":
                covered = 1 if record["home_goals"] - record["away_goals"] >= 2 else 0
                probability = cover_probability(home_mean, away_mean)
            else:
                covered = 1 if record["away_goals"] - record["home_goals"] >= 2 else 0
                probability = cover_probability(away_mean, home_mean)
            base = {
                "covered": covered,
                "probability": probability,
            }
            if info["poly"].get("close") is not None:
                books["polymarket"].append({
                    **base,
                    "prices": info["poly"],
                    "fee": (lambda side, rate=info["fee_rate"]: strategies._poly_fee(side, rate)),
                })
            if info["kalshi"].get("close") is not None:
                books["kalshi"].append({
                    **base,
                    "prices": info["kalshi"],
                    "fee": (lambda side, mult=spread_mult: kalshi.taker_fee_on_stake(side, mult) if mult else 0.0),
                })
        for record in day_games:
            lines._apply(record, windows, goalies, recent)

    rows = []
    verdicts = []
    for venue, games in books.items():
        counts = _clock_counts(games)
        clock = _choose_clock(counts)
        labels = {"h24": "24 hours out", "h12": "12 hours out", "open": "the first trade"}
        for offset, name in enumerate(("open", "h24", "h12")):
            money = _fade_money(games, name, SEED + offset + (0 if venue == "polymarket" else 10))
            judged = name == clock
            rows.append(_row(
                f"{venue} fade, {labels[name]}",
                "Flat $1 against the team laying -1.5. Usual goalie is not used, because the side does not depend on the model.",
                money,
                judged,
            ))
        edge = _edge_money(games, clock or "h24", SEED + 20 + (0 if venue == "polymarket" else 1))
        rows.append(_row(
            f"{venue} fixed model, 5 cent edge",
            "Context. Same 5 cent rule as before, with the wider margin model. Not the fade we are judging.",
            edge,
            False,
        ))
        judged_rows = [item for item in rows if item["name"].startswith(venue) and item["judged"]]
        judged_money = judged_rows[-1] if judged_rows else {
            "bets": 0, "roi": None, "roi_low": None, "roi_high": None,
            "mean_clv": None, "clv_low": None, "clv_high": None, "noise": "No early price.",
        }
        # A second season of prices would be passed here. This run has none, so real is unreachable.
        word = fade_verdict(0, judged_money)
        verdicts.append({
            "lead": f"Puck line -1.5 fade, {venue}",
            "verdict": word,
            "clock": clock,
            "counts": counts,
            "bets": judged_money["bets"],
            "roi": judged_money["roi"],
            "roi_low": judged_money["roi_low"],
            "roi_high": judged_money["roi_high"],
            "mean_clv": judged_money["mean_clv"],
            "clv_low": judged_money["clv_low"],
            "clv_high": judged_money["clv_high"],
            "noise": judged_money["noise"],
            "why": _fade_why(venue, clock, judged_money, coverage, rows),
        })
    return {"rows": rows, "verdicts": verdicts, "coverage": coverage}


def _fade_why(venue, clock, money, coverage, rows) -> str:
    where = "Polymarket's NHL series" if venue == "polymarket" else "Kalshi"
    oldest = coverage["polymarket_oldest"] if venue == "polymarket" else coverage["kalshi_oldest"]
    clock_name = {"h24": "24-hour", "h12": "12-hour", "open": "first-trade"}.get(clock, "missing")
    if money["bets"] < MIN_BETS:
        return (
            f"{where} has no 2024/25 puck line (history starts {oldest}). "
            f"The {clock_name} price on 2025/26 covered {money['bets']} games, under {MIN_BETS}, so the lead stays noise."
        )
    roi = f"{money['roi'] * 100:+.1f}%"
    band = f"{money['roi_low'] * 100:+.1f}% to {money['roi_high'] * 100:+.1f}%"
    clv = "no closing line" if money["mean_clv"] is None else f"{money['mean_clv'] * 100:+.1f} cents"
    return (
        f"{where} has no 2024/25 puck line (history starts {oldest}), so a second season was not available and this cannot be called real. "
        f"On 2025/26 the {clock_name} fade was {money['bets']} bets, ROI {roi}, noise {band}, closing-line value {clv}. "
        f"That is the same season the lead came from. {_other_clocks(venue, rows)}"
    )


def _other_clocks(venue: str, rows: list[dict]) -> str:
    """The clocks we did not judge. Shown so a better-looking one cannot be swapped in later."""
    bits = []
    for item in rows:
        if not item["name"].startswith(venue) or item["judged"] or item.get("roi") is None:
            continue
        if "fixed model" in item["name"]:
            fades = item.get("fades")
            fade_bit = f", {fades} of them were the fade" if fades is not None else ""
            bits.append(
                f"The fixed model at that same hour made {item['roi'] * 100:+.1f}% on {item['bets']} bets{fade_bit}."
            )
            continue
        clv = "no closing line" if item["mean_clv"] is None else f"{item['mean_clv'] * 100:+.1f} cents"
        bits.append(f"{item['name']} made {item['roi'] * 100:+.1f}% on {item['bets']} bets, closing-line value {clv}.")
    return " ".join(bits)


def _prop_rate(records: list[dict]) -> float:
    """Goals per skater-game before the split. The test half is not included."""
    goals = 0
    games = 0
    for record in records:
        if record["season"] != constants.TEST_SEASON or record["date"] >= PROP_SPLIT:
            continue
        for player in record.get("roster") or []:
            if player.get("pos") == "G":
                continue
            games += 1
            goals += (record.get("scorer_goals") or {}).get(player["id"], 0)
    if games < 1000:
        raise RuntimeError(f"Only {games} skater-games before {PROP_SPLIT}, so the prop rate is not frozen.")
    return goals / games


def _props(records: list[dict], rate: float) -> dict:
    print("Anytime goals, public trades")
    markets = lines._list_historical("KXNHLGOAL")
    dates = [lines._ticker_date(item.get("ticker") or "") for item in markets]
    dates = [day for day in dates if day]
    oldest = min(dates) if dates else None
    other_season = any(day < "2025-10-01" for day in dates)
    by_stamp = defaultdict(list)
    for market in markets:
        ticker = market.get("ticker") or ""
        day = lines._ticker_date(ticker)
        if not day or day < PROP_FIRST_DAY or day > "2026-04-16":
            continue
        title = (market.get("title") or "").casefold()
        if "anytime" not in title:
            continue
        parts = ticker.split("-")
        if len(parts) < 3:
            continue
        try:
            volume = float(market.get("volume_fp") or 0)
        except (TypeError, ValueError):
            volume = 0.0
        if volume <= 0:
            continue
        by_stamp[parts[1]].append({"suffix": parts[2], "ticker": ticker})

    jobs = []
    stamp_puck = {}
    for record in records:
        if record["season"] != constants.TEST_SEASON:
            continue
        stamp = lines._stamp(record)
        if stamp not in by_stamp:
            continue
        try:
            puck = download._puck_ts(record, {"game_start": record.get("start")})
        except (ValueError, TypeError):
            continue
        stamp_puck[stamp] = puck
        for market in by_stamp[stamp]:
            market["puck"] = puck
            jobs.append(_trade_job(market["ticker"]))
    _download(jobs, "anytime-goal trades")

    played = defaultdict(int)
    scored = defaultdict(int)
    test_rows = []
    ordered = [record for record in records if record["season"] in (20232024, constants.PRIOR_SEASON, constants.TEST_SEASON)]
    ordered.sort(key=lambda record: (record["date"], record["id"]))
    fees = lines._series_fee("KXNHLGOAL")
    multiplier = fees["fee_multiplier"] if (fees.get("fee_type") or "").startswith("quadratic") else 0
    index = 0
    while index < len(ordered):
        day = ordered[index]["date"]
        day_games = []
        while index < len(ordered) and ordered[index]["date"] == day:
            day_games.append(ordered[index])
            index += 1
        for record in day_games:
            if record["season"] != constants.TEST_SEASON or record["date"] < PROP_SPLIT:
                continue
            stamp = lines._stamp(record)
            codes = [kalshi.team_code(record["home"]), kalshi.team_code(record["away"])]
            by_sweater = {}
            for player in record.get("roster") or []:
                if player.get("pos") == "G":
                    continue
                by_sweater[(kalshi.team_code(player["team"]), player.get("sweater"))] = player["id"]
            tonight = record.get("scorer_goals") or {}
            for market in by_stamp.get(stamp) or []:
                if market.get("puck") is None:
                    continue
                parsed = lines._jersey(market["suffix"], codes)
                if not parsed:
                    continue
                player_id = by_sweater.get(parsed)
                if not player_id:
                    continue
                probability = 1.0 - math.exp(
                    -((scored[player_id] + rate * lines.PROP_PRIOR_GAMES) / (played[player_id] + lines.PROP_PRIOR_GAMES))
                )
                prices = _trade_prices(market["ticker"], market["puck"])
                if not prices or prices.get("close") is None:
                    continue
                won = 1 if tonight.get(player_id, 0) >= 1 else 0
                test_rows.append({
                    "probability": probability,
                    "prices": prices,
                    "won": won,
                    "fee": (lambda side, mult=multiplier: kalshi.taker_fee_on_stake(side, mult) if mult else 0.0),
                })
        for record in day_games:
            for player in record.get("roster") or []:
                if player.get("pos") == "G":
                    continue
                played[player["id"]] += 1
                scored[player["id"]] += (record.get("scorer_goals") or {}).get(player["id"], 0)

    # Clock from counts, then grade. Wins are not an input to the choice.
    counts = {"open": 0, "h24": 0, "h12": 0, "close": 0}
    for row in test_rows:
        for name in counts:
            if row["prices"].get(name) is not None:
                counts[name] += 1
    clock = _choose_clock(counts)
    close_games = [{
        "probability": row["probability"],
        "price": row["prices"]["close"],
        "close": row["prices"]["close"],
        "won": row["won"],
        "fee": row["fee"],
    } for row in test_rows if row["prices"].get("close") is not None]
    close_grade = lines._grade(
        "Anytime goal, test half, at the close",
        "Log loss against the last trade. The bet here is not the one we judge.",
        close_games,
        SEED + 30,
        False,
    ) if len(close_games) >= MIN_BETS else None
    entry_games = []
    if clock:
        for row in test_rows:
            price = row["prices"].get(clock)
            if price is None or row["prices"].get("close") is None:
                continue
            entry_games.append({
                "probability": row["probability"],
                "price": price,
                "close": row["prices"]["close"],
                "won": row["won"],
                "fee": row["fee"],
            })
    entry_grade = lines._grade(
        f"Anytime goal, test half, {clock}",
        "The shrink target is the goal rate before 1 February 2026. This half is the test.",
        entry_games,
        SEED + 31,
        True,
    ) if len(entry_games) >= MIN_BETS else None
    model_is_closer = bool(close_grade and close_grade["gap_high"] is not None and close_grade["gap_high"] < 0)
    judged = (entry_grade or {}).get("bets") or {"bets": 0, "roi": None, "roi_low": None, "roi_high": None, "mean_clv": None, "clv_low": None, "clv_high": None, "noise": "No bets."}
    word = prop_verdict(judged, model_is_closer)
    return {
        "other_season": other_season,
        "oldest": oldest,
        "split": PROP_SPLIT,
        "rate": round(rate, 4),
        "clock": clock,
        "counts": counts,
        "test_markets": len(test_rows),
        "close": None if close_grade is None else {
            "games": close_grade["games"],
            "model_log_loss": close_grade["model_log_loss"],
            "market_log_loss": close_grade["market_log_loss"],
            "closer": close_grade["closer"],
        },
        "entry": None if entry_grade is None else {
            "name": entry_grade["name"],
            "games": entry_grade["games"],
            "model_log_loss": entry_grade["model_log_loss"],
            "market_log_loss": entry_grade["market_log_loss"],
            "closer": entry_grade["closer"],
            **entry_grade["bets"],
        },
        "verdict": {
            "lead": "Kalshi anytime goal",
            "verdict": word,
            "clock": clock,
            "bets": judged["bets"],
            "roi": judged["roi"],
            "roi_low": judged["roi_low"],
            "roi_high": judged["roi_high"],
            "mean_clv": judged["mean_clv"],
            "clv_low": judged["clv_low"],
            "clv_high": judged["clv_high"],
            "noise": judged["noise"],
            "why": _prop_why(oldest, other_season, clock, judged, close_grade, rate),
        },
    }


def _prop_why(oldest, other_season, clock, money, close_grade, rate) -> str:
    season = "A prior season was listed." if other_season else f"No prior season. The oldest ticker day is {oldest}."
    clock_name = {"h24": "24-hour trade", "h12": "12-hour trade", "open": "first trade"}.get(clock, "no early price")
    loss = ""
    if close_grade:
        loss = (
            f" On the test half the model log loss was {close_grade['model_log_loss']} "
            f"and the closing price was {close_grade['market_log_loss']}."
        )
    numbers = ""
    if money.get("roi") is not None and money.get("roi_low") is not None and money.get("mean_clv") is not None:
        numbers = (
            f" ROI {money['roi'] * 100:+.1f}%, noise {money['roi_low'] * 100:+.1f}% to {money['roi_high'] * 100:+.1f}%,"
            f" closing-line value {money['mean_clv'] * 100:+.1f} cents."
        )
    if money["bets"] < MIN_BETS:
        return (
            f"{season} The shrink target fit before {PROP_SPLIT} was {rate:.3f} goals a night. "
            f"The {clock_name} produced {money['bets']} edge bets, under {MIN_BETS}.{numbers}{loss}"
        )
    roi = f"{money['roi'] * 100:+.1f}%"
    band = f"{money['roi_low'] * 100:+.1f}% to {money['roi_high'] * 100:+.1f}%"
    clv = "no closing line" if money["mean_clv"] is None else f"{money['mean_clv'] * 100:+.1f} cents"
    return (
        f"{season} The shrink target fit before {PROP_SPLIT} was {rate:.3f} goals a night. "
        f"The test bet is the {clock_name}: {money['bets']} bets, ROI {roi}, noise {band}, closing-line value {clv}.{loss}"
    )


def study(records: list[dict]) -> dict:
    print("Confirm or kill the two leads")
    calibration = _calibration(records)
    for row in calibration:
        print(
            f"  {row['season']} blowouts {row['pred_blowout']} predicted, {row['actual_blowout']} actual"
            f"{' (this is the fit)' if row['fit'] else ''}"
        )
    puck = _puck(records)
    rate = _prop_rate(records)
    print(f"  prop rate before {PROP_SPLIT}: {rate:.3f} goals per skater-game")
    props = _props(records, rate)
    verdicts = puck["verdicts"] + [props["verdict"]]
    for item in verdicts:
        print(f"  {item['verdict'].upper()}: {item['lead']}")
    return {
        "verdicts": verdicts,
        "calibration": calibration,
        "puck": {
            "goal_bump": GOAL_BUMP,
            "home_edge": HOME_EDGE,
            "dispersion": DISPERSION,
            "coverage": puck["coverage"],
            "rows": puck["rows"],
        },
        "props": {key: value for key, value in props.items() if key != "verdict"},
    }
