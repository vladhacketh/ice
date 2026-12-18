"""Four paper rows from the wave 10 study. No real orders.

The rules were frozen on 6 December 2026, after studies/wave10.md
was scored and before any of these names had a live bet. They do not
change the goal alert, the resting bid, the price jump, the puck line,
or the period rows that were already frozen.

- Goal alert 6c. Act at the later of 80 seconds after the goal and 30
  seconds after we detect it. Buy the first taker ask in the next 30
  seconds when it is more than 6 cents under the model, and only when
  $25 has traded at or below that ask in the 60 seconds after we act.
- Resting bid 6c. Forty-five seconds after the goal, bid the model
  minus 6 cents for 60 seconds. The fill is the first $25 printed at
  or below that bid. The recorded price is our bid.
  2026-12-14: fills at our bid, owner-approved.
- Price jump 4c. The same 10 cent jump as the frozen price jump. Act
  45 seconds later. Buy when the ask is more than 4 cents under the
  model and $25 trades at or below it within 60 seconds.
- Period winner after a goal in periods 1-2. The frozen period bid:
  8 cents, $50, 60 seconds, periods 1 and 2 only.

One bet per game per strategy. A moment that does not fill does not
block a later moment. Nothing is sent.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import evaluate
import live
import paper_edges
import paper_periods
import paper_wave8
import strategies

GOAL = "goal alert 6c"
REST = "resting bid 6c"
JUMP = "price jump 4c"
P12 = "Period winner after a goal in periods 1-2"
NAMES = (GOAL, REST, JUMP, P12)
# Added after the four frozen names. The bid opens when we detect the goal.
DETECT = "Period winner after a goal P1-2 at detection"
DETECT_FROM = "2026-12-07"
SCORED = NAMES + (DETECT,)

GOAL_EDGE = 0.06
GOAL_STAKE = 25.0
REST_EDGE = 0.06
REST_STAKE = 25.0
JUMP_EDGE = 0.04
JUMP_STAKE = 25.0
GOAL_LATE = 80
DETECT_WAIT = 30
BUY_WAIT = 30
SIZE_WINDOW = 60
LIVE_FROM = "2026-12-06"
SEED = {GOAL: 8801, REST: 8821, JUMP: 8833, P12: 8853, DETECT: 8863}

RULES = (
    "Paper only. Wave 10 variants. Frozen on 6 December 2026. "
    "The rules are in the README. One bet per game per strategy. "
    "The older frozen rows are separate."
)


def self_check() -> None:
    """The new cutoffs stay put, and the older frozen ones did not move."""
    import alert

    if (alert.ALERT_DELAY, alert.FILL_WAIT, alert.SIZE_WINDOW, alert.STAKE) != (30, 30, 60, 50.0):
        raise RuntimeError("The goal alert rules moved.")
    if (paper_edges.EDGE, paper_edges.STAKE, paper_edges.ACT_DELAY, paper_edges.FILL_WINDOW) != (0.08, 50.0, 45, 60):
        raise RuntimeError("The resting-bid cutoffs moved.")
    if (paper_edges.SHOCK_MOVE, paper_edges.GOAL_GAP) != (0.10, 120):
        raise RuntimeError("The price-jump rule moved.")
    if (paper_wave8.EDGE, paper_wave8.STAKE, paper_wave8.WINNER_OFFSET) != (0.08, 50.0, 1):
        raise RuntimeError("The period bid moved.")
    if (GOAL_EDGE, GOAL_STAKE, REST_EDGE, REST_STAKE, JUMP_EDGE, JUMP_STAKE) != (0.06, 25.0, 0.06, 25.0, 0.04, 25.0):
        raise RuntimeError("The wave 10 cutoffs moved.")
    if GOAL_LATE != 80 or DETECT_WAIT != 30 or LIVE_FROM != "2026-12-06":
        raise RuntimeError("The wave 10 clock moved.")
    trades = [
        {"t": 90, "p": 0.40, "s": 100, "side": "BUY", "token": "home"},
        {"t": 110, "p": 0.40, "s": 100, "side": "BUY", "token": "home"},
    ]
    bid = decide_bid(trades, 0.50, 100, None, REST_EDGE, REST_STAKE)
    if not bid.get("filled") or abs(bid["price"] - 0.44) > 1e-9 or bid.get("fill_model") != "bid":
        raise RuntimeError("The 6 cent bid did not fill at our bid.")
    thin = decide_bid(trades, 0.50, 100, None, REST_EDGE, 5000.0)
    if thin.get("filled"):
        raise RuntimeError("A thin tape counted as a 6 cent fill.")
    bought = decide_buy(trades, 0.50, 100, None, GOAL_EDGE, GOAL_STAKE, BUY_WAIT, SIZE_WINDOW)
    if not bought.get("filled"):
        raise RuntimeError("The 6 cent taker missed a buy at our price.")
    if paper_edges.EDGE != 0.08 or paper_edges.STAKE != 50.0:
        raise RuntimeError("Checking the new rows changed the frozen cutoffs.")
    if DETECT_FROM != "2026-12-07":
        raise RuntimeError("The detection-time tally moved.")
    side = {"token": "home", "bid": 0.42, "fair": 0.50, "rank": 0, "side": "home", "label": "home", "ticker": "T"}
    on_the_second = at_detection_offer(
        [{"t": 150, "token": "home", "p": 0.40, "s": 200, "side": "BUY"}],
        [side], 150, None,
    )
    if on_the_second.get("filled"):
        raise RuntimeError("A print on the detection second counted.")
    later = at_detection_offer(
        [
            {"t": 149, "token": "home", "p": 0.40, "s": 10, "side": "BUY"},
            {"t": 151, "token": "home", "p": 0.40, "s": 200, "side": "BUY"},
        ],
        [side], 150, None,
    )
    if not later.get("filled") or later.get("fill_at") != 151:
        raise RuntimeError("The detection bid missed a print after we saw the goal.")


def decide_bid(trades, model, act, horn, edge, stake):
    """Resting bid at `edge` under the model. The size is `stake` dollars."""
    trades = sorted(trades or [], key=lambda trade: trade["t"])
    span = _span(act, horn, paper_edges.FILL_WINDOW)
    fair_home = None if model is None else round(float(model), 4)
    if model is None:
        return {"filled": False, "reason": "no clock", "fair": None}
    if span <= 0:
        return {"filled": False, "reason": "the game ended before we could act", "fair": fair_home}
    last_home = paper_edges.last_price(trades, act - 1, act - 1 - paper_edges.STALE_SECONDS, "home")
    last_away = paper_edges.last_price(trades, act - 1, act - 1 - paper_edges.STALE_SECONDS, "away")
    best = None
    outside = False
    if last_home is not None:
        limit = model - edge
        gap = model - last_home
        if gap > edge and live.PRICE_FLOOR <= limit <= 1.0 - live.PRICE_FLOOR:
            best = ("home", limit, gap, model)
        elif gap > edge:
            outside = True
    away_fair = 1.0 - model
    if last_away is not None:
        limit = away_fair - edge
        gap = away_fair - last_away
        if gap > edge and live.PRICE_FLOOR <= limit <= 1.0 - live.PRICE_FLOOR and (best is None or gap > best[2]):
            best = ("away", limit, gap, away_fair)
        elif gap > edge and best is None:
            outside = True
    if best is None:
        if last_home is None and last_away is None:
            reason = "no trade in the previous 3 minutes"
        elif outside:
            reason = "outside 5 to 95 cents"
        else:
            reason = f"not {cents(edge)} cents under the model"
        return {"filled": False, "reason": reason, "fair": fair_home}
    side, limit, gap, fair = best
    filled = paper_edges.vwap_through(trades, side, act, span, limit, stake)
    base = {"side": side, "our_price": round(limit, 4), "fair": round(fair, 4), "gap": round(gap, 4)}
    if filled is None:
        return {**base, "filled": False, "reason": f"less than ${int(stake)} traded at our price"}
    price = filled["price"]
    if not live.PRICE_FLOOR <= price <= 1.0 - live.PRICE_FLOOR:
        return {**base, "filled": False, "reason": "outside 5 to 95 cents"}
    return {
        **base,
        "filled": True,
        "reason": "filled",
        "price": round(price, 4),
        "fill_at": filled["t"],
        "fill_model": "bid",
    }


def decide_buy(trades, model, act, horn, edge, stake, wait, size_window):
    """Taker buy. The first ask has `wait` seconds. The size has `size_window`."""
    trades = sorted(trades or [], key=lambda trade: trade["t"])
    buy_span = _span(act, horn, wait)
    size_span = _span(act, horn, size_window)
    fair_home = None if model is None else round(float(model), 4)
    if model is None:
        return {"filled": False, "reason": "no clock", "fair": None}
    if buy_span <= 0 or size_span <= 0:
        return {"filled": False, "reason": "the game ended before we could act", "fair": fair_home}
    home = paper_edges.first_buy(trades, "home", act, buy_span)
    away = paper_edges.first_buy(trades, "away", act, buy_span)
    best = None
    if home is not None and live.PRICE_FLOOR <= home["p"] <= 1.0 - live.PRICE_FLOOR:
        gap = model - home["p"]
        if gap > edge:
            best = ("home", home["p"], gap, home["t"], model)
    if away is not None and live.PRICE_FLOOR <= away["p"] <= 1.0 - live.PRICE_FLOOR:
        gap = (1.0 - model) - away["p"]
        if gap > edge and (best is None or gap > best[2]):
            best = ("away", away["p"], gap, away["t"], 1.0 - model)
    if best is None:
        reason = f"not {cents(edge)} cents under the model" if (home or away) else "no ask after we could act"
        return {"filled": False, "reason": reason, "fair": fair_home}
    side, price, gap, stamp, fair = best
    base = {"side": side, "our_price": round(price, 4), "fair": round(fair, 4), "gap": round(gap, 4)}
    if paper_edges.LIKELY:
        import likely
        if likely.decided_price(price):
            return {**base, "filled": False, "reason": "decided market"}
        dollars = likely.dollars_at(trades, side, act, size_span, price)
    else:
        dollars = paper_edges.notional_at_or_better(trades, side, act, size_span, price)
    if dollars + 1e-9 < stake:
        return {**base, "filled": False, "reason": f"less than ${int(stake)} traded at our price"}
    return {**base, "filled": True, "reason": "filled", "price": round(price, 4), "fill_at": stamp}


def at_detection_offer(prints, sides, detected, horn):
    """The period bid opened when we saw the goal. The detection second does not fill."""
    import paper_honest

    if detected is None:
        return {"filled": False, "reason": "no detection time"}
    return paper_wave8.offer(paper_honest.fills_after(prints, detected), sides, int(detected), horn)


def cents(edge: float) -> int:
    return int(round(edge * 100))


def _span(act, horn, window: int) -> int:
    if horn is None:
        return window
    if act >= horn:
        return 0
    return min(window, int(horn) - int(act))


def _box(log, key) -> dict:
    store = log.setdefault("wave10_decided", {})
    found = store.get(key)
    if not isinstance(found, dict):
        found = {"goal": [], "rest": [], "jump": [], "period": []}
        store[key] = found
    found.setdefault("goal", [])
    found.setdefault("rest", [])
    found.setdefault("jump", [])
    found.setdefault("period", [])
    found.setdefault("detect", [])
    return found


def _have(log, game_id, strategy: str) -> bool:
    for row in log.get("edges") or []:
        if str(row.get("game_id")) != str(game_id) or row.get("strategy") != strategy or not row.get("bet"):
            continue
        if row.get("replay"):
            continue
        return True
    return False


def _replay(date: str) -> bool:
    return bool(date) and date < LIVE_FROM


def _row(strategy, game, event_id, event_at, action_at, detect_at, outcome, maker: bool, bet: bool, stake: float, replay: bool):
    filled = bool(outcome.get("filled"))
    price = outcome.get("price")
    fee = 0.0
    if filled and price is not None:
        fee = paper_edges._fee(price, float(game.get("fee_rate") or 0.0), bool(game.get("taker_only")), maker, 1.0)
    row = {
        "id": f"{game['game_id']}:{strategy}:{event_id}",
        "strategy": strategy,
        "game_id": game["game_id"],
        "away": game.get("away"),
        "home": game.get("home"),
        "date": game.get("date"),
        "event_at": paper_edges.iso(event_at),
        "detect_at": paper_edges.iso(detect_at),
        "action_at": paper_edges.iso(action_at),
        "fill_at": paper_edges.iso(outcome.get("fill_at")),
        "side": outcome.get("side"),
        "label": outcome.get("label"),
        "period": outcome.get("period"),
        "ticker": outcome.get("ticker"),
        "our_price": outcome.get("our_price"),
        "price": price,
        "fair": outcome.get("fair"),
        "gap": outcome.get("gap"),
        "filled": filled,
        "reason": outcome.get("reason"),
        "bet": bool(bet and filled),
        "fee": fee,
        "stake": stake,
        "status": "open" if filled else "no-fill",
        "won": None,
        "profit": None,
        "replay": replay,
        "venue": "polymarket" if strategy != P12 else "kalshi",
    }
    if maker and filled:
        row["fill_model"] = "bid"
    return row


def _blank(reason, fair=None):
    return {"filled": False, "reason": reason, "fair": fair}


def goal_action(goal):
    """Later of 80 seconds after the goal and 30 seconds after we see it."""
    wall = goal.get("goal_time")
    detect = goal.get("detect_time")
    if wall is None or detect is None:
        return None
    return max(int(wall) + GOAL_LATE, int(detect) + DETECT_WAIT)


def advance(log: dict, games: list, now: float) -> None:
    """One pass. Writes the four new rows. Does not touch the older ones."""
    self_check()
    log.setdefault("edges", [])
    log["wave10_rules"] = RULES
    log.pop("wave10_error", None)
    import alert

    seen = set()
    for game in games or []:
        key = str(game.get("id"))
        if key in seen or key not in (log.get("joined") or {}):
            continue
        seen.add(key)
        if game.get("gameType") not in (None, 2):
            continue
        try:
            _money(log, game, now, alert)
            _periods(log, game, now, alert)
            _at_detection(log, game, now, alert)
        except Exception as error:
            log["wave10_error"] = f"{key}: {error}"[:300]
    tally(log)


def _money(log, game, now, alert) -> None:
    key = str(game["id"])
    box = _box(log, key)
    final = (game.get("gameState") or "") in alert.FINAL_STATES
    if final and not box.get("final_at"):
        box["final_at"] = int(now)
    give_up = bool(final and box.get("final_at") and now >= box["final_at"] + paper_edges.GIVE_UP_SECONDS)
    info = (log.get("games") or {}).get(key) or {}
    if not info.get("condition") or not info.get("token"):
        info = alert._book(log, game)
    goals = []
    known = []
    for goal in log.get("goals") or []:
        if str(goal.get("game_id")) != key:
            continue
        if alert.withheld(goal):
            continue
        if (goal.get("period_type") or "") != "REG":
            continue
        period = goal.get("period") or 0
        if not 1 <= period <= 3:
            continue
        if goal.get("skip") in ("not regulation", "no score on the play", alert.RESTART_SKIP):
            continue
        view = alert.clocked_goal(goal, log, now)
        goals.append(view)
        if view.get("goal_time") is not None:
            known.append(int(view["goal_time"]))
    goals.sort(key=lambda goal: (goal.get("goal_time") is None, goal.get("goal_time") or goal.get("detect_time") or 0))
    plays = []
    timeline = {}
    if info.get("espn_id"):
        try:
            payload = alert._espn_get(
                "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/summary?event=" + str(info["espn_id"]),
            )
            plays = payload.get("plays") or []
        except RuntimeError:
            plays = []
    try:
        import nhl
        timeline = live._timeline((nhl.fetch_play_by_play(game["id"]) or {}).get("plays"))
    except RuntimeError:
        timeline = {}
    faceoff, reg_end, game_end = paper_edges.bounds(plays)
    times = paper_edges.goal_clocks(known, paper_edges.scoring_times(plays))
    horn = game_end if final else None
    view = {
        "game_id": game["id"],
        "away": game.get("awayTeam", {}).get("abbrev") or info.get("away"),
        "home": game.get("homeTeam", {}).get("abbrev") or info.get("home"),
        "date": info.get("date") or (game.get("gameDate") or ""),
        "strength": info.get("strength"),
        "fee_rate": float(info.get("fee_rate") or 0.0),
        "taker_only": bool(info.get("taker_only")),
    }
    try:
        view["taker_only"] = paper_edges._taker_only(info, game)
    except RuntimeError:
        pass
    replay = _replay(view["date"])
    have = {GOAL: _have(log, game["id"], GOAL), REST: _have(log, game["id"], REST), JUMP: _have(log, game["id"], JUMP)}
    by_event = {paper_edges.event_key(goal): goal for goal in goals}

    def add(strategy, event_id, event_at, action_at, detect_at, outcome, maker, stake, seen_list, honest=None, detected=None):
        bet = bool(outcome.get("filled")) and not have[strategy]
        if outcome.get("filled"):
            have[strategy] = True
        row = _row(strategy, view, event_id, event_at, action_at, detect_at, outcome, maker, bet, stake, replay)
        alert.stamp_clock_source(row, by_event.get(str(event_id)))
        if strategy in (REST, JUMP):
            import paper_honest
            when = detect_at if strategy == REST else detected
            scored = honest if honest is not None else {"filled": False, "reason": outcome.get("reason")}
            paper_honest.attach(row, when, scored)
        import stopped
        if stopped.opens(strategy):
            log["edges"].append(row)
        seen_list.append(str(event_id))
        return row

    for goal in goals:
        event_id = paper_edges.event_key(goal)
        if event_id in box["goal"] and event_id in box["rest"]:
            continue
        moment = goal.get("goal_time")
        detect = goal.get("detect_time")
        if moment is None:
            if give_up and event_id not in box["goal"]:
                add(GOAL, event_id, None, None, detect, _blank("no wall clock"), False, GOAL_STAKE, box["goal"])
            if give_up and event_id not in box["rest"]:
                add(REST, event_id, None, None, detect, _blank("no wall clock"), True, REST_STAKE, box["rest"])
            if not give_up:
                break
            continue
        moment = int(moment)
        model = paper_edges.fair_at(
            view["strength"], goal.get("period"), goal.get("clock"),
            goal.get("home_score"), goal.get("away_score"), timeline, goal.get("situation"),
        )
        fair = None if model is None else round(model, 4)
        # Goal alert 6c. Do not act before 80 seconds, and do not commit
        # until a second goal would already have shown itself. An earlier
        # goal that is not ready yet blocks a later one from taking the bet.
        goal_waiting = False
        if event_id not in box["goal"]:
            act = goal_action(goal)
            ready_at = None if act is None else max(act + SIZE_WINDOW, moment + paper_edges.GOAL_GAP)
            if act is None or (ready_at is not None and now < ready_at and not give_up):
                goal_waiting = True
            elif paper_edges.later_goal(moment, times):
                add(GOAL, event_id, moment, act, detect, _blank("another goal within 2 minutes", fair), False, GOAL_STAKE, box["goal"])
            elif view["strength"] is None:
                add(GOAL, event_id, moment, act, detect, _blank("no opening price"), False, GOAL_STAKE, box["goal"])
            else:
                try:
                    pulled, complete, _kay = paper_edges._pull(alert, info, act - 5, act + SIZE_WINDOW + 5)
                except RuntimeError:
                    pulled, complete = None, False
                if not complete or pulled is None:
                    if give_up:
                        add(GOAL, event_id, moment, act, detect, _blank("trade list incomplete", fair), False, GOAL_STAKE, box["goal"])
                    else:
                        goal_waiting = True
                else:
                    outcome = decide_buy(pulled, model, act, horn, GOAL_EDGE, GOAL_STAKE, BUY_WAIT, SIZE_WINDOW)
                    add(GOAL, event_id, moment, act, detect, outcome, False, GOAL_STAKE, box["goal"])
        if event_id not in box["rest"]:
            act = moment + paper_edges.ACT_DELAY
            if now < moment + paper_edges.GOAL_GAP and not give_up:
                break
            import paper_honest
            if detect is not None and not give_up and not paper_honest.ready(now, detect, horn):
                break
            if paper_edges.later_goal(moment, times):
                add(REST, event_id, moment, act, detect, _blank("another goal within 2 minutes", fair), True, REST_STAKE, box["rest"])
            elif view["strength"] is None:
                add(REST, event_id, moment, act, detect, _blank("no opening price"), True, REST_STAKE, box["rest"])
            else:
                try:
                    pulled, complete, _kay = paper_edges._pull(
                        alert, info, act - paper_edges.STALE_SECONDS - 5,
                        paper_honest.cover_end(act + paper_edges.FILL_WINDOW + 5, detect),
                    )
                except RuntimeError:
                    pulled, complete = None, False
                if not complete or pulled is None:
                    if give_up:
                        add(REST, event_id, moment, act, detect, _blank("trade list incomplete", fair), True, REST_STAKE, box["rest"])
                    else:
                        break
                else:
                    outcome = decide_bid(pulled, model, act, horn, REST_EDGE, REST_STAKE)
                    honest = None
                    if detect is not None:
                        honest = decide_bid(
                            paper_honest.fills_after(pulled, detect), model, int(detect), horn, REST_EDGE, REST_STAKE,
                        )
                    add(REST, event_id, moment, act, detect, outcome, True, REST_STAKE, box["rest"], honest=honest)
        if goal_waiting:
            break

    _jumps(log, box, view, info, alert, now, give_up, final, plays, timeline, times, faceoff, reg_end, game_end, horn, have, replay)


def _jumps(log, box, view, info, alert, now, give_up, final, plays, timeline, times, faceoff, reg_end, game_end, horn, have, replay) -> None:
    if not info.get("condition") or not info.get("token") or faceoff is None:
        return
    joined = paper_edges.unix_of((log.get("joined") or {}).get(str(view["game_id"])))
    cursor = box.get("jump_cursor")
    if cursor is None:
        cursor = joined
    if box.get("jumps_closed"):
        return
    try:
        pulled, complete, _kay = paper_edges._pull(alert, info, int(cursor or now) - paper_edges.SHOCK_MAX_AGE - 5, int(now))
    except RuntimeError:
        pulled, complete = None, False
    if not complete or pulled is None:
        return
    ready_through = int(now) - paper_edges.SHOCK_GOAL_PAD
    if reg_end is not None:
        ready_through = min(ready_through, reg_end + paper_edges.SHOCK_GOAL_PAD)
    marks = paper_edges.jump_marks(pulled, times, faceoff, reg_end, joined)
    blocked = False
    for mark in marks:
        stamp = mark["t"]
        jump_id = f"{stamp}:{mark['price']:.4f}"
        if cursor is not None and stamp < int(cursor):
            continue
        if jump_id in box["jump"]:
            continue
        if stamp > ready_through and not give_up:
            box["jump_cursor"] = stamp
            blocked = True
            break
        seen_map = box.setdefault("jump_seen", {})
        if jump_id not in seen_map:
            seen_map[jump_id] = int(now)
        detected = int(seen_map[jump_id])
        import paper_honest
        if not give_up and not paper_honest.ready(now, detected, horn):
            box["jump_cursor"] = stamp
            blocked = True
            break
        act = int(stamp) + paper_edges.ACT_DELAY

        def _jump_row(outcome, bet, honest):
            row = _row(JUMP, view, jump_id, stamp, act, None, outcome, False, bet, JUMP_STAKE, replay)
            paper_honest.attach(row, detected, honest if honest is not None else {"filled": False, "reason": outcome.get("reason")})
            import stopped
            if stopped.keep(row):
                log["edges"].append(row)
            box["jump"].append(jump_id)

        if mark["blocked"]:
            _jump_row(_blank("a goal within 2 minutes"), False, None)
            continue
        play, why = paper_edges.state_before(plays, stamp)
        if play is None or view["strength"] is None:
            _jump_row(_blank(why or "no opening price"), False, None)
            continue
        model = paper_edges.fair_at(view["strength"], play["period"], play["clock"], play["home"], play["away"], timeline)
        outcome = decide_buy(pulled, model, act, horn, JUMP_EDGE, JUMP_STAKE, paper_edges.FILL_WINDOW, paper_edges.FILL_WINDOW)
        honest = decide_buy(
            paper_honest.fills_after(pulled, detected), model, detected, horn,
            JUMP_EDGE, JUMP_STAKE, paper_edges.FILL_WINDOW, paper_edges.FILL_WINDOW,
        )
        bet = bool(outcome.get("filled")) and not have[JUMP]
        if outcome.get("filled"):
            have[JUMP] = True
        _jump_row(outcome, bet, honest)
    if not blocked:
        box["jump_cursor"] = max(int(cursor or 0), ready_through)
    horizon = reg_end if reg_end is not None else game_end
    if final and (give_up or (horizon is not None and now >= horizon + paper_edges.SHOCK_GOAL_PAD)):
        box["jumps_closed"] = True


def _periods(log, game, now, alert) -> None:
    """Period winner after a goal in period 1 or period 2. The 8 cent, $50 bid."""
    import nhl

    key = str(game["id"])
    box = _box(log, key)
    final = (game.get("gameState") or "") in alert.FINAL_STATES
    info = (log.get("games") or {}).get(key) or {}
    date = info.get("date") or (game.get("gameDate") or "")
    opening = paper_wave8._opening(log, key)
    goals = []
    for goal in log.get("goals") or []:
        if str(goal.get("game_id")) != key:
            continue
        if not alert.regulation(goal) or goal.get("skip") == alert.RESTART_SKIP:
            continue
        if goal.get("period") not in (1, 2):
            continue
        goals.append(alert.clocked_goal(goal, log, now))
    goals.sort(key=lambda goal: (goal.get("goal_time") or goal.get("detect_time") or 0, str(goal.get("event_id"))))
    if not goals:
        if final and "none" not in box["period"]:
            _write_period(log, game, info, date, "none", None, {"filled": False, "reason": "no period 1 or 2 goal"}, final)
            box["period"].append("none")
        return
    plays = []
    if info.get("espn_id"):
        try:
            payload = alert._espn_get(
                "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/summary?event=" + str(info["espn_id"]),
            )
            plays = payload.get("plays") or []
        except RuntimeError:
            plays = []
    _starts, ends = paper_wave8.period_marks(plays)
    try:
        pbp = nhl.fetch_play_by_play(game["id"])
    except RuntimeError:
        pbp = None
    have = _have(log, game["id"], P12)
    for goal in goals:
        event = str(goal.get("event_id"))
        if event in box["period"]:
            continue
        period = goal.get("period")
        horn = ends.get(period)
        detect = goal.get("detect_time")
        moment = goal.get("goal_time")
        cancelled = paper_wave8._cancelled(goal, goals, pbp)
        if moment is None:
            if final:
                _write_period(log, game, info, date, event, None, {"filled": False, "reason": "no wall clock", "period": period}, final, detected=detect)
                _stamp_clock(log, game["id"], P12, event, goal)
                box["period"].append(event)
            break
        moment = int(moment)
        act = moment + paper_wave8.WINNER_OFFSET
        if not paper_wave8._cancel_ready(now, moment, horn, final, cancelled):
            break
        if cancelled:
            _write_period(log, game, info, date, event, act, {"filled": False, "reason": "another goal within 60 seconds", "period": period}, final, detected=detect)
            _stamp_clock(log, game["id"], P12, event, goal)
            box["period"].append(event)
            continue
        elapsed = live.elapsed_seconds(goal.get("clock") or "")
        if elapsed is None:
            if final:
                _write_period(log, game, info, date, event, act, {"filled": False, "reason": "no clock", "period": period}, final, detected=detect)
                _stamp_clock(log, game["id"], P12, event, goal)
                box["period"].append(event)
            break
        left = 20.0 - elapsed / 60.0
        if left < paper_wave8.MIN_LEFT:
            _write_period(log, game, info, date, event, act, {"filled": False, "reason": "under 1 minute left", "period": period}, final, detected=detect)
            _stamp_clock(log, game["id"], P12, event, goal)
            box["period"].append(event)
            continue
        if not paper_wave8._window_ready(now, act, horn, left, final):
            break
        import paper_honest
        if detect is not None and not final and not paper_honest.ready(now, detect, horn):
            break
        if opening is None:
            if final:
                _write_period(log, game, info, date, event, act, {"filled": False, "reason": "no opening price", "period": period}, final, detected=detect)
                _stamp_clock(log, game["id"], P12, event, goal)
                box["period"].append(event)
            break
        scored = paper_periods.period_score(pbp, goal.get("event_id")) if pbp is not None else None
        if scored is None or scored[0] != period:
            if final:
                why = "goal not on the play-by-play" if scored is None else "not a period 1 or 2 goal"
                _write_period(log, game, info, date, event, act, {"filled": False, "reason": why, "period": period}, final, detected=detect)
                _stamp_clock(log, game["id"], P12, event, goal)
                box["period"].append(event)
            break
        _period, home_goals, away_goals = scored
        table = paper_wave8._markets(log, game)
        tickers = (table.get("winner") or {}).get(str(period)) or {}
        if not tickers:
            if final or table.get("complete"):
                _write_period(log, game, info, date, event, act, {"filled": False, "reason": "no market", "period": period}, final, detected=detect)
                _stamp_clock(log, game["id"], P12, event, goal)
                box["period"].append(event)
            break
        home_rate, away_rate = paper_periods.split_rates(opening)
        state = paper_periods.period_state(home_rate, away_rate, period, elapsed, home_goals, away_goals)
        sides = paper_periods.winner_sides(state, tickers)
        probe = sides or [{"ticker": ticker} for ticker in tickers.values() if ticker]
        loaded, complete = paper_wave8._load(probe, act, horn)
        if loaded is None or not complete:
            if final:
                _write_period(log, game, info, date, event, act, {"filled": False, "reason": "trade list incomplete", "period": period}, final, detected=detect)
                _stamp_clock(log, game["id"], P12, event, goal)
                box["period"].append(event)
            break
        outcome = paper_wave8.offer(loaded, sides, act, horn)
        outcome["period"] = period
        honest = paper_wave8._honest_offer(probe, sides, goal.get("detect_time"), horn)
        _write_period(
            log, game, info, date, event, act, outcome, final,
            bet=not have and bool(outcome.get("filled")),
            detected=goal.get("detect_time"), honest=honest,
        )
        _stamp_clock(log, game["id"], P12, event, goal)
        if outcome.get("filled"):
            have = True
        box["period"].append(event)


def _stamp_clock(log, game_id, strategy, event, goal) -> None:
    import alert

    for row in reversed(log.get("edges") or []):
        if str(row.get("game_id")) != str(game_id):
            continue
        if row.get("strategy") != strategy:
            continue
        if str(row.get("id") or "").split(":")[-1] != str(event):
            continue
        alert.stamp_clock_source(row, goal)
        return


def _write_period(log, game, info, date, event, act, outcome, _final, bet=False, detected=None, honest=None) -> None:
    view = {
        "game_id": game["id"],
        "away": game.get("awayTeam", {}).get("abbrev") or info.get("away"),
        "home": game.get("homeTeam", {}).get("abbrev") or info.get("home"),
        "date": date,
        "fee_rate": 0.0,
        "taker_only": True,
    }
    row = _row(P12, view, event, act, act, None, outcome, True, bet, paper_wave8.STAKE, _replay(date))
    if row["filled"] and row["price"] is not None:
        row["fee"] = _period_fee(log, row["price"])
    import paper_honest
    scored = honest if honest is not None else {"filled": False, "reason": outcome.get("reason")}
    paper_honest.attach(row, detected, scored)
    import stopped
    if stopped.keep(row):
        log["edges"].append(row)


def _period_fee(log, price: float) -> float:
    """Maker fee from the period-winner series file. Zero when makers pay nothing."""
    fees = log.setdefault("wave10_fees", {})
    if "type" not in fees:
        try:
            fee_type, multiplier = paper_periods._series_fee("KXNHL1P")
            fees["type"] = fee_type
            fees["mult"] = multiplier
        except RuntimeError:
            return 0.0
    return round(paper_periods.maker_fee(price, fees.get("type") or "", float(fees.get("mult") or 1.0)), 4)


def _at_detection(log, game, now, alert) -> None:
    """Same 8 cent, $50, 60 second period bid. The bid opens when we see the goal."""
    import nhl

    key = str(game["id"])
    box = _box(log, key)
    final = (game.get("gameState") or "") in alert.FINAL_STATES
    info = (log.get("games") or {}).get(key) or {}
    date = info.get("date") or (game.get("gameDate") or "")
    opening = paper_wave8._opening(log, key)
    goals = []
    for goal in log.get("goals") or []:
        if str(goal.get("game_id")) != key or not alert.regulation(goal) or goal.get("skip") == alert.RESTART_SKIP:
            continue
        if goal.get("period") not in (1, 2):
            continue
        goals.append(alert.clocked_goal(goal, log, now))
    goals.sort(key=lambda goal: (goal.get("goal_time") or goal.get("detect_time") or 0, str(goal.get("event_id"))))
    if not goals:
        return
    plays = []
    if info.get("espn_id"):
        try:
            payload = alert._espn_get(
                "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/summary?event=" + str(info["espn_id"]),
            )
            plays = payload.get("plays") or []
        except RuntimeError:
            plays = []
    _starts, ends = paper_wave8.period_marks(plays)
    try:
        pbp = nhl.fetch_play_by_play(game["id"])
    except RuntimeError:
        pbp = None
    have = _have(log, game["id"], DETECT)
    replay = bool(final) or bool(date) and date < DETECT_FROM
    for goal in goals:
        event = str(goal.get("event_id"))
        if event in box["detect"]:
            continue
        period = goal.get("period")
        horn = ends.get(period)
        detect = goal.get("detect_time")
        moment = goal.get("goal_time")
        cancelled = paper_wave8._cancelled(goal, goals, pbp)
        if moment is None or detect is None:
            if final:
                _write_detect(log, game, info, date, event, detect, {"filled": False, "reason": "no wall clock" if moment is None else "no detection time", "period": period}, final, replay)
                _stamp_clock(log, game["id"], DETECT, event, goal)
                box["detect"].append(event)
            break
        moment = int(moment)
        detect = int(detect)
        if not paper_wave8._cancel_ready(now, moment, horn, final, cancelled):
            break
        if cancelled:
            _write_detect(log, game, info, date, event, detect, {"filled": False, "reason": "another goal within 60 seconds", "period": period}, final, replay)
            _stamp_clock(log, game["id"], DETECT, event, goal)
            box["detect"].append(event)
            continue
        elapsed = live.elapsed_seconds(goal.get("clock") or "")
        if elapsed is None:
            if final:
                _write_detect(log, game, info, date, event, detect, {"filled": False, "reason": "no clock", "period": period}, final, replay)
                _stamp_clock(log, game["id"], DETECT, event, goal)
                box["detect"].append(event)
            break
        left = 20.0 - elapsed / 60.0
        if left < paper_wave8.MIN_LEFT:
            _write_detect(log, game, info, date, event, detect, {"filled": False, "reason": "under 1 minute left", "period": period}, final, replay)
            _stamp_clock(log, game["id"], DETECT, event, goal)
            box["detect"].append(event)
            continue
        if not paper_wave8._window_ready(now, detect, horn, left, final):
            break
        if opening is None:
            if final:
                _write_detect(log, game, info, date, event, detect, {"filled": False, "reason": "no opening price", "period": period}, final, replay)
                _stamp_clock(log, game["id"], DETECT, event, goal)
                box["detect"].append(event)
            break
        scored = paper_periods.period_score(pbp, goal.get("event_id")) if pbp is not None else None
        if scored is None or scored[0] != period:
            if final:
                why = "goal not on the play-by-play" if scored is None else "not a period 1 or 2 goal"
                _write_detect(log, game, info, date, event, detect, {"filled": False, "reason": why, "period": period}, final, replay)
                _stamp_clock(log, game["id"], DETECT, event, goal)
                box["detect"].append(event)
            break
        _period, home_goals, away_goals = scored
        table = paper_wave8._markets(log, game)
        tickers = (table.get("winner") or {}).get(str(period)) or {}
        if not tickers:
            if final or table.get("complete"):
                _write_detect(log, game, info, date, event, detect, {"filled": False, "reason": "no market", "period": period}, final, replay)
                _stamp_clock(log, game["id"], DETECT, event, goal)
                box["detect"].append(event)
            break
        home_rate, away_rate = paper_periods.split_rates(opening)
        state = paper_periods.period_state(home_rate, away_rate, period, elapsed, home_goals, away_goals)
        sides = paper_periods.winner_sides(state, tickers)
        probe = sides or [{"ticker": ticker} for ticker in tickers.values() if ticker]
        loaded, complete = paper_wave8._load(probe, detect, horn)
        if loaded is None or not complete:
            if final:
                _write_detect(log, game, info, date, event, detect, {"filled": False, "reason": "trade list incomplete", "period": period}, final, replay)
                _stamp_clock(log, game["id"], DETECT, event, goal)
                box["detect"].append(event)
            break
        outcome = at_detection_offer(loaded, sides, detect, horn)
        outcome["period"] = period
        _write_detect(log, game, info, date, event, detect, outcome, final, replay, bet=not have and bool(outcome.get("filled")))
        _stamp_clock(log, game["id"], DETECT, event, goal)
        if outcome.get("filled"):
            have = True
        box["detect"].append(event)


def _write_detect(log, game, info, date, event, detected, outcome, _final, replay, bet=False) -> None:
    view = {
        "game_id": game["id"],
        "away": game.get("awayTeam", {}).get("abbrev") or info.get("away"),
        "home": game.get("homeTeam", {}).get("abbrev") or info.get("home"),
        "date": date,
        "fee_rate": 0.0,
        "taker_only": True,
    }
    row = _row(DETECT, view, event, detected, detected, detected, outcome, True, bet, paper_wave8.STAKE, replay)
    if row["filled"] and row["price"] is not None:
        row["fee"] = _period_fee(log, row["price"])
    import paper_honest
    paper_honest.attach(row, detected, outcome)
    import stopped
    if stopped.keep(row):
        log["edges"].append(row)


def settle(log: dict, games: list) -> int:
    """Grade filled rows. Moneyline uses the final. The period row uses that period."""
    import alert
    import nhl

    by_id = {}
    for game in games or []:
        by_id[game.get("id")] = game
        by_id[str(game.get("id"))] = game
    graded = 0
    books = {}
    for row in log.get("edges") or []:
        if row.get("strategy") not in SCORED or row.get("status") != "open" or not row.get("bet"):
            continue
        if row.get("replay"):
            continue
        game = by_id.get(row.get("game_id"))
        if not game or (game.get("gameState") or "") not in alert.FINAL_STATES:
            continue
        if not row.get("filled") or row.get("price") is None:
            continue
        if row["strategy"] in (P12, DETECT):
            game_id = game["id"]
            if game_id not in books:
                try:
                    books[game_id] = paper_periods.final_counts(
                        nhl.fetch_play_by_play(game_id),
                        game["homeTeam"]["id"],
                        game["awayTeam"]["id"],
                    )
                except RuntimeError:
                    continue
            period = row.get("period")
            if period not in books[game_id]:
                continue
            home_goals, away_goals = books[game_id][period]
            won = paper_periods._won(row, home_goals, away_goals)
            if won is None:
                continue
            row["period_home"] = home_goals
            row["period_away"] = away_goals
        else:
            if not row.get("side"):
                continue
            home_goals = alert._score(game.get("homeTeam"))
            away_goals = alert._score(game.get("awayTeam"))
            if home_goals is None or away_goals is None:
                continue
            won = home_goals > away_goals if row["side"] == "home" else away_goals > home_goals
            row["home_goals"] = home_goals
            row["away_goals"] = away_goals
        row["won"] = bool(won)
        row["profit"] = round(evaluate._bet_profit(row["price"], won) - float(row.get("fee") or 0.0), 4)
        row["status"] = "settled"
        graded += 1
    tally(log)
    return graded


def tally(log: dict) -> None:
    summary = {}
    for name in SCORED:
        rows = [
            row for row in (log.get("edges") or [])
            if row.get("strategy") == name and not row.get("replay")
        ]
        bets = [row for row in rows if row.get("bet")]
        profits = [
            row["profit"] for row in bets
            if row.get("status") == "settled" and row.get("profit") is not None
        ]
        money = strategies._money(profits, None, SEED[name])
        summary[name] = {
            "decisions": len(rows),
            "bets": len(bets),
            "no_fills": sum(1 for row in rows if not row.get("filled")),
            "open": sum(1 for row in bets if row.get("status") == "open"),
            "settled": len(profits),
            "roi": money["roi"],
        }
    log["wave10_summary"] = summary


def report(log: dict) -> None:
    summary = log.get("wave10_summary") or {}
    for name in SCORED:
        row = summary.get(name) or {}
        roi = row.get("roi")
        roi_text = "not graded yet" if roi is None else f"roi {roi * 100:+.1f}%"
        print(
            f"{name}: {row.get('bets') or 0} bets, {row.get('no_fills') or 0} no-fills, {roi_text}",
            flush=True,
        )
    if log.get("wave10_error"):
        print(f"Wave 10 strategies hit an error: {log['wave10_error']}", flush=True)
