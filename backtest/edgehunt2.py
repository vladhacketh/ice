"""Wave 2 pregame bets. The rules are studies/edge-hunt-wave2-rules.md.

That file was committed before any of these bets were scored. The
numbers below are those rules. Do not change them to fit a result.
"""

import math
import sys
import urllib.parse
from collections import defaultdict
from datetime import datetime

import cache
import constants
import download
import edgehunt
import features
import kalshi
import lines
import prepare
import timing

# Frozen in studies/edge-hunt-wave2-rules.md, from 2024/25 only.
REG_GOALS = 7707
REG_GAMES = 1312
PERIOD_GOALS = (2274, 2623, 2810)
POINT_POINTS = 21189
POINT_SKATER_GAMES = 47225
PRIOR_GAMES = 8
EDGE = 0.05
CLOCKS = (12, 6)
TOTAL_LINE = 1.5
TEAM_LINE = 3.5
SPREAD_LINE = 1.5
SEEDS = {
    "p1_winner": 8201,
    "p2_winner": 8202,
    "p1_total": 8203,
    "team_total": 8204,
    "points": 8205,
    "p1_spread": 8206,
}
RULES = {
    "p1_winner": "Buy the first-period side, home, away, or tie, where the win model disagrees with Kalshi by at least 5 cents.",
    "p2_winner": "The same bet on the second period, using that period's share of 2024/25 goals.",
    "p1_total": "Buy the first-period over 1.5 or the under, whichever the same model beats by at least 5 cents.",
    "team_total": "Buy the team over 3.5 or the under with the larger gap, when that gap is at least 5 cents.",
    "points": "Buy 1+ points on the dressed skater with the highest shrunk points rate, when the rate and the price differ by at least 5 cents.",
    "p1_spread": "Buy the first-period win-by-over-1.5 with the larger gap, when that gap is at least 5 cents.",
}
TITLES = {
    "p1_winner": "First-period winner vs the win model",
    "p2_winner": "Second-period winner vs the win model",
    "p1_total": "First-period over 1.5 vs the win model",
    "team_total": "Team total over 3.5 vs the win model",
    "points": "1+ points, highest shrunk rate",
    "p1_spread": "First-period −1.5 vs the win model",
}


def point_rate() -> float:
    """2024/25 points per dressed skater-game. Not fit on a later season."""
    return POINT_POINTS / POINT_SKATER_GAMES


def point_probability(points: int, games: int) -> float:
    """Chance of at least one point. Eight games of shrinkage, same length as anytime goals."""
    mean = (points + point_rate() * PRIOR_GAMES) / (games + PRIOR_GAMES)
    return 1.0 - math.exp(-mean)


def _masses(left: list[float], right: list[float]) -> tuple[float, float, float]:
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


def _game_win(lam_home: float, lam_away: float) -> float:
    """Regulation Poisson, with overtime treated as a coin flip."""
    home, _away, tie = _masses(lines._pmf(lam_home), lines._pmf(lam_away))
    return home + 0.5 * tie


def split_rates(home_win: float) -> tuple[float, float]:
    """Home and away regulation rates that match the model's game-win probability."""
    total = REG_GOALS / REG_GAMES
    low = 0.02
    high = 0.98
    for _step in range(48):
        share = (low + high) / 2.0
        if _game_win(share * total, (1.0 - share) * total) < home_win:
            low = share
        else:
            high = share
    share = (low + high) / 2.0
    return share * total, (1.0 - share) * total


def _period_share(period: int) -> float:
    return PERIOD_GOALS[period - 1] / REG_GOALS


def period_outcome(lam_home: float, lam_away: float, period: int) -> tuple[float, float, float]:
    """Home win, away win, and tie for one period. The share is the 2024/25 goal split."""
    share = _period_share(period)
    return _masses(lines._pmf(lam_home * share), lines._pmf(lam_away * share))


def period_over(lam_home: float, lam_away: float, period: int, line: float) -> float:
    """Chance the two teams combine for more goals than a .5 line in that period."""
    need = int(math.floor(line)) + 1
    share = _period_share(period)
    left = lines._pmf(lam_home * share)
    right = lines._pmf(lam_away * share)
    total = 0.0
    for scored, p_scored in enumerate(left):
        for allowed, p_allowed in enumerate(right):
            if scored + allowed >= need:
                total += p_scored * p_allowed
    return total


def period_cover(lam_for: float, lam_against: float, period: int) -> float:
    """Chance this team wins the period by 2 or more."""
    share = _period_share(period)
    return lines.cover_probability(lam_for * share, lam_against * share)


def choose_clock(fresh_counts: dict) -> int | None:
    """Earliest clock with at least 100 games. 12 hours, then 6. Never later."""
    for hours in CLOCKS:
        if fresh_counts.get(hours, 0) >= edgehunt.MIN_BETS:
            return hours
    return None


def feature_rows(games: list[dict]) -> list[dict]:
    """2025/26 and 2026/27 rows. 2026/27 keeps the running memory. It does not roll the season again."""
    ordered = sorted(games, key=lambda game: (game["date"], game["id"]))
    memory = features.Memory()
    rows = []
    index = 0
    wanted = {constants.TEST_SEASON, edgehunt.NEXT_SEASON}
    while index < len(ordered):
        day = []
        date = ordered[index]["date"]
        while index < len(ordered) and ordered[index]["date"] == date:
            day.append(ordered[index])
            index += 1
        season = day[0]["season"]
        if season == constants.TEST_SEASON and not memory.rolled:
            memory.roll_into_test_season()
        if season in wanted:
            for game in day:
                if game["home_score"] == game["away_score"]:
                    continue
                rows.append(memory.snapshot(game))
        for game in day:
            if game["home_score"] == game["away_score"]:
                continue
            memory.apply(game)
    if not memory.rolled:
        raise RuntimeError("The 2024/25 season never got turned into a prior.")
    return rows


def _event_key(market: dict) -> str:
    event = market.get("event") or ""
    if event:
        return event
    parts = (market.get("ticker") or "").split("-")
    return "-".join(parts[:2])


def load_series(series: str) -> dict:
    """Markets from the inventory pages, one row per ticker."""
    found = {}
    for kind in ("historical", "settled"):
        for page in range(400):
            blob = cache.load_json(f"edgehunt/inventory/{series}-{kind}-{page}.json")
            if not blob:
                break
            for market in blob.get("markets") or []:
                ticker = market.get("ticker") or ""
                if not ticker:
                    continue
                current = found.get(ticker)
                if current is None or (current.get("result") is None and market.get("result")):
                    found[ticker] = market
    by_event = defaultdict(list)
    for market in found.values():
        by_event[_event_key(market)].append(market)
    return by_event


def _floor_is(market: dict, line: float) -> bool:
    try:
        return abs(float(market.get("floor")) - line) < 0.01
    except (TypeError, ValueError):
        return False


def _one(matches: list[dict]):
    if len(matches) != 1:
        return None
    return matches[0]


def _side_market(markets: list[dict], code: str):
    hits = [market for market in markets if (market.get("ticker") or "").split("-")[-1] == code]
    return _one(hits)


def _exchange(market: dict):
    result = (market.get("result") or "").lower()
    if result == "yes":
        return True
    if result == "no":
        return False
    return None


def read_box(game: dict):
    """Period goals, the dressed skaters, and points. Shootout plays are ignored."""
    payload = cache.load_json(f"nhl/pbp/{game['id']}.json")
    if not payload:
        return None
    home_id = game["home_id"]
    away_id = game["away_id"]
    periods = {1: [0, 0], 2: [0, 0], 3: [0, 0]}
    points = defaultdict(int)
    roster = []
    for spot in payload.get("rosterSpots") or []:
        team_id = spot.get("teamId")
        if team_id == home_id:
            team = game["home_abbrev"]
        elif team_id == away_id:
            team = game["away_abbrev"]
        else:
            continue
        sweater = spot.get("sweaterNumber")
        try:
            sweater = int(sweater)
        except (TypeError, ValueError):
            sweater = None
        roster.append({
            "id": str(spot.get("playerId")),
            "team": team,
            "sweater": sweater,
            "pos": spot.get("positionCode") or "",
        })
    for play in payload.get("plays") or []:
        desc = play.get("periodDescriptor") or {}
        period_type = desc.get("periodType")
        if period_type not in ("REG", "OT"):
            continue
        if play.get("typeDescKey") != "goal":
            continue
        details = play.get("details") or {}
        owner = details.get("eventOwnerTeamId")
        if period_type == "REG":
            try:
                number = int(desc.get("number") or 0)
            except (TypeError, ValueError):
                number = 0
            if number in periods:
                if owner == home_id:
                    periods[number][0] += 1
                elif owner == away_id:
                    periods[number][1] += 1
        scorer = details.get("scoringPlayerId")
        if scorer:
            points[str(scorer)] += 1
        for key in ("assist1PlayerId", "assist2PlayerId"):
            assist = details.get(key)
            if assist:
                points[str(assist)] += 1
    return {"periods": periods, "roster": roster, "points": dict(points)}


def _puck(game: dict) -> int | None:
    try:
        return download._puck_ts(game, {"game_start": game.get("start") or ""})
    except (ValueError, TypeError):
        return None


def trades_to_points(trades: list[dict], puck: int) -> list:
    """One point per minute: the last trade's price, and the contracts in that minute."""
    buckets = {}
    for trade in trades or []:
        text = (trade.get("created_time") or "").replace("Z", "+00:00")
        try:
            when = int(datetime.fromisoformat(text).timestamp())
            price = float(trade.get("yes_price_dollars"))
            size = float(trade.get("count_fp") or 0)
        except (TypeError, ValueError):
            continue
        if when > puck or not 0 < price < 1:
            continue
        minute = when // 60
        slot = buckets.get(minute)
        if slot is None:
            buckets[minute] = [when, price, size]
            continue
        slot[2] += size
        if when >= slot[0]:
            slot[0] = when
            slot[1] = price
    points = [(slot[0], slot[1], slot[2]) for slot in buckets.values()]
    points.sort()
    return points


def read_points(ticker: str, puck: int) -> list:
    """Public trades when we have them. Candles only if the trade file is empty.

    Most 2026/27 period markets answer 404 on the candlestick route and
    still have trades. A missing candle file is not a missing fill.
    """
    payload = cache.load_json(f"edgehunt/trades/{ticker}.json")
    if payload and payload.get("trades"):
        return trades_to_points(payload["trades"], puck)
    return edgehunt.read_kalshi(ticker, puck)


def _all_fresh(tickers: list[str], puck: int, hours: int) -> bool:
    cutoff = edgehunt._clock(puck, hours)
    if not tickers:
        return False
    for ticker in tickers:
        if edgehunt._entry(read_points(ticker, puck), cutoff) is None:
            return False
    return True


def _pick(specs: list[dict], puck: int, hours: int):
    """The side with the largest gap of at least 5 cents. Settlement is not an input."""
    cutoff = edgehunt._clock(puck, hours)
    found = []
    for spec in specs:
        points = read_points(spec["ticker"], puck)
        entry = edgehunt._entry(points, cutoff)
        if entry is None:
            continue
        yes_price = entry[1]
        close = edgehunt._close(points, puck)
        for side, probability in (("yes", spec["prob"]), ("no", 1.0 - spec["prob"])):
            price = yes_price if side == "yes" else 1.0 - yes_price
            if price < edgehunt.PRICE_MIN or price > edgehunt.PRICE_MAX:
                continue
            gap = probability - price
            if gap < EDGE:
                continue
            found.append({
                "rank": spec["rank"] * 2 + (0 if side == "yes" else 1),
                "gap": gap,
                "side": side,
                "price": price,
                "entry": entry,
                "close": close,
                "yes_won": spec["yes_won"],
                "exchange": spec["exchange"],
                "firm_only": spec["firm_only"],
            })
    if not found:
        return None
    found.sort(key=lambda item: (-item["gap"], item["rank"]))
    return found[0]


def _take(bucket: dict, choice: dict, multiplier: float) -> None:
    if choice["firm_only"] and choice["exchange"] is None:
        bucket["dropped"] += 1
        return
    settled = edgehunt.settle(choice["exchange"], choice["yes_won"])
    if settled is None:
        bucket["dropped"] += 1
        return
    won = settled if choice["side"] == "yes" else not settled
    price = choice["price"]
    fee = kalshi.taker_fee_on_stake(price, multiplier)
    profit = edgehunt.net_profit(price, won, fee)
    if profit is None:
        return
    close = choice["close"]
    if choice["side"] == "yes":
        close_side = close
    else:
        close_side = None if close is None else (close[0], 1.0 - close[1], close[2])
    edgehunt._record(
        bucket,
        profit,
        edgehunt._clv(price, choice["entry"][0], close_side),
        choice["entry"][2],
        price,
    )


def _score_group(ready: list[dict], multiplier: float, seed: int) -> dict:
    """Pick the clock from fresh-trade counts, then score. Profit is not used to pick the clock."""
    fresh = {}
    # 1 hour is counted and not bet. The rule stops at 6.
    for hours in CLOCKS + (1,):
        fresh[hours] = sum(
            1 for game in ready if _all_fresh(game["tickers"], game["puck"], hours)
        )
    clock = choose_clock(fresh)
    bucket = edgehunt._empty()
    bucket["seen"] = len(ready)
    if clock is None:
        summary = edgehunt._finish(bucket, seed, "contracts in the entry minute")
        summary["clock"] = None
        summary["fresh"] = fresh
        return summary
    for game in ready:
        if not _all_fresh(game["tickers"], game["puck"], clock):
            bucket["stale"] += 1
            continue
        choice = _pick(game["specs"], game["puck"], clock)
        if choice is None:
            continue
        _take(bucket, choice, multiplier)
    summary = edgehunt._finish(bucket, seed, "contracts in the entry minute")
    summary["clock"] = clock
    summary["fresh"] = fresh
    return summary


def _winner_specs(markets: dict, lam_home: float, lam_away: float, period: int, box: dict, game: dict):
    home_p, away_p, tie_p = period_outcome(lam_home, lam_away, period)
    home_goals, away_goals = box["periods"][period]
    sides = (
        (0, "home", home_p, game["home_abbrev"], home_goals > away_goals),
        (1, "away", away_p, game["away_abbrev"], away_goals > home_goals),
        (2, "tie", tie_p, "TIE", home_goals == away_goals),
    )
    specs = []
    tickers = []
    for rank, _name, prob, code, yes_won in sides:
        market = _side_market(markets, kalshi.team_code(code) if code != "TIE" else "TIE")
        if market is None:
            return None
        tickers.append(market["ticker"])
        specs.append({
            "rank": rank,
            "prob": prob,
            "ticker": market["ticker"],
            "yes_won": yes_won,
            "exchange": _exchange(market),
            "firm_only": False,
        })
    return tickers, specs


def _listed_props(markets: list[dict], game: dict) -> list[dict]:
    codes = [kalshi.team_code(game["home_abbrev"]), kalshi.team_code(game["away_abbrev"])]
    listed = []
    for market in markets:
        if not _floor_is(market, 0.5):
            continue
        parts = (market.get("ticker") or "").split("-")
        if len(parts) < 4:
            continue
        parsed = lines._jersey(parts[-2], codes)
        if not parsed:
            continue
        listed.append({"market": market, "code": parsed[0], "sweater": parsed[1]})
    return listed


def build_ready(games: list[dict], probs: dict, boxes: dict, indexes: dict) -> dict:
    """One row per game the rule can consider. The price is not read here."""
    ready = {name: [] for name in SEEDS}
    played = defaultdict(int)
    scored = defaultdict(int)
    ordered = sorted(games, key=lambda game: (game["date"], game["id"]))
    index = 0
    while index < len(ordered):
        day = []
        date = ordered[index]["date"]
        while index < len(ordered) and ordered[index]["date"] == date:
            day.append(ordered[index])
            index += 1
        for game in day:
            if game["season"] not in edgehunt.BET_SEASONS:
                continue
            puck = _puck(game)
            box = boxes.get(game["id"])
            if puck is None or box is None:
                continue
            stamp = edgehunt.stamp_for(game)
            _add_model_bets(ready, game, puck, box, probs.get(game["id"]), stamp, indexes)
            _add_point_bet(ready, game, puck, box, stamp, indexes["KXNHLPTS"], played, scored)
        for game in day:
            box = boxes.get(game["id"])
            if box is None:
                continue
            for player in box["roster"]:
                if player["pos"] == "G":
                    continue
                played[player["id"]] += 1
                scored[player["id"]] += box["points"].get(player["id"], 0)
    return ready


def _add_model_bets(ready, game, puck, box, probability, stamp, indexes) -> None:
    if probability is None:
        return
    lam_home, lam_away = split_rates(probability)
    for name, series, period in (("p1_winner", "KXNHL1P", 1), ("p2_winner", "KXNHL2P", 2)):
        packed = _winner_specs(indexes[series].get(f"{series}-{stamp}") or [], lam_home, lam_away, period, box, game)
        if packed is None:
            continue
        tickers, specs = packed
        ready[name].append({"puck": puck, "tickers": tickers, "specs": specs})
    total_markets = [
        market for market in indexes["KXNHL1PTOTAL"].get(f"KXNHL1PTOTAL-{stamp}") or []
        if _floor_is(market, TOTAL_LINE)
    ]
    total = _one(total_markets)
    if total is not None:
        home_goals, away_goals = box["periods"][1]
        ready["p1_total"].append({
            "puck": puck,
            "tickers": [total["ticker"]],
            "specs": [{
                "rank": 0,
                "prob": period_over(lam_home, lam_away, 1, TOTAL_LINE),
                "ticker": total["ticker"],
                "yes_won": home_goals + away_goals >= int(TOTAL_LINE) + 1,
                "exchange": _exchange(total),
                "firm_only": False,
            }],
        })
    team_specs = []
    team_tickers = []
    for rank, abbrev, lam, goals in (
        (0, game["home_abbrev"], lam_home, game["home_score"]),
        (1, game["away_abbrev"], lam_away, game["away_score"]),
    ):
        matches = [
            market for market in indexes["KXNHLTEAMTOTAL"].get(f"KXNHLTEAMTOTAL-{stamp}") or []
            if _floor_is(market, TEAM_LINE) and edgehunt._team_suffix(market.get("ticker") or "", abbrev)
        ]
        market = _one(matches)
        if market is None or goals is None:
            team_specs = None
            break
        team_tickers.append(market["ticker"])
        team_specs.append({
            "rank": rank,
            "prob": lines.over_probability(lam, TEAM_LINE),
            "ticker": market["ticker"],
            "yes_won": goals >= int(TEAM_LINE) + 1,
            "exchange": _exchange(market),
            "firm_only": False,
        })
    if team_specs:
        ready["team_total"].append({"puck": puck, "tickers": team_tickers, "specs": team_specs})
    spread_specs = []
    spread_tickers = []
    home_goals, away_goals = box["periods"][1]
    for rank, abbrev, lam_for, lam_against, margin in (
        (0, game["home_abbrev"], lam_home, lam_away, home_goals - away_goals),
        (1, game["away_abbrev"], lam_away, lam_home, away_goals - home_goals),
    ):
        matches = [
            market for market in indexes["KXNHL1PSPREAD"].get(f"KXNHL1PSPREAD-{stamp}") or []
            if _floor_is(market, SPREAD_LINE) and edgehunt._team_suffix(market.get("ticker") or "", abbrev)
        ]
        market = _one(matches)
        if market is None:
            spread_specs = None
            break
        spread_tickers.append(market["ticker"])
        spread_specs.append({
            "rank": rank,
            "prob": period_cover(lam_for, lam_against, 1),
            "ticker": market["ticker"],
            "yes_won": margin >= 2,
            "exchange": _exchange(market),
            "firm_only": False,
        })
    if spread_specs:
        ready["p1_spread"].append({"puck": puck, "tickers": spread_tickers, "specs": spread_specs})


def _add_point_bet(ready, game, puck, box, stamp, by_event, played, scored) -> None:
    roster = {}
    ambiguous = set()
    for player in box["roster"]:
        if player["pos"] == "G" or player["sweater"] is None:
            continue
        key = (kalshi.team_code(player["team"]), player["sweater"])
        if key in roster:
            ambiguous.add(key)
        roster[key] = player["id"]
    best = None
    for listed in _listed_props(by_event.get(f"KXNHLPTS-{stamp}") or [], game):
        key = (listed["code"], listed["sweater"])
        if key in ambiguous:
            continue
        player_id = roster.get(key)
        if not player_id or played[player_id] < 1:
            continue
        probability = point_probability(scored[player_id], played[player_id])
        # Highest rate, then the smaller id. The price is not part of this.
        if best is None or probability > best[0] or (
            probability == best[0] and int(player_id) < int(best[2])
        ):
            best = (probability, listed["market"], player_id)
    if best is None:
        return
    probability, market, player_id = best
    ready["points"].append({
        "puck": puck,
        "tickers": [market["ticker"]],
        "specs": [{
            "rank": 0,
            "prob": probability,
            "ticker": market["ticker"],
            "yes_won": box["points"].get(player_id, 0) >= 1,
            "exchange": _exchange(market),
            "firm_only": True,
        }],
    })


def _trade_job(ticker: str):
    """Public trades for one market. Candles are empty for most of these series."""
    relative = f"edgehunt/trades/{ticker}.json"
    if cache.exists(relative):
        return None

    def run(name=ticker, path=relative):
        trades = []
        cursor = ""
        live = False
        for _page in range(40):
            base = f"{kalshi.BASE}/markets/trades" if live else f"{kalshi.BASE}/historical/trades"
            url = f"{base}?ticker={name}&limit=1000"
            if cursor:
                url += "&cursor=" + urllib.parse.quote(cursor)
            payload = kalshi._get(url)
            if payload is None and not live:
                live = True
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
            if not live and not trades:
                live = True
                cursor = ""
                continue
            break
        cache.save_json(path, {"trades": trades}, pretty=False)

    return run


def _trade_jobs(ready: dict) -> list:
    jobs = []
    seen = set()
    for games in ready.values():
        for game in games:
            for ticker in game["tickers"]:
                if ticker in seen:
                    continue
                seen.add(ticker)
                jobs.append(_trade_job(ticker))
    return jobs


def _jobs(ready: dict) -> list:
    jobs = []
    seen = set()
    for games in ready.values():
        for game in games:
            for ticker in game["tickers"]:
                if ticker in seen:
                    continue
                seen.add(ticker)
                jobs.append(edgehunt._kalshi_job(ticker, game["puck"]))
    return jobs


def _games(count: int) -> str:
    return f"{count} game" if count == 1 else f"{count} games"


def _sentence(name: str, row: dict) -> str:
    fresh = row.get("fresh") or {}
    clock = row.get("clock")
    later = (
        f" A 1-hour clock would have covered {_games(fresh.get(1, 0))}, and the rule does not use it."
    )
    if clock is None:
        where = (
            f"Fresh trades covered {_games(fresh.get(12, 0))} at 12 hours and "
            f"{_games(fresh.get(6, 0))} at 6 hours, so neither clock reached 100 games.{later}"
        )
    else:
        where = (
            f"Fresh trades covered {_games(fresh.get(12, 0))} at 12 hours and "
            f"{_games(fresh.get(6, 0))} at 6 hours, so the bet uses the {clock}-hour trade. "
            f"Of {row['seen']} listed games, {row['stale']} had no fresh trade at that clock"
            f" and {row['dropped']} were dropped because the exchange disagreed.{later}"
        )
    if row["verdict"] == "not enough data":
        scored = ""
        if row.get("roi") is not None and row.get("roi_low") is not None:
            scored = (
                f" On the bets it did make, ROI was {row['roi'] * 100:+.1f}% "
                f"with a 90% range of {row['roi_low'] * 100:+.1f}% to {row['roi_high'] * 100:+.1f}% "
                f"and closing-line value of {row['mean_clv'] * 100:+.1f} cents."
            )
        return (
            f"{RULES[name]} {where} It produced {row['bets']} bets, under the 100-bet line, "
            f"so there is not enough data.{scored}"
        )
    return (
        f"{RULES[name]} {where} That was {row['bets']} bets, {row['roi'] * 100:+.1f}% ROI, "
        f"a 90% range of {row['roi_low'] * 100:+.1f}% to {row['roi_high'] * 100:+.1f}%, "
        f"and closing-line value of {row['mean_clv'] * 100:+.1f} cents. "
        f"{edgehunt.liquidity_text(row)[0].upper()}{edgehunt.liquidity_text(row)[1:]}. "
        f"Verdict: {row['verdict']}."
    )


def append_report(rows: dict) -> str:
    """Add the wave 2 inventory and table. The wave 1 section stays."""
    path = cache.REPO_ROOT / "studies" / "edge-hunt-pregame.md"
    current = path.read_text(encoding="utf-8")
    marker = "## Wave 2"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n"
    order = list(TITLES)
    lines_out = [
        "",
        "## Wave 2",
        "",
        "Six more bets, scored once, under `studies/edge-hunt-wave2-rules.md`. "
        "That file was committed before these numbers were computed. "
        "The same fee, the same 5-to-95-cent band, and the same 1,000-draw bootstrap apply. "
        "The clock is 12 hours when at least 100 games have a fresh trade on every market the bet looks at, and 6 hours otherwise. "
        "The price is the public trade. The candlestick route is empty for most of these 2026/27 markets, so an empty candle is not treated as a missing fill.",
        "",
        "Kalshi is the book with the history. Period markets, period totals, period spreads, and team totals cover the 447 finished 2026/27 games from 30 September through 2 December 2026. "
        "Anytime goals and first-goalscorer markets cover 1,436 games from December 2025, and points markets cover 1,417. "
        "Median lifetime volume is about 1,252 contracts on a first-period winner, 1,882 on a first-period total, 429 on a team total, 39 on an anytime goal, 19 on a first goal, and 0 on a points contract because 34,540 of the 62,380 listed points markets never traded. "
        "There is no shots series. Goalie saves exist for 445 games, with a different line for each goalie. "
        "Cup, conference, division, playoff, and award markets are listed for 2026/27 and none of them have settled. "
        "Polymarket's NHL series is still moneyline, totals, and spreads only. It has no period market and no player prop.",
        "",
        "| Idea | Bets | ROI | 90% range | CLV | Liquidity | Verdict |",
        "| --- | ---: | ---: | --- | ---: | --- | --- |",
    ]
    for name in order:
        cell = edgehunt._cell(rows[name])
        lines_out.append(
            f"| {TITLES[name]} | {cell['bets']} | {cell['roi']} | {cell['range']} | {cell['clv']} | {cell['liquidity']} | {cell['verdict']} |"
        )
    lines_out.append("")
    for name in order:
        lines_out.append(_sentence(name, rows[name]))
        lines_out.append("")
    lines_out.append(
        "The first-period winner required a fresh trade on the home, the away, and the tie at the same clock. "
        "The tie is the thin market. Home and away together, ignoring the tie, were fresh on 6 games at 12 hours and 53 at 6 hours, still under 100. "
        "At 1 hour both teams were fresh on 198 games, and the rule does not move to that clock. "
        "The team total and the first-period spread have the same shape: one side is often priced "
        "(269 team-total games and 149 spread games at 6 hours) and both sides together are not (46 and 51)."
    )
    lines_out.append("")
    real = [TITLES[name] for name in order if rows[name]["verdict"] == "real"]
    if real:
        worth = real[0] if len(real) == 1 else " and ".join(real)
        lines_out.append(f"Worth a paper test from wave 2: {worth}.")
    else:
        lines_out.append(
            "Worth a paper test from wave 2: none. No new bet cleared both the 90% range and a positive closing line."
        )
    lines_out.append("")
    text = current + "\n".join(lines_out)
    path.write_text(text, encoding="utf-8")
    return text


def main() -> dict:
    print("Wave 2. Rules are studies/edge-hunt-wave2-rules.md")
    multipliers = {}
    for series in ("KXNHL1P", "KXNHL2P", "KXNHL1PTOTAL", "KXNHLTEAMTOTAL", "KXNHLPTS", "KXNHL1PSPREAD"):
        multipliers[series] = edgehunt.series_multiplier(series)
        print(f"  {series} fee multiplier {multipliers[series]}")
    games = edgehunt.load_games()
    print("Building the win model")
    parsed, _coefficients = prepare.build(games)
    rows = feature_rows(parsed)
    probs = timing.early_probabilities(rows)
    print(f"  {len(probs)} games with a usual-goalie probability")
    print("Reading play-by-play boxes")
    boxes = {}
    for game in games:
        box = read_box(game)
        if box is not None:
            boxes[game["id"]] = box
    print(f"  {len(boxes)} boxes")
    print("Loading Kalshi lists")
    indexes = {
        series: load_series(series)
        for series in ("KXNHL1P", "KXNHL2P", "KXNHL1PTOTAL", "KXNHLTEAMTOTAL", "KXNHLPTS", "KXNHL1PSPREAD")
    }
    ready = build_ready(games, probs, boxes, indexes)
    for name in SEEDS:
        print(f"  {name}: {len(ready[name])} games with the markets and a priceable number")
    edgehunt._download(_jobs(ready), "Kalshi candles")
    edgehunt._download(_trade_jobs(ready), "Kalshi trades")
    print("Choosing clocks from fresh-trade counts, then scoring")
    series_for = {
        "p1_winner": "KXNHL1P",
        "p2_winner": "KXNHL2P",
        "p1_total": "KXNHL1PTOTAL",
        "team_total": "KXNHLTEAMTOTAL",
        "points": "KXNHLPTS",
        "p1_spread": "KXNHL1PSPREAD",
    }
    scored = {}
    for name in SEEDS:
        summary = _score_group(ready[name], multipliers[series_for[name]], SEEDS[name])
        summary["rule"] = RULES[name]
        scored[name] = summary
        print(
            f"  {name}: clock {summary['clock']} fresh {summary['fresh']} "
            f"bets {summary['bets']} roi {summary['roi']} clv {summary['mean_clv']} {summary['verdict']}"
        )
    cache.save_json("edgehunt/wave2.json", scored, pretty=True)
    text = append_report(scored)
    print(text)
    return scored


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        sys.stderr.write(str(error) + "\n")
        sys.exit(1)
