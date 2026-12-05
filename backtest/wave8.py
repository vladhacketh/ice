"""Wave 8 in-game windows. The rules are studies/wave8.md.

That file was committed before this script counted a bet. Do not move a
cutoff to fit a result.
"""

import json
import math
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import cache
import edge_hunt
import evaluate
import kalshi
import lines
import live

# Frozen in studies/wave8.md. Seeds follow the row order there.
EDGE = 0.08
STAKE = 50.0
FILL_WINDOW = 60
STALE_SECONDS = 180
ACT_DELAY = 45
GOAL_GAP = 120
PERIOD_GAP = 60
CLV_AFTER = 300
LATE_MINUTES = 5.0
MIN_LEFT = 1.0
TOTAL_LINE = 6.5
PERIOD_TOTAL = 1.5
REG_GOALS = 7707
REG_GAMES = 1312
PERIOD_GOALS = (2274, 2623, 2810)
MAKER_COEF = 0.0175
RULES_PATH = cache.REPO_ROOT / "studies" / "wave8.md"
OUT_JSON = cache.REPO_ROOT / "studies" / "wave8.json"

ROWS = (
    ("empty_poly_ml", "Empty net, Polymarket moneyline", 8701, True),
    ("empty_kalshi_ml", "Empty net, Kalshi moneyline", 8702, True),
    ("empty_poly_total", "Empty net, Polymarket total 6.5", 8703, True),
    ("empty_kalshi_total", "Empty net, Kalshi total 6.5", 8704, True),
    ("p3_winner", "Third-period winner after a goal", 8705, False),
    ("p3_total", "Third-period total after a goal", 8706, False),
    ("start_p1_winner", "Period 1 winner at the start", 8707, False),
    ("start_p2_winner", "Period 2 winner at the start", 8708, False),
    ("start_p3_winner", "Period 3 winner at the start", 8709, False),
    ("start_p1_total", "Period 1 total at the start", 8710, False),
    ("start_p2_total", "Period 2 total at the start", 8711, False),
    ("start_p3_total", "Period 3 total at the start", 8712, False),
    ("pp_poly", "Power-play goal, Polymarket fade", 8713, True),
    ("pp_kalshi", "Power-play goal, Kalshi fade", 8714, True),
)


def self_check() -> None:
    """The orientation and the frozen counts, on made-up numbers."""
    text = RULES_PATH.read_text(encoding="utf-8")
    for phrase in ("8 cents", "trailing by 1 or 2", "Power-play goal", "Period start", "20 bets"):
        if phrase not in text:
            raise RuntimeError(f"The rules are missing {phrase!r}.")
    if sum(PERIOD_GOALS) != REG_GOALS:
        raise RuntimeError("The 2024/25 period goals have to add up to 7,707.")
    home_pull, away_shot = edge_hunt.multipliers("1560")
    if (home_pull, away_shot) != (live.EMPTY_FOR, live.EMPTY_AGAINST):
        raise RuntimeError("1560 is the home goalie pulled.")
    if edge_hunt.multipliers("0651") != (live.EMPTY_AGAINST, live.EMPTY_FOR):
        raise RuntimeError("0651 is the away goalie pulled.")
    if pp_side("1541") != "away" or pp_side("1451") != "home" or pp_side("1551") is not None:
        raise RuntimeError("A power play is the side with more skaters, both goalies in.")
    if not is_pull("1560") or is_pull("1541"):
        raise RuntimeError("A pull needs the extra attacker, not a penalty.")
    home_rate, away_rate = split_rates(0.62)
    if home_rate <= away_rate or abs(home_rate + away_rate - REG_GOALS / REG_GAMES) > 1e-6:
        raise RuntimeError("A 62 cent home price has to give the home team more of the 2024/25 goals.")
    trades = [
        {"t": 10, "p": 0.40, "s": 200, "token": "yes"},
        {"t": 70, "p": 0.50, "s": 200, "token": "yes"},
    ]
    if edge_hunt.vwap_through(trades, "yes", 60, 60, 0.52, STAKE) is None:
        raise RuntimeError("Fifty dollars at 50 cents has to fill a 52 cent bid.")
    if edge_hunt.vwap_through(trades, "yes", 60, 60, 0.45, STAKE) is not None:
        raise RuntimeError("A print above the bid is not a fill.")


def code_parts(code):
    text = str(code or "").strip()
    if len(text) != 4 or not text.isdigit():
        return None
    return tuple(int(part) for part in text)


def is_pull(code) -> bool:
    parts = code_parts(code)
    if parts is None:
        return False
    away_goalie, away_skaters, home_skaters, home_goalie = parts
    home_pulled = home_goalie == 0 and away_goalie == 1 and home_skaters >= 5
    away_pulled = away_goalie == 0 and home_goalie == 1 and away_skaters >= 5
    return home_pulled or away_pulled


def pull_side(code):
    parts = code_parts(code)
    if parts is None:
        return None
    away_goalie, away_skaters, home_skaters, home_goalie = parts
    if home_goalie == 0 and away_goalie == 1 and home_skaters >= 5:
        return "home"
    if away_goalie == 0 and home_goalie == 1 and away_skaters >= 5:
        return "away"
    return None


def pp_side(code):
    """The team on the power play, or None when it is not a power play."""
    parts = code_parts(code)
    if parts is None:
        return None
    away_goalie, away_skaters, home_skaters, home_goalie = parts
    if away_goalie != 1 or home_goalie != 1:
        return None
    if home_skaters > away_skaters:
        return "home"
    if away_skaters > home_skaters:
        return "away"
    return None


def split_rates(home_win: float) -> tuple[float, float]:
    """Home and away regulation rates that match a pregame home price.

    The total is the frozen 2024/25 goal count. The split is not fit here.
    """
    total = REG_GOALS / REG_GAMES
    low = 0.02
    high = 0.98

    def game_win(share: float) -> float:
        home, _away, tie = masses(lines._pmf(share * total), lines._pmf((1.0 - share) * total))
        return home + 0.5 * tie

    for _step in range(48):
        share = (low + high) / 2.0
        if game_win(share) < home_win:
            low = share
        else:
            high = share
    share = (low + high) / 2.0
    return share * total, (1.0 - share) * total


def masses(left, right):
    home = away = tie = 0.0
    for scored, p_scored in enumerate(left):
        for allowed, p_allowed in enumerate(right):
            weight = p_scored * p_allowed
            if scored > allowed:
                home += weight
            elif scored < allowed:
                away += weight
            else:
                tie += weight
    return home, away, tie


def period_probs(lam_home, lam_away, period, elapsed, home_goals, away_goals):
    """Home, away, tie, and over 1.5 for the rest of this period."""
    left = max(0.0, 20.0 - elapsed / 60.0)
    share = PERIOD_GOALS[period - 1] / REG_GOALS
    rem_home = lam_home * share * (left / 20.0)
    rem_away = lam_away * share * (left / 20.0)
    home = away = tie = over = 0.0
    for scored, p_scored in enumerate(live.poisson_pmf(rem_home, cap=12)):
        for allowed, p_allowed in enumerate(live.poisson_pmf(rem_away, cap=12)):
            weight = p_scored * p_allowed
            end_home = home_goals + scored
            end_away = away_goals + allowed
            if end_home > end_away:
                home += weight
            elif end_home < end_away:
                away += weight
            else:
                tie += weight
            if end_home + end_away >= 2:
                over += weight
    return home, away, tie, over


def final_over(strength, home_score, away_score, minutes, code) -> float:
    """Chance the final total, with the empty-net stretch, is 7 or more."""
    home_rate = live.BASE_PER_MINUTE * math.exp(strength)
    away_rate = live.BASE_PER_MINUTE * math.exp(-strength)
    home_mult, away_mult = edge_hunt.multipliers(code)
    special = 0.0
    if home_mult != 1.0 or away_mult != 1.0:
        special = min(live.SPECIAL_MINUTES, max(0.0, minutes))
    even = max(0.0, minutes) - special
    home_mean = home_rate * (home_mult * special + even)
    away_mean = away_rate * (away_mult * special + even)
    over = 0.0
    for scored, p_scored in enumerate(live.poisson_pmf(home_mean, cap=12)):
        for allowed, p_allowed in enumerate(live.poisson_pmf(away_mean, cap=12)):
            weight = p_scored * p_allowed
            reg_home = home_score + scored
            reg_away = away_score + allowed
            total = reg_home + reg_away + (1 if reg_home == reg_away else 0)
            if total >= 7:
                over += weight
    return over


def unix_of(text) -> int | None:
    if not text:
        return None
    try:
        return int(live._unix(text))
    except (TypeError, ValueError):
        return None


def play_clock(play):
    period = int((play.get("period") or {}).get("number") or 0)
    elapsed = live.elapsed_seconds((play.get("clock") or {}).get("displayValue") or "")
    stamp = unix_of(play.get("wallclock"))
    if period < 1 or period > 3 or elapsed is None or stamp is None:
        return None
    score = None
    if "homeScore" in play and "awayScore" in play:
        score = (int(play.get("homeScore") or 0), int(play.get("awayScore") or 0))
    kind = (play.get("type") or {}).get("text") or ""
    return {
        "period": period,
        "elapsed": elapsed,
        "stamp": stamp,
        "score": score,
        "kind": kind,
        "scoring": bool(play.get("scoringPlay")),
    }


def prior_code(timeline, period, elapsed):
    code = None
    for stamp, item, _side in timeline.get(period) or []:
        if stamp < elapsed:
            code = item
        else:
            break
    return code


def kalshi_maker(price: float) -> float:
    return kalshi.ceil_cent(MAKER_COEF * (1.0 - price))


def poly_maker(price: float, rate: float, taker_only: bool) -> float:
    return edge_hunt.maker_fee(price, rate, taker_only)


def quote_side(trades, token, act):
    """Last price before we act, and whether it is more than 8 cents cheap or rich."""
    last = edge_hunt.last_price(trades, act - 1, act - 1 - STALE_SECONDS, token)
    return last


def try_bid(trades, token, fair, act, horn):
    """One side of a resting bid. The status says why it did not fill."""
    if fair is None or horn is None or act is None:
        return "none", None
    if fair <= 0.0 or fair >= 1.0:
        return "locked", None
    window = horn - act
    if window <= 0:
        return "late", None
    window = min(FILL_WINDOW, window)
    limit = fair - EDGE
    if not live.PRICE_FLOOR <= limit <= 1.0 - live.PRICE_FLOOR:
        return "band", None
    last = quote_side(trades, token, act)
    if last is None:
        return "no_quote", None
    gap = fair - last
    if gap <= EDGE:
        return "close", None
    filled = edge_hunt.vwap_through(trades, token, act, window, limit, STAKE)
    if filled is None:
        return "thin", {"gap": gap, "fair": fair, "limit": limit}
    price = filled["price"]
    if not live.PRICE_FLOOR <= price <= 1.0 - live.PRICE_FLOOR:
        return "band", None
    return "fill", {
        "t": filled["t"],
        "price": price,
        "gap": gap,
        "fair": fair,
        "token": token,
    }


def clv_of(trades, token, fill_t, fill_price, horn) -> float | None:
    if horn is None:
        return None
    later = edge_hunt.last_price(trades, min(fill_t + CLV_AFTER, horn), fill_t, token)
    if later is None:
        return None
    return later - fill_price


def bet_from(fill, won, fee, season, horn, trades) -> dict:
    return {
        "profit": evaluate._bet_profit(fill["price"], won) - fee,
        "clv": clv_of(trades, fill["token"], fill["t"], fill["price"], horn),
        "t": fill["t"],
        "gap": fill["gap"],
        "season": season,
        "price": fill["price"],
    }


def keep(bucket, game_id, bet) -> None:
    current = bucket.get(game_id)
    if current is None or (bet["t"], -bet["gap"]) < (current["t"], -current["gap"]):
        bucket[game_id] = bet


def load_jobs() -> list[dict]:
    """Finished games already on the saved schedules. A missing tape is fetched."""
    games = edge_hunt._download_schedules()
    boards = edge_hunt._scoreboards(games)
    jobs, _coverage = edge_hunt._match_jobs(games, boards)
    missing = []
    for job in jobs:
        poly = cache.load_json(f"edgehunt/poly/{job['condition']}.json") or {}
        kay = cache.load_json(f"edgehunt/kalshi/{job['ticker']}.json") or {}
        if not poly.get("complete") or not kay.get("trades"):
            missing.append(job)
    print(f"Tapes to fetch: {len(missing)}", flush=True)
    if missing:
        with ThreadPoolExecutor(6) as pool:
            futures = [pool.submit(edge_hunt._download_job, job, "historical") for job in missing]
            for future in as_completed(futures):
                future.result()
        for job in missing:
            edge_hunt._fill_empty_kalshi(job)
    return jobs


def tape(relative: str) -> list:
    payload = cache.load_json(relative) or {}
    if not payload.get("complete") and not payload.get("trades"):
        return []
    return sorted(payload.get("trades") or [], key=lambda trade: trade["t"])


def score_money(jobs) -> dict:
    """Empty-net and power-play rows. One pass over the prepared games."""
    buckets = {key: {} for key, _title, _seed, train in ROWS if train}
    rates = {key: empty_rate() for key in buckets}
    prepared = {"2025/26": 0, "2026/27": 0}
    books = {}
    for index, job in enumerate(jobs, start=1):
        game = edge_hunt._prepare_game(job)
        if game is None or game["strength"] is None:
            continue
        season = game["season"]
        prepared[season] = prepared.get(season, 0) + 1
        book = cache.load_json(f"wave2/books/{job['game_id']}.json") or {}
        books[job["game_id"]] = book
        score_empty(buckets, rates, job, game, book)
        score_pp(buckets, rates, job, game)
        if index % 250 == 0:
            print(f"  moneyline games {index}/{len(jobs)}", flush=True)
    return {"bets": buckets, "rates": rates, "prepared": prepared}


def empty_rate():
    return {"moments": 0, "cheap": 0, "filled": 0}


def trail(side, score) -> bool:
    home, away = score
    if side == "home":
        return away - home in (1, 2)
    return home - away in (1, 2)


def score_empty(buckets, rates, job, game, book) -> None:
    moment = first_pull(game)
    if moment is None:
        return
    if later_goal(moment["stamp"], game["goals"], GOAL_GAP):
        return
    act = moment["stamp"] + ACT_DELAY
    fair = edge_hunt.model_at(
        game["strength"], moment["home"], moment["away"], moment["minutes"], moment["code"],
    )
    season = game["season"]
    post_money(buckets, rates, "empty_poly_ml", job, game["poly"], fair, act, game["game_end"], season, game["home_won"], game["fee_rate"], game["taker_only"], True)
    post_money(buckets, rates, "empty_kalshi_ml", job, game["kalshi"], fair, act, game["game_end"], season, game["home_won"], 0.0, False, False)
    over = final_over(game["strength"], moment["home"], moment["away"], moment["minutes"], moment["code"])
    post_total(buckets, rates, "empty_poly_total", job, book.get("poly_total"), over, act, game["game_end"], season, job["home_score"] + job["away_score"] >= 7)
    post_total(buckets, rates, "empty_kalshi_total", job, {"ticker": (book.get("kalshi") or {}).get("total"), "fee_rate": 0.0, "taker_only": True}, over, act, game["game_end"], season, job["home_score"] + job["away_score"] >= 7)


def first_pull(game):
    timeline = game["timeline"]
    for play in game["plays"]:
        row = play_clock(play)
        if row is None or row["period"] != 3 or row["score"] is None:
            continue
        minutes = live.minutes_left(3, row["elapsed"], "REG")
        if minutes is None or minutes > LATE_MINUTES:
            continue
        code, _side = live._at_clock(timeline.get(3) or [], row["elapsed"])
        side = pull_side(code)
        if side is None or not trail(side, row["score"]):
            continue
        return {
            "stamp": row["stamp"],
            "home": row["score"][0],
            "away": row["score"][1],
            "minutes": minutes,
            "code": code,
        }
    return None


def later_goal(stamp, goals, gap) -> bool:
    return any(0 < goal - stamp <= gap for goal in goals)


def post_money(buckets, rates, key, job, trades, fair, act, horn, season, home_won, rate, taker_only, polymarket: bool) -> None:
    if not trades:
        return
    rates[key]["moments"] += 1
    best = None
    cheap = False
    for token, side_fair, won in (
        ("home", fair, home_won == 1),
        ("away", 1.0 - fair, home_won == 0),
    ):
        status, payload = try_bid(trades, token, side_fair, act, horn)
        if status in ("thin", "fill"):
            cheap = True
        if status != "fill":
            continue
        fee = poly_maker(payload["price"], rate, taker_only) if polymarket else kalshi_maker(payload["price"])
        bet = bet_from(payload, won, fee, season, horn, trades)
        if best is None or (bet["t"], -bet["gap"]) < (best["t"], -best["gap"]):
            best = bet
    if cheap:
        rates[key]["cheap"] += 1
    if best is None:
        return
    rates[key]["filled"] += 1
    keep(buckets[key], job["game_id"], best)


def post_total(buckets, rates, key, job, market, over, act, horn, season, over_won) -> None:
    if not market:
        return
    if market.get("ticker"):
        trades = tape(f"wave2/kalshi/{market['ticker']}.json")
        fee_of = lambda price: 0.0
    elif market.get("condition"):
        trades = tape(f"wave2/poly/{market['condition']}.json")
        fee_of = lambda price, rate=float(market.get("fee_rate") or 0.0), taker=bool(market.get("taker_only")): poly_maker(price, rate, taker)
    else:
        return
    if not trades:
        return
    rates[key]["moments"] += 1
    best = None
    cheap = False
    for token, fair, won in (("yes", over, over_won), ("no", 1.0 - over, not over_won)):
        status, payload = try_bid(trades, token, fair, act, horn)
        if status in ("thin", "fill"):
            cheap = True
        if status != "fill":
            continue
        bet = bet_from(payload, won, fee_of(payload["price"]), season, horn, trades)
        if best is None or (bet["t"], -bet["gap"]) < (best["t"], -best["gap"]):
            best = bet
    if cheap:
        rates[key]["cheap"] += 1
    if best is None:
        return
    rates[key]["filled"] += 1
    keep(buckets[key], job["game_id"], best)


def score_pp(buckets, rates, job, game) -> None:
    previous = (0, 0)
    timeline = game["timeline"]
    for play in game["plays"]:
        row = play_clock(play)
        if row is None:
            continue
        score = row["score"] if row["score"] is not None else previous
        if row["scoring"] and row["score"] is not None:
            home_delta = row["score"][0] - previous[0]
            away_delta = row["score"][1] - previous[1]
            scorer = "home" if (home_delta, away_delta) == (1, 0) else None
            if (home_delta, away_delta) == (0, 1):
                scorer = "away"
            current, _side = live._at_clock(timeline.get(row["period"]) or [], row["elapsed"])
            before = prior_code(timeline, row["period"], row["elapsed"])
            side = pp_side(current) or pp_side(before)
            if scorer is not None and side == scorer and not later_goal(row["stamp"], game["goals"], GOAL_GAP):
                post_fade(buckets, rates, job, game, row, scorer)
        if row["score"] is not None:
            previous = row["score"]


def post_fade(buckets, rates, job, game, row, scorer) -> None:
    minutes = live.minutes_left(row["period"], row["elapsed"], "REG")
    if minutes is None or row["score"] is None:
        return
    fair_home = edge_hunt.model_at(
        game["strength"], row["score"][0], row["score"][1], minutes, "1551",
    )
    other = "away" if scorer == "home" else "home"
    fair_scorer = fair_home if scorer == "home" else 1.0 - fair_home
    fair_other = 1.0 - fair_scorer
    act = row["stamp"] + ACT_DELAY
    won = game["home_won"] == 1 if other == "home" else game["home_won"] == 0
    season = game["season"]
    for key, trades, polymarket in (
        ("pp_poly", game["poly"], True),
        ("pp_kalshi", game["kalshi"], False),
    ):
        if not trades:
            continue
        rich = quote_side(trades, scorer, act)
        if rich is None or rich <= fair_scorer + EDGE:
            rates[key]["moments"] += 1
            continue
        rates[key]["moments"] += 1
        status, payload = try_bid(trades, other, fair_other, act, game["game_end"])
        if status in ("thin", "fill"):
            rates[key]["cheap"] += 1
        if status != "fill":
            continue
        fee = poly_maker(payload["price"], game["fee_rate"], game["taker_only"]) if polymarket else kalshi_maker(payload["price"])
        rates[key]["filled"] += 1
        keep(buckets[key], job["game_id"], bet_from(payload, won, fee, season, game["game_end"], trades))


def download_lists(series_names) -> None:
    for series in series_names:
        for kind in ("historical", "settled"):
            cursor = ""
            for page in range(400):
                relative = f"edgehunt/inventory/{series}-{kind}-{page}.json"
                cached = cache.load_json(relative)
                if cached:
                    batch = cached.get("markets") or []
                    cursor = cached.get("cursor") or ""
                else:
                    if kind == "historical":
                        url = f"{kalshi.BASE}/historical/markets?series_ticker={series}&limit=1000"
                    else:
                        url = f"{kalshi.BASE}/markets?series_ticker={series}&limit=1000&status=settled"
                    if cursor:
                        url += "&cursor=" + urllib.parse.quote(cursor)
                    payload = kalshi._get(url) or {}
                    raw = payload.get("markets") or []
                    cursor = payload.get("cursor") or ""
                    batch = [slim_market(market) for market in raw]
                    cache.save_json(relative, {"markets": batch, "cursor": cursor}, pretty=False)
                print(f"  {series} {kind} page {page}: {len(batch)}", flush=True)
                if not batch or not cursor:
                    break


def slim_market(market: dict) -> dict:
    result = (market.get("result") or "").lower()
    ticker = market.get("ticker") or ""
    event = market.get("event_ticker") or ""
    if not event and ticker:
        event = ticker.rsplit("-", 1)[0]
    return {
        "ticker": ticker,
        "event": event,
        "floor": market.get("floor_strike"),
        "result": result if result in ("yes", "no") else None,
    }


def series_markets(series: str) -> dict:
    found = {}
    for kind in ("historical", "settled"):
        for page in range(400):
            blob = cache.load_json(f"edgehunt/inventory/{series}-{kind}-{page}.json")
            if not blob:
                break
            for market in blob.get("markets") or []:
                ticker = market.get("ticker") or ""
                if ticker:
                    found[ticker] = market
    by_event = {}
    for market in found.values():
        by_event.setdefault(market.get("event") or "", []).append(market)
    return by_event


def download_trades(tickers: list[str]) -> None:
    needed = [ticker for ticker in tickers if ticker and not cache.exists(f"edgehunt/trades/{ticker}.json")]
    print(f"Period trades to fetch: {len(needed)} of {len(tickers)}", flush=True)
    done = 0
    with ThreadPoolExecutor(6) as pool:
        futures = [pool.submit(save_trades, ticker) for ticker in needed]
        for future in as_completed(futures):
            future.result()
            done += 1
            if done % 200 == 0 or done == len(needed):
                print(f"  period trades {done}/{len(needed)}", flush=True)


def save_trades(ticker: str) -> None:
    relative = f"edgehunt/trades/{ticker}.json"
    trades = []
    cursor = ""
    live_book = False
    for _page in range(40):
        base = f"{kalshi.BASE}/markets/trades" if live_book else f"{kalshi.BASE}/historical/trades"
        url = f"{base}?ticker={ticker}&limit=1000"
        if cursor:
            url += "&cursor=" + urllib.parse.quote(cursor)
        payload = kalshi._get(url)
        if payload is None and not live_book:
            live_book = True
            cursor = ""
            continue
        if not payload:
            break
        batch = payload.get("trades") or []
        for trade in batch:
            trades.append({
                "created_time": trade.get("created_time"),
                "yes_price_dollars": trade.get("yes_price_dollars"),
                "count_fp": trade.get("count_fp"),
            })
        cursor = payload.get("cursor") or ""
        if cursor and batch:
            continue
        if not live_book and not trades:
            live_book = True
            cursor = ""
            continue
        break
    cache.save_json(relative, {"trades": trades}, pretty=False)


def load_period_trades(ticker: str) -> list:
    payload = cache.load_json(f"edgehunt/trades/{ticker}.json") or {}
    rows = []
    for trade in payload.get("trades") or []:
        text = (trade.get("created_time") or "").replace("Z", "+00:00")
        try:
            when = int(datetime.fromisoformat(text).timestamp())
            price = float(trade.get("yes_price_dollars"))
            count = float(trade.get("count_fp") or 0)
        except (TypeError, ValueError):
            continue
        if count <= 0 or not 0 < price < 1:
            continue
        rows.append({"t": when, "p": price, "s": count, "token": "yes"})
        rows.append({"t": when, "p": round(1.0 - price, 6), "s": count, "token": "no"})
    rows.sort(key=lambda trade: trade["t"])
    return rows


def side_market(markets, code):
    hits = [market for market in markets if (market.get("ticker") or "").split("-")[-1] == code]
    if len(hits) != 1:
        return None
    return hits[0]


def total_market(markets):
    hits = []
    for market in markets:
        try:
            floor = float(market.get("floor"))
        except (TypeError, ValueError):
            continue
        if abs(floor - PERIOD_TOTAL) < 0.01:
            hits.append(market)
    if len(hits) == 1:
        return hits[0]
    return None


def agrees(market, yes_won) -> bool:
    result = (market.get("result") or "").lower()
    if result not in ("yes", "no"):
        return True
    return (result == "yes") == bool(yes_won)


def score_periods(jobs) -> dict:
    winner_index = {period: series_markets(f"KXNHL{period}P") for period in (1, 2, 3)}
    total_index = {period: series_markets(f"KXNHL{period}PTOTAL") for period in (1, 2, 3)}
    tickers = []
    for index in winner_index.values():
        for markets in index.values():
            tickers.extend(market.get("ticker") or "" for market in markets)
    for index in total_index.values():
        for markets in index.values():
            chosen = total_market(markets)
            if chosen:
                tickers.append(chosen.get("ticker") or "")
    download_trades(sorted(set(tickers)))
    buckets = {key: {} for key, _title, _seed, train in ROWS if not train}
    rates = {key: empty_rate() for key in buckets}
    prepared = {"2026/27": 0}
    trade_cache = {}
    for index, job in enumerate(jobs, start=1):
        if edge_hunt.season_name(job["season"]) != "2026/27":
            continue
        game = edge_hunt._prepare_game(job)
        if game is None or game["opening"] is None:
            continue
        if not live.PRICE_FLOOR <= game["opening"] <= 1.0 - live.PRICE_FLOOR:
            continue
        prepared["2026/27"] += 1
        lam_home, lam_away = split_rates(game["opening"])
        stamp = lines._stamp({"date": job["date"], "away": job["away"], "home": job["home"]})
        rows = [play_clock(play) for play in game["plays"]]
        rows = [row for row in rows if row is not None]
        ends = {}
        starts = {}
        for row in rows:
            if row["kind"] == "Period End":
                ends[row["period"]] = row["stamp"]
            if row["kind"] == "Period Start" and row["period"] not in starts:
                starts[row["period"]] = row
        goals = period_goals(rows)
        finals = period_finals(goals)
        score_starts(buckets, rates, job, lam_home, lam_away, stamp, starts, ends, finals, winner_index, total_index, trade_cache)
        score_third(buckets, rates, job, lam_home, lam_away, stamp, goals, ends, winner_index, total_index, trade_cache)
        if index % 100 == 0:
            print(f"  period games {index}", flush=True)
    return {"bets": buckets, "rates": rates, "prepared": prepared, "fees": period_fees()}


def period_goals(rows):
    base = {1: (0, 0), 2: None, 3: None}
    last = (0, 0)
    for row in rows:
        if row["score"] is not None:
            last = row["score"]
        if row["kind"] == "Period Start" and row["score"] is not None:
            base[row["period"]] = row["score"]
        if row["kind"] == "Period End" and row["period"] < 3:
            base[row["period"] + 1] = row["score"] if row["score"] is not None else last
    goals = []
    for row in rows:
        if not row["scoring"] or row["score"] is None:
            continue
        start = base.get(row["period"])
        if start is None:
            continue
        goals.append({
            "period": row["period"],
            "elapsed": row["elapsed"],
            "stamp": row["stamp"],
            "p_home": row["score"][0] - start[0],
            "p_away": row["score"][1] - start[1],
        })
    goals.sort(key=lambda goal: goal["stamp"])
    return goals


def cached_rows(trade_cache, ticker):
    if ticker not in trade_cache:
        trade_cache[ticker] = load_period_trades(ticker)
    return trade_cache[ticker]


def score_starts(buckets, rates, job, lam_home, lam_away, stamp, starts, ends, finals, winner_index, total_index, trade_cache) -> None:
    for period in (1, 2, 3):
        start = starts.get(period)
        horn = ends.get(period)
        if start is None or horn is None:
            continue
        probs = period_probs(lam_home, lam_away, period, 0, 0, 0)
        post_winner(
            buckets, rates, f"start_p{period}_winner", job, probs, finals.get(period, (0, 0)),
            winner_index[period].get(f"KXNHL{period}P-{stamp}") or [],
            start["stamp"], horn, trade_cache, job["season"],
        )
        home_goals, away_goals = finals.get(period, (0, 0))
        post_period_total(
            buckets, rates, f"start_p{period}_total", job, probs[3], home_goals + away_goals >= 2,
            total_index[period].get(f"KXNHL{period}PTOTAL-{stamp}") or [],
            start["stamp"], horn, trade_cache,
        )


def period_finals(goals) -> dict:
    """Goals in each period after the last goal of that period. No goals is 0-0."""
    finals = {1: (0, 0), 2: (0, 0), 3: (0, 0)}
    for goal in goals:
        if goal["p_home"] < 0 or goal["p_away"] < 0:
            continue
        finals[goal["period"]] = (goal["p_home"], goal["p_away"])
    return finals


def score_third(buckets, rates, job, lam_home, lam_away, stamp, goals, ends, winner_index, total_index, trade_cache) -> None:
    horn = ends.get(3)
    if horn is None:
        return
    third = [goal for goal in goals if goal["period"] == 3 and goal["p_home"] >= 0 and goal["p_away"] >= 0]
    if not third:
        return
    final_home, final_away = period_finals(third)[3]
    markets = winner_index[3].get(f"KXNHL3P-{stamp}") or []
    totals = total_index[3].get(f"KXNHL3PTOTAL-{stamp}") or []
    for index, goal in enumerate(third):
        nxt = third[index + 1]["stamp"] if index + 1 < len(third) else None
        if nxt is not None and nxt - goal["stamp"] <= PERIOD_GAP:
            continue
        left = 20.0 - goal["elapsed"] / 60.0
        probs = period_probs(lam_home, lam_away, 3, goal["elapsed"], goal["p_home"], goal["p_away"])
        # One second after the goal, so a print on the goal's own second is not the fill.
        if left >= MIN_LEFT:
            post_winner(
                buckets, rates, "p3_winner", job, probs, (final_home, final_away),
                markets, goal["stamp"] + 1, horn, trade_cache, job["season"],
            )
        if goal["p_home"] + goal["p_away"] < 2:
            post_period_total(
                buckets, rates, "p3_total", job, probs[3], final_home + final_away >= 2,
                totals, goal["stamp"] + 1, horn, trade_cache,
            )


def post_winner(buckets, rates, key, job, probs, final, markets, act, horn, trade_cache, season, after=None) -> None:
    home_goals, away_goals = final if isinstance(final, tuple) else (None, None)
    if home_goals is None:
        return
    specs = (
        (0, probs[0], kalshi.team_code(job["home"]), home_goals > away_goals),
        (1, probs[1], kalshi.team_code(job["away"]), away_goals > home_goals),
        (2, probs[2], "TIE", home_goals == away_goals),
    )
    post_specs(buckets, rates, key, job, specs, markets, act, horn, trade_cache, after)


def post_period_total(buckets, rates, key, job, over, over_won, markets, act, horn, trade_cache, after=None) -> None:
    market = total_market(markets)
    if market is None:
        return
    specs = ((0, over, "YES", over_won),)
    # total_market returns one over market. YES above is not a ticker suffix.
    post_one_market(buckets, rates, key, job, market, over, over_won, act, horn, trade_cache, after)


def post_specs(buckets, rates, key, job, specs, markets, act, horn, trade_cache, after) -> None:
    listed = []
    for rank, prob, code, yes_won in specs:
        market = side_market(markets, code)
        if market is None or not agrees(market, yes_won):
            continue
        listed.append((rank, market, prob, yes_won))
    if not listed:
        return
    rates[key]["moments"] += 1
    best = None
    cheap = False
    season = edge_hunt.season_name(job["season"])
    for rank, market, prob, yes_won in listed:
        trades = cached_rows(trade_cache, market["ticker"])
        if not trades:
            continue
        start = after if after is not None else act - 1
        usable = [trade for trade in trades if trade["t"] > start] if after is not None else trades
        # Quotes still need the prints from before the open.
        book = trades if after is None else trades
        for extra, token, fair, won in (
            (0, "yes", prob, yes_won),
            (1, "no", 1.0 - prob, not yes_won),
        ):
            status, payload = try_bid(book if after is None else shift_open(book, start), token, fair, act, horn)
            if status in ("thin", "fill"):
                cheap = True
            if status != "fill":
                continue
            bet = bet_from(payload, won, 0.0, season, horn, book)
            bet["rank"] = rank * 2 + extra
            if best is None or (bet["t"], -bet["gap"], bet["rank"]) < (best["t"], -best["gap"], best["rank"]):
                best = bet
    if cheap:
        rates[key]["cheap"] += 1
    if best is None:
        return
    rates[key]["filled"] += 1
    keep(buckets[key], job["game_id"], best)


def shift_open(trades, start):
    """Drop prints at or before the goal so the bid only sees later trades.

    The quote looks back three minutes, so those earlier prints stay.
    """
    return trades


def post_one_market(buckets, rates, key, job, market, over, over_won, act, horn, trade_cache, after) -> None:
    if not agrees(market, over_won):
        return
    trades = cached_rows(trade_cache, market["ticker"])
    if not trades:
        return
    rates[key]["moments"] += 1
    best = None
    cheap = False
    season = edge_hunt.season_name(job["season"])
    start = after if after is not None else None
    book = [trade for trade in trades if start is None or trade["t"] > start or trade["t"] <= act]
    # Keep quotes before `act` and fills after `start`.
    if start is not None:
        book = [trade for trade in trades if trade["t"] <= act - 1 or trade["t"] > start]
    for token, fair, won in (("yes", over, over_won), ("no", 1.0 - over, not over_won)):
        status, payload = try_bid(book, token, fair, act, horn)
        if status in ("thin", "fill"):
            cheap = True
        if status != "fill":
            continue
        bet = bet_from(payload, won, 0.0, season, horn, book)
        if best is None or (bet["t"], -bet["gap"]) < (best["t"], -best["gap"]):
            best = bet
    if cheap:
        rates[key]["cheap"] += 1
    if best is None:
        return
    rates[key]["filled"] += 1
    keep(buckets[key], job["game_id"], best)


def period_fees() -> dict:
    found = {}
    for series in ("KXNHL1P", "KXNHL3P", "KXNHL1PTOTAL", "KXNHL3PTOTAL"):
        payload = kalshi._get(f"{kalshi.BASE}/series/{series}") or {}
        series_row = payload.get("series") or {}
        found[series] = {
            "fee_type": series_row.get("fee_type"),
            "fee_multiplier": series_row.get("fee_multiplier"),
        }
    return found


def pack(key, title, seed, train_ok, buckets, rates, prepared) -> dict:
    bets = list(buckets.get(key, {}).values())
    train = [bet for bet in bets if bet["season"] == "2025/26"]
    hold = [bet for bet in bets if bet["season"] == "2026/27"]
    train_cell = edge_hunt._cell(train, seed)
    hold_cell = edge_hunt._cell(hold, seed + 50)
    qualifies = bool(
        train_ok
        and train_cell["bets"] >= 20
        and hold_cell["bets"] >= 20
        and hold_cell.get("roi_low") is not None
        and hold_cell["roi_low"] > 0
    )
    rate = rates.get(key) or empty_rate()
    moments = rate["moments"]
    return {
        "key": key,
        "title": title,
        "seed": seed,
        "train_season": train_ok,
        "qualifies": qualifies,
        "train": train_cell,
        "holdout": hold_cell,
        "moments": moments,
        "cheap": rate["cheap"],
        "filled_moments": rate["filled"],
        "cheap_rate": None if not moments else rate["cheap"] / moments,
        "fill_rate": None if not moments else rate["filled"] / moments,
        "prepared": prepared,
    }


def write_report(rows: list[dict], meta: dict) -> None:
    OUT_JSON.write_text(json.dumps({"meta": meta, "rows": rows}, indent=2) + "\n", encoding="utf-8")
    ranked = sorted(rows, key=lambda row: (not row["qualifies"], -(row["holdout"].get("roi_low") or -9)))
    lines_out = [
        "## Results",
        "",
        f"Scored once. {meta['games']} games had a page. Prepared moneyline games: {meta['prepared']}. Period markets were scored on {meta['period_prepared']} of the 2026/27 games that also had an opening price. Period fees: {meta['fees']}.",
        "",
        "| Idea | 2025/26 bets | 2025/26 ROI | 2025/26 range | 2026/27 bets | 2026/27 ROI | 2026/27 range | 2026/27 CLV | 8c off | Filled | Qualifies |",
        "| --- | ---: | ---: | --- | ---: | ---: | --- | ---: | ---: | ---: | --- |",
    ]
    for row in rows:
        lines_out.append(
            "| {title} | {tb} | {tr} | {tband} | {hb} | {hr} | {hband} | {clv} | {off} | {fill} | {yes} |".format(
                title=row["title"],
                tb=row["train"]["bets"],
                tr=fmt_pct(row["train"].get("roi")),
                tband=fmt_range(row["train"]),
                hb=row["holdout"]["bets"],
                hr=fmt_pct(row["holdout"].get("roi")),
                hband=fmt_range(row["holdout"]),
                clv=fmt_clv(row["holdout"]),
                off=fmt_share(row["cheap_rate"], row["cheap"], row["moments"]),
                fill=fmt_share(row["fill_rate"], row["filled_moments"], row["moments"]),
                yes="yes" if row["qualifies"] else "no",
            )
        )
    lines_out.append("")
    qualifiers = [row["title"] for row in rows if row["qualifies"]]
    if qualifiers:
        lines_out.append("Qualifies: " + "; ".join(qualifiers) + ".")
    else:
        lines_out.append("None of these qualify to be frozen. A row needed 20 bets in 2025/26 and 20 in 2026/27, with the 2026/27 band above zero.")
    lines_out.append("")
    lines_out.append("Ranked by the holdout band's low end:")
    lines_out.append("")
    for row in ranked:
        night = night_line(row, meta)
        lines_out.append(
            f"- {row['title']}: holdout {row['holdout']['bets']} bets, {fmt_pct(row['holdout'].get('roi'))}, "
            f"band {fmt_range(row['holdout'])}, close {fmt_clv(row['holdout'])}. "
            f"The price was 8 cents off on {fmt_share(row['cheap_rate'], row['cheap'], row['moments'])} of moments, "
            f"and {fmt_share(row['fill_rate'], row['filled_moments'], row['moments'])} filled. {night}"
        )
    lines_out.append("")
    body = RULES_PATH.read_text(encoding="utf-8")
    body = body.replace(" Not scored in this commit.", "")
    marker = "## Results"
    if marker in body:
        body = body[: body.index(marker)]
    RULES_PATH.write_text(body.rstrip() + "\n\n" + "\n".join(lines_out) + "\n", encoding="utf-8")


def night_line(row, meta) -> str:
    prepared = meta["prepared"].get("2026/27") or 0
    if not row["train_season"]:
        prepared = meta["period_prepared"]
    bets = row["holdout"]["bets"]
    if not prepared:
        return "No holdout games were prepared."
    return f"A 12-game night at the holdout rate expects {12 * bets / prepared:.2f} bets."


def fmt_pct(value) -> str:
    if value is None:
        return "n/a"
    return f"{value * 100:+.1f}%"


def fmt_range(cell: dict) -> str:
    if cell.get("roi_low") is None:
        return "n/a"
    return f"{cell['roi_low'] * 100:+.1f}% to {cell['roi_high'] * 100:+.1f}%"


def fmt_clv(cell: dict) -> str:
    if cell.get("mean_clv") is None:
        return "n/a"
    return f"{cell['mean_clv'] * 100:+.1f}c"


def fmt_share(rate, count, total) -> str:
    if rate is None:
        return "n/a"
    return f"{rate * 100:.0f}% ({count}/{total})"


def main() -> None:
    self_check()
    print("Wave 8. Rules are studies/wave8.md", flush=True)
    jobs = load_jobs()
    print(f"Matched {len(jobs)} games", flush=True)
    money = score_money(jobs)
    print("Listing period markets", flush=True)
    download_lists(("KXNHL1PTOTAL", "KXNHL2PTOTAL", "KXNHL3PTOTAL"))
    periods = score_periods(jobs)
    rows = []
    for key, title, seed, train_ok in ROWS:
        source = money if train_ok else periods
        prepared = source["prepared"]
        rows.append(pack(key, title, seed, train_ok, source["bets"], source["rates"], prepared))
    meta = {
        "games": len(jobs),
        "prepared": money["prepared"],
        "period_prepared": periods["prepared"].get("2026/27", 0),
        "fees": periods["fees"],
    }
    write_report(rows, meta)
    for row in rows:
        print(row["title"], "train", row["train"]["bets"], "hold", row["holdout"]["bets"], "qualifies", row["qualifies"], flush=True)


if __name__ == "__main__":
    main()
