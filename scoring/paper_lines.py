"""Two more paper strategies beside the goal alert. No real orders.

Frozen on 3 December 2026, before that night's first game, from
studies/edge-hunt-live-wave2.md. These rows do not change the goal
alert, the resting bid, the price jump, the period markets, or the
puck-line fade.

After a regulation goal the watcher has just seen, wait 45 seconds,
then bid the fair price minus 8 cents for 60 seconds. The bid fills
only when later trades, buys or sells, print at or below it and add up
to $50. The price is our bid. 2026-12-14: fills at our bid, owner-approved.
A side whose fair price is already 0 or 1 is not posted.

The Kalshi bet is the full-game moneyline. Its fair price is the live
win model. The Polymarket bet is the puck line -1.5, the home team's
market when that market exists, otherwise the away team's. Its fair
price is the chance that team wins by 2 or more in regulation. A
regulation tie ends as a one-goal game, so it does not cover.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import json
import math

import evaluate
import kalshi
import lines
import live
import paper
import paper_edges
import strategies

# The same entry as the wave-2 study. Not a new cutoff.
ACT_DELAY = paper_edges.ACT_DELAY
FILL_WINDOW = paper_edges.FILL_WINDOW
STAKE = paper_edges.STAKE
EDGE = paper_edges.EDGE
GOAL_GAP = paper_edges.GOAL_GAP
MAKER_COEF = 0.0175
LOCKED = 1e-8

KALSHI = "kalshi moneyline"
PUCK = "puck line"
SEED = {KALSHI: 8401, PUCK: 8404}

LINE_RULES = (
    "Paper only. Kalshi full-game moneyline and Polymarket puck line -1.5 "
    "after a goal we see arrive. Frozen on 3 December 2026. The rules are in the README. "
    "Act 45 seconds after the goal, bid fair minus 8 cents for 60 seconds, "
    "and fill only when later trades cross that bid and $50 prints at or below it. "
    "The recorded price is our bid. 2026-12-14: fills at our bid, owner-approved. "
    "Skip a side the score has already decided. "
    "One bet per game per strategy. The goal alert's own rows are separate."
)


def iso(stamp):
    return paper_edges.iso(stamp)


def locked(probability: float) -> bool:
    """True when the fair price is already 0 or 1."""
    return probability <= LOCKED or probability >= 1.0 - LOCKED


def kalshi_maker_fee(price: float, fee_type: str, multiplier: float) -> float:
    """Fee on a $1 resting bid. The game-winner series charges makers a quarter of the taker rate."""
    if fee_type == "quadratic":
        return 0.0
    if fee_type == "quadratic_with_maker_fees":
        return kalshi.ceil_cent(multiplier * MAKER_COEF * (1.0 - price))
    return 0.0


def cover_probs(strength: float, home_score: int, away_score: int, minutes: float, code) -> tuple[float, float]:
    """Chance each team wins by 2 or more once regulation ends.

    Remaining goals are the live model's Poisson, including the two-minute
    special-teams stretch. A tied regulation ends with a one-goal margin.
    """
    home_rate = live.BASE_PER_MINUTE * math.exp(strength)
    away_rate = live.BASE_PER_MINUTE * math.exp(-strength)
    home_mult, away_mult = paper_edges.multipliers(code)
    if minutes <= 0:
        home_pmf = [1.0]
        away_pmf = [1.0]
    else:
        special = 0.0
        if home_mult != 1.0 or away_mult != 1.0:
            special = min(live.SPECIAL_MINUTES, minutes)
        even = max(0.0, minutes - special)
        home_pmf = live._convolve(
            live.poisson_pmf(home_rate * home_mult * special),
            live.poisson_pmf(home_rate * even),
        )
        away_pmf = live._convolve(
            live.poisson_pmf(away_rate * away_mult * special),
            live.poisson_pmf(away_rate * even),
        )
    home_cover = away_cover = 0.0
    for home_goals, home_weight in enumerate(home_pmf):
        if not home_weight:
            continue
        for away_goals, away_weight in enumerate(away_pmf):
            mass = home_weight * away_weight
            if not mass:
                continue
            reg_home = home_score + home_goals
            reg_away = away_score + away_goals
            if reg_home == reg_away:
                continue
            if reg_home - reg_away >= 2:
                home_cover += mass
            if reg_away - reg_home >= 2:
                away_cover += mass
    return home_cover, away_cover


def prices(strength, goal: dict, timeline) -> dict | None:
    """Moneyline and both puck-line prices at this goal. None when the clock is missing."""
    if strength is None or goal.get("home_score") is None or goal.get("away_score") is None:
        return None
    period = goal.get("period")
    if period is None:
        return None
    elapsed = live.elapsed_seconds(goal.get("clock") or "")
    if elapsed is None:
        return None
    minutes = live.minutes_left(int(period), elapsed, "REG")
    if minutes is None:
        return None
    code, _side = live._at_clock((timeline or {}).get(int(period)) or [], elapsed)
    if paper_edges._code(code) is None:
        code = goal.get("situation")
    home = int(goal["home_score"])
    away = int(goal["away_score"])
    home_cover, away_cover = cover_probs(strength, home, away, minutes, code)
    return {
        "money": paper_edges.fair_at(
            strength, goal.get("period"), goal.get("clock"), home, away, timeline, goal.get("situation"),
        ),
        "home_cover": home_cover,
        "away_cover": away_cover,
    }


def offer(trades, fair, act: int, game_end):
    """The resting bid, or why it was not posted. A decided side is not a bid."""
    if fair is None:
        return {"filled": False, "reason": "no clock", "fair": None}
    shown = round(float(fair), 4)
    if locked(float(fair)):
        return {"filled": False, "reason": "already decided", "fair": shown}
    return paper_edges.decide_rest(trades, float(fair), act, game_end)


def _series_fee(log: dict):
    """The Kalshi game-winner fee file. Unknown types are not cached."""
    saved = (log.get("line_fees") or {}).get("KXNHLGAME")
    if saved and saved[0] in ("quadratic", "quadratic_with_maker_fees"):
        return saved[0], float(saved[1])
    info = lines._series_fee("KXNHLGAME")
    fee_type = info.get("fee_type") or ""
    if fee_type not in ("quadratic", "quadratic_with_maker_fees"):
        return None
    pair = [fee_type, float(info.get("fee_multiplier") or 1)]
    log.setdefault("line_fees", {})["KXNHLGAME"] = pair
    return pair[0], pair[1]


def _lookup_puck(game: dict) -> dict:
    event = paper._poly_event(game)
    if not event:
        return {"missing": True, "complete": False}
    side, market = paper._choose_line(event.get("markets") or [], game["homeTeam"], game["awayTeam"])
    if not side or not market:
        return {"missing": True, "complete": True}
    import polymarket

    tokens = [str(item) for item in polymarket.parse_json_list(market.get("clobTokenIds"))]
    if len(tokens) < 2 or not (market.get("conditionId") or market.get("condition_id")):
        return {"missing": True, "complete": True}
    schedule = market.get("feeSchedule") or {}
    if isinstance(schedule, str):
        try:
            schedule = json.loads(schedule)
        except ValueError:
            schedule = {}
    return {
        "missing": False,
        "complete": True,
        "side": side,
        "condition": market.get("conditionId") or market.get("condition_id"),
        "yes_token": tokens[0],
        "no_token": tokens[1],
        "fee_rate": lines._fee_rate(market),
        "taker_only": bool(schedule.get("takerOnly")) if market.get("feesEnabled") else False,
    }


def _pull_kalshi(alert, ticker: str, start: int, end: int):
    last = None
    for root in ("markets/trades", "historical/trades"):
        try:
            trades, complete = alert._trades(
                f"{kalshi.BASE}/{root}?ticker={ticker}&limit=1000",
                "Kalshi",
                start,
                end,
                alert._strip_kalshi,
            )
        except RuntimeError:
            continue
        last = (trades, complete)
        if trades:
            return trades, complete
    return last


def _pull_poly(alert, market: dict, start: int, end: int):
    trades, complete = alert._trades(
        f"https://data-api.polymarket.com/v2/trades?condition={market['condition']}&limit=1000",
        "Polymarket",
        start,
        end,
        lambda row: alert._strip_poly(row, market["yes_token"], market["no_token"]),
    )
    return trades, complete


def _blank(reason, fair=None):
    return {"filled": False, "reason": reason, "fair": fair}


def _row(strategy, game, goal, outcome, bet: bool, fee: float, extra: dict | None = None) -> dict:
    filled = bool(outcome.get("filled"))
    row = {
        "id": f"{game['id']}:{strategy}:{goal.get('event_id')}",
        "strategy": strategy,
        "game_id": game["id"],
        "away": game["awayTeam"]["abbrev"],
        "home": game["homeTeam"]["abbrev"],
        "date": game.get("gameDate") or "",
        "event_at": iso(goal.get("goal_time")),
        "detect_at": iso(goal.get("detect_time")),
        "action_at": iso(None if goal.get("goal_time") is None else int(goal["goal_time"]) + ACT_DELAY),
        "fill_at": iso(outcome.get("fill_at")),
        "side": outcome.get("side"),
        "our_price": outcome.get("our_price"),
        "price": outcome.get("price"),
        "fair": outcome.get("fair"),
        "filled": filled,
        "reason": outcome.get("reason"),
        "bet": bool(bet and filled),
        "fee": round(float(fee or 0.0), 4),
        "stake": STAKE,
        "status": "open" if filled else "no-fill",
        "won": None,
        "profit": None,
        "home_goals": None,
        "away_goals": None,
    }
    if extra:
        row.update(extra)
    if filled:
        row["fill_model"] = "bid"
    return row


def _have(log: dict, game_id, strategy: str) -> bool:
    for row in log.get("edges") or []:
        if str(row.get("game_id")) == str(game_id) and row.get("strategy") == strategy and row.get("bet"):
            return True
    return False


def _goals(log: dict, game_id) -> list:
    import alert

    rows = []
    for goal in log.get("goals") or []:
        if str(goal.get("game_id")) != str(game_id):
            continue
        if not alert.regulation(goal):
            continue
        if goal.get("skip") in ("not regulation", "no score on the play", alert.RESTART_SKIP):
            continue
        rows.append(goal)
    rows.sort(key=lambda goal: (goal.get("detect_time") or 0, str(goal.get("event_id"))))
    return rows


def _clock(alert, info: dict):
    plays = []
    if info.get("espn_id"):
        try:
            payload = alert._espn_get(
                "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/summary?event=" + str(info["espn_id"]),
            )
            plays = payload.get("plays") or []
        except RuntimeError:
            plays = []
    _faceoff, _reg_end, game_end = paper_edges.bounds(plays)
    return game_end, paper_edges.scoring_times(plays)


def _timeline(game_id):
    import nhl

    try:
        payload = nhl.fetch_play_by_play(game_id)
    except RuntimeError:
        return {}, None
    return live._timeline((payload or {}).get("plays")), payload or {}


def advance(log: dict, games: list, now: float) -> None:
    """One pass. Writes the two new rows onto edges. Does not touch the goal alert."""
    import alert

    log.setdefault("edges", [])
    log.setdefault("line_decided", {})
    log.setdefault("line_markets", {})
    log["line_rules"] = LINE_RULES
    log.pop("line_error", None)
    joined = log.get("joined") or {}
    for game in games or []:
        key = str(game.get("id"))
        if key not in joined:
            continue
        if game.get("gameType") not in (None, 2):
            continue
        try:
            _one(log, game, now, alert)
        except Exception as error:
            log["line_error"] = f"{key}: {error}"[:300]
    tally(log)


def _one(log, game, now, alert) -> None:
    key = str(game["id"])
    decided = log["line_decided"].setdefault(key, {})
    decided.setdefault(KALSHI, [])
    decided.setdefault(PUCK, [])
    final = (game.get("gameState") or "") in alert.FINAL_STATES
    if final and not decided.get("final_at"):
        decided["final_at"] = int(now)
    give_up = bool(final and decided.get("final_at") and now >= decided["final_at"] + paper_edges.GIVE_UP_SECONDS)
    goals = [alert.clocked_goal(goal, log, now) for goal in _goals(log, game["id"])]
    if not goals:
        return
    if all(str(goal.get("event_id")) in decided[KALSHI] and str(goal.get("event_id")) in decided[PUCK] for goal in goals):
        return
    info = (log.get("games") or {}).get(key) or {}
    if not info.get("ticker") or info.get("strength") is None:
        info = alert._book(log, game)
    game_end, espn_goals = _clock(alert, info)
    timeline, pbp = _timeline(game["id"])
    fee = _series_fee(log)
    puck = log["line_markets"].get(key)
    if not puck or not puck.get("complete"):
        try:
            puck = _lookup_puck(game)
        except RuntimeError:
            puck = puck or {"missing": True, "complete": False}
        if puck.get("complete"):
            log["line_markets"][key] = puck
    moments = paper_edges.goal_clocks(_goal_times(log, game["id"], now), espn_goals)
    _walk_money(log, game, goals, decided, info, timeline, game_end, now, give_up, fee, alert, moments, pbp)
    _walk_puck(log, game, goals, decided, info, timeline, game_end, now, give_up, puck, alert, moments, pbp)


def _ready(goal, now, give_up) -> str | None:
    """None when this goal can be decided. A string means stop, or a no-fill reason."""
    moment = goal.get("goal_time")
    if moment is None:
        if give_up:
            return "no wall clock"
        return "wait"
    moment = int(moment)
    if now < moment + GOAL_GAP and not give_up:
        return "wait"
    return None


def _walk_money(log, game, goals, decided, info, timeline, game_end, now, give_up, fee, alert, moments, pbp=None) -> None:
    for goal in goals:
        event = str(goal.get("event_id"))
        if event in decided[KALSHI]:
            continue
        state = _ready(goal, now, give_up)
        if state == "wait":
            return
        if state:
            _write(log, game, goal, KALSHI, _blank(state), decided)
            continue
        if paper_edges.later_goal(int(goal["goal_time"]), goals, pbp):
            _write(log, game, goal, KALSHI, _blank("another goal within 2 minutes"), decided)
            continue
        if info.get("strength") is None:
            _write(log, game, goal, KALSHI, _blank("no opening price"), decided)
            continue
        if fee is None:
            if give_up:
                _write(log, game, goal, KALSHI, _blank("fee file missing"), decided)
            return
        quote = prices(info.get("strength"), goal, timeline)
        if quote is None:
            _write(log, game, goal, KALSHI, _blank("no clock"), decided)
            continue
        act = int(goal["goal_time"]) + ACT_DELAY
        detect = goal.get("detect_time")
        import paper_honest
        if detect is not None and not give_up and not paper_honest.ready(now, detect, game_end):
            return
        end = paper_honest.cover_end(act + FILL_WINDOW + 5, detect)
        pulled = _pull_kalshi(alert, info.get("ticker") or "", act - paper_edges.STALE_SECONDS - 5, end)
        if pulled is None or not pulled[1]:
            if give_up:
                _write(log, game, goal, KALSHI, _blank("trade list incomplete", round(quote["money"], 4)), decided)
                continue
            return
        outcome = offer(pulled[0], quote["money"], act, game_end)
        honest = None
        if detect is not None:
            honest = offer(paper_honest.fills_after(pulled[0], detect), quote["money"], int(detect), game_end)
        extra = {}
        cost = 0.0
        if outcome.get("filled") and outcome.get("price") is not None:
            cost = kalshi_maker_fee(outcome["price"], fee[0], fee[1])
            extra = {"fee_type": fee[0]}
        _write(log, game, goal, KALSHI, outcome, decided, cost, extra, honest=honest)


def _walk_puck(log, game, goals, decided, info, timeline, game_end, now, give_up, puck, alert, moments, pbp=None) -> None:
    for goal in goals:
        event = str(goal.get("event_id"))
        if event in decided[PUCK]:
            continue
        state = _ready(goal, now, give_up)
        if state == "wait":
            return
        if state:
            _write(log, game, goal, PUCK, _blank(state), decided)
            continue
        if paper_edges.later_goal(int(goal["goal_time"]), goals, pbp):
            _write(log, game, goal, PUCK, _blank("another goal within 2 minutes"), decided)
            continue
        if not puck or not puck.get("complete"):
            if give_up:
                _write(log, game, goal, PUCK, _blank("puck line market not loaded"), decided)
                continue
            return
        if puck.get("missing"):
            _write(log, game, goal, PUCK, _blank("no puck line market"), decided)
            continue
        if info.get("strength") is None:
            _write(log, game, goal, PUCK, _blank("no opening price"), decided)
            continue
        quote = prices(info.get("strength"), goal, timeline)
        if quote is None:
            _write(log, game, goal, PUCK, _blank("no clock"), decided)
            continue
        fair = quote["home_cover"] if puck["side"] == "home" else quote["away_cover"]
        act = int(goal["goal_time"]) + ACT_DELAY
        detect = goal.get("detect_time")
        import paper_honest
        if detect is not None and not give_up and not paper_honest.ready(now, detect, game_end):
            return
        end = paper_honest.cover_end(act + FILL_WINDOW + 5, detect)
        try:
            trades, complete = _pull_poly(alert, puck, act - paper_edges.STALE_SECONDS - 5, end)
        except RuntimeError:
            trades, complete = None, False
        if not complete:
            if give_up:
                _write(log, game, goal, PUCK, _blank("trade list incomplete", round(fair, 4)), decided, extra={"line_side": puck["side"]})
                continue
            return
        # The shared resting-bid reader calls the two tokens home and away.
        # Here home means the -1.5 side.
        outcome = offer(trades, fair, act, game_end)
        honest = None
        if detect is not None:
            honest = offer(paper_honest.fills_after(trades, detect), fair, int(detect), game_end)
        for scored in (outcome, honest):
            if not scored:
                continue
            if scored.get("side") == "home":
                scored["side"] = "yes"
            elif scored.get("side") == "away":
                scored["side"] = "no"
        cost = 0.0
        if outcome.get("filled") and outcome.get("price") is not None:
            cost = paper_edges.maker_fee(outcome["price"], float(puck.get("fee_rate") or 0.0), bool(puck.get("taker_only")))
        _write(log, game, goal, PUCK, outcome, decided, cost, {"line_side": puck["side"]}, honest=honest)


def _goal_times(log, game_id, now=None) -> list:
    import alert

    times = []
    for goal in _goals(log, game_id):
        view = alert.clocked_goal(goal, log, now)
        if view.get("goal_time") is not None:
            times.append(int(view["goal_time"]))
    return times


def _write(log, game, goal, strategy, outcome, decided, fee: float = 0.0, extra: dict | None = None, honest=None) -> None:
    import alert
    import paper_honest
    import stopped

    if not stopped.opens(strategy):
        decided[strategy].append(str(goal.get("event_id")))
        return
    bet = not _have(log, game["id"], strategy)
    row = _row(strategy, game, goal, outcome, bet, fee, extra)
    alert.stamp_clock_source(row, goal)
    scored = honest if honest is not None else {"filled": False, "reason": outcome.get("reason")}
    paper_honest.attach(row, goal.get("detect_time"), scored)
    log["edges"].append(row)
    decided[strategy].append(str(goal.get("event_id")))


def _won(row: dict, home: int, away: int):
    strategy = row.get("strategy")
    side = row.get("side")
    if strategy == KALSHI:
        if home == away:
            return False
        return home > away if side == "home" else away > home
    if strategy != PUCK:
        return None
    line_side = row.get("line_side")
    if line_side == "home":
        cover = home - away >= 2
    elif line_side == "away":
        cover = away - home >= 2
    else:
        return None
    if side == "yes":
        return cover
    if side == "no":
        return not cover
    return None


def settle(log: dict, games: list) -> int:
    """Grade filled rows from the final score. No-fills stay no-fills."""
    import alert

    by_id = {}
    for game in games or []:
        by_id[game.get("id")] = game
        by_id[str(game.get("id"))] = game
    graded = 0
    for row in log.get("edges") or []:
        if row.get("strategy") not in (KALSHI, PUCK) or row.get("status") != "open":
            continue
        game = by_id.get(row.get("game_id"))
        if not game or (game.get("gameState") or "") not in alert.FINAL_STATES:
            continue
        if not row.get("filled") or row.get("price") is None or not row.get("side"):
            continue
        home = alert._score(game.get("homeTeam"))
        away = alert._score(game.get("awayTeam"))
        if home is None or away is None:
            continue
        won = _won(row, home, away)
        if won is None:
            continue
        row["won"] = bool(won)
        row["home_goals"] = home
        row["away_goals"] = away
        row["profit"] = round(evaluate._bet_profit(row["price"], won) - float(row.get("fee") or 0.0), 4)
        row["status"] = "settled"
        graded += 1
    tally(log)
    return graded


def tally(log: dict) -> None:
    summary = {}
    for name in (KALSHI, PUCK):
        rows = [row for row in (log.get("edges") or []) if row.get("strategy") == name]
        bets = [row for row in rows if row.get("bet")]
        profits = [
            row["profit"] for row in bets
            if row.get("status") == "settled" and row.get("profit") is not None
        ]
        money = strategies._money(profits, None, SEED[name])
        summary[name] = {
            "decisions": len(rows),
            "bets": len(bets),
            "fills": sum(1 for row in rows if row.get("filled")),
            "no_fills": sum(1 for row in rows if not row.get("filled")),
            "open": sum(1 for row in bets if row.get("status") == "open"),
            "settled": len(profits),
            "roi": money["roi"],
            "roi_low": money["roi_low"],
            "roi_high": money["roi_high"],
        }
    log["line_summary"] = summary


def report(log: dict) -> None:
    summary = log.get("line_summary") or {}
    for name in (KALSHI, PUCK):
        row = summary.get(name) or {}
        roi = row.get("roi")
        roi_text = "not graded yet" if roi is None else f"roi {roi * 100:+.1f}%"
        print(
            f"{name}: {row.get('bets') or 0} bets, {row.get('no_fills') or 0} no-fills, {roi_text}",
            flush=True,
        )
    if log.get("line_error"):
        print(f"Line strategies hit an error: {log['line_error']}", flush=True)


def self_check() -> None:
    """Lock the new rules and show the older paper rules did not move."""
    import alert

    paper_edges.self_check()
    if alert.ALERT_DELAY != 30 or alert.FILL_WAIT != 30 or alert.SIZE_WINDOW != 60:
        raise RuntimeError("The goal alert rules moved.")
    if ACT_DELAY != 45 or FILL_WINDOW != 60 or EDGE != 0.08 or STAKE != 50:
        raise RuntimeError("The line-strategy cutoffs moved.")
    if KALSHI != "kalshi moneyline" or PUCK != "puck line":
        raise RuntimeError("The strategy names moved.")
    tied = cover_probs(0.0, 3, 3, 10.0, "1551")
    if locked(tied[0]) or locked(tied[1]):
        raise RuntimeError("A tied game looked like a decided puck line.")
    lead = cover_probs(0.0, 2, 0, 30.0, "1551")
    if locked(lead[0]) or locked(lead[1]):
        raise RuntimeError("A two-goal lead with time left looked decided.")
    open_game = prices(0.0, {"home_score": 0, "away_score": 0, "period": 1, "clock": "0:00"}, {1: [(0, "1551", None)]})
    if open_game is None or locked(open_game["money"]):
        raise RuntimeError("A 0-0 game looked already decided.")
    finished = prices(0.0, {"home_score": 2, "away_score": 0, "period": 3, "clock": "20:00", "situation": "1551"}, {3: [(20 * 60, "1551", None)]})
    if finished is None or not locked(finished["money"]) or not locked(finished["home_cover"]):
        raise RuntimeError("A finished two-goal lead was still treated as live.")
    maker = kalshi_maker_fee(0.50, "quadratic_with_maker_fees", 1.0)
    if maker != kalshi.ceil_cent(MAKER_COEF * 0.5):
        raise RuntimeError("The Kalshi maker fee is not the published quarter rate.")
    if maker >= kalshi.taker_fee_on_stake(0.50, 1.0):
        raise RuntimeError("The resting bid was charged the taker fee.")
    if kalshi_maker_fee(0.50, "quadratic", 1.0) != 0.0:
        raise RuntimeError("A taker-only Kalshi series charged the resting bid.")
    trades = [
        {"t": 100, "p": 0.40, "s": 10, "side": "BUY", "token": "home"},
        {"t": 160, "p": 0.40, "s": 200, "side": "BUY", "token": "home"},
    ]
    filled = offer(trades, 0.60, 145, None)
    if not filled["filled"] or filled["our_price"] != 0.52 or filled["price"] != 0.52 or filled["side"] != "home":
        raise RuntimeError("A last trade 20 cents under the model should bid model minus 8 cents and fill there.")
    blocked = offer(trades, 1.0, 145, None)
    if blocked.get("filled") or blocked.get("reason") != "already decided":
        raise RuntimeError("An already-decided side was posted.")
    log = {"alerts": [], "goals": [], "edges": [], "line_decided": {"1": {KALSHI: [], PUCK: []}}}
    game = {
        "id": 1,
        "awayTeam": {"abbrev": "ANA"},
        "homeTeam": {"abbrev": "STL"},
        "gameDate": "2025-12-01",
    }
    goal = {"event_id": "g1", "goal_time": 1000, "detect_time": 1000}
    decided = log["line_decided"]["1"]
    _write(log, game, goal, KALSHI, {"filled": True, "reason": "filled", "side": "home", "our_price": 0.52, "price": 0.40, "fair": 0.60, "fill_at": 1100}, decided, 0.01)
    goal["event_id"] = "g2"
    _write(log, game, goal, KALSHI, {"filled": True, "reason": "filled", "side": "home", "our_price": 0.52, "price": 0.40, "fair": 0.60, "fill_at": 2100}, decided, 0.01)
    bets = [row for row in log["edges"] if row["bet"]]
    if len(bets) != 1 or not bets[0]["id"].endswith(":g1") or bets[0]["fee"] != 0.01:
        raise RuntimeError("Only the earliest Kalshi fill is the bet.")
    if alert.summarize(log) or log["summary"]["alerts"] != 0:
        raise RuntimeError("The goal alert scoreboard counted a line strategy.")
    print("  line self-check passed")


def replay_cached() -> dict | None:
    """Run the resting bid on one cached Kalshi tape. None when the cache is absent."""
    import cache

    payload = cache.load_json("edgehunt/kalshi/KXNHLGAME-25DEC01ANASTL-STL.json") or {}
    trades = payload.get("trades") or []
    if not trades:
        return None
    # A goal-sized window inside the tape, not a search for a profitable one.
    start = trades[len(trades) // 2]["t"]
    window = [trade for trade in trades if start - 180 <= trade["t"] <= start + 45 + 60]
    outcome = offer(window, 0.62, start + 45, None)
    print(
        f"  past tape KXNHLGAME-25DEC01ANASTL-STL: {len(window)} prints, "
        f"filled {outcome.get('filled')}, reason {outcome.get('reason')}",
        flush=True,
    )
    return outcome


if __name__ == "__main__":
    self_check()
    replay_cached()
