"""Wave 3 bets. The rules are studies/edge-hunt-wave3-rules.md.

That file was committed before any of these bets were scored. The
numbers below are those rules. Do not change them to fit a result.
"""

import math
import sys
from collections import defaultdict
from datetime import datetime

import cache
import constants
import edgehunt
import edgehunt2
import features
import fetch
import kalshi
import lines
import live
import prepare
import timing

# Frozen in studies/edge-hunt-wave3-rules.md. Not fit on a price.
SAVE_SAVES = 64746
SAVE_STARTS = 2624
PRIOR_GAMES = 8
EDGE = 0.05
BID_GAP = 0.08
REST_SECONDS = 60
CLV_SECONDS = 300
MIN_DOLLARS = 50.0
MAKER_FEE = 0.0
CLOCK_HOURS = (1.0, 0.25)
TOTAL_LINE = 1.5
TEAM_LINE = 3.5
SEEDS = {
    "p1_winner_1h": 8301,
    "p1_winner_15m": 8302,
    "p1_total_1h": 8303,
    "p1_total_15m": 8304,
    "team_total_1h": 8305,
    "team_total_15m": 8306,
    "saves_1h": 8307,
    "saves_15m": 8308,
    "anytime_1h": 8309,
    "goal_winner": 8310,
    "goal_total": 8311,
    "goal_team": 8312,
    "pull_team": 8313,
}
RULES = {
    "p1_winner_1h": "Buy the first-period side the win model beats by at least 5 cents, at 1 hour, with the tie optional.",
    "p1_winner_15m": "The same first-period winner bet at 15 minutes.",
    "p1_total_1h": "Buy the first-period over 1.5 or the under at 1 hour, when the model is ahead by at least 5 cents.",
    "p1_total_15m": "The same first-period total at 15 minutes.",
    "team_total_1h": "Buy the team over 3.5 or the under with the larger gap at 1 hour, when that gap is at least 5 cents.",
    "team_total_15m": "The same team total at 15 minutes.",
    "saves_1h": "Buy the usual starter's closest save line at 1 hour, when the shrunk Poisson rate disagrees by at least 5 cents.",
    "saves_15m": "The same save bet at 15 minutes.",
    "anytime_1h": "Buy 1+ goals on the dressed skater with the highest shrunk goal rate, at 1 hour, when the gap is at least 5 cents.",
    "goal_winner": "After a regulation goal, rest a bid 8 cents under the remaining-time period-winner price for 60 seconds.",
    "goal_total": "After a regulation goal, rest the same bid on that period's over 1.5.",
    "goal_team": "After a regulation goal, rest the same bid on a team over 3.5.",
    "pull_team": "When a goalie is pulled in the third, rest the same bid on a team over 3.5 using the empty-net rates.",
}
TITLES = {
    "p1_winner_1h": "First-period winner, 1 hour",
    "p1_winner_15m": "First-period winner, 15 minutes",
    "p1_total_1h": "First-period over 1.5, 1 hour",
    "p1_total_15m": "First-period over 1.5, 15 minutes",
    "team_total_1h": "Team total over 3.5, 1 hour",
    "team_total_15m": "Team total over 3.5, 15 minutes",
    "saves_1h": "Goalie saves, 1 hour",
    "saves_15m": "Goalie saves, 15 minutes",
    "anytime_1h": "Anytime goal, 1 hour",
    "goal_winner": "Period winner after a goal",
    "goal_total": "Period total after a goal",
    "goal_team": "Team total after a goal",
    "pull_team": "Team total when a goalie is pulled",
}
PAIRS = (
    ("p1_winner_1h", "p1_winner_15m"),
    ("p1_total_1h", "p1_total_15m"),
    ("team_total_1h", "team_total_15m"),
    ("saves_1h", "saves_15m"),
)


def save_rate() -> float:
    """2024/25 saves per start. Not fit on a later season."""
    return SAVE_SAVES / SAVE_STARTS


def shrunk_saves(saves: int, starts: int) -> float:
    """Saves per start, pulled toward the 2024/25 rate by eight games."""
    return (saves + save_rate() * PRIOR_GAMES) / (starts + PRIOR_GAMES)


def saves_over(mean: float, floor: float) -> float:
    """Chance of more saves than a .5 strike. The mean is not floored."""
    need = int(math.floor(floor)) + 1
    probs = live.poisson_pmf(mean, cap=80)
    if need <= 0:
        return 1.0
    if need >= len(probs):
        return 0.0
    return sum(probs[need:])


def closest_market(markets: list[dict], mean: float):
    """Listed strike closest to the mean. A tie takes the lower strike."""
    best = None
    for market in markets:
        try:
            floor = float(market.get("floor"))
        except (TypeError, ValueError):
            continue
        distance = abs(mean - floor)
        if best is None or distance < best[0] - 1e-9 or (
            abs(distance - best[0]) <= 1e-9 and floor < best[1]
        ):
            best = (distance, floor, market)
    if best is None:
        return None
    return best[2]


def _add(left: list[float], right: list[float], home_goals: int, away_goals: int):
    home = away = tie = over = 0.0
    for scored, p_scored in enumerate(left):
        for allowed, p_allowed in enumerate(right):
            weight = p_scored * p_allowed
            if home_goals + scored > away_goals + allowed:
                home += weight
            elif home_goals + scored < away_goals + allowed:
                away += weight
            else:
                tie += weight
            if home_goals + away_goals + scored + allowed >= 2:
                over += weight
    return home, away, tie, over


def period_state(lam_home: float, lam_away: float, period: int, elapsed: int, home_goals: int, away_goals: int):
    """Home, away, tie, and over 1.5 for the rest of this period.

    Goals already on the board are included. The mean may be zero.
    """
    left = max(0.0, 20.0 - elapsed / 60.0)
    share = edgehunt2._period_share(period)
    rem_home = lam_home * share * (left / 20.0)
    rem_away = lam_away * share * (left / 20.0)
    return _add(
        live.poisson_pmf(rem_home, cap=12),
        live.poisson_pmf(rem_away, cap=12),
        home_goals,
        away_goals,
    )


def team_over(already: int, mean: float, line: float = TEAM_LINE) -> float:
    """Chance a team finishes regulation with more goals than a .5 line.

    Goals already scored are included. Overtime is not.
    """
    need = int(math.floor(line)) + 1
    if already >= need:
        return 1.0
    probs = live.poisson_pmf(mean, cap=16)
    return sum(probs[max(0, need - already):])


def pull_mean(lam: float, minutes: float, multiplier: float) -> float:
    """Empty-net stretch, then the base rate, as one Poisson mean."""
    pull = min(2.0, max(0.0, minutes))
    rest = max(0.0, minutes) - pull
    per_minute = lam / 60.0
    return per_minute * pull * multiplier + per_minute * rest


def resting_fill(trades: list, start: int, end: int, bid: float, side: str):
    """Fill only when later trades at or below the bid add up to $50.

    The fill price is the bid. A better print is not taken.
    """
    if bid < edgehunt.PRICE_MIN or bid > edgehunt.PRICE_MAX:
        return None
    dollars = 0.0
    contracts = 0.0
    for when, yes_price, count in trades:
        if when <= start or when > end:
            continue
        side_price = yes_price if side == "yes" else 1.0 - yes_price
        if side_price > bid + 1e-9 or side_price <= 0 or count <= 0:
            continue
        dollars += count * side_price
        contracts += count
        if dollars + 1e-9 >= MIN_DOLLARS:
            return {"stamp": when, "dollars": dollars, "contracts": contracts, "price": bid}
    return None


def _side_close(trades: list, fill_stamp: int, clv_end: int, side: str):
    chosen = None
    for when, yes_price, count in trades:
        if when <= fill_stamp or when > clv_end:
            continue
        price = yes_price if side == "yes" else 1.0 - yes_price
        if not 0 < price < 1:
            continue
        chosen = (when, price, count)
    return chosen


def _is_pull(code: str | None) -> bool:
    if not code or len(code) != 4 or not code.isdigit():
        return False
    home_goalie = int(code[0])
    home_skaters = int(code[1])
    away_skaters = int(code[2])
    away_goalie = int(code[3])
    if home_goalie == 0 and away_goalie == 1 and home_skaters >= 5:
        return True
    if away_goalie == 0 and home_goalie == 1 and away_skaters >= 5:
        return True
    return False


def _goalie_lines(payload: dict, game: dict) -> dict:
    """Saves by goalie, and the goalie who faced each team's first shot."""
    home_id = game["home_id"]
    away_id = game["away_id"]
    faced = defaultdict(lambda: [0, 0])
    starter = {}
    for play in (payload or {}).get("plays") or []:
        desc = play.get("periodDescriptor") or {}
        if desc.get("periodType") not in ("REG", "OT"):
            continue
        event = play.get("typeDescKey")
        if event not in ("shot-on-goal", "goal"):
            continue
        details = play.get("details") or {}
        goalie = details.get("goalieInNetId")
        owner = details.get("eventOwnerTeamId")
        if not goalie or owner not in (home_id, away_id):
            continue
        side = "home" if owner == home_id else "away"
        goalie = str(goalie)
        if side not in starter:
            starter[side] = goalie
        faced[goalie][0] += 1
        if event == "goal":
            faced[goalie][1] += 1
    saves = {goalie: shots - goals for goalie, (shots, goals) in faced.items()}
    # starter is keyed by the shooting side, so the goalie belongs to the other team.
    by_team = {}
    if "away" in starter:
        by_team["home"] = starter["away"]
    if "home" in starter:
        by_team["away"] = starter["home"]
    return {"saves": saves, "starter": by_team}


def _player_goals(payload: dict) -> dict:
    goals = defaultdict(int)
    for play in (payload or {}).get("plays") or []:
        desc = play.get("periodDescriptor") or {}
        if desc.get("periodType") not in ("REG", "OT"):
            continue
        if play.get("typeDescKey") != "goal":
            continue
        scorer = (play.get("details") or {}).get("scoringPlayerId")
        if scorer:
            goals[str(scorer)] += 1
    return dict(goals)


def _regulation_goals(box: dict) -> tuple[int, int]:
    home = away = 0
    for period in (1, 2, 3):
        scored = box["periods"][period]
        home += scored[0]
        away += scored[1]
    return home, away


def check_save_prior(games: list[dict]) -> None:
    """The frozen 2024/25 count has to come back out of the same definition."""
    saves = 0
    starts = 0
    for game in games:
        if game["season"] != constants.PRIOR_SEASON:
            continue
        payload = cache.load_json(f"nhl/pbp/{game['id']}.json")
        lines_out = _goalie_lines(payload, game)
        for goalie in lines_out["starter"].values():
            starts += 1
            saves += lines_out["saves"].get(goalie, 0)
    if saves != SAVE_SAVES or starts != SAVE_STARTS:
        raise RuntimeError(
            f"2024/25 starter saves are {saves} in {starts} starts, not the frozen {SAVE_SAVES} in {SAVE_STARTS}."
        )


def _walk_history(games: list[dict]) -> tuple[dict, dict]:
    """Usual starter and save history, both updated only after the day is bet."""
    ordered = sorted(games, key=lambda game: (game["date"], game["id"]))
    memory = features.Memory()
    starters = {}
    book = {"saves": defaultdict(int), "starts": defaultdict(int)}
    known = {}
    index = 0
    while index < len(ordered):
        day = []
        date = ordered[index]["date"]
        while index < len(ordered) and ordered[index]["date"] == date:
            day.append(ordered[index])
            index += 1
        season = day[0]["season"]
        if season == constants.TEST_SEASON and not memory.rolled:
            memory.roll_into_test_season()
        for game in day:
            starters[game["id"]] = {
                "home": memory._expected_starter(game["home_abbrev"]),
                "away": memory._expected_starter(game["away_abbrev"]),
            }
            known[game["id"]] = {
                goalie: (book["saves"][goalie], book["starts"][goalie])
                for goalie in (
                    starters[game["id"]]["home"],
                    starters[game["id"]]["away"],
                )
                if goalie
            }
        for game in day:
            payload = cache.load_json(f"nhl/pbp/{game['id']}.json")
            counted = _goalie_lines(payload, game)
            for goalie in counted["starter"].values():
                book["starts"][goalie] += 1
                book["saves"][goalie] += counted["saves"].get(goalie, 0)
            if game["home_score"] == game["away_score"]:
                continue
            memory.apply(game)
    if not memory.rolled:
        raise RuntimeError("The 2024/25 season never got turned into a prior.")
    return starters, known


def _save_markets(markets: list[dict], game: dict, goalie_id: str, roster: list[dict]) -> list[dict]:
    sweater = None
    for player in roster:
        if player["id"] == str(goalie_id) and player["team"] == game["team"]:
            sweater = player["sweater"]
    if sweater is None:
        return []
    codes = [kalshi.team_code(game["abbrev"])]
    found = []
    for market in markets:
        parts = (market.get("ticker") or "").split("-")
        if len(parts) < 4:
            continue
        parsed = lines._jersey(parts[-2], codes)
        if parsed and parsed[1] == sweater:
            found.append(market)
    return found


def _spec(rank: int, prob: float, market: dict, yes_won: bool, firm_only: bool) -> dict:
    return {
        "rank": rank,
        "prob": prob,
        "ticker": market["ticker"],
        "yes_won": yes_won,
        "exchange": edgehunt2._exchange(market),
        "firm_only": firm_only,
    }


def _winner_ready(markets: dict, lam_home: float, lam_away: float, box: dict, game: dict, puck: int):
    home_p, away_p, tie_p = edgehunt2.period_outcome(lam_home, lam_away, 1)
    home_goals, away_goals = box["periods"][1]
    rows = (
        (0, home_p, game["home_abbrev"], home_goals > away_goals, True),
        (1, away_p, game["away_abbrev"], away_goals > home_goals, True),
        (2, tie_p, "TIE", home_goals == away_goals, False),
    )
    specs = []
    required = []
    for rank, prob, code, yes_won, must in rows:
        side = "TIE" if code == "TIE" else kalshi.team_code(code)
        market = edgehunt2._side_market(markets, side)
        if market is None:
            if must:
                return None
            continue
        if must:
            required.append(market["ticker"])
        specs.append(_spec(rank, prob, market, yes_won, False))
    if len(required) != 2:
        return None
    return {"puck": puck, "tickers": required, "specs": specs, "need": "all"}


def _one_ready(market: dict, prob: float, yes_won: bool, puck: int, firm_only: bool):
    return {
        "puck": puck,
        "tickers": [market["ticker"]],
        "specs": [_spec(0, prob, market, yes_won, firm_only)],
        "need": "all",
    }


def build_pregame(games, probs, boxes, indexes, starters, save_history) -> dict:
    """Rows the rules can consider. The price is not read here."""
    ready = {
        "p1_winner": [],
        "p1_total": [],
        "team_total": [],
        "saves": [],
        "anytime": [],
    }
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
            puck = edgehunt2._puck(game)
            box = boxes.get(game["id"])
            if puck is None or box is None:
                continue
            stamp = edgehunt.stamp_for(game)
            _add_pregame(ready, game, puck, box, probs.get(game["id"]), stamp, indexes, starters, save_history)
            _add_anytime(ready, game, puck, box, stamp, indexes["KXNHLGOAL"], played, scored)
        for game in day:
            box = boxes.get(game["id"])
            if box is None:
                continue
            goals = _player_goals(cache.load_json(f"nhl/pbp/{game['id']}.json"))
            for player in box["roster"]:
                if player["pos"] == "G":
                    continue
                played[player["id"]] += 1
                scored[player["id"]] += goals.get(player["id"], 0)
    return ready


def _add_pregame(ready, game, puck, box, probability, stamp, indexes, starters, save_history) -> None:
    if probability is None:
        return
    lam_home, lam_away = edgehunt2.split_rates(probability)
    winner = _winner_ready(indexes["KXNHL1P"].get(f"KXNHL1P-{stamp}") or [], lam_home, lam_away, box, game, puck)
    if winner is not None:
        ready["p1_winner"].append(winner)
    totals = [
        market for market in indexes["KXNHL1PTOTAL"].get(f"KXNHL1PTOTAL-{stamp}") or []
        if edgehunt2._floor_is(market, TOTAL_LINE)
    ]
    total = edgehunt2._one(totals)
    if total is not None:
        home_goals, away_goals = box["periods"][1]
        ready["p1_total"].append(
            _one_ready(
                total,
                edgehunt2.period_over(lam_home, lam_away, 1, TOTAL_LINE),
                home_goals + away_goals >= 2,
                puck,
                False,
            )
        )
    team_specs = []
    team_tickers = []
    for rank, abbrev, lam, goals in (
        (0, game["home_abbrev"], lam_home, game["home_score"]),
        (1, game["away_abbrev"], lam_away, game["away_score"]),
    ):
        matches = [
            market for market in indexes["KXNHLTEAMTOTAL"].get(f"KXNHLTEAMTOTAL-{stamp}") or []
            if edgehunt2._floor_is(market, TEAM_LINE) and edgehunt._team_suffix(market.get("ticker") or "", abbrev)
        ]
        market = edgehunt2._one(matches)
        if market is None or goals is None:
            team_specs = None
            break
        team_tickers.append(market["ticker"])
        team_specs.append(_spec(rank, lines.over_probability(lam, TEAM_LINE), market, goals >= 4, False))
    if team_specs:
        ready["team_total"].append({"puck": puck, "tickers": team_tickers, "specs": team_specs, "need": "all"})
    _add_saves(ready, game, puck, box, stamp, indexes["KXNHLSAVE"], starters.get(game["id"]) or {}, save_history.get(game["id"]) or {})


def _add_saves(ready, game, puck, box, stamp, by_event, starter_ids, history) -> None:
    markets = by_event.get(f"KXNHLSAVE-{stamp}") or []
    specs = []
    tonight = _goalie_lines(cache.load_json(f"nhl/pbp/{game['id']}.json"), game)
    for rank, side, abbrev in ((0, "home", game["home_abbrev"]), (1, "away", game["away_abbrev"])):
        goalie = starter_ids.get(side)
        if not goalie or goalie not in history:
            continue
        saves, starts = history[goalie]
        mean = shrunk_saves(saves, starts)
        roster = [{"id": player["id"], "team": abbrev, "sweater": player["sweater"]} for player in box["roster"]]
        listed = _save_markets(
            markets,
            {"team": abbrev, "abbrev": abbrev},
            goalie,
            roster,
        )
        market = closest_market(listed, mean)
        if market is None:
            continue
        try:
            floor = float(market.get("floor"))
        except (TypeError, ValueError):
            continue
        made = tonight["saves"].get(str(goalie), 0)
        specs.append(_spec(rank, saves_over(mean, floor), market, made > floor, True))
    if specs:
        ready["saves"].append({
            "puck": puck,
            "tickers": [spec["ticker"] for spec in specs],
            "specs": specs,
            "need": "any",
        })


def _add_anytime(ready, game, puck, box, stamp, by_event, played, scored) -> None:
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
    seen = set()
    for listed in edgehunt2._listed_props(by_event.get(f"KXNHLGOAL-{stamp}") or [], game):
        key = (listed["code"], listed["sweater"])
        if key in ambiguous:
            continue
        player_id = roster.get(key)
        if not player_id or played[player_id] < 1 or player_id in seen:
            continue
        seen.add(player_id)
        probability = lines._prop_probability(scored[player_id], played[player_id])
        if best is None or probability > best[0] or (
            probability == best[0] and int(player_id) < int(best[2])
        ):
            best = (probability, listed["market"], player_id)
    if best is None:
        return
    probability, market, player_id = best
    goals = _player_goals(cache.load_json(f"nhl/pbp/{game['id']}.json"))
    ready["anytime"].append(
        _one_ready(market, probability, goals.get(player_id, 0) >= 1, puck, True)
    )


def _fresh(ticker: str, puck: int, hours: float) -> bool:
    cutoff = edgehunt._clock(puck, hours)
    return edgehunt._entry(edgehunt2.read_points(ticker, puck), cutoff) is not None


def score_clock(games: list[dict], hours: float, seed: int, multiplier: float) -> dict:
    """Score one frozen clock. The clock is not chosen from the results."""
    bucket = edgehunt._empty()
    bucket["seen"] = len(games)
    for game in games:
        if game["need"] == "all":
            fresh = all(_fresh(ticker, game["puck"], hours) for ticker in game["tickers"])
        else:
            fresh = any(_fresh(spec["ticker"], game["puck"], hours) for spec in game["specs"])
        if not fresh:
            bucket["stale"] += 1
            continue
        choice = edgehunt2._pick(game["specs"], game["puck"], hours)
        if choice is None:
            continue
        edgehunt2._take(bucket, choice, multiplier)
    summary = edgehunt._finish(bucket, seed, "contracts in the entry minute")
    summary["clock"] = hours
    return summary


def _load_trades(ticker: str) -> list:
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
        rows.append((when, price, count))
    rows.sort()
    return rows


def _best_fill(specs: list[dict], start: int, end: int, clv_end: int, cache_trades: dict):
    found = []
    for spec in specs:
        trades = cache_trades.setdefault(spec["ticker"], _load_trades(spec["ticker"]))
        for side, probability, extra in (
            ("yes", spec["prob"], 0),
            ("no", 1.0 - spec["prob"], 1),
        ):
            bid = probability - BID_GAP
            hit = resting_fill(trades, start, end, bid, side)
            if hit is None:
                continue
            found.append({
                "stamp": hit["stamp"],
                "rank": spec["rank"] * 2 + extra,
                "side": side,
                "price": hit["price"],
                "contracts": hit["contracts"],
                "dollars": hit["dollars"],
                "yes_won": spec["yes_won"],
                "exchange": spec["exchange"],
                "firm_only": spec["firm_only"],
                "close": _side_close(trades, hit["stamp"], clv_end, side),
            })
    if not found:
        return None
    found.sort(key=lambda item: (item["stamp"], item["rank"]))
    return found[0]


def _take_resting(bucket: dict, choice: dict) -> None:
    if choice["firm_only"] and choice["exchange"] is None:
        bucket["dropped"] += 1
        return
    settled = edgehunt.settle(choice["exchange"], choice["yes_won"])
    if settled is None:
        bucket["dropped"] += 1
        return
    won = settled if choice["side"] == "yes" else not settled
    profit = edgehunt.net_profit(choice["price"], won, MAKER_FEE)
    if profit is None:
        return
    edgehunt._record(
        bucket,
        profit,
        edgehunt._clv(choice["price"], choice["stamp"], choice["close"]),
        choice["dollars"],
        choice["price"],
    )


def _clock_label(hours: float) -> str:
    if abs(hours - 1.0) < 1e-9:
        return "1 hour"
    if abs(hours - 0.25) < 1e-9:
        return "15 minutes"
    return f"{hours:g} hours"


def _sentence(name: str, row: dict) -> str:
    if name in ("goal_winner", "goal_total", "goal_team", "pull_team"):
        where = (
            f"Of {row['seen']} chances, {row['stale']} never got a $50 print at or below the bid"
            f" and {row['dropped']} were dropped because the exchange disagreed."
        )
    else:
        where = (
            f"The clock is {_clock_label(row['clock'])}. "
            f"Of {row['seen']} listed games, {row['stale']} had no fresh trade"
            f" and {row['dropped']} were dropped because the exchange disagreed."
        )
    numbers = ""
    if row.get("roi") is not None and row.get("roi_low") is not None:
        numbers = (
            f" ROI was {row['roi'] * 100:+.1f}%, the 90% range was "
            f"{row['roi_low'] * 100:+.1f}% to {row['roi_high'] * 100:+.1f}%, "
            f"and closing-line value was {row['mean_clv'] * 100:+.1f} cents."
        )
    liquidity = edgehunt.liquidity_text(row)
    if row["verdict"] == "not enough data":
        return (
            f"{RULES[name]} {where} It produced {row['bets']} bets, under the 100-bet line, "
            f"so there is not enough data.{numbers} {liquidity[0].upper()}{liquidity[1:]}."
        )
    return (
        f"{RULES[name]} {where} That was {row['bets']} bets.{numbers} "
        f"{liquidity[0].upper()}{liquidity[1:]}. Verdict: {row['verdict']}."
    )


def append_report(rows: dict) -> str:
    """Add the wave 3 table. Wave 1 and wave 2 stay as they were written."""
    path = cache.REPO_ROOT / "studies" / "edge-hunt-pregame.md"
    current = path.read_text(encoding="utf-8")
    marker = "## Wave 3"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n"
    order = list(TITLES)
    lines_out = [
        "",
        "## Wave 3",
        "",
        "Thirteen bets, scored once, under `studies/edge-hunt-wave3-rules.md`. "
        "That file was committed before these numbers were computed. "
        "The 1-hour and 15-minute clocks are fixed. They are not a fallback from the 12-hour and 6-hour bets already scored. "
        "A pregame bet still takes the last trade and pays the taker fee. "
        "An in-game bet rests a bid 8 cents under the model for 60 seconds, fills only when later trades at or below that bid add up to $50, and pays no maker fee. "
        "The Poisson rates are the wave 2 split. After a goal they shrink with the time left. A pulled goalie uses the published 1.6 and 3.0 empty-net rates for two minutes.",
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
    live_row = rows["goal_winner"]
    if live_row.get("skipped") or live_row.get("mismatched"):
        lines_out.append(
            f"In-game clocks: {live_row.get('skipped', 0)} games had no ESPN wall clock and "
            f"{live_row.get('mismatched', 0)} did not match the NHL score, so those games were not bet."
        )
        lines_out.append("")
    real = [TITLES[name] for name in order if rows[name]["verdict"] == "real"]
    if real:
        worth = real[0] if len(real) == 1 else " and ".join(real)
        lines_out.append(f"Worth adding to the nightly paper test: {worth}.")
    else:
        lines_out.append(
            "Worth adding to the nightly paper test: none. No bet cleared both the 90% range and a positive closing line."
        )
    lines_out.append("")
    text = current + "\n".join(lines_out)
    path.write_text(text, encoding="utf-8")
    return text


def download_espn(games: list[dict]) -> dict:
    """ESPN ids for 2026/27 games, joined on the date and the two teams."""
    dates = sorted({game["date"] for game in games})
    jobs = []
    for day in dates:
        relative = f"espn/scoreboard/{day}.json"

        def run(day=day, path=relative):
            if cache.load_json(path) is not None:
                return
            payload = fetch.fetch_json(
                "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard?dates=" + day.replace("-", ""),
                "ESPN",
            )
            cache.save_json(path, payload, pretty=False)

        jobs.append(run)
    edgehunt._download(jobs, "ESPN scoreboards")
    by_teams = {}
    for day in dates:
        board = cache.load_json(f"espn/scoreboard/{day}.json") or {}
        for event in board.get("events") or []:
            competition = (event.get("competitions") or [{}])[0]
            away = home = None
            for competitor in competition.get("competitors") or []:
                abbrev = live._canon((competitor.get("team") or {}).get("abbreviation") or "")
                if competitor.get("homeAway") == "home":
                    home = abbrev
                else:
                    away = abbrev
            if away and home:
                by_teams[(day, away, home)] = str(event["id"])
    ids = {}
    summary_jobs = []
    for game in games:
        espn_id = by_teams.get((game["date"], game["away_abbrev"], game["home_abbrev"]))
        if not espn_id:
            continue
        ids[game["id"]] = espn_id
        relative = f"espn/summary/{espn_id}.json"

        def run(espn_id=espn_id, path=relative):
            if cache.load_json(path) is not None:
                return
            payload = fetch.fetch_json(
                "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/summary?event=" + espn_id,
                "ESPN",
            )
            cache.save_json(path, payload, pretty=False)

        summary_jobs.append(run)
    edgehunt._download(summary_jobs, "ESPN summaries")
    return ids


def _espn_state(summary: dict, pbp: dict):
    plays = summary.get("plays") or []
    if not plays or not summary.get("wallclockAvailable", True):
        return None
    timeline = live._timeline((pbp or {}).get("plays"))
    start_score = {1: (0, 0), 2: None, 3: None}
    ends = {}
    last_score = (0, 0)
    rows = []
    for play in plays:
        period = int((play.get("period") or {}).get("number") or 0)
        elapsed = live.elapsed_seconds((play.get("clock") or {}).get("displayValue") or "")
        kind = (play.get("type") or {}).get("text") or ""
        if period < 1 or period > 3 or elapsed is None or not play.get("wallclock"):
            continue
        try:
            stamp = live._unix(play["wallclock"])
        except (TypeError, ValueError):
            continue
        score = None
        if "homeScore" in play and "awayScore" in play:
            score = (int(play.get("homeScore") or 0), int(play.get("awayScore") or 0))
            last_score = score
        if kind == "Period Start" and score is not None:
            start_score[period] = score
        if start_score.get(period) is None and elapsed == 0 and score is not None and not play.get("scoringPlay"):
            start_score[period] = score
        if kind == "Period End":
            ends[period] = stamp
            if period < 3:
                start_score[period + 1] = score if score is not None else last_score
        rows.append({
            "period": period,
            "elapsed": elapsed,
            "stamp": stamp,
            "score": score,
            "kind": kind,
            "scoring": bool(play.get("scoringPlay")),
        })
    goals = []
    for row in rows:
        if not row["scoring"] or row["score"] is None:
            continue
        base = start_score.get(row["period"])
        if base is None:
            continue
        goals.append({
            "period": row["period"],
            "elapsed": row["elapsed"],
            "stamp": row["stamp"],
            "home": row["score"][0],
            "away": row["score"][1],
            "p_home": row["score"][0] - base[0],
            "p_away": row["score"][1] - base[1],
        })
    goals.sort(key=lambda item: item["stamp"])
    pull = None
    previous = False
    running = (0, 0)
    for row in rows:
        if row["score"] is not None:
            running = row["score"]
        if row["period"] != 3:
            continue
        code, _side = live._at_clock(timeline.get(3) or [], row["elapsed"])
        pulled = _is_pull(code)
        if pulled and not previous and pull is None:
            minutes = live.minutes_left(3, row["elapsed"], "REG")
            pull = {
                "stamp": row["stamp"],
                "elapsed": row["elapsed"],
                "home": running[0],
                "away": running[1],
                "code": code,
                "minutes": minutes,
            }
        previous = pulled
    return {"goals": goals, "pull": pull, "ends": ends}


def _market_table(indexes: dict, stamp: str) -> dict:
    table = {}
    for period, series in ((1, "KXNHL1P"), (2, "KXNHL2P"), (3, "KXNHL3P")):
        table[("winner", period)] = indexes[series].get(f"{series}-{stamp}") or []
    for period, series in ((1, "KXNHL1PTOTAL"), (2, "KXNHL2PTOTAL"), (3, "KXNHL3PTOTAL")):
        table[("total", period)] = [
            market for market in indexes[series].get(f"{series}-{stamp}") or []
            if edgehunt2._floor_is(market, TOTAL_LINE)
        ]
    table["team"] = indexes["KXNHLTEAMTOTAL"].get(f"KXNHLTEAMTOTAL-{stamp}") or []
    return table


def _winner_specs(markets: list[dict], probs: tuple, box: dict, period: int) -> list[dict]:
    home_goals, away_goals = box["periods"][period]
    rows = (
        (0, probs[0], kalshi.team_code(box["home"]), home_goals > away_goals),
        (1, probs[1], kalshi.team_code(box["away"]), away_goals > home_goals),
        (2, probs[2], "TIE", home_goals == away_goals),
    )
    specs = []
    for rank, prob, code, yes_won in rows:
        market = edgehunt2._side_market(markets, code)
        if market is None:
            continue
        specs.append(_spec(rank, prob, market, yes_won, False))
    return specs


def _team_specs(markets: list[dict], game: dict, home_prob: float, away_prob: float) -> list[dict]:
    specs = []
    for rank, abbrev, prob, goals in (
        (0, game["home_abbrev"], home_prob, game["home_score"]),
        (1, game["away_abbrev"], away_prob, game["away_score"]),
    ):
        matches = [
            market for market in markets
            if edgehunt2._floor_is(market, TEAM_LINE) and edgehunt._team_suffix(market.get("ticker") or "", abbrev)
        ]
        market = edgehunt2._one(matches)
        if market is None or goals is None:
            continue
        specs.append(_spec(rank, prob, market, goals >= 4, False))
    return specs


def _next_stamp(goals: list[dict], index: int):
    if index + 1 < len(goals):
        return goals[index + 1]["stamp"]
    return None


def score_live(games, probs, boxes, indexes, espn_ids) -> dict:
    buckets = {name: edgehunt._empty() for name in ("goal_winner", "goal_total", "goal_team", "pull_team")}
    trades = {}
    skipped = 0
    mismatched = 0
    for game in games:
        if game["season"] != edgehunt.NEXT_SEASON:
            continue
        probability = probs.get(game["id"])
        box = boxes.get(game["id"])
        espn_id = espn_ids.get(game["id"])
        if probability is None or box is None or not espn_id:
            skipped += 1
            continue
        summary = cache.load_json(f"espn/summary/{espn_id}.json")
        payload = cache.load_json(f"nhl/pbp/{game['id']}.json")
        if not summary:
            skipped += 1
            continue
        state = _espn_state(summary, payload)
        if state is None:
            skipped += 1
            continue
        nhl_home, nhl_away = _regulation_goals(box)
        espn_goals = len(state["goals"])
        last = state["goals"][-1] if state["goals"] else {"home": 0, "away": 0}
        bad_period = any(goal["p_home"] < 0 or goal["p_away"] < 0 for goal in state["goals"])
        if bad_period or espn_goals != nhl_home + nhl_away or last["home"] != nhl_home or last["away"] != nhl_away:
            mismatched += 1
            continue
        lam_home, lam_away = edgehunt2.split_rates(probability)
        table = _market_table(indexes, edgehunt.stamp_for(game))
        box_sides = {"periods": box["periods"], "home": game["home_abbrev"], "away": game["away_abbrev"]}
        _score_goals(buckets, state, lam_home, lam_away, table, box_sides, game, trades)
        _score_pull(buckets, state, lam_home, lam_away, table, game, trades)
    scored = {}
    for name in ("goal_winner", "goal_total", "goal_team", "pull_team"):
        summary = edgehunt._finish(buckets[name], SEEDS[name], "dollars at or below the bid")
        summary["skipped"] = skipped
        summary["mismatched"] = mismatched
        scored[name] = summary
    return scored


def _score_goals(buckets, state, lam_home, lam_away, table, box, game, trades) -> None:
    goals = state["goals"]
    for index, goal in enumerate(goals):
        if goal["p_home"] < 0 or goal["p_away"] < 0:
            continue
        nxt = _next_stamp(goals, index)
        if nxt is not None and nxt - goal["stamp"] <= REST_SECONDS:
            continue
        period_left = 20.0 - goal["elapsed"] / 60.0
        game_left = live.minutes_left(goal["period"], goal["elapsed"], "REG")
        end = goal["stamp"] + REST_SECONDS
        nxt_or_late = nxt if nxt is not None else goal["stamp"] + CLV_SECONDS + 1
        if period_left >= 1.0 and state["ends"].get(goal["period"]):
            probs = period_state(
                lam_home, lam_away, goal["period"], goal["elapsed"], goal["p_home"], goal["p_away"]
            )
            clv_end = min(goal["stamp"] + CLV_SECONDS, nxt_or_late, state["ends"][goal["period"]])
            buckets["goal_winner"]["seen"] += 1
            choice = _best_fill(
                _winner_specs(table[("winner", goal["period"])], probs, box, goal["period"]),
                goal["stamp"],
                end,
                clv_end,
                trades,
            )
            if choice is None:
                buckets["goal_winner"]["stale"] += 1
            else:
                _take_resting(buckets["goal_winner"], choice)
            total_market = edgehunt2._one(table[("total", goal["period"])])
            if total_market is not None:
                buckets["goal_total"]["seen"] += 1
                home_final, away_final = box["periods"][goal["period"]]
                spec = _spec(0, probs[3], total_market, home_final + away_final >= 2, False)
                choice = _best_fill([spec], goal["stamp"], end, clv_end, trades)
                if choice is None:
                    buckets["goal_total"]["stale"] += 1
                else:
                    _take_resting(buckets["goal_total"], choice)
        if game_left is None or game_left < 1.0 or not state["ends"].get(3):
            continue
        buckets["goal_team"]["seen"] += 1
        reg_left = game_left
        home_mean = lam_home * (reg_left / 60.0)
        away_mean = lam_away * (reg_left / 60.0)
        clv_end = min(goal["stamp"] + CLV_SECONDS, nxt_or_late, state["ends"][3])
        specs = _team_specs(
            table["team"],
            game,
            team_over(goal["home"], home_mean),
            team_over(goal["away"], away_mean),
        )
        choice = _best_fill(specs, goal["stamp"], end, clv_end, trades)
        if choice is None:
            buckets["goal_team"]["stale"] += 1
        else:
            _take_resting(buckets["goal_team"], choice)


def _score_pull(buckets, state, lam_home, lam_away, table, game, trades) -> None:
    pull = state["pull"]
    if pull is None or pull["minutes"] is None or pull["minutes"] < 1.0 or not state["ends"].get(3):
        return
    blocked = False
    for goal in state["goals"]:
        if pull["stamp"] < goal["stamp"] <= pull["stamp"] + REST_SECONDS:
            blocked = True
    if blocked:
        return
    home_mult, away_mult = live.situation_multipliers(pull["code"])
    buckets["pull_team"]["seen"] += 1
    clv_end = min(pull["stamp"] + CLV_SECONDS, state["ends"][3])
    for goal in state["goals"]:
        if pull["stamp"] < goal["stamp"] < clv_end:
            clv_end = goal["stamp"]
    specs = _team_specs(
        table["team"],
        game,
        team_over(pull["home"], pull_mean(lam_home, pull["minutes"], home_mult)),
        team_over(pull["away"], pull_mean(lam_away, pull["minutes"], away_mult)),
    )
    choice = _best_fill(specs, pull["stamp"], pull["stamp"] + REST_SECONDS, clv_end, trades)
    if choice is None:
        buckets["pull_team"]["stale"] += 1
    else:
        _take_resting(buckets["pull_team"], choice)


def _trade_tickers(ready: dict, indexes: dict, games: list[dict]) -> list[str]:
    tickers = []
    seen = set()

    def add(ticker: str) -> None:
        if ticker and ticker not in seen:
            seen.add(ticker)
            tickers.append(ticker)

    for rows in ready.values():
        for row in rows:
            for ticker in row["tickers"]:
                add(ticker)
    for game in games:
        if game["season"] != edgehunt.NEXT_SEASON:
            continue
        stamp = edgehunt.stamp_for(game)
        for series in ("KXNHL1P", "KXNHL2P", "KXNHL3P"):
            for market in indexes[series].get(f"{series}-{stamp}") or []:
                add(market.get("ticker") or "")
        for series in ("KXNHL1PTOTAL", "KXNHL2PTOTAL", "KXNHL3PTOTAL"):
            for market in indexes[series].get(f"{series}-{stamp}") or []:
                if edgehunt2._floor_is(market, TOTAL_LINE):
                    add(market.get("ticker") or "")
        for market in indexes["KXNHLTEAMTOTAL"].get(f"KXNHLTEAMTOTAL-{stamp}") or []:
            if edgehunt2._floor_is(market, TEAM_LINE):
                add(market.get("ticker") or "")
    return tickers


def _boxes(games: list[dict]) -> dict:
    boxes = {}
    for game in games:
        box = edgehunt2.read_box(game)
        if box is not None:
            boxes[game["id"]] = box
    return boxes


def main() -> dict:
    print("Wave 3. Rules are studies/edge-hunt-wave3-rules.md")
    games = edgehunt.load_games()
    check_save_prior(games)
    print("  2024/25 starter saves match the frozen count")
    parsed, _coefficients = prepare.build(games)
    print("Building the win model")
    rows = edgehunt2.feature_rows(parsed)
    probs = timing.early_probabilities(rows)
    print(f"  {len(probs)} games with a usual-goalie probability")
    print("Save history and play-by-play boxes")
    starters, save_history = _walk_history(parsed)
    boxes = _boxes(parsed)
    print(f"  {len(boxes)} boxes")
    series = (
        "KXNHL1P", "KXNHL2P", "KXNHL3P",
        "KXNHL1PTOTAL", "KXNHL2PTOTAL", "KXNHL3PTOTAL",
        "KXNHLTEAMTOTAL", "KXNHLSAVE", "KXNHLGOAL",
    )
    multipliers = {name: edgehunt.series_multiplier(name) for name in series}
    for name, multiplier in multipliers.items():
        if multiplier != 1.0:
            raise RuntimeError(f"{name} fee multiplier is {multiplier}, not the frozen 1.")
    print("Loading Kalshi lists")
    indexes = {name: edgehunt2.load_series(name) for name in series}
    ready = build_pregame(parsed, probs, boxes, indexes, starters, save_history)
    for name in ("p1_winner", "p1_total", "team_total", "saves", "anytime"):
        print(f"  {name}: {len(ready[name])} games with a market and a number")
    next_games = [game for game in parsed if game["season"] == edgehunt.NEXT_SEASON]
    tickers = _trade_tickers(ready, indexes, next_games)
    edgehunt._download([edgehunt2._trade_job(ticker) for ticker in tickers], "Kalshi trades")
    print("Scoring the fixed clocks")
    scored = {}
    group_for = {
        "p1_winner_1h": "p1_winner",
        "p1_total_1h": "p1_total",
        "team_total_1h": "team_total",
        "saves_1h": "saves",
    }
    fee_for = {
        "p1_winner": multipliers["KXNHL1P"],
        "p1_total": multipliers["KXNHL1PTOTAL"],
        "team_total": multipliers["KXNHLTEAMTOTAL"],
        "saves": multipliers["KXNHLSAVE"],
        "anytime": multipliers["KXNHLGOAL"],
    }
    for early, late in PAIRS:
        group = group_for[early]
        for name, hours in ((early, 1.0), (late, 0.25)):
            summary = score_clock(ready[group], hours, SEEDS[name], fee_for[group])
            summary["rule"] = RULES[name]
            scored[name] = summary
            print(
                f"  {name}: bets {summary['bets']} roi {summary['roi']} "
                f"range {summary['roi_low']} {summary['roi_high']} clv {summary['mean_clv']} {summary['verdict']}"
            )
    summary = score_clock(ready["anytime"], 1.0, SEEDS["anytime_1h"], fee_for["anytime"])
    summary["rule"] = RULES["anytime_1h"]
    scored["anytime_1h"] = summary
    print(
        f"  anytime_1h: bets {summary['bets']} roi {summary['roi']} "
        f"clv {summary['mean_clv']} {summary['verdict']}"
    )
    print("ESPN clocks for the in-game bets")
    espn_ids = download_espn(next_games)
    print(f"  {len(espn_ids)} games matched an ESPN summary")
    live_rows = score_live(parsed, probs, boxes, indexes, espn_ids)
    for name, summary in live_rows.items():
        summary["rule"] = RULES[name]
        scored[name] = summary
        print(
            f"  {name}: seen {summary['seen']} bets {summary['bets']} roi {summary['roi']} "
            f"clv {summary['mean_clv']} {summary['verdict']} "
            f"skipped {summary['skipped']} mismatched {summary['mismatched']}"
        )
    cache.save_json("edgehunt/wave3.json", scored, pretty=True)
    text = append_report(scored)
    print(text)
    return scored


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        sys.stderr.write(str(error) + "\n")
        sys.exit(1)
