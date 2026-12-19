"""Paper bets on a fast moneyline jump, confirmed by the NHL feed.

Frozen on 8 December 2026, before that night's first puck drop. The
rule is in docs/paper-rules.md under "Fast goal". This does not change the goal
alert, the resting bid, the price jump, the period rows, or the wave
10 rows. Nothing is sent and no order is placed.

The jump is 8 cents against the last home price that is at least 5
seconds older and at most 60 seconds older. Home and away tokens, and
Kalshi, fold into one home price. The bet clock is the jump. The score
comes from the goal the feed confirms. Both bids fill at our price once
$50 prints at or below that bid. 2026-12-14: fills at our bid, owner-approved.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import evaluate
import kalshi
import live
import paper_edges
import paper_periods
import paper_wave8
import paper_wave10
import strategies

NAME = "fast goal"
CONFIRM_NAME = "fast goal at confirm"
LIVE_FROM = "2026-12-08"
SEED = 8871

MOVE = 0.08
QUIET = 5
LOOKBACK = 60
DEBOUNCE = 45
CONFIRM = 120
HIT_AFTER = 45
EARLY = 5
FILL_WINDOW = 60
EDGE = 0.08
STAKE = 50.0
TAPE_SECONDS = 180


def self_check() -> None:
    """The frozen numbers, and a jump the rule must accept or ignore."""
    if MOVE != 0.08 or QUIET != 5 or LOOKBACK != 60 or DEBOUNCE != 45:
        raise RuntimeError("fast goal jump settings changed")
    if CONFIRM != 120 or HIT_AFTER != 45 or EARLY != 5 or FILL_WINDOW != 60:
        raise RuntimeError("fast goal window changed")
    if EDGE != 0.08 or STAKE != 50.0 or LIVE_FROM != "2026-12-08":
        raise RuntimeError("fast goal stake or start date changed")
    if paper_wave8.EDGE != 0.08 or paper_wave8.STAKE != 50 or paper_wave8.FILL_WINDOW != 60:
        raise RuntimeError("period bid settings changed under fast goal")
    if paper_wave8.MIN_LEFT != 1 or paper_wave8.PERIOD_GAP != 60:
        raise RuntimeError("period cancel settings changed under fast goal")
    if paper_edges.GOAL_GAP != 120:
        raise RuntimeError("moneyline cancel window changed under fast goal")
    quiet = series_of([
        {"t": 1000, "p": 0.50, "token": "home"},
        {"t": 1020, "p": 0.53, "token": "home"},
    ])
    if find_triggers(quiet):
        raise RuntimeError("a 3 cent move fired fast goal")
    jump = series_of([
        {"t": 1000, "p": 0.40, "token": "away"},
        {"t": 1020, "p": 0.32, "token": "away"},
        {"t": 1040, "p": 0.20, "token": "away"},
        {"t": 1080, "p": 0.40, "token": "away"},
    ])
    # Away 0.40 is home 0.60. Away 0.32 is home 0.68. That is +8 cents.
    # The next print is inside 45 seconds, so it is the same moment.
    # The print at 1080 is a new moment, home price back down.
    fired = find_triggers(jump)
    if [row["t"] for row in fired] != [1020, 1080]:
        raise RuntimeError(f"fast goal trigger times were {[row['t'] for row in fired]}")
    if round(fired[0]["move"], 2) != 0.08 or fired[0]["move"] <= 0:
        raise RuntimeError("fast goal read the away token the wrong way")
    if fired[1]["move"] >= 0:
        raise RuntimeError("fast goal missed the downward jump")


def series_of(trades) -> list:
    """One home price per second. An away print is one minus its price."""
    rows = []
    for trade in trades or []:
        price = _home_price(trade)
        if price is None or trade.get("t") is None:
            continue
        rows.append({"t": int(trade["t"]), "p": price})
    rows.sort(key=lambda trade: trade["t"])
    collapsed = []
    for trade in rows:
        if collapsed and collapsed[-1]["t"] == trade["t"]:
            collapsed[-1] = trade
        else:
            collapsed.append(trade)
    return collapsed


def find_triggers(series) -> list:
    """Jumps of 8 cents versus the last quote 5 to 60 seconds older."""
    found = []
    last_fire = None
    for index, trade in enumerate(series or []):
        prior = None
        for older in range(index - 1, -1, -1):
            age = trade["t"] - series[older]["t"]
            if age < QUIET:
                continue
            if age > LOOKBACK:
                break
            prior = series[older]
            break
        if prior is None:
            continue
        move = trade["p"] - prior["p"]
        if abs(move) + 1e-12 < MOVE:
            continue
        if last_fire is not None and trade["t"] - last_fire < DEBOUNCE:
            continue
        last_fire = trade["t"]
        found.append({
            "t": trade["t"],
            "move": move,
            "price": trade["p"],
            "prior": prior["p"],
            "age": trade["t"] - prior["t"],
        })
    return found


def proof(goals, series) -> dict:
    """Which logged goals this rule's jump would have caught. Not a bet."""
    fires = find_triggers(series)
    rows = []
    caught = set()
    for goal in goals or []:
        wall = goal.get("goal_time")
        if wall is None:
            rows.append({"goal": goal, "trigger": None, "lead": None})
            continue
        wall = int(wall)
        chosen = _trigger_for(wall, fires)
        if chosen is None:
            rows.append({"goal": goal, "trigger": None, "lead": None, "lag": None})
            continue
        caught.add(chosen["t"])
        lead = None
        if goal.get("detect_time") is not None:
            lead = int(goal["detect_time"]) - chosen["t"]
        rows.append({
            "goal": goal,
            "trigger": chosen,
            "lead": lead,
            "lag": chosen["t"] - wall,
        })
    false = [fire for fire in fires if fire["t"] not in caught and not _near_goal(fire, goals)]
    hits = [row for row in rows if row.get("trigger")]
    return {"fires": fires, "rows": rows, "hits": hits, "false": false}


def _trigger_for(wall: int, fires: list):
    after = [fire for fire in fires if 0 < fire["t"] - wall <= HIT_AFTER]
    before = [fire for fire in fires if 0 <= wall - fire["t"] <= EARLY]
    if after:
        return min(after, key=lambda fire: fire["t"])
    if before:
        return max(before, key=lambda fire: fire["t"])
    return None


def _near_goal(fire, goals) -> bool:
    for goal in goals or []:
        wall = goal.get("goal_time")
        if wall is None:
            continue
        wall = int(wall)
        if 0 < fire["t"] - wall <= HIT_AFTER or 0 <= wall - fire["t"] <= EARLY:
            return True
    return False


def _home_price(trade):
    try:
        price = float(trade["p"])
    except (TypeError, ValueError, KeyError):
        return None
    if trade.get("token") == "home":
        return price
    if trade.get("token") == "away":
        return 1.0 - price
    return None


def _box(log, key) -> dict:
    store = log.setdefault("fast_state", {})
    found = store.get(key)
    if not isinstance(found, dict):
        found = {"cursor": None, "tape": [], "pending": [], "done": []}
        store[key] = found
    found.setdefault("tape", [])
    found.setdefault("pending", [])
    found.setdefault("done", [])
    return found


def _have(log, game_id, market: str, strategy: str | None = None) -> bool:
    strategy = strategy or NAME
    for row in log.get("edges") or []:
        if str(row.get("game_id")) != str(game_id) or row.get("strategy") != strategy:
            continue
        if row.get("market") != market or not row.get("bet") or row.get("replay"):
            continue
        return True
    return False


def _done(box, stamp, market) -> bool:
    return f"{int(stamp)}:{market}" in box["done"]


def _mark(box, stamp, market) -> None:
    token = f"{int(stamp)}:{market}"
    if token not in box["done"]:
        box["done"].append(token)


def _confirm_token(stamp, market) -> str:
    return f"confirm:{int(stamp)}:{market}"


def _confirm_done(box, stamp, market) -> bool:
    return _confirm_token(stamp, market) in box["done"]


def _confirm_mark(box, stamp, market) -> None:
    token = _confirm_token(stamp, market)
    if token not in box["done"]:
        box["done"].append(token)


def _old_done(box, trigger) -> bool:
    return _done(box, trigger["t"], "moneyline") and _done(box, trigger["t"], "period")


def _confirm_finished(box, trigger) -> bool:
    return _confirm_done(box, trigger["t"], "moneyline") and _confirm_done(box, trigger["t"], "period")


def _goals(log, game_id) -> list:
    import alert

    rows = []
    for goal in log.get("goals") or []:
        if str(goal.get("game_id")) != str(game_id):
            continue
        if not alert.regulation(goal) or goal.get("skip") == alert.RESTART_SKIP:
            continue
        rows.append(goal)
    rows.sort(key=lambda goal: (goal.get("goal_time") or goal.get("detect_time") or 0, str(goal.get("event_id"))))
    return rows


def _ordered(goals):
    return sorted(
        goals or [],
        key=lambda goal: (goal.get("goal_time") or goal.get("detect_time") or 0, str(goal.get("event_id"))),
    )


def _scored_side(goal, goals):
    """Who the score says scored. None when the score did not move by one."""
    if goal.get("home_score") is None or goal.get("away_score") is None:
        return None
    prev_home, prev_away = 0, 0
    for other in _ordered(goals):
        if str(other.get("event_id")) == str(goal.get("event_id")):
            break
        if other.get("home_score") is None or other.get("away_score") is None:
            continue
        prev_home = int(other["home_score"])
        prev_away = int(other["away_score"])
    home = int(goal["home_score"]) - prev_home
    away = int(goal["away_score"]) - prev_away
    if home == 1 and away == 0:
        return "home"
    if away == 1 and home == 0:
        return "away"
    return None


def _without_jump(trades, trigger_t):
    """The fill window opens the second after the jump, like a period bid."""
    moment = int(trigger_t)
    return [row for row in trades or [] if row.get("t") != moment]


def _fallback_ready(goal) -> bool:
    """True when a missing ESPN wall clock may be scored from detect_time."""
    if not isinstance(goal, dict) or goal.get("goal_time") is not None:
        return False
    if goal.get("detect_time") is None:
        return False
    if goal.get("clock_source") == "detect_time":
        return True
    return bool(goal.get("espn_error"))


def _clock_views(log, goals, now) -> list:
    """Scoring views. The stored goal_time stays empty for the morning backfill."""
    import alert

    views = []
    error = (log or {}).get("espn_error")
    for goal in goals or []:
        view = dict(goal)
        if view.get("goal_time") is None:
            _moment, source = alert.effective_goal_time(goal, log, now)
            if source == "detect_time":
                view["clock_source"] = "detect_time"
                if error:
                    view["espn_error"] = error
        views.append(view)
    return views


def _goal_moment(goal):
    """ESPN wall clock, or detect_time when the wall clock is missing."""
    if not isinstance(goal, dict):
        return None
    moment = goal.get("goal_time")
    if moment is None:
        moment = goal.get("detect_time")
    if moment is None:
        return None
    try:
        return int(moment)
    except (TypeError, ValueError):
        return None


def _matches(trigger, goal) -> bool:
    wall = goal.get("goal_time")
    detect = goal.get("detect_time")
    if detect is None:
        return False
    lead = int(detect) - int(trigger["t"])
    if wall is None:
        if not _fallback_ready(goal):
            return False
        return 0 <= lead <= CONFIRM
    lag = int(trigger["t"]) - int(wall)
    if not (-EARLY <= lag <= HIT_AFTER):
        return False
    if lead < 0 or lead > CONFIRM:
        return False
    return True


def _clock_pending(trigger, goals, now, final) -> bool:
    """A goal arrived on the feed and its wall clock is not in yet."""
    if final or now > int(trigger["t"]) + CONFIRM + 30:
        return False
    for goal in goals:
        detect = goal.get("detect_time")
        if detect is None or goal.get("goal_time") is not None:
            continue
        if _fallback_ready(goal):
            continue
        if abs(int(detect) - int(trigger["t"])) <= CONFIRM:
            return True
    return False


def confirm_goal(trigger, goals):
    """The regulation goal this jump belongs to, or None."""
    want = "home" if trigger["move"] > 0 else "away"
    best = None
    for goal in goals:
        if not _matches(trigger, goal):
            continue
        if _scored_side(goal, goals) != want:
            continue
        if best is None or int(goal["detect_time"]) < int(best["detect_time"]):
            best = goal
    return best


def _later(goal, goals, gap: int, pbp=None) -> bool:
    moment = _goal_moment(goal)
    if moment is None:
        return False
    for other in goals:
        if str(other.get("event_id")) == str(goal.get("event_id")):
            continue
        other_moment = _goal_moment(other)
        if other_moment is None:
            continue
        delta = other_moment - moment
        if delta <= paper_edges.TWIN_SECONDS:
            continue
        if 0 < delta <= gap:
            if pbp is not None and not paper_edges._feed_goal(pbp, other.get("event_id")):
                continue
            return True
    return False


def _ready_at(now, act, goal, final: bool, gap: int) -> bool:
    if final:
        return True
    wall = goal.get("goal_time") or goal.get("detect_time")
    if wall is None or act is None:
        return False
    return now >= int(act) + FILL_WINDOW and now >= int(wall) + gap


def _ready(now, trigger, goal, final: bool, gap: int) -> bool:
    return _ready_at(now, int(trigger["t"]), goal, final, gap)


def advance(log: dict, games: list, now: float) -> None:
    """One pass. New jumps are read on this tick. The heavy books are not."""
    self_check()
    import alert

    log.setdefault("edges", [])
    live_games = []
    for game in games or []:
        key = str(game["id"])
        if key not in (log.get("joined") or {}):
            continue
        if (game.get("gameState") or "") in alert.FINAL_STATES:
            continue
        live_games.append(game)
    fetched = _fetch_all(live_games, log, now)
    for game in live_games:
        _scan(log, game, now, fetched.get(str(game["id"])))
    _resolve(log, games, now)
    settle(log, games)


def _fetch_all(games, log, now) -> dict:
    if not games:
        return {}
    import alert

    start = int(now) - TAPE_SECONDS
    end = int(now) + 5
    jobs = []
    for game in games:
        info = alert._book(log, game)
        jobs.append((str(game["id"]), info))
    if len(jobs) == 1:
        key, info = jobs[0]
        return {key: _pull(info, start, end)}
    from concurrent.futures import ThreadPoolExecutor

    found = {}
    with ThreadPoolExecutor(max_workers=min(8, len(jobs))) as pool:
        keyed = pool.map(lambda job: (job[0], _pull(job[1], start, end)), jobs)
        for key, pulled in keyed:
            found[key] = pulled
    return found


def _pull(info, start, end):
    """Recent moneyline prints. None when neither book answered."""
    import alert

    trades = []
    ok = False
    if info.get("condition") and info.get("token"):
        try:
            rows, _complete = alert._trades(
                f"https://data-api.polymarket.com/v2/trades?condition={info['condition']}&limit=1000",
                "Polymarket",
                start,
                end,
                lambda row: alert._strip_poly(row, info["token"], info.get("away_token") or ""),
            )
            ok = True
            for row in rows or []:
                row["venue"] = "polymarket"
            trades.extend(rows or [])
        except RuntimeError:
            pass
    if info.get("ticker"):
        try:
            rows, _complete = alert._trades(
                f"{kalshi.BASE}/markets/trades?ticker={info['ticker']}&limit=1000",
                "Kalshi",
                start,
                end,
                alert._strip_kalshi,
            )
            ok = True
            for row in rows or []:
                row["venue"] = "kalshi"
            trades.extend(rows or [])
        except RuntimeError:
            pass
    if not ok:
        return None
    return trades


def _scan(log, game, now, pulled) -> None:
    if pulled is None:
        return
    box = _box(log, str(game["id"]))
    seen = {
        (row["t"], row.get("token"), round(float(row["p"]), 4), row.get("venue"))
        for row in box["tape"]
    }
    for trade in pulled:
        if trade.get("t") is None or trade.get("p") is None:
            continue
        key = (int(trade["t"]), trade.get("token"), round(float(trade["p"]), 4), trade.get("venue"))
        if key in seen:
            continue
        seen.add(key)
        box["tape"].append(trade)
    floor = int(now) - TAPE_SECONDS
    box["tape"] = [trade for trade in box["tape"] if int(trade["t"]) >= floor]
    if box.get("cursor") is None:
        newest = max((int(trade["t"]) for trade in box["tape"]), default=int(now))
        box["cursor"] = newest
        return
    fresh = [fire for fire in find_triggers(series_of(box["tape"])) if fire["t"] > int(box["cursor"])]
    pending = {int(item["t"]) for item in box["pending"]}
    for fire in fresh:
        if fire["t"] in pending:
            continue
        box["pending"].append(fire)
        pending.add(fire["t"])
    if box["tape"]:
        box["cursor"] = max(int(box["cursor"]), max(int(trade["t"]) for trade in box["tape"]))


def _resolve(log, games, now) -> None:
    import alert

    by_id = {str(game["id"]): game for game in games or []}
    for key, box in list((log.get("fast_state") or {}).items()):
        game = by_id.get(str(key))
        if game is None or not box.get("pending"):
            continue
        final = (game.get("gameState") or "") in alert.FINAL_STATES
        goals = _clock_views(log, _goals(log, game["id"]), now)
        still = []
        for trigger in box["pending"]:
            if _old_done(box, trigger) and _confirm_finished(box, trigger):
                continue
            goal = confirm_goal(trigger, goals)
            if goal is None:
                if _clock_pending(trigger, goals, now, final):
                    still.append(trigger)
                    continue
                if final or now > int(trigger["t"]) + CONFIRM:
                    _drop(log, game, trigger, "no goal on the feed")
                    _confirm_mark(box, trigger["t"], "moneyline")
                    _confirm_mark(box, trigger["t"], "period")
                else:
                    still.append(trigger)
                continue
            held = False
            if not _old_done(box, trigger):
                if not _place(log, game, trigger, goal, goals, now, final):
                    held = True
            if not _confirm_finished(box, trigger):
                if not _place_confirm(log, game, trigger, goal, goals, now, final):
                    held = True
            if held:
                still.append(trigger)
        box["pending"] = still


def _drop(log, game, trigger, reason) -> None:
    import alert

    info = alert._book(log, game)
    box = _box(log, str(game["id"]))
    for market in ("moneyline", "period"):
        if _done(box, trigger["t"], market):
            continue
        _write(log, game, info, trigger, None, market, {"filled": False, "reason": reason}, False)
        _mark(box, trigger["t"], market)


def _place(log, game, trigger, goal, goals, now, final) -> bool:
    """Write the rows whose windows have closed. False when one is still open."""
    import alert

    info = alert._book(log, game)
    box = _box(log, str(game["id"]))
    money_ready = _done(box, trigger["t"], "moneyline") or _ready(now, trigger, goal, final, paper_edges.GOAL_GAP)
    period_ready = _done(box, trigger["t"], "period") or _ready(now, trigger, goal, final, paper_wave8.PERIOD_GAP)
    if not money_ready and not period_ready:
        return False
    pbp = _sheet(game)
    if money_ready and not _done(box, trigger["t"], "moneyline"):
        if not _moneyline(log, game, info, trigger, goal, goals, final, pbp):
            return False
    if period_ready and not _done(box, trigger["t"], "period"):
        if not _period(log, game, info, trigger, goal, goals, final, pbp):
            return False
    return _done(box, trigger["t"], "moneyline") and _done(box, trigger["t"], "period")


def _place_confirm(log, game, trigger, goal, goals, now, final) -> bool:
    """Same bids as fast goal. The clock is the feed's confirm time."""
    import alert

    detect = None if goal is None else goal.get("detect_time")
    if detect is None:
        return False
    act = int(detect)
    info = alert._book(log, game)
    box = _box(log, str(game["id"]))
    money_ready = _confirm_done(box, trigger["t"], "moneyline") or _ready_at(
        now, act, goal, final, paper_edges.GOAL_GAP
    )
    period_ready = _confirm_done(box, trigger["t"], "period") or _ready_at(
        now, act, goal, final, paper_wave8.PERIOD_GAP
    )
    if not money_ready and not period_ready:
        return False
    pbp = _sheet(game)
    if money_ready and not _confirm_done(box, trigger["t"], "moneyline"):
        if not _moneyline(
            log, game, info, trigger, goal, goals, final, pbp, act=act, strategy=CONFIRM_NAME
        ):
            return False
    if period_ready and not _confirm_done(box, trigger["t"], "period"):
        if not _period(
            log, game, info, trigger, goal, goals, final, pbp, act=act, strategy=CONFIRM_NAME
        ):
            return False
    return _confirm_finished(box, trigger)


def _sheet(game):
    import nhl

    try:
        return nhl.fetch_play_by_play(game["id"]) or {}
    except RuntimeError:
        return None


def _moneyline(log, game, info, trigger, goal, goals, final, pbp=None, *, act=None, strategy=None) -> bool:
    box = _box(log, str(game["id"]))
    opened = int(trigger["t"] if act is None else act)
    strategy = strategy or NAME

    def finish(outcome, bet):
        _write(log, game, info, trigger, goal, "moneyline", outcome, bet, strategy=strategy, act=opened)
        if strategy == CONFIRM_NAME:
            _confirm_mark(box, trigger["t"], "moneyline")
        else:
            _mark(box, trigger["t"], "moneyline")

    if _later(goal, goals, paper_edges.GOAL_GAP, pbp):
        finish({"filled": False, "reason": "another goal within 2 minutes"}, False)
        return True
    if info.get("strength") is None:
        finish({"filled": False, "reason": "no opening price"}, False)
        return True
    model = _model(info, goal, game)
    if model is None:
        finish({"filled": False, "reason": "no clock"}, False)
        return True
    if not info.get("condition") or not info.get("token"):
        finish({"filled": False, "reason": "no Polymarket moneyline"}, False)
        return True
    pulled = _money_trades(info, opened, final)
    if pulled is None:
        return False
    trades, complete = pulled
    if not complete:
        finish({"filled": False, "reason": "trade list incomplete"}, False)
        return True
    outcome = paper_wave10.decide_bid(
        _without_jump(trades, opened), model, opened, None, EDGE, STAKE,
    )
    bet = bool(outcome.get("filled")) and not _have(log, game["id"], "moneyline", strategy)
    finish(outcome, bet)
    return True


def _money_trades(info, act, final):
    import alert

    try:
        rows, complete = alert._trades(
            f"https://data-api.polymarket.com/v2/trades?condition={info['condition']}&limit=1000",
            "Polymarket",
            act - paper_edges.STALE_SECONDS,
            act + FILL_WINDOW,
            lambda row: alert._strip_poly(row, info["token"], info.get("away_token") or ""),
        )
    except RuntimeError:
        if not final:
            return None
        return [], False
    if not complete and not final:
        return None
    return rows or [], bool(complete)


def _model(info, goal, game):
    import nhl

    try:
        payload = nhl.fetch_play_by_play(game["id"])
    except RuntimeError:
        payload = {}
    timeline = live._timeline((payload or {}).get("plays"))
    return paper_edges.fair_at(
        info.get("strength"),
        goal.get("period"),
        goal.get("clock"),
        goal.get("home_score"),
        goal.get("away_score"),
        timeline,
        goal.get("situation"),
    )


def _period(log, game, info, trigger, goal, goals, final, pbp=None, *, act=None, strategy=None) -> bool:
    box = _box(log, str(game["id"]))
    opened = int(trigger["t"] if act is None else act)
    strategy = strategy or NAME
    period = goal.get("period")
    outcome = {"filled": False, "reason": "no clock", "period": period}
    elapsed = live.elapsed_seconds(goal.get("clock") or "")
    if _later(goal, goals, paper_wave8.PERIOD_GAP, pbp):
        outcome = {"filled": False, "reason": "another goal within 60 seconds", "period": period}
    elif elapsed is None:
        outcome = {"filled": False, "reason": "no clock", "period": period}
    elif 20.0 - elapsed / 60.0 < paper_wave8.MIN_LEFT:
        outcome = {"filled": False, "reason": "under 1 minute left", "period": period}
    elif info.get("opening") is None:
        outcome = {"filled": False, "reason": "no opening price", "period": period}
    else:
        placed = _period_fill(log, game, info, trigger, goal, elapsed, final, act=opened)
        if placed is None:
            return False
        outcome = placed
    bet = bool(outcome.get("filled")) and not _have(log, game["id"], "period", strategy)
    _write(log, game, info, trigger, goal, "period", outcome, bet, strategy=strategy, act=opened)
    if strategy == CONFIRM_NAME:
        _confirm_mark(box, trigger["t"], "period")
    else:
        _mark(box, trigger["t"], "period")
    return True


def _period_fill(log, game, info, trigger, goal, elapsed, final, act=None):
    import alert
    import nhl

    period = goal.get("period")
    try:
        pbp = nhl.fetch_play_by_play(game["id"])
    except RuntimeError:
        return None if not final else {"filled": False, "reason": "goal not on the play-by-play", "period": period}
    scored = paper_periods.period_score(pbp, goal.get("event_id"))
    if scored is None or scored[0] != period:
        if not final:
            return None
        why = "goal not on the play-by-play" if scored is None else "not a regulation period"
        return {"filled": False, "reason": why, "period": period}
    _number, home_goals, away_goals = scored
    horn = _horn(info, period)
    table = paper_wave8._markets(log, game)
    tickers = (table.get("winner") or {}).get(str(period)) or {}
    if not tickers:
        if final or table.get("complete"):
            return {"filled": False, "reason": "no market", "period": period}
        return None
    home_rate, away_rate = paper_periods.split_rates(info["opening"])
    state = paper_periods.period_state(home_rate, away_rate, int(period), elapsed, home_goals, away_goals)
    sides = paper_periods.winner_sides(state, tickers)
    probe = sides or [{"ticker": ticker} for ticker in tickers.values() if ticker]
    opened = int(trigger["t"] if act is None else act)
    loaded, complete = paper_wave8._load(probe, opened, horn)
    if loaded is None or not complete:
        if final:
            return {"filled": False, "reason": "trade list incomplete", "period": period}
        return None
    span = paper_wave8._window(opened, horn)
    if span is None or span <= 0:
        return {"filled": False, "reason": "late", "period": period}
    outcome = paper_periods.decide(_without_jump(loaded, opened), sides, opened, span)
    outcome["period"] = period
    return outcome


def _horn(info, period):
    import alert

    if not info.get("espn_id"):
        return None
    try:
        payload = alert.fetch.fetch_json(
            "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/summary?event=" + str(info["espn_id"]),
            "ESPN",
        )
    except RuntimeError:
        return None
    _starts, ends = paper_wave8.period_marks(payload.get("plays") or [])
    return ends.get(period)


def _write(log, game, info, trigger, goal, market, outcome, bet, *, strategy=None, act=None) -> None:
    strategy = strategy or NAME
    import stopped
    if not stopped.opens(strategy):
        return
    date = info.get("date") or (game.get("gameDate") or "")
    replay = bool(date) and date < LIVE_FROM
    detect = None if goal is None else goal.get("detect_time")
    lead = None
    if detect is not None:
        lead = int(detect) - int(trigger["t"])
    price = outcome.get("price")
    filled = bool(outcome.get("filled"))
    fee = 0.0
    if filled and price is not None:
        if market == "period":
            fee = _period_fee(log, price)
        else:
            fee = paper_edges._fee(price, float(info.get("fee_rate") or 0.0), bool(info.get("taker_only")), True, 1.0)
    stamp = int(trigger["t"] if act is None else act)
    if strategy == CONFIRM_NAME and (detect is None or stamp < int(detect)):
        raise RuntimeError("confirm action before detection")
    log["edges"].append({
        "id": f"{game['id']}:{strategy}:{market}:{stamp}",
        "strategy": strategy,
        "market": market,
        "game_id": game["id"],
        "away": info.get("away") or game.get("awayTeam", {}).get("abbrev"),
        "home": info.get("home") or game.get("homeTeam", {}).get("abbrev"),
        "date": date,
        "event_at": paper_edges.iso(None if goal is None else (goal.get("goal_time") or detect)),
        "detect_at": paper_edges.iso(detect),
        "action_at": paper_edges.iso(stamp),
        "fill_at": paper_edges.iso(outcome.get("fill_at")),
        "lead_seconds": lead,
        "move": round(float(trigger["move"]), 4),
        "side": outcome.get("side"),
        "label": outcome.get("label"),
        "period": outcome.get("period") if outcome.get("period") is not None else (None if goal is None else goal.get("period")),
        "ticker": outcome.get("ticker"),
        "our_price": outcome.get("our_price"),
        "price": price,
        "fair": outcome.get("fair"),
        "gap": outcome.get("gap"),
        "filled": filled,
        "reason": outcome.get("reason"),
        "bet": bool(bet and filled),
        "fee": fee,
        "stake": STAKE,
        "status": "open" if filled else "no-fill",
        "won": None,
        "profit": None,
        "replay": replay,
        "venue": "kalshi" if market == "period" else "polymarket",
    })
    if goal is not None:
        import alert
        alert.stamp_clock_source(log["edges"][-1], goal)
    if filled:
        log["edges"][-1]["fill_model"] = "bid"


def _period_fee(log, price: float) -> float:
    fees = log.setdefault("fast_fees", {})
    if "type" not in fees:
        try:
            fee_type, multiplier = paper_periods._series_fee("KXNHL1P")
            fees["type"] = fee_type
            fees["mult"] = multiplier
        except RuntimeError:
            return 0.0
    return round(paper_periods.maker_fee(price, fees.get("type") or "", float(fees.get("mult") or 1.0)), 4)


def settle(log: dict, games: list) -> int:
    """Grade filled fast-goal bets. The period row uses that period's score."""
    import alert
    import nhl

    by_id = {}
    for game in games or []:
        by_id[game.get("id")] = game
        by_id[str(game.get("id"))] = game
    graded = 0
    books = {}
    for row in log.get("edges") or []:
        if row.get("strategy") not in (NAME, CONFIRM_NAME) or row.get("status") != "open" or not row.get("bet"):
            continue
        if row.get("replay"):
            continue
        game = by_id.get(row.get("game_id"))
        if not game or (game.get("gameState") or "") not in alert.FINAL_STATES:
            continue
        if not row.get("filled") or row.get("price") is None:
            continue
        if row.get("market") == "period":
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


def _summary(log: dict, strategy: str) -> dict:
    rows = [
        row for row in (log.get("edges") or [])
        if row.get("strategy") == strategy and not row.get("replay")
    ]
    bets = [row for row in rows if row.get("bet")]
    profits = [row["profit"] for row in bets if row.get("status") == "settled" and row.get("profit") is not None]
    money = strategies._money(profits, None, SEED)
    leads = [row["lead_seconds"] for row in rows if row.get("lead_seconds") is not None]
    return {
        "decisions": len(rows),
        "bets": len(bets),
        "no_fills": sum(1 for row in rows if not row.get("filled")),
        "open": sum(1 for row in bets if row.get("status") == "open"),
        "settled": len(profits),
        "roi": money["roi"],
        "lead_median": _median(leads),
        "moneyline_bets": sum(1 for row in bets if row.get("market") == "moneyline"),
        "period_bets": sum(1 for row in bets if row.get("market") == "period"),
    }


def tally(log: dict) -> None:
    log["fast_summary"] = _summary(log, NAME)
    log["confirm_summary"] = _summary(log, CONFIRM_NAME)


def _report_one(name: str, row: dict) -> None:
    roi = row.get("roi")
    roi_text = "not graded yet" if roi is None else f"roi {roi * 100:+.1f}%"
    lead = row.get("lead_median")
    lead_text = "no confirmed jump yet" if lead is None else f"median lead {lead}s"
    print(
        f"{name}: {row.get('bets') or 0} bets, {row.get('no_fills') or 0} no-fills, {roi_text}, {lead_text}",
        flush=True,
    )


def report(log: dict) -> None:
    _report_one(NAME, log.get("fast_summary") or {})
    _report_one(CONFIRM_NAME, log.get("confirm_summary") or {})
    if log.get("fast_error"):
        print(f"Fast goal hit an error: {log['fast_error']}", flush=True)


def prove_confirm() -> list:
    """Rows for the confirm rule. Action time is the detection time."""
    import paper_wave10

    log = {"edges": []}
    cases = ((980, 1000), (1000, 1000), (900, 1020), (1100, 1150))
    for jump, detect in cases:
        trigger = {"t": jump, "move": 0.08}
        goal = {"detect_time": detect, "goal_time": detect - 4, "period": 1}
        game = {"id": f"g{jump}", "gameDate": "2026-12-10"}
        info = {"away": "DET", "home": "NJD", "date": "2026-12-10"}
        for market in ("moneyline", "period"):
            _write(
                log, game, info, trigger, goal, market,
                {"filled": False, "reason": "dry"}, False,
                strategy=CONFIRM_NAME, act=detect,
            )
    # A print on the detection second does not fill. The next second can.
    model = 0.50
    on_second = [
        {"t": 990, "token": "home", "p": 0.40, "s": 10},
        {"t": 1000, "token": "home", "p": 0.40, "s": 200},
    ]
    later = on_second + [{"t": 1001, "token": "home", "p": 0.40, "s": 200}]
    blocked = paper_wave10.decide_bid(_without_jump(on_second, 1000), model, 1000, None, EDGE, STAKE)
    filled = paper_wave10.decide_bid(_without_jump(later, 1000), model, 1000, None, EDGE, STAKE)
    if blocked.get("filled"):
        raise RuntimeError("a print on the detection second filled the confirm bid")
    if not filled.get("filled") or int(filled.get("fill_at")) < 1000:
        raise RuntimeError("the confirm bid did not fill after detection")
    trigger = {"t": 980, "move": 0.08}
    goal = {"detect_time": 1000, "goal_time": 996, "period": 1}
    game = {"id": "fill", "gameDate": "2026-12-10"}
    info = {"away": "DET", "home": "NJD", "date": "2026-12-10", "fee_rate": 0.0}
    _write(
        log, game, info, trigger, goal, "moneyline", filled, True,
        strategy=CONFIRM_NAME, act=1000,
    )
    bad = []
    for row in log["edges"]:
        if row.get("strategy") != CONFIRM_NAME:
            continue
        action = paper_edges.unix_of(row["action_at"])
        detect = paper_edges.unix_of(row["detect_at"])
        print(
            f"{row['id']} action {row['action_at']} detect {row['detect_at']} "
            f"fill {row.get('fill_at')}",
            flush=True,
        )
        if detect is None or action is None or action < detect:
            bad.append(row["id"])
    if bad:
        raise RuntimeError(f"confirm action before detection: {bad}")
    return log["edges"]


def _median(values):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[len(ordered) // 2]


if __name__ == "__main__":
    self_check()
    print("fast goal self check passed")
