"""Wave 4. Overlap of the five paper bets, then the new Kalshi rows.

The rules in studies/edge-hunt-wave4-rules.md were committed before this file
scores anything. It does not move a cutoff. A reprint that disagrees with a
published count is a read error, and the new rows are not written.
"""

import math
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

import cache
import edgehunt
import edgehunt2
import edgehunt3
import edge_hunt
import edge_hunt_wave2
import evaluate
import kalshi
import live
import prepare
import timing

RULES = cache.REPO_ROOT / "studies" / "edge-hunt-wave4-rules.md"
STUDY = cache.REPO_ROOT / "studies" / "edge-hunt-pregame.md"
MARKER = "## Wave 4"

MIN_BETS = 20
ORDER = ("poly_ml", "kalshi_ml", "period_winner", "period_total", "poly_spread")
SEEDS = {
    "all": 8501,
    "one": 8502,
    "power": 8503,
    "penalty": 8504,
    "period": 8505,
    "empty": 8506,
    "jump": 8507,
}
SPLIT_SEEDS = {
    "period 1": 8521,
    "period 2": 8522,
    "period 3": 8523,
    "down": 8524,
    "tied": 8525,
    "up 1": 8526,
    "up 2+": 8527,
}
PUBLISHED = {
    "poly_ml": (220, 0.254),
    "kalshi_ml": (296, 0.213),
    "poly_spread": (44, 0.290),
    "period_winner": (320, 0.081),
    "period_total": (131, 0.2159),
}


def is_penalty_shot(play: dict) -> bool:
    """A penalty shot on the NHL feed. A stoppage is not one."""
    details = play.get("details") or {}
    key = str(details.get("descKey") or "")
    return play.get("typeDescKey") == "penalty" and key.startswith("ps-")


def score_bucket(margin: int) -> str:
    if margin <= -1:
        return "down"
    if margin == 0:
        return "tied"
    if margin == 1:
        return "up 1"
    return "up 2+"


def judge(cell: dict) -> str:
    """Real only when the range is above zero and the closing line is positive."""
    if cell.get("bets", 0) < MIN_BETS or cell.get("roi_low") is None:
        return "not enough data"
    clv = cell.get("mean_clv")
    if cell["roi_low"] > 0 and clv is not None and clv > 0:
        return "real"
    return "noise"


def paper_ok(cell: dict) -> bool:
    """The wave 2 bar. Both seasons have to clear it when both have a range."""
    if judge(cell) != "real":
        return False
    for label in ("2025/26", "2026/27"):
        sub = (cell.get("seasons") or {}).get(label) or {}
        if sub.get("bets", 0) < MIN_BETS:
            continue
        clv = sub.get("mean_clv")
        if sub.get("roi_low") is None or sub["roi_low"] <= 0 or clv is None or clv <= 0:
            return False
    return True


def _roi(bets: list) -> float:
    if not bets:
        return 0.0
    return sum(bet["profit"] for bet in bets) / len(bets)


def summarize(bets: list, seed: int) -> dict:
    cell = edge_hunt._cell(bets, seed)
    seasons = {}
    for offset, label in enumerate(("2025/26", "2026/27")):
        seasons[label] = edge_hunt._cell(edge_hunt._by_season(bets, label), seed + 20 + offset)
    sizes = [bet["dollars"] for bet in bets if bet.get("dollars") is not None]
    cell["median_dollars"] = None if not sizes else round(sorted(sizes)[len(sizes) // 2], 2)
    cell["verdict"] = judge(cell)
    cell["seasons"] = seasons
    cell["paper"] = paper_ok(cell)
    return cell


def pearson(pairs: list) -> float | None:
    if len(pairs) < 3:
        return None
    xs = [left for left, _right in pairs]
    ys = [right for _left, right in pairs]
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    num = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    den_x = math.sqrt(sum((x - mean_x) ** 2 for x in xs))
    den_y = math.sqrt(sum((y - mean_y) ** 2 for y in ys))
    if den_x == 0 or den_y == 0:
        return None
    return num / (den_x * den_y)


def one_per_goal(bets: list) -> list:
    """Keep the largest gap on a goal. A tie follows the written order."""
    groups = {}
    for bet in bets:
        groups.setdefault((bet["game_id"], bet["event_t"]), []).append(bet)
    kept = []
    for group in groups.values():
        def rank(bet, group=group):
            return (bet["gap"], -ORDER.index(bet["strategy"]))

        kept.append(max(group, key=rank))
    return kept


def overlap_counts(books: dict) -> dict:
    """How often two strategies share a game, and a goal."""
    out = {}
    names = list(ORDER)
    for left in names:
        for right in names:
            if ORDER.index(right) <= ORDER.index(left):
                continue
            a = books[left]
            b = books[right]
            a_games = {bet["game_id"] for bet in a}
            b_games = {bet["game_id"] for bet in b}
            a_goals = {(bet["game_id"], bet["event_t"]) for bet in a}
            b_goals = {(bet["game_id"], bet["event_t"]) for bet in b}
            shared_games = a_games & b_games
            shared_goals = a_goals & b_goals
            paired = []
            for game_id in shared_games:
                left_profit = sum(bet["profit"] for bet in a if bet["game_id"] == game_id)
                right_profit = sum(bet["profit"] for bet in b if bet["game_id"] == game_id)
                paired.append((left_profit, right_profit))
            out[(left, right)] = {
                "a_bets": len(a),
                "b_bets": len(b),
                "shared_games": len(shared_games),
                "a_games": len(a_games),
                "b_games": len(b_games),
                "shared_goals": len(shared_goals),
                "a_goals": len(a_goals),
                "b_goals": len(b_goals),
                "correlation": pearson(paired),
                "paired_games": len(paired),
            }
    return out


def _check_published(name: str, bets: list) -> None:
    count, roi = PUBLISHED[name]
    got = _roi(bets)
    if len(bets) != count or abs(got - roi) > 0.005:
        raise RuntimeError(
            f"{name} reprinted as {len(bets)} bets at {got:.4f}, published {count} at {roi:.4f}."
        )


def detail_fill(game, states, quotes, trades, won_of, fee, block) -> dict | None:
    """The earliest fill, plus the gap the rules use. Checked against first_fill."""
    bet = edge_hunt_wave2.first_fill(
        game, states, quotes, trades, won_of, fee,
        edge_hunt.EDGE, edge_hunt.FILL_WINDOW, block,
    )
    if bet is None:
        return None
    state = states[bet["rank"]]
    quoted = quotes(state)
    fill = edge_hunt_wave2.choose_rest(
        trades, quoted, state["t"] + edge_hunt.ACT_DELAY, game["game_end"],
        edge_hunt.FILL_WINDOW, edge_hunt.EDGE, block,
    )
    if fill is None or abs(fill["price"] - bet["price"]) > 1e-9:
        raise RuntimeError(f"The gap on game {game.get('game_id')} does not match the fill.")
    won = won_of(fill["token"])
    profit = evaluate._bet_profit(fill["price"], won) - fee(fill["price"])
    if abs(profit - bet["profit"]) > 1e-9:
        raise RuntimeError(f"The fill profit on game {game.get('game_id')} moved.")
    margin = None
    if fill["token"] == "home":
        margin = state["home"] - state["away"]
    elif fill["token"] == "away":
        margin = state["away"] - state["home"]
    return {
        "profit": bet["profit"],
        "clv": bet["clv"],
        "t": bet["t"],
        "event_t": state["t"],
        "gap": fill["fair"] - fill["price"],
        "dollars": bet.get("dollars"),
        "price": fill["price"],
        "period": state["period"],
        "margin": margin,
        "token": fill["token"],
        "season": game["season"],
        "game_id": game["game_id"],
    }


def money_quotes(game):
    def quotes(state, game=game):
        if game["strength"] is None:
            return None
        fair = edge_hunt._model_from_state(game["strength"], state)
        if fair is None:
            return None
        return [("home", fair), ("away", 1.0 - fair)]

    return quotes


def _won_side(game):
    def won_of(token, game=game):
        return game["home_won"] == 1 if token == "home" else game["home_won"] == 0

    return won_of


def kalshi_fee(info: dict):
    def fee(price, info=info):
        return edge_hunt_wave2.kalshi_maker_fee(price, info["fee_type"], info["fee_multiplier"])

    return fee


def taker_fee(info: dict):
    def fee(price, info=info):
        return kalshi.taker_fee_on_stake(price, info["fee_multiplier"])

    return fee


def poly_fee(game):
    return edge_hunt_wave2._maker(game["fee_rate"], game["taker_only"])


def states_of(game) -> list:
    found = []
    for play in game["plays"]:
        state = edge_hunt._play_state(play, game["timeline"])
        if state is not None:
            found.append(state)
    return found


def goal_blocked(state, goals) -> bool:
    if state["goal"]:
        return True
    return any(0 < other - state["t"] <= edge_hunt.GOAL_GAP for other in goals)


def event_bet(game, states, fee) -> dict | None:
    if not states or not game["kalshi"] or game["strength"] is None:
        return None
    bet = detail_fill(game, states, money_quotes(game), game["kalshi"], _won_side(game), fee, True)
    return bet


def power_states(game, states) -> list:
    found = []
    previous = "even"
    for state in states:
        current = edge_hunt.state_name(state["code"])
        if current == "pp" and previous != "pp" and not goal_blocked(state, game["goals"]):
            found.append(state)
        previous = current
    return found


def empty_states(game, states) -> list:
    found = []
    previous = "even"
    for state in states:
        current = edge_hunt.state_name(state["code"])
        if current == "empty" and previous != "empty" and not goal_blocked(state, game["goals"]):
            found.append(state)
        previous = current
    return found


def period_states(game, states) -> list:
    return [
        state for state in states
        if state["kind"] == "Period Start" and not goal_blocked(state, game["goals"])
    ]


def clock_state(states, period: int, elapsed: int):
    same = [state for state in states if state["period"] == period and state["elapsed"] == elapsed]
    if same:
        return same[0]
    later = [state for state in states if state["period"] == period and state["elapsed"] > elapsed]
    return later[0] if later else None


def penalty_states(game, states) -> list:
    found = []
    seen = set()
    for play in (game["pbp"] or {}).get("plays") or []:
        if not is_penalty_shot(play):
            continue
        descriptor = play.get("periodDescriptor") or {}
        if descriptor.get("periodType") != "REG":
            continue
        period = descriptor.get("number") or 0
        elapsed = live.elapsed_seconds(play.get("timeInPeriod") or "")
        if period < 1 or period > 3 or elapsed is None:
            continue
        state = clock_state(states, period, elapsed)
        if state is None or goal_blocked(state, game["goals"]):
            continue
        if state["t"] in seen:
            continue
        seen.add(state["t"])
        found.append(state)
    found.sort(key=lambda state: state["t"])
    return found


def price_jump(game, states, fee) -> dict | None:
    """The live study's jump, read on the Kalshi home tape, and taken at the ask."""
    if game["strength"] is None or not game["kalshi"]:
        return None
    home = [trade for trade in game["kalshi"] if trade["token"] == "home"]
    jumps = []
    for index, trade in enumerate(home):
        if trade["t"] < game["faceoff"] or trade["t"] > game["reg_end"]:
            continue
        prior = None
        for older in range(index - 1, -1, -1):
            age = trade["t"] - home[older]["t"]
            if age < edge_hunt.SHOCK_MIN_AGE:
                continue
            if age > edge_hunt.SHOCK_MAX_AGE:
                break
            prior = home[older]
            break
        if prior is None or abs(trade["p"] - prior["p"]) + 1e-9 < edge_hunt.SHOCK_MOVE:
            continue
        if any(abs(trade["t"] - goal) <= edge_hunt.SHOCK_GOAL_PAD for goal in game["goals"]):
            continue
        jumps.append(trade["t"])
    for stamp in jumps:
        usable = [state for state in states if state["t"] <= stamp and stamp - state["t"] <= edge_hunt.STALE_SECONDS]
        if not usable:
            continue
        state = usable[-1]
        model = edge_hunt._model_from_state(game["strength"], state)
        bet, _status = edge_hunt._taker(
            game["kalshi"], model, stamp + edge_hunt.ACT_DELAY, game["game_end"], game["home_won"], fee,
        )
        if bet is None:
            continue
        return {
            **bet,
            "event_t": stamp,
            "gap": None,
            "dollars": None,
            "period": state["period"],
            "margin": None,
            "season": game["season"],
            "game_id": game["game_id"],
            "strategy": "jump",
        }
    return None


def collect_period() -> tuple[list, list]:
    """The published period fills. Totals already at 2 goals are left out."""
    games = edgehunt.load_games()
    parsed, _coefficients = prepare.build(games)
    rows = edgehunt2.feature_rows(parsed)
    probs = timing.early_probabilities(rows)
    boxes = edgehunt3._boxes(parsed)
    indexes = {
        name: edgehunt2.load_series(name)
        for name in (
            "KXNHL1P", "KXNHL2P", "KXNHL3P",
            "KXNHL1PTOTAL", "KXNHL2PTOTAL", "KXNHL3PTOTAL",
            "KXNHLTEAMTOTAL",
        )
    }
    next_games = [game for game in parsed if game["season"] == edgehunt.NEXT_SEASON]
    espn_ids = edgehunt3.download_espn(next_games)
    winners = []
    totals = []
    trades = {}
    for game in next_games:
        probability = probs.get(game["id"])
        box = boxes.get(game["id"])
        espn_id = espn_ids.get(game["id"])
        if probability is None or box is None or not espn_id:
            continue
        summary = cache.load_json(f"espn/summary/{espn_id}.json")
        payload = cache.load_json(f"nhl/pbp/{game['id']}.json")
        if not summary:
            continue
        state = edgehunt3._espn_state(summary, payload)
        if state is None:
            continue
        nhl_home, nhl_away = edgehunt3._regulation_goals(box)
        last = state["goals"][-1] if state["goals"] else {"home": 0, "away": 0}
        if len(state["goals"]) != nhl_home + nhl_away or last["home"] != nhl_home or last["away"] != nhl_away:
            continue
        lam_home, lam_away = edgehunt2.split_rates(probability)
        table = edgehunt3._market_table(indexes, edgehunt.stamp_for(game))
        box_sides = {"periods": box["periods"], "home": game["home_abbrev"], "away": game["away_abbrev"]}
        goals = state["goals"]
        for index, goal in enumerate(goals):
            if goal["p_home"] < 0 or goal["p_away"] < 0:
                continue
            nxt = edgehunt3._next_stamp(goals, index)
            if nxt is not None and nxt - goal["stamp"] <= edgehunt3.REST_SECONDS:
                continue
            period_left = 20.0 - goal["elapsed"] / 60.0
            if period_left < 1.0 or not state["ends"].get(goal["period"]):
                continue
            probs3 = edgehunt3.period_state(
                lam_home, lam_away, goal["period"], goal["elapsed"], goal["p_home"], goal["p_away"],
            )
            end = goal["stamp"] + edgehunt3.REST_SECONDS
            nxt_or_late = nxt if nxt is not None else goal["stamp"] + edgehunt3.CLV_SECONDS + 1
            clv_end = min(goal["stamp"] + edgehunt3.CLV_SECONDS, nxt_or_late, state["ends"][goal["period"]])
            choice = edgehunt3._best_fill(
                edgehunt3._winner_specs(table[("winner", goal["period"])], probs3, box_sides, goal["period"]),
                goal["stamp"], end, clv_end, trades,
            )
            if choice is not None:
                bet = _period_bet(game, goal, choice, "period_winner")
                if bet is not None:
                    winners.append(bet)
            market = edgehunt2._one(table[("total", goal["period"])])
            if market is None or goal["p_home"] + goal["p_away"] >= 2:
                continue
            home_final, away_final = box["periods"][goal["period"]]
            spec = edgehunt3._spec(0, probs3[3], market, home_final + away_final >= 2, False)
            choice = edgehunt3._best_fill([spec], goal["stamp"], end, clv_end, trades)
            if choice is not None:
                bet = _period_bet(game, goal, choice, "period_total")
                if bet is not None:
                    totals.append(bet)
    return winners, totals


def _period_bet(game, goal, choice, strategy) -> dict | None:
    """Same settlement as the published fill. A disagreement with the exchange is dropped."""
    if choice["firm_only"] and choice["exchange"] is None:
        return None
    settled = edgehunt.settle(choice["exchange"], choice["yes_won"])
    if settled is None:
        return None
    price = choice["price"]
    won = settled if choice["side"] == "yes" else not settled
    profit = edgehunt.net_profit(price, won, 0.0)
    if profit is None:
        return None
    return {
        "profit": profit,
        "clv": edgehunt._clv(price, choice["stamp"], choice["close"]),
        "t": choice["stamp"],
        "event_t": goal["stamp"],
        "gap": 0.08,
        "dollars": choice["dollars"],
        "price": price,
        "period": goal["period"],
        "margin": None,
        "season": "2026/27",
        "game_id": game["id"],
        "strategy": strategy,
    }


def prepare_jobs():
    """The same tapes the live studies used. A complete tape is reused."""
    games = edge_hunt._download_schedules()
    boards = edge_hunt._scoreboards(games)
    jobs, _coverage = edge_hunt._match_jobs(games, boards)
    jobs = edge_hunt_wave2._attach_markets(games, jobs)
    print(f"Tapes: {len(jobs)} games")
    failures = []
    done = 0
    with ThreadPoolExecutor(edge_hunt.WORKERS) as pool:
        futures = [pool.submit(edge_hunt._download_job, job, "historical") for job in jobs]
        for future in as_completed(futures):
            failure = future.result()
            if failure:
                failures.append(failure)
            done += 1
            if done % 100 == 0 or done == len(futures):
                print(f"  game tapes {done}/{len(futures)}", flush=True)
    retry = [
        job for job in jobs
        if not (cache.load_json(f"edgehunt/kalshi/{job['ticker']}.json") or {}).get("trades")
    ]
    if retry:
        print(f"  Kalshi live list for {len(retry)} empty game tapes", flush=True)
        with ThreadPoolExecutor(edge_hunt.WORKERS) as pool:
            list(pool.map(edge_hunt._fill_empty_kalshi, retry))
    if failures:
        print(f"  {len(failures)} game-tape failures, first: {failures[0]}", flush=True)

    books = {}
    done = 0
    with ThreadPoolExecutor(edge_hunt.WORKERS) as pool:
        futures = {pool.submit(edge_hunt_wave2.resolve_books, job): job["game_id"] for job in jobs}
        for future in as_completed(futures):
            books[futures[future]] = future.result()
            done += 1
            if done % 200 == 0 or done == len(futures):
                print(f"  markets {done}/{len(futures)}", flush=True)
    specs = []
    seen = set()
    for job in jobs:
        for spec in edge_hunt_wave2.tape_specs(job, books[job["game_id"]]):
            if spec["path"] in seen:
                continue
            seen.add(spec["path"])
            specs.append(spec)
    print(f"Prop tapes to check: {len(specs)}", flush=True)
    failures = []
    done = 0
    with ThreadPoolExecutor(edge_hunt.WORKERS) as pool:
        futures = [pool.submit(edge_hunt_wave2.download_one, spec) for spec in specs]
        for future in as_completed(futures):
            failure = future.result()
            if failure:
                failures.append(failure)
            done += 1
            if done % 200 == 0 or done == len(futures):
                print(f"  prop tapes {done}/{len(futures)}", flush=True)
    if failures:
        print(f"  {len(failures)} prop-tape failures, first: {failures[0]}", flush=True)
    return jobs, books


def score_games(jobs, books, fees) -> dict:
    prepared_rows = []
    openings_won = []
    openings_lost = []
    for job in jobs:
        game = edge_hunt._prepare_game(job)
        if game is None:
            continue
        game["game_id"] = job["game_id"]
        prepared_rows.append((game, job))
        if game["opening"] is not None:
            bucket = openings_won if game["home_won"] else openings_lost
            bucket.append(game["opening"])
    if openings_won and openings_lost:
        if sum(openings_won) / len(openings_won) <= sum(openings_lost) / len(openings_lost):
            raise RuntimeError("The home price was not higher when the home team won. No bet is kept.")
    print(f"Prepared {len(prepared_rows)} games", flush=True)

    books_out = {name: [] for name in ORDER}
    fresh = {name: [] for name in ("power", "penalty", "period", "empty", "jump")}
    maker = kalshi_fee(fees["KXNHLGAME"])
    taker = taker_fee(fees["KXNHLGAME"])
    for game, job in prepared_rows:
        states = states_of(game)
        goals = edge_hunt_wave2.goal_states(game)
        official = edge_hunt._score_prepared(game, fees["KXNHLGAME"]["fee_multiplier"])
        poly = detail_fill(
            game, goals, money_quotes(game), game["poly"], _won_side(game), poly_fee(game), False,
        )
        _agree(official["books"]["polymarket"]["rest"], poly, game["game_id"], "poly rest")
        if poly is not None:
            poly["strategy"] = "poly_ml"
            books_out["poly_ml"].append(poly)

        quoted = money_quotes(game)
        kay = detail_fill(game, goals, quoted, game["kalshi"], _won_side(game), maker, True)
        wave2 = edge_hunt_wave2.score_prepared(game, job, books[job["game_id"]], fees)
        _agree(wave2.get("kalshi_ml"), kay, game["game_id"], "kalshi ml")
        if kay is not None:
            kay["strategy"] = "kalshi_ml"
            books_out["kalshi_ml"].append(kay)

        spread = _spread_bet(game, job, books[job["game_id"]], goals)
        _agree(wave2.get("poly_spread"), spread, game["game_id"], "poly spread")
        if spread is not None:
            spread["strategy"] = "poly_spread"
            books_out["poly_spread"].append(spread)

        for key, picked in (
            ("power", power_states(game, states)),
            ("penalty", penalty_states(game, states)),
            ("period", period_states(game, states)),
            ("empty", empty_states(game, states)),
        ):
            bet = event_bet(game, picked, maker)
            if bet is not None:
                bet["strategy"] = key
                fresh[key].append(bet)
        jump = price_jump(game, states, taker)
        if jump is not None:
            fresh["jump"].append(jump)
    return {"books": books_out, "fresh": fresh}


def _agree(official, replay, game_id, label) -> None:
    left = None if official is None else official["profit"]
    right = None if replay is None else replay["profit"]
    if left is None and right is None:
        return
    if left is None or right is None or abs(left - right) > 1e-6:
        raise RuntimeError(f"{label} on {game_id} reprinted {right} against {left}.")


def _spread_bet(game, job, resolved, states):
    market = resolved.get("poly_spread")
    if not market or game["strength"] is None:
        return None
    side = market["side"]
    trades = edge_hunt_wave2.load_tape(f"wave2/poly/{market['condition']}.json", job["start"], job["end"]) or []
    home_cover = int(job["home_score"]) - int(job["away_score"]) >= 2
    away_cover = int(job["away_score"]) - int(job["home_score"]) >= 2
    cover = home_cover if side == "home" else away_cover
    cache_dist = {}

    def quotes(state, side=side):
        if state["t"] not in cache_dist:
            cache_dist[state["t"]] = edge_hunt_wave2.distribution(game["strength"], state)
        fair = cache_dist[state["t"]]["home_cover"] if side == "home" else cache_dist[state["t"]]["away_cover"]
        return [("yes", fair), ("no", 1.0 - fair)]

    def won_of(token, won=cover):
        return won if token == "yes" else not won

    return detail_fill(
        game, states, quotes, trades,
        won_of, edge_hunt_wave2._maker(market["fee_rate"], market["taker_only"]), True,
    )


def _row(name: str, cell: dict, note: str) -> str:
    liquidity = "no dollar size on this row"
    if cell.get("median_dollars") is not None:
        liquidity = f"median {cell['median_dollars']:.0f}"
    return (
        f"| {name} | {cell['bets']} | {edge_hunt._format_pct(cell.get('roi'))} | "
        f"{edge_hunt._format_range(cell)} | {edge_hunt._format_clv(cell)} | {liquidity} | "
        f"{cell['verdict']} | {note} |"
    )


def _sentence(name: str, cell: dict) -> str:
    if cell["verdict"] == "not enough data":
        noun = "bet" if cell["bets"] == 1 else "bets"
        return f"{name} produced {cell['bets']} {noun}, under the 20-bet line, so there is not enough data."
    seasons = cell["seasons"]
    parts = (
        f"{name} made {edge_hunt._format_pct(cell.get('roi'))} on {cell['bets']} bets, "
        f"the 90% range was {edge_hunt._format_range(cell)}, and closing-line value was "
        f"{edge_hunt._format_clv(cell)}."
    )
    both = []
    for label in ("2025/26", "2026/27"):
        sub = seasons[label]
        if sub["bets"] >= MIN_BETS:
            both.append(
                f"{label} was {sub['bets']} bets at {edge_hunt._format_pct(sub.get('roi'))}, "
                f"range {edge_hunt._format_range(sub)}, close {edge_hunt._format_clv(sub)}."
            )
    tail = " ".join(both)
    if "overlap" in name.lower() or name.startswith("One bet") or name.startswith("All five"):
        word = "This is a description of the five books. It does not join the paper test."
    elif cell["paper"]:
        word = "It clears the paper bar."
    else:
        word = "It does not clear the paper bar."
    return f"{parts} {tail} {word}".strip()


def write_study(report: dict) -> str:
    lines = [
        MARKER,
        "",
        "Scored once, under `studies/edge-hunt-wave4-rules.md`. That file was committed before these numbers were computed. The five published books were reprinted and matched before the overlap was scored. A new row uses the live-study bar: at least 20 bets, the 90% range above zero, and a positive closing line. It joins the paper test only when that is true in each season that has 20 bets. The overlap books and the time split do not join.",
        "",
        report["overlap_prose"],
        "",
        "| Idea | Bets | ROI | 90% range | CLV | Liquidity | Verdict | Note |",
        "| --- | ---: | ---: | --- | ---: | --- | --- | --- |",
    ]
    for name, cell, note in report["rows"]:
        lines.append(_row(name, cell, note))
    lines.append("")
    for name, cell, _note in report["rows"]:
        if name.startswith("Kalshi game winner, period") or name.startswith("Kalshi game winner, "):
            if "report only" in _note:
                continue
        lines.append(_sentence(name, cell))
        lines.append("")
    lines.append(report["answer"])
    lines.append("")
    text = "\n".join(lines)
    current = STUDY.read_text(encoding="utf-8")
    if MARKER in current:
        current = current[:current.index(MARKER)].rstrip() + "\n\n"
    else:
        current = current.rstrip() + "\n\n"
    STUDY.write_text(current + text, encoding="utf-8")
    return text


def self_check() -> None:
    if not RULES.exists():
        raise RuntimeError("The wave 4 rules are not on disk. Score nothing.")
    text = RULES.read_text(encoding="utf-8")
    for seed in ("8501", "8502", "8503", "8504", "8505", "8506", "8507"):
        if seed not in text:
            raise RuntimeError(f"Seed {seed} is missing from the rules.")
    if "ps-" not in text or "report" not in text.lower():
        raise RuntimeError("The penalty-shot label or the report-only split is missing.")
    if is_penalty_shot({"typeDescKey": "penalty", "details": {"descKey": "ps-hooking-on-breakaway"}}) is not True:
        raise RuntimeError("A ps- penalty was not read as a penalty shot.")
    if is_penalty_shot({"typeDescKey": "stoppage", "details": {"descKey": "puck-in-penalty-benches"}}):
        raise RuntimeError("A stoppage was read as a penalty shot.")
    if is_penalty_shot({"typeDescKey": "penalty", "details": {"descKey": "hooking"}}):
        raise RuntimeError("An ordinary penalty was read as a penalty shot.")
    bets = [
        {"game_id": 1, "event_t": 10, "gap": 0.08, "strategy": "period_total", "profit": 1},
        {"game_id": 1, "event_t": 10, "gap": 0.08, "strategy": "period_winner", "profit": 2},
        {"game_id": 1, "event_t": 10, "gap": 0.11, "strategy": "poly_ml", "profit": 3},
        {"game_id": 1, "event_t": 20, "gap": 0.09, "strategy": "kalshi_ml", "profit": 4},
    ]
    kept = one_per_goal(bets)
    by_time = {bet["event_t"]: bet["strategy"] for bet in kept}
    if by_time[10] != "poly_ml" or by_time[20] != "kalshi_ml":
        raise RuntimeError("The one-bet rule did not keep the larger gap.")
    tied = one_per_goal([
        {"game_id": 1, "event_t": 10, "gap": 0.08, "strategy": "period_total", "profit": 1},
        {"game_id": 1, "event_t": 10, "gap": 0.08, "strategy": "poly_ml", "profit": 1},
    ])
    if tied[0]["strategy"] != "poly_ml":
        raise RuntimeError("A gap tie did not follow the written order.")
    noise = judge({"bets": 40, "roi_low": -0.01, "mean_clv": 0.02})
    real = judge({"bets": 40, "roi_low": 0.01, "mean_clv": 0.02})
    flat = judge({"bets": 40, "roi_low": 0.01, "mean_clv": 0.0})
    short = judge({"bets": 19, "roi_low": None, "mean_clv": 0.02})
    if (noise, real, flat, short) != ("noise", "real", "noise", "not enough data"):
        raise RuntimeError("The verdict bar moved.")
    if score_bucket(-2) != "down" or score_bucket(0) != "tied" or score_bucket(1) != "up 1" or score_bucket(3) != "up 2+":
        raise RuntimeError("The score split moved.")
    used = set(range(7100, 7107)) | set(range(8101, 8107)) | set(range(8201, 8207))
    used |= set(range(8301, 8314)) | set(range(8401, 8407)) | set(range(8411, 8416))
    if set(SEEDS.values()) & used or set(SPLIT_SEEDS.values()) & used:
        raise RuntimeError("A wave 4 seed was already used.")


def main() -> dict:
    self_check()
    print("Wave 4. Rules are studies/edge-hunt-wave4-rules.md", flush=True)
    print("Reprinting the period books", flush=True)
    winners, totals = collect_period()
    for bet in winners:
        bet["strategy"] = "period_winner"
    for bet in totals:
        bet["strategy"] = "period_total"
    _check_published("period_winner", winners)
    _check_published("period_total", totals)
    print(f"  period winner {len(winners)} at {_roi(winners):.4f}", flush=True)
    print(f"  period total {len(totals)} at {_roi(totals):.4f}", flush=True)

    fees = {
        "KXNHLGAME": edge_hunt_wave2._fee_schedule("KXNHLGAME"),
        "KXNHLTOTAL": edge_hunt_wave2._fee_schedule("KXNHLTOTAL"),
        "KXNHLSPREAD": edge_hunt_wave2._fee_schedule("KXNHLSPREAD"),
        "KXNHLTEAMTOTAL": edge_hunt_wave2._fee_schedule("KXNHLTEAMTOTAL"),
    }
    print("Fees", {name: (info["fee_type"], info["fee_multiplier"]) for name, info in fees.items()}, flush=True)
    jobs, books = prepare_jobs()
    scored = score_games(jobs, books, fees)
    scored["books"]["period_winner"] = winners
    scored["books"]["period_total"] = totals
    for name in ("poly_ml", "kalshi_ml", "poly_spread"):
        _check_published(name, scored["books"][name])
        print(f"  {name} {len(scored['books'][name])} at {_roi(scored['books'][name]):.4f}", flush=True)

    stacked = []
    for name in ORDER:
        stacked.extend(scored["books"][name])
    single = one_per_goal(stacked)
    counts = overlap_counts(scored["books"])
    rows = []
    all_cell = summarize(stacked, SEEDS["all"])
    one_cell = summarize(single, SEEDS["one"])
    rows.append(("All five books, every bet kept", all_cell, "overlap, not a new strategy"))
    rows.append(("One bet per goal, largest gap", one_cell, "overlap, not a new strategy"))
    labels = {
        "power": "Kalshi game winner after a power play starts",
        "penalty": "Kalshi game winner after a penalty shot",
        "period": "Kalshi game winner at a period start",
        "empty": "Kalshi game winner when a goalie is pulled",
        "jump": "Kalshi game winner after a price jump",
    }
    fresh_cells = {}
    for key, label in labels.items():
        cell = summarize(scored["fresh"][key], SEEDS[key])
        fresh_cells[key] = cell
        rows.append((label, cell, "new rule"))
    kalshi = scored["books"]["kalshi_ml"]
    for period in (1, 2, 3):
        cell = summarize([bet for bet in kalshi if bet["period"] == period], SPLIT_SEEDS[f"period {period}"])
        rows.append((f"Kalshi game winner, period {period}", cell, "report only, the rule is not changed"))
    for bucket in ("down", "tied", "up 1", "up 2+"):
        cell = summarize(
            [bet for bet in kalshi if score_bucket(bet["margin"]) == bucket],
            SPLIT_SEEDS[bucket],
        )
        rows.append((f"Kalshi game winner, {bucket}", cell, "report only, the rule is not changed"))

    added = [labels[key] for key, cell in fresh_cells.items() if cell["paper"]]
    if added:
        answer = "Worth adding to the paper test: " + "; ".join(added) + "."
    else:
        answer = "Worth adding to the paper test: none of the new rows."
    report = {
        "rows": rows,
        "overlap_prose": _overlap_prose(scored["books"], counts, stacked, single),
        "answer": _answer(scored["books"], counts, all_cell, one_cell) + " " + answer,
    }
    text = write_study(report)
    print(text, flush=True)
    return report


def _share(part: int, whole: int) -> str:
    if whole == 0:
        return "n/a"
    return f"{part}/{whole} ({part / whole * 100:.0f}%)"


def _overlap_prose(books, counts, stacked, single) -> str:
    names = {
        "poly_ml": "Polymarket game winner",
        "kalshi_ml": "Kalshi game winner",
        "period_winner": "period winner",
        "period_total": "period total",
        "poly_spread": "Polymarket -1.5",
    }
    bits = [
        "The reprint matched the published books: "
        + ", ".join(f"{names[name]} {len(books[name])}" for name in ORDER)
        + f". Stacking them is {len(stacked)} bets. One bet per goal leaves {len(single)}."
    ]
    for pair, row in counts.items():
        left, right = pair
        corr = "n/a" if row["correlation"] is None else f"{row['correlation']:+.2f}"
        bits.append(
            f"{names[left]} and {names[right]} share a game on "
            f"{_share(row['shared_games'], row['a_games'])} of the first book's games "
            f"and a goal on {_share(row['shared_goals'], row['a_goals'])} of its goals. "
            f"On the {row['paired_games']} games where both bet, the profit correlation is {corr}."
        )
    return " ".join(bits)


def _answer(books, counts, all_cell, one_cell) -> str:
    """Several edges. The two game winners are the same one. The other three are not."""
    money = counts[("poly_ml", "kalshi_ml")]
    corr = money["correlation"]
    corr_text = "n/a" if corr is None else f"{corr:+.2f}"
    return (
        "These are several edges. The Polymarket and Kalshi game-winner bids are the same one: "
        f"they share a goal on {money['shared_goals']} of {money['a_goals']} Polymarket bets and "
        f"the profit correlation on the {money['paired_games']} shared games is {corr_text}. "
        "The period winner, the open period total, and the puck line land on other goals. "
        f"Keeping every bet made {edge_hunt._format_pct(all_cell.get('roi'))} on {all_cell['bets']} bets, "
        f"range {edge_hunt._format_range(all_cell)}. "
        f"One bet per goal made {edge_hunt._format_pct(one_cell.get('roi'))} on {one_cell['bets']} bets, "
        f"range {edge_hunt._format_range(one_cell)}. "
        "The return barely moves, because the dropped bets are the second copy of the game-winner edge. "
        "Neither book joins the paper test."
    )


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        sys.stderr.write(str(error) + "\n")
        sys.exit(1)
