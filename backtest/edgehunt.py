"""Six pregame bets. The rules are studies/edge-hunt-rules.md.

That file was committed before this module's results were read. The
numbers below are those rules. Do not change them to fit a result.
"""

import json
import statistics
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

import cache
import constants
import download
import evaluate
import features
import kalshi
import lines
import nhl
import polymarket
import strategies

# Frozen in studies/edge-hunt-rules.md. Not fit on the scored games.
NEXT_SEASON = 20262027
BET_SEASONS = (constants.TEST_SEASON, NEXT_SEASON)
MIN_BETS = 100
PRICE_MIN = 0.05
PRICE_MAX = 0.95
MAX_AGE = 3 * 3600
MOVE = 0.04
GAP = 0.05
ASSUMED_POLY_RATE = 0.05
SPREAD_LINE = 1.5
TOTAL_LINE = 6.5
SEEDS = {
    "road_poly": 8101,
    "road_kalshi": 8102,
    "total_gap": 8103,
    "back_to_back": 8104,
    "road_trip": 8105,
    "late_fade": 8106,
}
WORKERS = 6

RULES = {
    "road_poly": "Buy No on the road team's −1.5 at the 24-hour Polymarket trade, and only when both teams have a −1.5 listed.",
    "road_kalshi": "Buy No on Kalshi's road-team market for winning by over 1.5, at 24 hours, and only when the home team has that market too.",
    "total_gap": "Buy the over 6.5 on the book whose all-in price is at least 5 cents cheaper at 24 hours.",
    "back_to_back": "When exactly one team played yesterday, buy the other team at the 24-hour Polymarket moneyline.",
    "road_trip": "Buy the home moneyline at 24 hours when the away team is on a road trip of 2 or 3 days and the home team did not play yesterday.",
    "late_fade": "If the Polymarket home price moves by 4 cents or more from 6 hours out to 1 hour out, bet against that move at the 1-hour price.",
}


def rested_side(home_b2b: bool, away_b2b: bool):
    """The team that did not play yesterday, when exactly one of them did."""
    if home_b2b and not away_b2b:
        return "away"
    if away_b2b and not home_b2b:
        return "home"
    return None


def on_road_trip(away_prev: dict | None, game: dict, home_b2b: bool) -> bool:
    """Away team's previous game was also away, 2 or 3 days ago, home rested yesterday."""
    if away_prev is None or home_b2b:
        return False
    gap = features._days_between(away_prev["date"], game["date"])
    if gap not in (2, 3):
        return False
    return away_prev["away_abbrev"] == game["away_abbrev"]


def previous_game(by_team: dict, team: str, date: str):
    found = None
    for game in by_team.get(team) or []:
        if game["date"] < date:
            found = game
        else:
            break
    return found


def situations(games: list[dict]) -> dict:
    """Back-to-back and road-trip flags. Previous games can be last season."""
    by_team = defaultdict(list)
    for game in games:
        by_team[game["away_abbrev"]].append(game)
        by_team[game["home_abbrev"]].append(game)
    for team in by_team:
        by_team[team].sort(key=lambda game: (game["date"], game["id"]))
    flags = {}
    for game in games:
        if game["season"] not in BET_SEASONS:
            continue
        home_prev = previous_game(by_team, game["home_abbrev"], game["date"])
        away_prev = previous_game(by_team, game["away_abbrev"], game["date"])
        home_b2b = home_prev is not None and features._days_between(home_prev["date"], game["date"]) == 1
        away_b2b = away_prev is not None and features._days_between(away_prev["date"], game["date"]) == 1
        flags[game["id"]] = {
            "home_b2b": home_b2b,
            "away_b2b": away_b2b,
            "rested": rested_side(home_b2b, away_b2b),
            "road_trip": on_road_trip(away_prev, game, home_b2b),
        }
    return flags


def poly_rate(market: dict | None) -> float:
    """Published taker rate, zero when the market says fees are off, else 0.05."""
    if not market or "feesEnabled" not in market:
        return ASSUMED_POLY_RATE
    if not market.get("feesEnabled"):
        return 0.0
    schedule = market.get("feeSchedule") or {}
    if isinstance(schedule, str):
        try:
            schedule = json.loads(schedule)
        except ValueError:
            return ASSUMED_POLY_RATE
    try:
        return float(schedule.get("rate"))
    except (TypeError, ValueError):
        return ASSUMED_POLY_RATE


def stake_fee_poly(price: float, rate: float) -> float:
    return strategies._poly_fee(price, rate)


def contract_fee_poly(price: float, rate: float) -> float:
    """Fee on one contract. The stake fee times the price."""
    return rate * price * (1.0 - price)


def cheaper_over(poly_price: float, kalshi_price: float, rate: float, multiplier: float):
    """Which book's over is at least 5 cents cheaper after the per-contract fee."""
    poly_in = poly_price + contract_fee_poly(poly_price, rate)
    kalshi_in = kalshi_price + kalshi.taker_fee_per_contract(kalshi_price, multiplier)
    if poly_in + GAP <= kalshi_in:
        return "poly"
    if kalshi_in + GAP <= poly_in:
        return "kalshi"
    return None


def late_side(price_6h: float, price_1h: float):
    """Fade a move of at least 4 cents. Returns the side we buy, or None."""
    move = price_1h - price_6h
    if move >= MOVE:
        return "away"
    if move <= -MOVE:
        return "home"
    return None


def net_profit(price: float, won: bool, fee: float):
    if price < PRICE_MIN or price > PRICE_MAX:
        return None
    return evaluate._bet_profit(price, won) - fee


def judge(summary: dict) -> str:
    if summary["bets"] < MIN_BETS or summary.get("roi_low") is None or summary.get("mean_clv") is None:
        return "not enough data"
    if summary["roi_low"] > 0 and summary["mean_clv"] > 0:
        return "real"
    return "noise"


def last_point(points: list, cutoff: int, max_age: int | None):
    """Last trade at or before the cutoff. Drops a trade older than max_age."""
    chosen = None
    for stamp, price, volume in points:
        if stamp <= cutoff:
            chosen = (stamp, price, volume)
        else:
            break
    if chosen is None:
        return None
    stamp, price, volume = chosen
    if max_age is not None and cutoff - stamp > max_age:
        return None
    return chosen


def prints_within(points: list, stamp: int, window: int = 3600) -> int:
    return sum(1 for traded_at, _price, _volume in points if stamp - window < traded_at <= stamp)


def candle_price(candle: dict):
    traded = candle.get("price") or {}
    if traded.get("close") is None:
        return None
    try:
        return float(traded["close"])
    except (TypeError, ValueError):
        return None


def candle_volume(candle: dict) -> float:
    for key in ("volume_fp", "volume"):
        if candle.get(key) is None:
            continue
        try:
            return float(candle[key])
        except (TypeError, ValueError):
            return 0.0
    return 0.0


def kalshi_points(candles: list, puck: int) -> list:
    """Trades whose minute ends at or before puck drop."""
    points = []
    for candle in candles or []:
        end = candle.get("end_period_ts")
        price = candle_price(candle)
        if end is None or price is None:
            continue
        end = int(end)
        if end > puck or not 0 < price < 1:
            continue
        points.append((end, price, candle_volume(candle)))
    points.sort()
    return points


def _firm(value: float):
    """True at 1, False at 0, 'void' in between, None if the field is junk."""
    if value >= 0.99:
        return True
    if value <= 0.01:
        return False
    if 0.01 < value < 0.99:
        return "void"
    return None


def yes_won(market: dict):
    """Whether the first outcome won. 'void' is a 50-50 or an unfinished price."""
    prices = polymarket.parse_json_list(market.get("outcomePrices"))
    if not prices:
        return None
    try:
        flags = [_firm(float(price)) for price in prices]
    except (TypeError, ValueError):
        return None
    if any(flag == "void" for flag in flags):
        return "void"
    return flags[0]


def home_won_market(market: dict, home_name: str, away_name: str):
    outcomes = polymarket.parse_json_list(market.get("outcomes"))
    prices = polymarket.parse_json_list(market.get("outcomePrices"))
    if not outcomes or len(outcomes) != len(prices):
        return None
    try:
        flags = [_firm(float(price)) for price in prices]
    except (TypeError, ValueError):
        return None
    if any(flag == "void" for flag in flags):
        return "void"
    winners = [str(outcome) for outcome, flag in zip(outcomes, flags) if flag is True]
    if len(winners) != 1:
        return None
    winner = winners[0]
    home_hit = download._name_hit(winner, home_name)
    away_hit = download._name_hit(winner, away_name)
    if home_hit and not away_hit:
        return True
    if away_hit and not home_hit:
        return False
    return None


def settle(exchange, nhl_yes: bool):
    """Final score, unless the exchange contradicts it or voids the market."""
    if exchange == "void" or nhl_yes is None:
        return None
    if exchange is not None and exchange != nhl_yes:
        return None
    return nhl_yes


def covers(team_score: int, opp_score: int) -> bool:
    return team_score - opp_score >= 2


def stamp_for(game: dict) -> str:
    return lines._stamp({
        "date": game["date"],
        "away": game["away_abbrev"],
        "home": game["home_abbrev"],
    })


def _team_suffix(ticker: str, abbrev: str) -> bool:
    code = kalshi.team_code(abbrev)
    last = (ticker or "").split("-")[-1]
    return last.startswith(code) and last[len(code):].isdigit()


def find_spread(indexed: dict, game: dict, abbrev: str):
    event = f"KXNHLSPREAD-{stamp_for(game)}"
    for market in indexed.get(event) or []:
        try:
            floor = float(market.get("floor"))
        except (TypeError, ValueError):
            continue
        if abs(floor - SPREAD_LINE) > 0.01:
            continue
        if _team_suffix(market.get("ticker") or "", abbrev):
            return market
    return None


def find_total(indexed: dict, game: dict):
    event = f"KXNHLTOTAL-{stamp_for(game)}"
    for market in indexed.get(event) or []:
        try:
            floor = float(market.get("floor"))
        except (TypeError, ValueError):
            continue
        if abs(floor - TOTAL_LINE) < 0.01:
            return market
    return None


def find_period(indexed: dict, game: dict, abbrev: str):
    event = f"KXNHL1P-{stamp_for(game)}"
    code = kalshi.team_code(abbrev)
    for market in indexed.get(event) or []:
        last = (market.get("ticker") or "").split("-")[-1]
        if last == code:
            return market
    return None


def _download(jobs: list, label: str) -> None:
    pending = [job for job in jobs if job is not None]
    if not pending:
        print(f"  {label}: nothing to fetch")
        return
    print(f"  {label}: {len(pending)} to fetch")
    done = 0
    with ThreadPoolExecutor(WORKERS) as pool:
        futures = [pool.submit(job) for job in pending]
        for future in as_completed(futures):
            future.result()
            done += 1
            if done % 200 == 0 or done == len(pending):
                print(f"  {label} {done}/{len(pending)}")


def load_games() -> list[dict]:
    games = []
    seen = set()
    seasons = (constants.PRIOR_SEASON, constants.TEST_SEASON, NEXT_SEASON)
    for season in seasons:
        for team in constants.TEAMS:
            relative = f"nhl/schedule/{season}/{team}.json"
            url = f"https://api-web.nhle.com/v1/club-schedule-season/{team}/{season}"

            def loader(url=url):
                return nhl.fetch_json(url)

            payload = download._cached(relative, url, loader)
            for game in payload.get("games") or []:
                if not nhl.is_final_regular_season(game, season):
                    continue
                if game["id"] in seen:
                    continue
                seen.add(game["id"])
                games.append(download._slim_game(game))
    games.sort(key=lambda game: (game["date"], game["id"]))
    return games


def load_events() -> list[dict]:
    return lines._load_events()


def match_events(games: list[dict], events: list[dict]) -> dict:
    by_teams_date = {}
    by_id = {game["id"]: game for game in games if game["season"] in BET_SEASONS}
    for game in by_id.values():
        utc_day = (game.get("start") or "")[:10]
        for day in {game["date"], utc_day}:
            if day:
                by_teams_date[(game["away_abbrev"], game["home_abbrev"], day)] = game["id"]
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
        game = by_id[game_id]
        title = event.get("title") or ""
        title_ok = download._name_hit(title, game["away_name"]) and download._name_hit(title, game["home_name"])
        previous = matched.get(game_id)
        if previous and previous["title_ok"] and not title_ok:
            continue
        matched[game_id] = {"event": event, "title_ok": title_ok}
    return matched


def _named_token(market: dict, want: str, other: str) -> str | None:
    """The token whose outcome names `want` and not the other team.

    A miss is no price. The token list is not assumed to be away-then-home.
    """
    outcomes = polymarket.parse_json_list(market.get("outcomes"))
    tokens = polymarket.parse_json_list(market.get("clobTokenIds"))
    if len(outcomes) != len(tokens):
        return None
    for outcome, token in zip(outcomes, tokens):
        if download._name_hit(str(outcome), want) and not download._name_hit(str(outcome), other):
            return str(token)
    return None


def _outcome_token(market: dict, want_first: bool) -> str | None:
    tokens = polymarket.parse_json_list(market.get("clobTokenIds"))
    if not tokens:
        return None
    return str(tokens[0] if want_first else tokens[-1])


def poly_markets(event: dict, game: dict) -> dict:
    """The contracts these rules use. Picking them does not look at the score."""
    found = {"moneyline": None, "road": None, "home_spread": False, "total": None}
    for market in event.get("markets") or []:
        kind = market.get("sportsMarketType")
        if kind == "moneyline" and found["moneyline"] is None:
            token = _named_token(market, game["home_name"], game["away_name"])
            if token:
                found["moneyline"] = {"market": market, "token": token}
        elif kind == "spreads" and "-1.5" in (market.get("question") or ""):
            outcomes = polymarket.parse_json_list(market.get("outcomes"))
            if not outcomes:
                continue
            label = str(outcomes[0])
            token = _outcome_token(market, True)
            if download._name_hit(label, game["away_name"]) and not download._name_hit(label, game["home_name"]):
                if token:
                    found["road"] = {"market": market, "token": token}
            elif download._name_hit(label, game["home_name"]) and not download._name_hit(label, game["away_name"]):
                found["home_spread"] = True
        elif kind == "totals":
            try:
                line = float(market.get("line"))
            except (TypeError, ValueError):
                continue
            if abs(line - TOTAL_LINE) > 0.01:
                continue
            outcomes = [str(item).casefold() for item in polymarket.parse_json_list(market.get("outcomes"))]
            token = _outcome_token(market, True)
            if outcomes and outcomes[0] == "over" and token:
                found["total"] = {"market": market, "token": token}
    return found


def _slim_market(market: dict) -> dict:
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


def _page(series: str, kind: str) -> list[dict]:
    import urllib.parse

    markets = []
    cursor = ""
    for page in range(200):
        relative = f"edgehunt/lists/{series}-{kind}-{page}.json"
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
            batch = [_slim_market(market) for market in raw]
            cache.save_json(relative, {"markets": batch, "cursor": cursor}, pretty=False)
        markets.extend(batch)
        if not batch or not cursor:
            break
    return markets


def load_kalshi_index() -> dict:
    indexed = defaultdict(list)
    seen = set()
    for series in ("KXNHLSPREAD", "KXNHLTOTAL", "KXNHL1P"):
        for kind in ("historical", "settled"):
            print(f"  Kalshi list {series} {kind}")
            for market in _page(series, kind):
                ticker = market.get("ticker")
                if not ticker or ticker in seen:
                    continue
                seen.add(ticker)
                indexed[market["event"]].append(market)
    return indexed


def puck_time(game: dict, event: dict) -> int | None:
    start = ""
    for market in event.get("markets") or []:
        if market.get("gameStartTime"):
            start = market["gameStartTime"]
            break
    try:
        return download._puck_ts(game, {"game_start": start or game.get("start") or ""})
    except (ValueError, TypeError):
        return None


def build_plans(games: list[dict], matched: dict, indexed: dict, flags: dict) -> list[dict]:
    plans = []
    for game in games:
        if game["season"] not in BET_SEASONS:
            continue
        info = matched.get(game["id"])
        if not info:
            continue
        event = info["event"]
        puck = puck_time(game, event)
        if puck is None:
            continue
        poly = poly_markets(event, game)
        road = find_spread(indexed, game, game["away_abbrev"])
        home = find_spread(indexed, game, game["home_abbrev"])
        total = find_total(indexed, game)
        period_home = find_period(indexed, game, game["home_abbrev"])
        period_away = find_period(indexed, game, game["away_abbrev"])
        flag = flags.get(game["id"]) or {}
        plans.append({
            "game": game,
            "puck": puck,
            "poly": poly,
            "kalshi_road": road if road and home else None,
            "kalshi_total": total,
            "flag": flag,
        })
        # Period markets are indexed so the list is complete, and then not bet.
        # Keeping the lookup makes a missing series obvious in the log.
        plans[-1]["period_listed"] = bool(period_home and period_away)
    return plans


def collect_jobs(plans: list[dict]) -> tuple[list, list]:
    poly_jobs = []
    kalshi_jobs = []
    seen_poly = set()
    seen_kalshi = set()
    for plan in plans:
        puck = plan["puck"]
        poly = plan["poly"]
        wanted = []
        if poly.get("moneyline"):
            wanted.append(poly["moneyline"])
        if poly.get("home_spread") and poly.get("road"):
            wanted.append(poly["road"])
        if poly.get("total") and plan.get("kalshi_total"):
            wanted.append(poly["total"])
        for item in wanted:
            if item["token"] in seen_poly:
                continue
            seen_poly.add(item["token"])
            poly_jobs.append(lines._poly_price_job(item["token"], puck))
        kalshi_markets = []
        if plan.get("kalshi_road"):
            kalshi_markets.append(plan["kalshi_road"])
        if poly.get("total") and plan.get("kalshi_total"):
            kalshi_markets.append(plan["kalshi_total"])
        for market in kalshi_markets:
            if market["ticker"] in seen_kalshi:
                continue
            seen_kalshi.add(market["ticker"])
            kalshi_jobs.append(_kalshi_job(market["ticker"], puck))
    return poly_jobs, kalshi_jobs


def _kalshi_job(ticker: str, puck: int):
    relative = f"edgehunt/kalshi/{ticker}.json"
    start = puck - 26 * 3600
    end = puck
    cached = cache.load_json(relative)
    if cached and cached.get("start_ts") == start and cached.get("end_ts") == end:
        return None

    def run():
        query = f"start_ts={start}&end_ts={end}&period_interval=1"
        try:
            payload = kalshi._get(f"{kalshi.BASE}/historical/markets/{ticker}/candlesticks?{query}")
            if not payload or not payload.get("candlesticks"):
                live = kalshi._get(f"{kalshi.BASE}/markets/{ticker}/candlesticks?{query}")
                if live and live.get("candlesticks"):
                    payload = live
        except RuntimeError:
            payload = None
        if payload is None or "candlesticks" not in payload:
            saved = {"start_ts": start, "end_ts": end, "missing": True, "candlesticks": []}
        else:
            saved = {
                "start_ts": start,
                "end_ts": end,
                "missing": False,
                "candlesticks": payload["candlesticks"],
            }
        cache.save_json(relative, saved, pretty=False)

    return run


def read_poly(token: str, puck: int) -> list:
    payload = cache.load_json(f"polymarket/prices/{token}.json")
    if not payload:
        return []
    points = []
    for stamp, price in download._points_before(payload.get("history") or [], puck):
        if 0 < price < 1:
            points.append((stamp, price, None))
    return points


def read_kalshi(ticker: str, puck: int) -> list:
    payload = cache.load_json(f"edgehunt/kalshi/{ticker}.json")
    if not payload or payload.get("missing"):
        return []
    return kalshi_points(payload.get("candlesticks") or [], puck)


def _clock(puck: int, hours: float) -> int:
    return puck - int(hours * 3600)


def _side_price(yes_price: float, side: str) -> float:
    if side == "home" or side == "yes":
        return yes_price
    return 1.0 - yes_price


def _median(values: list[float]):
    if not values:
        return None
    return statistics.median(values)


def _record(bucket: dict, profit: float, clv: float, liquidity, price: float) -> None:
    bucket["profits"].append(profit)
    bucket["clvs"].append(clv)
    if liquidity is not None:
        bucket["liquidity"].append(liquidity)
    bucket["prices"].append(price)


def _empty():
    return {
        "profits": [],
        "clvs": [],
        "liquidity": [],
        "liq_poly": [],
        "liq_kalshi": [],
        "prices": [],
        "dropped": 0,
        "stale": 0,
        "seen": 0,
    }


def _finish(bucket: dict, seed: int, liquidity_unit: str) -> dict:
    summary = strategies._money(bucket["profits"], bucket["clvs"], seed)
    summary["verdict"] = judge(summary)
    median_liq = _median(bucket["liquidity"])
    summary["median_liquidity"] = None if median_liq is None else round(median_liq, 1)
    summary["liquidity_unit"] = liquidity_unit
    summary["median_price"] = None if not bucket["prices"] else round(_median(bucket["prices"]), 3)
    summary["dropped"] = bucket["dropped"]
    summary["stale"] = bucket["stale"]
    summary["seen"] = bucket["seen"]
    poly_liq = _median(bucket["liq_poly"])
    kay_liq = _median(bucket["liq_kalshi"])
    notes = []
    if poly_liq is not None:
        notes.append(f"Polymarket median {poly_liq:.0f} prints in the hour before the bet, and that feed has no dollar size")
    if kay_liq is not None:
        notes.append(f"Kalshi median {kay_liq:.0f} contracts in the entry minute")
    if notes:
        summary["liquidity_note"] = "; ".join(notes)
    return summary


def _entry(points: list, cutoff: int):
    return last_point(points, cutoff, MAX_AGE)


def _close(points: list, puck: int):
    return last_point(points, puck, None)


def _clv(entry_price: float, entry_stamp: int, close) -> float:
    if close is None or close[0] <= entry_stamp:
        return 0.0
    return close[1] - entry_price


def score(plans: list[dict], multiplier: float) -> dict:
    buckets = {name: _empty() for name in SEEDS}
    for plan in plans:
        game = plan["game"]
        puck = plan["puck"]
        home_goals = game["home_score"]
        away_goals = game["away_score"]
        if home_goals is None or away_goals is None or home_goals == away_goals:
            continue
        home_win = home_goals > away_goals
        total_yes = home_goals + away_goals >= 7
        road_yes = covers(away_goals, home_goals)

        _score_road_poly(buckets["road_poly"], plan, road_yes)
        _score_road_kalshi(buckets["road_kalshi"], plan, road_yes, multiplier)
        _score_gap(buckets["total_gap"], plan, total_yes, multiplier)
        _score_side(buckets["back_to_back"], plan, (plan["flag"].get("rested")), home_win, "back_to_back")
        if plan["flag"].get("road_trip"):
            _score_side(buckets["road_trip"], plan, "home", home_win, "road_trip")
        _score_late(buckets["late_fade"], plan, home_win)

    units = {
        "road_poly": "prints in the hour before the entry",
        "road_kalshi": "contracts in the entry minute",
        "total_gap": "mixed; see the sentence",
        "back_to_back": "prints in the hour before the entry",
        "road_trip": "prints in the hour before the entry",
        "late_fade": "prints in the hour before the entry",
    }
    # The gap bet mixes two books, so liquidity is recorded in the book's own unit
    # and the sentence says which book was bought. The median is still reported.
    return {name: _finish(buckets[name], SEEDS[name], units[name]) for name in SEEDS}


def _score_road_poly(bucket: dict, plan: dict, nhl_yes: bool) -> None:
    poly = plan["poly"]
    if not poly.get("home_spread") or not poly.get("road"):
        return
    bucket["seen"] += 1
    item = poly["road"]
    points = read_poly(item["token"], plan["puck"])
    entry = _entry(points, _clock(plan["puck"], 24))
    if entry is None:
        bucket["stale"] += 1
        return
    close = _close(points, plan["puck"])
    exchange = yes_won(item["market"])
    settled = settle(exchange, nhl_yes)
    if settled is None:
        bucket["dropped"] += 1
        return
    # We buy No. No wins when the road team does not cover.
    price = 1.0 - entry[1]
    won = not settled
    fee = stake_fee_poly(price, poly_rate(item["market"]))
    profit = net_profit(price, won, fee)
    if profit is None:
        return
    no_close = None if close is None else (close[0], 1.0 - close[1], close[2])
    _record(bucket, profit, _clv(price, entry[0], no_close), prints_within(points, entry[0]), price)


def _score_road_kalshi(bucket: dict, plan: dict, nhl_yes: bool, multiplier: float) -> None:
    market = plan.get("kalshi_road")
    if not market:
        return
    bucket["seen"] += 1
    points = read_kalshi(market["ticker"], plan["puck"])
    entry = _entry(points, _clock(plan["puck"], 24))
    if entry is None:
        bucket["stale"] += 1
        return
    close = _close(points, plan["puck"])
    exchange = True if market.get("result") == "yes" else False if market.get("result") == "no" else None
    settled = settle(exchange, nhl_yes)
    if settled is None:
        bucket["dropped"] += 1
        return
    price = 1.0 - entry[1]
    won = not settled
    fee = kalshi.taker_fee_on_stake(price, multiplier)
    profit = net_profit(price, won, fee)
    if profit is None:
        return
    no_close = None if close is None else (close[0], 1.0 - close[1], close[2])
    _record(bucket, profit, _clv(price, entry[0], no_close), entry[2], price)


def _score_gap(bucket: dict, plan: dict, nhl_yes: bool, multiplier: float) -> None:
    item = plan["poly"].get("total")
    market = plan.get("kalshi_total")
    if not item or not market:
        return
    bucket["seen"] += 1
    poly_points = read_poly(item["token"], plan["puck"])
    kay_points = read_kalshi(market["ticker"], plan["puck"])
    cutoff = _clock(plan["puck"], 24)
    poly_entry = _entry(poly_points, cutoff)
    kay_entry = _entry(kay_points, cutoff)
    if poly_entry is None or kay_entry is None:
        bucket["stale"] += 1
        return
    rate = poly_rate(item["market"])
    book = cheaper_over(poly_entry[1], kay_entry[1], rate, multiplier)
    if book is None:
        return
    poly_exchange = yes_won(item["market"])
    kay_flag = True if market.get("result") == "yes" else False if market.get("result") == "no" else None
    if settle(poly_exchange, nhl_yes) is None or settle(kay_flag, nhl_yes) is None:
        bucket["dropped"] += 1
        return
    if book == "poly":
        entry = poly_entry
        close = _close(poly_points, plan["puck"])
        fee = stake_fee_poly(entry[1], rate)
    else:
        entry = kay_entry
        close = _close(kay_points, plan["puck"])
        fee = kalshi.taker_fee_on_stake(entry[1], multiplier)
    profit = net_profit(entry[1], nhl_yes, fee)
    if profit is None:
        return
    if book == "poly":
        bucket["liq_poly"].append(prints_within(poly_points, entry[0]))
    else:
        bucket["liq_kalshi"].append(entry[2])
    _record(bucket, profit, _clv(entry[1], entry[0], close), None, entry[1])


def _moneyline_settled(plan: dict, home_win: bool):
    market = plan["poly"]["moneyline"]["market"]
    game = plan["game"]
    exchange = home_won_market(market, game["home_name"], game["away_name"])
    return settle(exchange, home_win)


def _score_side(bucket: dict, plan: dict, side: str | None, home_win: bool, _name: str) -> None:
    if side is None or not plan["poly"].get("moneyline"):
        return
    bucket["seen"] += 1
    item = plan["poly"]["moneyline"]
    points = read_poly(item["token"], plan["puck"])
    entry = _entry(points, _clock(plan["puck"], 24))
    if entry is None:
        bucket["stale"] += 1
        return
    close = _close(points, plan["puck"])
    settled_home = _moneyline_settled(plan, home_win)
    if settled_home is None:
        bucket["dropped"] += 1
        return
    yes_entry = entry[1]
    price = _side_price(yes_entry, "yes" if side == "home" else "no")
    won = settled_home if side == "home" else not settled_home
    fee = stake_fee_poly(price, poly_rate(item["market"]))
    profit = net_profit(price, won, fee)
    if profit is None:
        return
    if side == "home":
        close_side = close
        clv = _clv(price, entry[0], close_side)
    else:
        close_side = None if close is None else (close[0], 1.0 - close[1], close[2])
        clv = _clv(price, entry[0], close_side)
    _record(bucket, profit, clv, prints_within(points, entry[0]), price)


def _score_late(bucket: dict, plan: dict, home_win: bool) -> None:
    if not plan["poly"].get("moneyline"):
        return
    bucket["seen"] += 1
    item = plan["poly"]["moneyline"]
    points = read_poly(item["token"], plan["puck"])
    early = _entry(points, _clock(plan["puck"], 6))
    entry = _entry(points, _clock(plan["puck"], 1))
    if early is None or entry is None:
        bucket["stale"] += 1
        return
    side = late_side(early[1], entry[1])
    if side is None:
        return
    close = _close(points, plan["puck"])
    settled_home = _moneyline_settled(plan, home_win)
    if settled_home is None:
        bucket["dropped"] += 1
        return
    price = _side_price(entry[1], "yes" if side == "home" else "no")
    won = settled_home if side == "home" else not settled_home
    fee = stake_fee_poly(price, poly_rate(item["market"]))
    profit = net_profit(price, won, fee)
    if profit is None:
        return
    if side == "home":
        close_side = close
    else:
        close_side = None if close is None else (close[0], 1.0 - close[1], close[2])
    _record(bucket, profit, _clv(price, entry[0], close_side), prints_within(points, entry[0]), price)


def liquidity_text(row: dict) -> str:
    if row.get("liquidity_note"):
        return row["liquidity_note"]
    value = row.get("median_liquidity")
    unit = row.get("liquidity_unit") or ""
    if value is None:
        return "no liquidity figure"
    if "prints" in unit:
        return f"median {value:.0f} prints in the hour before the bet, and the feed has no dollar size"
    if "contracts" in unit:
        return f"median {value:.0f} contracts traded in the entry minute"
    return f"median liquidity {value:.0f} ({unit})"


def one_sentence(rule: str, row: dict) -> str:
    if row["verdict"] == "not enough data":
        return (
            f"{rule} It produced {row['bets']} bets, under the 100-bet line, so there is not enough data. "
            f"{liquidity_text(row)}."
        )
    return (
        f"{rule} That was {row['bets']} bets, {row['roi'] * 100:+.1f}% ROI, "
        f"a 90% range of {row['roi_low'] * 100:+.1f}% to {row['roi_high'] * 100:+.1f}%, "
        f"and closing-line value of {row['mean_clv'] * 100:+.1f} cents. "
        f"{liquidity_text(row)[0].upper()}{liquidity_text(row)[1:]}. Verdict: {row['verdict']}."
    )


def _cell(row: dict) -> dict:
    def pct(value):
        if value is None:
            return "—"
        return f"{value * 100:+.1f}%"

    def cents(value):
        if value is None:
            return "—"
        return f"{value * 100:+.1f}¢"

    span = "—"
    if row.get("roi_low") is not None:
        span = f"{row['roi_low'] * 100:+.1f}% to {row['roi_high'] * 100:+.1f}%"
    return {
        "bets": row["bets"],
        "roi": pct(row.get("roi")),
        "range": span,
        "clv": cents(row.get("mean_clv")),
        "liquidity": liquidity_text(row),
        "verdict": row["verdict"],
    }


def write_report(rows: dict, period_games: int) -> str:
    order = (
        ("road_poly", "Road −1.5 fade, Polymarket"),
        ("road_kalshi", "Road −1.5 fade, Kalshi"),
        ("total_gap", "Over 6.5 book gap"),
        ("back_to_back", "One-sided back-to-back"),
        ("road_trip", "Road trip, home moneyline"),
        ("late_fade", "Fade a late moneyline move"),
    )
    lines_out = [
        "# Pregame edge hunt",
        "",
        "Six bets, scored once, under the rules in `studies/edge-hunt-rules.md`. "
        "Those rules were committed before these numbers existed. "
        "A bet is real only when it has at least 100 bets, the 90% bootstrap range is above zero, "
        "and the average closing-line value is positive. Flat $1, fees on, last trade before the clock.",
        "",
        "| Idea | Bets | ROI | 90% range | CLV | Liquidity | Verdict |",
        "| --- | ---: | ---: | --- | ---: | --- | --- |",
    ]
    sentences = []
    real = []
    for key, title in order:
        row = rows[key]
        cell = _cell(row)
        lines_out.append(
            f"| {title} | {cell['bets']} | {cell['roi']} | {cell['range']} | {cell['clv']} | {cell['liquidity']} | {cell['verdict']} |"
        )
        sentences.append(one_sentence(RULES[key], row))
        if row["verdict"] == "real":
            real.append(title)
    lines_out.append("")
    for sentence in sentences:
        lines_out.append(sentence)
        lines_out.append("")
    if real:
        worth = real[0] if len(real) == 1 else " and ".join(real)
        lines_out.append(f"Worth a paper test: {worth}.")
    else:
        lines_out.append("Worth a paper test: none. No bet cleared both the 90% range and a positive closing line.")
    lines_out.append("")
    lines_out.append(
        f"Not scored, on purpose: Polymarket lists no +1.5. "
        f"Kalshi's first-period winner was listed on {period_games} of these games, and it is not one of the six. "
        "First-goal props and goalie changes were already studied. "
        "The home −1.5 fade and the goal alert stay on their own logs and were not touched."
    )
    lines_out.append("")
    text = "\n".join(lines_out)
    path = cache.REPO_ROOT / "studies" / "edge-hunt-pregame.md"
    path.write_text(text, encoding="utf-8")
    return text


def series_multiplier(series: str) -> float:
    fees = lines._series_fee(series)
    fee_type = fees.get("fee_type") or ""
    if not fee_type.startswith("quadratic"):
        raise RuntimeError(f"{series} fee is {fee_type or 'missing'}, so its bets stop.")
    return float(fees["fee_multiplier"])


def main() -> dict:
    print("Edge hunt. Rules are studies/edge-hunt-rules.md")
    games = load_games()
    bet_games = [game for game in games if game["season"] in BET_SEASONS]
    print(f"  {len(bet_games)} final regular-season games in 2025/26 and 2026/27")
    flags = situations(games)
    events = load_events()
    matched = match_events(games, events)
    print(f"  {len(matched)} matched to a Polymarket event")
    indexed = load_kalshi_index()
    plans = build_plans(games, matched, indexed, flags)
    period_games = sum(1 for plan in plans if plan["period_listed"])
    print(f"  {len(plans)} plans, {period_games} with both first-period team markets")
    poly_jobs, kalshi_jobs = collect_jobs(plans)
    _download(poly_jobs, "Polymarket prices")
    _download(kalshi_jobs, "Kalshi candles")
    multiplier = series_multiplier("KXNHLSPREAD")
    total_multiplier = series_multiplier("KXNHLTOTAL")
    if abs(multiplier - total_multiplier) > 1e-9:
        raise RuntimeError("Spread and total fees differ. The gap rule assumed one Kalshi schedule.")
    rows = score(plans, multiplier)
    cache.save_json("edgehunt/scored.json", rows, pretty=True)
    text = write_report(rows, period_games)
    print(text)
    return rows


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        sys.stderr.write(str(error) + "\n")
        sys.exit(1)
