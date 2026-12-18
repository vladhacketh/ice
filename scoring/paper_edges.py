"""Two paper strategies beside the goal alert. No real orders.

Frozen on 3 December 2026, before that night's games, from the rules in
the edge study. Do not move a cutoff because a night looks good or bad.

The goal alert in alert.py is a different rule. This file does not change
it. The puck-line fade is not touched either.

Both strategies use the live win model: the last home price before the
opening faceoff, then the score, the clock, and the manpower. The
manpower code is away goalie, away skaters, home skaters, home goalie.
That is the order on the public feed. live.py reads it the other way,
and the goal alert still uses live.py. These two strategies do not.

We act 45 seconds after the event's ESPN wall clock. A fill has to be a
real trade at or after that second, at a price between 5 and 95 cents,
with at least $50 traded at or below our price. A resting bid is recorded
at our bid, not at the average of the prints that went through it.
2026-12-14: fills at our bid, owner-approved. One bet per game per
strategy: the earliest moment that fills. Polymarket is the bet. Kalshi
is the same moment, written beside it.

A resting bid pays no Polymarket fee when that market charges takers
only. A bet that takes the ask pays the published taker fee. Kalshi
pays its taker fee on either one.

Rows land in the goal-alert log under "edges", with a strategy name, so
the goal alert's own list and its scoreboard stay as they were.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import bisect
import math
from datetime import datetime, timezone

import evaluate
import kalshi
import live
import strategies

# Frozen with the study. Forty-five seconds is the only delay.
ACT_DELAY = 45
FILL_WINDOW = 60
STAKE = 50.0
EDGE = 0.08
SHOCK_MOVE = 0.10
SHOCK_MIN_AGE = 30
SHOCK_MAX_AGE = 90
SHOCK_GOAL_PAD = 120
GOAL_GAP = 120
# An ESPN clock this close to a stored goal is the same goal. The 2-3 Dec
# twins were 1 to 3 seconds. The closest real pair was 9 seconds.
TWIN_SECONDS = 5
STALE_SECONDS = 180
# If the public clock never arrives, write a no-fill instead of sitting
# on a finished game. This is not a betting cutoff.
GIVE_UP_SECONDS = 15 * 60
SEED = 7100

REST = "resting bid"
JUMP = "price jump"

EDGE_RULES = (
    "Paper only. Resting bid after a goal, and a price jump with no goal. "
    "Frozen on 3 December 2026. The rules are in the README. "
    "One bet per game per strategy. The goal alert's own rows are separate."
)


def iso(stamp):
    if stamp is None:
        return None
    return datetime.fromtimestamp(int(stamp), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def unix_of(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).replace("Z", "+00:00")
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return int(moment.timestamp())


def _code(value):
    if value is None:
        return None
    text = str(value).strip()
    if text.isdigit() and len(text) < 4:
        text = text.zfill(4)
    return text


def multipliers(code) -> tuple[float, float]:
    """Home and away rate multipliers.

    The code is away goalie, away skaters, home skaters, home goalie.
    """
    code = _code(code)
    if not code or len(code) != 4 or not code.isdigit():
        return 1.0, 1.0
    away_goalie = int(code[0])
    away_skaters = int(code[1])
    home_skaters = int(code[2])
    home_goalie = int(code[3])
    if home_goalie == 0 and away_goalie == 1 and home_skaters >= 5:
        return live.EMPTY_FOR, live.EMPTY_AGAINST
    if away_goalie == 0 and home_goalie == 1 and away_skaters >= 5:
        return live.EMPTY_AGAINST, live.EMPTY_FOR
    if home_goalie == 1 and away_goalie == 1 and home_skaters > away_skaters:
        return live.PP_RATE, live.PK_RATE
    if home_goalie == 1 and away_goalie == 1 and away_skaters > home_skaters:
        return live.PK_RATE, live.PP_RATE
    return 1.0, 1.0


def model_at(strength: float, home_score: int, away_score: int, minutes: float, code) -> float:
    home_rate = live.BASE_PER_MINUTE * math.exp(strength)
    away_rate = live.BASE_PER_MINUTE * math.exp(-strength)
    home_mult, away_mult = multipliers(code)
    return live.win_probability(
        home_score, away_score, home_rate, away_rate, minutes, home_mult, away_mult, "reg",
    )


def maker_fee(price: float, rate: float, taker_only: bool) -> float:
    """Fee on a $1 resting bid. Zero when only takers pay, or when the rate is zero."""
    if not rate or taker_only:
        return 0.0
    return strategies._poly_fee(price, rate)


def _window(act: int, game_end) -> int:
    if game_end is None:
        return FILL_WINDOW
    if act >= game_end:
        return 0
    return min(FILL_WINDOW, int(game_end) - act)


def last_price(trades: list, cutoff: int, earliest: int, token: str):
    """Last print at or before `cutoff` and strictly after `earliest`."""
    hi = bisect.bisect_right(trades, cutoff, key=lambda trade: trade["t"])
    for index in range(hi - 1, -1, -1):
        trade = trades[index]
        if trade["t"] <= earliest:
            return None
        if trade.get("token") != token:
            continue
        value = trade.get("p")
        if value is None:
            continue
        return float(value)
    return None


# The verdict sets this. The live log keeps the frozen fill.
LIKELY = False


def vwap_through(trades: list, token: str, start: int, window: int, limit: float, stake: float):
    """Fill at our bid once `stake` dollars print at or below `limit`.

    Buys and sells both count. A print above the bid does not.
    A print before `start` does not count. A print on `start` does.
    The size test is unchanged. The price is `limit`, our bid, not the
    average of the prints that swept through it.
    2026-12-14: fills at our bid, owner-approved.
    The fast-goal window drops the jump second before it calls this,
    the same way a period bid opens one second after the goal.
    """
    if LIKELY:
        import likely
        return likely.maker_fill(trades, token, start, window, limit, stake)
    if window <= 0:
        return None
    deadline = start + window
    cost = 0.0
    shares = 0.0
    done_at = None
    for trade in trades:
        if trade.get("token") != token:
            continue
        stamp = trade["t"]
        if stamp < start or stamp > deadline:
            continue
        price = trade["p"]
        size = trade["s"]
        if price > limit + 1e-9 or price <= 0 or size <= 0:
            continue
        notional = size * price
        room = stake - cost
        if notional <= room + 1e-9:
            cost += notional
            shares += size
        else:
            cost += room
            shares += size * (room / notional)
        done_at = stamp
        if cost + 1e-9 >= stake:
            break
    if cost + 1e-9 < stake or shares <= 0 or done_at is None:
        return None
    return {"price": float(limit), "t": done_at, "fill_model": "bid"}


def first_buy(trades: list, token: str, start: int, wait: int):
    """First taker buy of `token` at or after `start`, within `wait` seconds."""
    found = None
    deadline = start + wait
    for trade in trades:
        if trade.get("token") != token or trade.get("side") != "BUY":
            continue
        stamp = trade["t"]
        if stamp < start or stamp > deadline:
            continue
        if found is None or stamp < found["t"]:
            found = trade
    return found


def notional_at_or_better(trades: list, token: str, start: int, window: int, limit: float) -> float:
    total = 0.0
    deadline = start + window
    for trade in trades:
        if trade.get("token") != token or trade.get("side") != "BUY":
            continue
        stamp = trade["t"]
        if stamp < start or stamp > deadline:
            continue
        if trade["p"] <= limit + 1e-9:
            total += trade["s"] * trade["p"]
    return total


def choose_side(model: float, home_ask, away_ask):
    """Home or away when that ask is more than 8 cents under the model."""
    best = None
    if home_ask is not None and live.PRICE_FLOOR <= home_ask <= 1.0 - live.PRICE_FLOOR:
        gap = model - home_ask
        if gap > EDGE:
            best = ("home", home_ask, gap)
    if away_ask is not None and live.PRICE_FLOOR <= away_ask <= 1.0 - live.PRICE_FLOOR:
        gap = (1.0 - model) - away_ask
        if gap > EDGE and (best is None or gap > best[2]):
            best = ("away", away_ask, gap)
    return best


def decide_rest(trades: list, model: float, act: int, game_end):
    """The resting bid, or the reason it did not fill."""
    trades = sorted(trades or [], key=lambda trade: trade["t"])
    span = _window(act, game_end)
    fair_home = None if model is None else round(model, 4)
    if model is None:
        return {"filled": False, "reason": "no clock", "fair": None}
    if span <= 0:
        return {"filled": False, "reason": "the game ended before we could act", "fair": fair_home}
    last_home = last_price(trades, act - 1, act - 1 - STALE_SECONDS, "home")
    last_away = last_price(trades, act - 1, act - 1 - STALE_SECONDS, "away")
    best = None
    outside = False
    if last_home is not None:
        limit = model - EDGE
        gap = model - last_home
        if gap > EDGE and live.PRICE_FLOOR <= limit <= 1.0 - live.PRICE_FLOOR:
            best = ("home", limit, gap)
        elif gap > EDGE:
            outside = True
    away_fair = 1.0 - model
    if last_away is not None:
        limit = away_fair - EDGE
        gap = away_fair - last_away
        if gap > EDGE and live.PRICE_FLOOR <= limit <= 1.0 - live.PRICE_FLOOR and (best is None or gap > best[2]):
            best = ("away", limit, gap)
        elif gap > EDGE and best is None:
            outside = True
    if best is None:
        if last_home is None and last_away is None:
            reason = "no trade in the previous 3 minutes"
        elif outside:
            reason = "outside 5 to 95 cents"
        else:
            reason = "not 8 cents under the model"
        return {"filled": False, "reason": reason, "fair": fair_home}
    side, limit, _gap = best
    fair = model if side == "home" else away_fair
    base = {"side": side, "our_price": round(limit, 4), "fair": round(fair, 4)}
    filled = vwap_through(trades, side, act, span, limit, STAKE)
    if filled is None:
        return {**base, "filled": False, "reason": "less than $50 traded at our price"}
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


def decide_taker(trades: list, model: float, act: int, game_end):
    """The taker buy, or the reason it did not fill."""
    trades = sorted(trades or [], key=lambda trade: trade["t"])
    span = _window(act, game_end)
    fair_home = None if model is None else round(model, 4)
    if model is None:
        return {"filled": False, "reason": "no clock", "fair": None}
    if span <= 0:
        return {"filled": False, "reason": "the game ended before we could act", "fair": fair_home}
    home = first_buy(trades, "home", act, span)
    away = first_buy(trades, "away", act, span)
    choice = choose_side(model, None if home is None else home["p"], None if away is None else away["p"])
    if choice is None:
        reason = "not 8 cents under the model" if (home or away) else "no ask after we could act"
        return {"filled": False, "reason": reason, "fair": fair_home}
    side, price, _gap = choice
    dollars = notional_at_or_better(trades, side, act, span, price)
    fair = model if side == "home" else 1.0 - model
    base = {"side": side, "our_price": round(price, 4), "fair": round(fair, 4)}
    if dollars + 1e-9 < STAKE:
        return {**base, "filled": False, "reason": "less than $50 traded at our price"}
    stamp = home["t"] if side == "home" else away["t"]
    return {**base, "filled": True, "reason": "filled", "price": round(price, 4), "fill_at": stamp}


def fair_at(strength, period, clock, home_score, away_score, timeline, situation=None):
    """Home win probability at this score and clock. None when the clock is missing."""
    if strength is None or home_score is None or away_score is None or period is None:
        return None
    elapsed = live.elapsed_seconds(clock or "")
    if elapsed is None:
        return None
    minutes = live.minutes_left(int(period), elapsed, "REG")
    if minutes is None:
        return None
    code, _side = live._at_clock((timeline or {}).get(int(period)) or [], elapsed)
    if _code(code) is None:
        code = situation
    return model_at(strength, int(home_score), int(away_score), minutes, code)


def bounds(plays: list):
    """Faceoff, end of regulation, and the final horn. Missing clocks stay None."""
    faceoff = None
    reg_end = None
    game_end = None
    overtime = None
    for play in plays or []:
        wall = play.get("wallclock")
        if not wall:
            continue
        stamp = live._unix(wall)
        kind = (play.get("type") or {}).get("text")
        period = (play.get("period") or {}).get("number") or 0
        if kind == "End of Game":
            game_end = stamp
        if kind == "Period Start" and period == 1 and faceoff is None:
            faceoff = stamp
        if kind == "Period End" and period == 3:
            reg_end = stamp
        if period >= 4 and overtime is None:
            overtime = stamp
    if reg_end is None and overtime is not None:
        reg_end = overtime
    return faceoff, reg_end, game_end


def scoring_times(plays: list) -> list:
    times = []
    for play in plays or []:
        period = (play.get("period") or {}).get("number") or 0
        if play.get("scoringPlay") and 1 <= period <= 3 and play.get("wallclock"):
            times.append(live._unix(play["wallclock"]))
    times.sort()
    return times


def goal_clocks(stored: list, espn: list, slack: int = TWIN_SECONDS) -> list:
    """One wall clock per goal.

    The stored time is the one matched to the NHL goal. An ESPN scoring
    play within `slack` seconds is that same goal, so it does not count as
    another goal. An ESPN time farther away stays, which still blocks a
    price jump when the NHL feed missed the goal.
    """
    kept = []
    for moment in stored or []:
        if moment is None:
            continue
        moment = int(moment)
        if moment not in kept:
            kept.append(moment)
    for moment in espn or []:
        if moment is None:
            continue
        moment = int(moment)
        if any(abs(moment - have) <= slack for have in kept):
            continue
        if moment not in kept:
            kept.append(moment)
    kept.sort()
    return kept


def state_before(plays: list, when: int):
    """Last play at or before `when`. The reason says when that play is too old."""
    best = None
    best_t = None
    for play in plays or []:
        wall = play.get("wallclock")
        if not wall:
            continue
        stamp = live._unix(wall)
        if stamp > when:
            continue
        if best_t is None or stamp >= best_t:
            best = play
            best_t = stamp
    if best is None:
        return None, "no play on the feed yet"
    if when - best_t > STALE_SECONDS:
        return None, "the last play was more than 3 minutes old"
    period = (best.get("period") or {}).get("number") or 0
    if period < 1 or period > 3:
        return None, "outside regulation"
    if best.get("homeScore") is None or best.get("awayScore") is None:
        return None, "no score on the play"
    return {
        "period": period,
        "clock": (best.get("clock") or {}).get("displayValue") or "",
        "home": int(best.get("homeScore")),
        "away": int(best.get("awayScore")),
    }, None


def jump_marks(trades: list, goal_times: list, faceoff, reg_end, start_at):
    """Home-token jumps of at least 10 cents, in time order."""
    ordered = sorted(trades or [], key=lambda trade: trade["t"])
    home = [trade for trade in ordered if trade.get("token") == "home"]
    found = []
    for index, trade in enumerate(home):
        stamp = trade["t"]
        if start_at is not None and stamp < start_at:
            continue
        if faceoff is not None and stamp < faceoff:
            continue
        if reg_end is not None and stamp > reg_end:
            continue
        prior = None
        for older in range(index - 1, -1, -1):
            age = stamp - home[older]["t"]
            if age < SHOCK_MIN_AGE:
                continue
            if age > SHOCK_MAX_AGE:
                break
            prior = home[older]
            break
        if prior is None or abs(trade["p"] - prior["p"]) + 1e-9 < SHOCK_MOVE:
            continue
        blocked = any(abs(stamp - goal) <= SHOCK_GOAL_PAD for goal in goal_times)
        found.append({"t": stamp, "price": trade["p"], "blocked": blocked})
    return found


def event_key(goal: dict) -> str:
    value = goal.get("event_id")
    if value is None:
        value = goal.get("detect_time")
    return str(value)


def later_goal(moment: int, others: list, pbp=None, gap: int | None = None) -> bool:
    """True when a later goal lands inside `gap` seconds.

    A timestamp list keeps the clock test. When `pbp` is the current
    play-by-play, the later event has to still be a goal there and the
    score has to move by one. A review that was taken off the sheet
    does not cancel the goal in front of it.
    """
    limit = GOAL_GAP if gap is None else gap
    for other in others:
        event_id = None
        if isinstance(other, dict):
            stamp = other.get("goal_time")
            event_id = other.get("event_id")
        else:
            stamp = other
        if stamp is None or stamp == moment:
            continue
        try:
            delta = int(stamp) - int(moment)
        except (TypeError, ValueError):
            continue
        if not (0 < delta <= limit):
            continue
        if pbp is not None and not _feed_goal(pbp, event_id if event_id is not None else stamp, by_time=event_id is None):
            continue
        return True
    return False


def _feed_goal(pbp, key, by_time: bool = False) -> bool:
    """True when this event is still a goal and the score moved by one."""
    previous = None
    for play in (pbp or {}).get("plays") or []:
        if play.get("typeDescKey") != "goal":
            continue
        details = play.get("details") or {}
        home = details.get("homeScore")
        away = details.get("awayScore")
        moved = _one_score(home, away, previous)
        previous = (home, away)
        if by_time:
            continue
        if str(play.get("eventId")) != str(key):
            continue
        return moved
    return False


def _one_score(home, away, previous) -> bool:
    try:
        home = int(home)
        away = int(away)
    except (TypeError, ValueError):
        return False
    prev_home, prev_away = (0, 0) if previous is None else previous
    try:
        prev_home = int(prev_home or 0)
        prev_away = int(prev_away or 0)
    except (TypeError, ValueError):
        return False
    return (home - prev_home == 1 and away == prev_away) or (away - prev_away == 1 and home == prev_home)


def real_goal_ids(pbp) -> set:
    """Event ids that are still goals and moved the score by one."""
    found = set()
    previous = None
    for play in (pbp or {}).get("plays") or []:
        if play.get("typeDescKey") != "goal":
            continue
        details = play.get("details") or {}
        home = details.get("homeScore")
        away = details.get("awayScore")
        if _one_score(home, away, previous):
            found.add(str(play.get("eventId")))
        previous = (home, away)
    return found


CANCEL_REASONS = (
    "another goal within 2 minutes",
    "another goal within 60 seconds",
    "a goal within 2 minutes",
)


def repair_phantoms(log, game_id, pbp) -> list:
    """Drop goals the final sheet no longer calls goals, and reopen what they cancelled.

    A cancelled row is removed so the next pass can decide it again.
    The id lists that remember "already decided" forget those events too.
    """
    plays = (pbp or {}).get("plays") or []
    if not plays:
        return []
    real = real_goal_ids(pbp)
    if not real:
        return []
    dropped = []
    dropped_goals = []
    kept = []
    for goal in log.get("goals") or []:
        if str(goal.get("game_id")) != str(game_id):
            kept.append(goal)
            continue
        if goal.get("status") == "retracted":
            kept.append(goal)
            continue
        if str(goal.get("event_id")) in real:
            kept.append(goal)
            continue
        dropped.append(str(goal.get("event_id")))
        dropped_goals.append(goal)
    if not dropped:
        return []
    log["goals"] = kept
    if log.get("pending"):
        log["pending"] = [
            goal for goal in log["pending"]
            if not (str(goal.get("game_id")) == str(game_id) and str(goal.get("event_id")) in set(dropped))
        ]
    remaining = [goal for goal in kept if str(goal.get("game_id")) == str(game_id)]
    reopen_long = set()
    reopen_short = set()
    for goal in remaining:
        moment = goal.get("goal_time")
        if moment is None:
            continue
        event = str(goal.get("event_id"))
        if not later_goal(int(moment), remaining, pbp, GOAL_GAP):
            reopen_long.add(event)
            if goal.get("skip") == "another goal within 2 minutes":
                goal["skip"] = None
        if not later_goal(int(moment), remaining, pbp, 60):
            reopen_short.add(event)
    dropped_set = set(dropped)
    by_stamp = {}
    for goal in remaining + dropped_goals:
        for key in (goal.get("goal_time"), goal.get("detect_time")):
            if key is None:
                continue
            by_stamp.setdefault(iso(key), str(goal.get("event_id")))
    erased = set()
    kept_edges = []
    for row in log.get("edges") or []:
        if str(row.get("game_id")) != str(game_id):
            kept_edges.append(row)
            continue
        if row.get("strategy") == "fast goal":
            event = by_stamp.get(row.get("event_at")) or ""
        else:
            event = str(row.get("id") or "").split(":")[-1]
        reason = row.get("reason")
        if event in dropped_set:
            erased.add((row.get("strategy"), event))
            continue
        if reason in ("another goal within 2 minutes", "a goal within 2 minutes") and event in reopen_long:
            erased.add((row.get("strategy"), event))
            continue
        if reason == "another goal within 60 seconds" and event in reopen_short:
            erased.add((row.get("strategy"), event))
            continue
        kept_edges.append(row)
    log["edges"] = kept_edges
    _forget_decided(log, game_id, erased)
    return dropped


def _forget_decided(log, game_id, erased) -> None:
    """Let a deleted row be decided again. Other rows for that goal stay put."""
    buckets = {
        REST: ("edge_decided", "rest"),
        JUMP: ("edge_decided", "jump"),
        "period winner": ("period_decided", "winner"),
        "period total": ("period_decided", "total"),
        "kalshi moneyline": ("line_decided", "kalshi moneyline"),
        "puck line": ("line_decided", "puck line"),
        "goal alert 6c": ("wave10_decided", "goal"),
        "resting bid 6c": ("wave10_decided", "rest"),
        "price jump 4c": ("wave10_decided", "jump"),
        "Period winner after a goal in periods 1-2": ("wave10_decided", "period"),
        "Period winner after a goal P1-2 at detection": ("wave10_decided", "detect"),
        "Third-period winner after a goal": ("wave8_seen", "goals"),
    }
    touched = set()
    for strategy, event in erased:
        place = buckets.get(strategy)
        if place is None:
            continue
        store_name, field = place
        store = log.get(store_name) or {}
        box = store.get(str(game_id))
        if box is None:
            box = store.get(game_id)
        if not isinstance(box, dict):
            continue
        values = box.get(field)
        if isinstance(values, list):
            box[field] = [item for item in values if str(item) != str(event)]
        touched.add(store_name)
        if store_name == "edge_decided":
            box["closed"] = False
            box.pop("jumps_closed", None)


def _fee(price, rate, taker_only, maker: bool, multiplier: float) -> float:
    del multiplier
    if maker:
        return round(maker_fee(price, rate, taker_only), 4)
    return round(strategies._poly_fee(price, rate), 4)


def _row(strategy, game, event_id, event_at, action_at, detect_at, outcome, maker: bool, bet: bool, book):
    filled = bool(outcome.get("filled"))
    price = outcome.get("price")
    fee = 0.0
    if filled and price is not None:
        fee = _fee(price, float(game.get("fee_rate") or 0.0), bool(game.get("taker_only")), maker, 1.0)
    kalshi_row = None
    if book is not None:
        kalshi_filled = bool(book.get("filled"))
        kalshi_price = book.get("price")
        kalshi_fee = None
        if kalshi_filled and kalshi_price is not None:
            kalshi_fee = round(kalshi.taker_fee_on_stake(kalshi_price, float(game.get("multiplier") or 1.0)), 4)
        kalshi_row = {
            "filled": kalshi_filled,
            "our_price": book.get("our_price"),
            "price": kalshi_price,
            "fair": book.get("fair"),
            "reason": book.get("reason"),
            "fill_at": iso(book.get("fill_at")),
            "fee": kalshi_fee,
        }
        if maker and kalshi_filled:
            kalshi_row["fill_model"] = "bid"
    row = {
        "id": f"{game['game_id']}:{strategy}:{event_id}",
        "strategy": strategy,
        "game_id": game["game_id"],
        "away": game.get("away"),
        "home": game.get("home"),
        "date": game.get("date"),
        "event_at": iso(event_at),
        "detect_at": iso(detect_at),
        "action_at": iso(action_at),
        "fill_at": iso(outcome.get("fill_at")),
        "side": outcome.get("side"),
        "our_price": outcome.get("our_price"),
        "price": price,
        "fair": outcome.get("fair"),
        "filled": filled,
        "reason": outcome.get("reason"),
        "bet": bool(bet and filled),
        "fee": fee,
        "stake": STAKE,
        "status": "open" if filled else "no-fill",
        "won": None,
        "profit": None,
        "home_goals": None,
        "away_goals": None,
        "kalshi": kalshi_row,
    }
    if maker and filled:
        row["fill_model"] = "bid"
    return row


def _blank(reason, fair=None):
    return {"filled": False, "reason": reason, "fair": fair}


def records_for(game: dict, now: float):
    """Decisions that are ready at `now`. Also says whether to keep watching.

    `game["trades"]` is None when the trade list did not load. An empty
    list means the list loaded and nothing printed.
    """
    rows = []
    waiting = False
    have = {
        REST: bool(game.get("have_rest")),
        JUMP: bool(game.get("have_jump")),
    }
    skip_rest = set(game.get("skip_rest") or [])
    skip_jump = set(game.get("skip_jump") or [])
    trades = game.get("trades")
    kalshi_trades = game.get("kalshi")
    give_up = bool(game.get("give_up"))
    goal_times = list(game.get("goal_times") or [])
    goals = list(game.get("goals") or [])
    goals.sort(key=lambda goal: goal.get("detect_time") or goal.get("goal_time") or 0)

    def add(strategy, event_id, event_at, action_at, detect_at, outcome, maker, book, detected=None, honest=None):
        bet = bool(outcome.get("filled")) and not have[strategy]
        if outcome.get("filled"):
            have[strategy] = True
        row = _row(strategy, game, event_id, event_at, action_at, detect_at, outcome, maker, bet, book)
        if strategy in (REST, JUMP):
            import paper_honest
            when = detect_at if strategy == REST else detected
            scored = honest if honest is not None else {"filled": False, "reason": outcome.get("reason")}
            paper_honest.attach(row, when, scored)
        rows.append(row)

    for goal in goals:
        event_id = event_key(goal)
        if event_id in skip_rest:
            continue
        moment = goal.get("goal_time")
        if moment is None:
            if give_up:
                add(REST, event_id, None, None, goal.get("detect_time"), _blank("no wall clock"), True, None)
                continue
            waiting = True
            break
        if now < moment + GOAL_GAP and not give_up:
            # A later goal must not take the one bet while an earlier one is still open.
            waiting = True
            break
        if later_goal(moment, game.get("pbp_goals") or goal_times, game.get("pbp")):
            model = fair_at(
                game.get("strength"), goal.get("period"), goal.get("clock"),
                goal.get("home_score"), goal.get("away_score"), game.get("timeline"),
                goal.get("situation"),
            )
            fair = None if model is None else round(model, 4)
            add(REST, event_id, moment, moment + ACT_DELAY, goal.get("detect_time"), _blank("another goal within 2 minutes", fair), True, None)
            continue
        if game.get("strength") is None:
            add(REST, event_id, moment, moment + ACT_DELAY, goal.get("detect_time"), _blank("no opening price"), True, None)
            continue
        if trades is None:
            if give_up:
                add(REST, event_id, moment, moment + ACT_DELAY, goal.get("detect_time"), _blank("trade list incomplete"), True, None)
            else:
                waiting = True
            continue
        model = fair_at(
            game.get("strength"), goal.get("period"), goal.get("clock"),
            goal.get("home_score"), goal.get("away_score"), game.get("timeline"),
            goal.get("situation"),
        )
        act = int(moment) + ACT_DELAY
        horn = game.get("game_end") or game.get("reg_end")
        detect = goal.get("detect_time")
        if detect is not None and not give_up and not __import__("paper_honest").ready(now, detect, horn):
            waiting = True
            break
        outcome = decide_rest(trades, model, act, horn)
        book = None if kalshi_trades is None else decide_rest(kalshi_trades, model, act, horn)
        import paper_honest
        honest = None
        if detect is not None:
            honest = decide_rest(paper_honest.fills_after(trades, detect), model, int(detect), horn)
        add(REST, event_id, moment, act, detect, outcome, True, book, honest=honest)

    faceoff = game.get("faceoff")
    reg_end = game.get("reg_end")
    joined = game.get("joined")
    cursor = game.get("cursor")
    if cursor is None:
        cursor = joined
    new_cursor = cursor
    if trades is None or faceoff is None:
        if game.get("final") and not give_up:
            waiting = True
        elif give_up:
            new_cursor = int(now)
        else:
            waiting = True
        game["new_cursor"] = new_cursor
        return rows, waiting

    if not game.get("jump_tape_ok", True):
        game["new_cursor"] = cursor
        return rows, not game.get("give_up")

    ready_through = int(now) - SHOCK_GOAL_PAD
    if reg_end is not None:
        ready_through = min(ready_through, reg_end + SHOCK_GOAL_PAD)
    start_at = joined if joined is not None else None
    marks = jump_marks(trades, goal_times, faceoff, reg_end, start_at)
    open_goals = list(game.get("open_goals") or [])
    blocked_cursor = False
    for mark in marks:
        stamp = mark["t"]
        jump_id = f"{stamp}:{mark['price']:.4f}"
        if cursor is not None and stamp < cursor:
            continue
        if jump_id in skip_jump:
            continue
        if stamp > ready_through and not give_up:
            waiting = True
            new_cursor = stamp
            blocked_cursor = True
            break
        seen_map = game.setdefault("jump_seen", {})
        if jump_id not in seen_map:
            seen_map[jump_id] = int(now)
        detected = int(seen_map[jump_id])
        horn_now = game.get("game_end") if game.get("final") else None
        if not give_up and not __import__("paper_honest").ready(now, detected, horn_now):
            waiting = True
            new_cursor = stamp
            blocked_cursor = True
            break
        uncertain = False
        for goal in open_goals:
            detect = goal.get("detect_time")
            if detect is None or abs(stamp - detect) <= SHOCK_GOAL_PAD + 180:
                uncertain = True
                break
        if uncertain and not give_up:
            waiting = True
            new_cursor = stamp
            blocked_cursor = True
            break
        if mark["blocked"]:
            add(JUMP, jump_id, stamp, stamp + ACT_DELAY, None, _blank("a goal within 2 minutes"), False, None, detected=detected)
            continue
        if uncertain:
            add(JUMP, jump_id, stamp, stamp + ACT_DELAY, None, _blank("no wall clock on a nearby goal"), False, None, detected=detected)
            continue
        play, why = state_before(game.get("plays") or [], stamp)
        if play is None:
            add(JUMP, jump_id, stamp, stamp + ACT_DELAY, None, _blank(why), False, None, detected=detected)
            continue
        if game.get("strength") is None:
            add(JUMP, jump_id, stamp, stamp + ACT_DELAY, None, _blank("no opening price"), False, None, detected=detected)
            continue
        model = fair_at(
            game.get("strength"), play["period"], play["clock"], play["home"], play["away"], game.get("timeline"),
        )
        act = int(stamp) + ACT_DELAY
        horn = game.get("game_end") or game.get("reg_end")
        outcome = decide_taker(trades, model, act, horn)
        book = None if kalshi_trades is None else decide_taker(kalshi_trades, model, act, horn)
        import paper_honest
        honest = decide_taker(paper_honest.fills_after(trades, detected), model, detected, horn)
        add(JUMP, jump_id, stamp, act, None, outcome, False, book, detected=detected, honest=honest)
    if not blocked_cursor:
        new_cursor = max(cursor or 0, ready_through)
    game["new_cursor"] = new_cursor
    if game.get("final") and not give_up:
        horizon = reg_end if reg_end is not None else game.get("game_end")
        if horizon is not None and now < horizon + SHOCK_GOAL_PAD:
            waiting = True
    return rows, waiting


def _decided(log: dict, key: str) -> dict:
    store = log.setdefault("edge_decided", {})
    row = store.get(key)
    if not isinstance(row, dict):
        row = {}
        store[key] = row
    row.setdefault("rest", [])
    row.setdefault("jump", [])
    row.setdefault("jump_seen", {})
    return row


def _have(log: dict, game_id, strategy: str) -> bool:
    for row in log.get("edges") or []:
        if row.get("game_id") == game_id and row.get("strategy") == strategy and row.get("bet"):
            return True
    return False


def _taker_only(info: dict, game: dict) -> bool:
    if "taker_only" in info:
        return bool(info["taker_only"])
    import paper
    import polymarket
    event = paper._poly_event(game)
    market = polymarket.moneyline(event) if event else None
    taker_only = False
    if market and market.get("feesEnabled"):
        schedule = market.get("feeSchedule") or {}
        if isinstance(schedule, str):
            import json
            try:
                schedule = json.loads(schedule)
            except ValueError:
                schedule = {}
        taker_only = bool(schedule.get("takerOnly"))
    info["taker_only"] = taker_only
    return taker_only


def _merge(parts: list) -> list:
    seen = set()
    rows = []
    for part in parts:
        for trade in part or []:
            key = (trade.get("t"), trade.get("token"), trade.get("side"), trade.get("p"), trade.get("s"))
            if key in seen:
                continue
            seen.add(key)
            rows.append(trade)
    rows.sort(key=lambda trade: trade["t"])
    return rows


def _pull(alert, info: dict, start: int, end: int):
    if end < start:
        end = start
    trades, complete = alert._trades(
        f"https://data-api.polymarket.com/v2/trades?condition={info['condition']}&limit=1000",
        "Polymarket",
        start,
        end,
        lambda row: alert._strip_poly(row, info["token"], info.get("away_token") or ""),
    )
    kalshi_trades = None
    ticker = info.get("ticker")
    if ticker:
        try:
            kalshi_trades, _done = alert._trades(
                f"{kalshi.BASE}/markets/trades?ticker={ticker}&limit=1000",
                "Kalshi",
                start,
                end,
                alert._strip_kalshi,
            )
        except RuntimeError:
            kalshi_trades = None
    return trades, complete, kalshi_trades


def advance(log: dict, games: list, now: float, multiplier: float) -> None:
    """One pass. Writes edges. Does not touch the goal alert's own rows."""
    log.setdefault("edges", [])
    log.setdefault("edge_decided", {})
    log["edge_rules"] = EDGE_RULES
    log.pop("edge_error", None)
    import alert

    waiting = False
    seen = set()
    for game in games or []:
        key = str(game.get("id"))
        if key in seen or key not in (log.get("joined") or {}):
            continue
        seen.add(key)
        if game.get("gameType") not in (None, 2):
            continue
        try:
            if _one(log, game, now, multiplier, alert):
                waiting = True
        except Exception as error:
            log["edge_error"] = f"{key}: {error}"[:300]
            waiting = True
    log["edge_waiting"] = waiting
    tally(log)


def _one(log, game, now, multiplier, alert) -> bool:
    key = str(game["id"])
    decided = _decided(log, key)
    final = (game.get("gameState") or "") in alert.FINAL_STATES
    if final and not decided.get("final_at"):
        decided["final_at"] = int(now)
    sheet = None
    if final:
        try:
            import nhl
            sheet = nhl.fetch_play_by_play(game["id"]) or {}
        except RuntimeError:
            sheet = None
        if sheet:
            repair_phantoms(log, game["id"], sheet)
    if decided.get("closed"):
        return False
    give_up = bool(final and decided.get("final_at") and now >= decided["final_at"] + GIVE_UP_SECONDS)
    info = (log.get("games") or {}).get(key) or {}
    if not info.get("condition") or not info.get("token"):
        info = alert._book(log, game)
    joined = unix_of((log.get("joined") or {}).get(key))
    goals = []
    open_goals = []
    known_times = []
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
        view = alert.clocked_goal(goal, log, now)
        if view.get("goal_time") is None:
            open_goals.append(view)
        else:
            known_times.append(int(view["goal_time"]))
        if goal.get("skip") in ("not regulation", "no score on the play", alert.RESTART_SKIP):
            continue
        goals.append(view)

    plays = []
    timeline = {}
    faceoff = reg_end = game_end = None
    nhl_pbp = sheet
    if nhl_pbp is None:
        try:
            import nhl
            nhl_pbp = nhl.fetch_play_by_play(game["id"]) or {}
        except RuntimeError:
            nhl_pbp = None
    if nhl_pbp:
        timeline = live._timeline(nhl_pbp.get("plays"))
        if final:
            goals = [
                goal for goal in goals
                if str(goal.get("event_id")) in real_goal_ids(nhl_pbp)
            ]
    if info.get("espn_id"):
        try:
            payload = alert._espn_get(
                "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/summary?event=" + str(info["espn_id"]),
            )
            plays = payload.get("plays") or []
        except RuntimeError:
            plays = []
    faceoff, reg_end, game_end = bounds(plays)
    times = goal_clocks(known_times, scoring_times(plays))

    cursor = decided.get("jump_cursor")
    if cursor is None:
        cursor = joined
    poly_parts = []
    kay_parts = []
    jump_tape_ok = False
    if decided.get("jumps_closed"):
        cursor = int(now) + 1
        jump_tape_ok = True
    if info.get("condition") and info.get("token"):
        if not decided.get("jumps_closed") and cursor is not None:
            try:
                part, complete, kay = _pull(alert, info, int(cursor) - SHOCK_MAX_AGE - 5, int(now))
            except RuntimeError:
                part, complete, kay = None, False, None
            if complete and part is not None:
                poly_parts.append(part)
                kay_parts.append(kay)
                jump_tape_ok = True
        for goal in goals:
            if event_key(goal) in decided["rest"] or goal.get("goal_time") is None:
                continue
            moment = int(goal["goal_time"])
            try:
                end = moment + ACT_DELAY + FILL_WINDOW + 5
                for goal_row in goals:
                    if event_key(goal_row) == event_key(goal) and goal_row.get("detect_time") is not None:
                        import paper_honest
                        end = paper_honest.cover_end(end, goal_row.get("detect_time"))
                part, complete, kay = _pull(
                    alert, info,
                    moment + ACT_DELAY - STALE_SECONDS - 5,
                    end,
                )
            except RuntimeError:
                part, complete, kay = None, False, None
            if complete and part is not None:
                poly_parts.append(part)
                kay_parts.append(kay)
            elif not give_up:
                goals = [item for item in goals if event_key(item) != event_key(goal)]
    trades = _merge(poly_parts) if poly_parts else None
    kalshi_trades = _merge([part for part in kay_parts if part is not None]) if any(kay_parts) else None

    taker_only = False
    if info.get("condition"):
        try:
            taker_only = _taker_only(info, game)
        except RuntimeError:
            taker_only = bool(info.get("taker_only"))

    bundle = {
        "game_id": game["id"],
        "away": game.get("awayTeam", {}).get("abbrev") or info.get("away"),
        "home": game.get("homeTeam", {}).get("abbrev") or info.get("home"),
        "date": info.get("date") or (game.get("gameDate") or ""),
        "strength": info.get("strength"),
        "fee_rate": float(info.get("fee_rate") or 0.0),
        "taker_only": taker_only,
        "multiplier": multiplier,
        "trades": trades,
        "kalshi": kalshi_trades,
        "plays": plays,
        "timeline": timeline,
        "goals": goals,
        "open_goals": open_goals,
        "goal_times": times,
        "pbp": nhl_pbp,
        "pbp_goals": goals,
        "faceoff": faceoff,
        "reg_end": reg_end,
        "game_end": game_end,
        "final": final,
        "give_up": give_up,
        "joined": joined,
        "cursor": cursor,
        "skip_rest": decided["rest"],
        "skip_jump": decided["jump"],
        "jump_seen": decided.setdefault("jump_seen", {}),
        "have_rest": _have(log, game["id"], REST),
        "have_jump": _have(log, game["id"], JUMP),
        "jump_tape_ok": jump_tape_ok,
    }
    rows, still = records_for(bundle, now)
    import stopped
    by_event = {event_key(goal): goal for goal in goals}
    for row in rows:
        alert.stamp_clock_source(row, by_event.get(str(row.get("id") or "").split(":")[-1]))
        if stopped.keep(row):
            log["edges"].append(row)
        kind = row["id"].split(":", 2)[-1]
        if row["strategy"] == REST:
            decided["rest"].append(kind)
        else:
            decided["jump"].append(kind)
    if bundle.get("new_cursor") is not None and trades is not None:
        decided["jump_cursor"] = int(bundle["new_cursor"])
    horizon = reg_end if reg_end is not None else game_end
    jumps_done = bool(final and (give_up or (horizon is not None and now >= horizon + SHOCK_GOAL_PAD)))
    if jumps_done:
        decided["jumps_closed"] = True
    rests_done = all(event_key(goal) in decided["rest"] for goal in goals)
    if final and rests_done and decided.get("jumps_closed") and not still:
        decided["closed"] = True
        return False
    return bool(still or not decided.get("closed"))


def settle(log: dict, games: list) -> int:
    """Grade filled paper rows once the game is final. No-fills stay no-fills."""
    import alert

    by_id = {}
    for game in games or []:
        by_id[game.get("id")] = game
        by_id[str(game.get("id"))] = game
    graded = 0
    for row in log.get("edges") or []:
        # Period rows settle on that period's goals. The game score would grade them wrong.
        if row.get("strategy") not in (REST, JUMP):
            continue
        if row.get("status") != "open":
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
        won = home > away if row["side"] == "home" else away > home
        row["won"] = bool(won)
        row["home_goals"] = home
        row["away_goals"] = away
        row["profit"] = round(evaluate._bet_profit(row["price"], won) - float(row.get("fee") or 0.0), 4)
        row["status"] = "settled"
        graded += 1
    tally(log)
    return graded


def tally(log: dict) -> None:
    """Per-strategy counts. The goal alert's summary is left alone."""
    summary = {}
    for name in (REST, JUMP):
        rows = [row for row in (log.get("edges") or []) if row.get("strategy") == name]
        bets = [row for row in rows if row.get("bet")]
        profits = [
            row["profit"] for row in bets
            if row.get("status") == "settled" and row.get("profit") is not None
        ]
        money = strategies._money(profits, None, SEED)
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
    log["edge_summary"] = summary


def report(log: dict) -> None:
    summary = log.get("edge_summary") or {}
    for name in (REST, JUMP):
        row = summary.get(name) or {}
        roi = row.get("roi")
        roi_text = "not graded yet" if roi is None else f"roi {roi * 100:+.1f}%"
        print(
            f"{name}: {row.get('bets') or 0} bets, {row.get('no_fills') or 0} no-fills, {roi_text}",
            flush=True,
        )
    if log.get("edge_error"):
        print(f"Paper strategies hit an error: {log['edge_error']}", flush=True)


def self_check() -> None:
    """Lock the frozen numbers and the fill rules. Raises if one moves."""
    import alert

    if alert.ALERT_DELAY != 30 or alert.FILL_WAIT != 30 or alert.SIZE_WINDOW != 60 or alert.STAKE != 50:
        raise RuntimeError("The goal alert rules moved.")
    if alert.live_choose(0.60, 0.50, None) != choose_side(0.60, 0.50, None):
        raise RuntimeError("The 8 cent taker rule drifted from the goal alert.")
    if EDGE != live.LIVE_EDGE or ACT_DELAY != 45 or FILL_WINDOW != 60 or STAKE != 50:
        raise RuntimeError("The paper-strategy cutoffs moved.")
    if multipliers("1541") != (live.PK_RATE, live.PP_RATE):
        raise RuntimeError("Manpower 1541 is a home penalty kill, not a home power play.")
    if live.situation_multipliers("1541") != multipliers("1541"):
        raise RuntimeError("The goal alert reads manpower backwards.")
    twin = 1_796_264_188
    if goal_clocks([twin], [twin + 2]) != [twin]:
        raise RuntimeError("A 2-second ESPN twin was counted as another goal.")
    first, second = 1_796_263_778, 1_796_263_787
    pair = goal_clocks([first, second], [first + 2, second + 1])
    if first not in pair or second not in pair or not later_goal(first, pair):
        raise RuntimeError("The 9-second Pittsburgh at St. Louis pair was collapsed.")
    if maker_fee(0.40, 0.05, True) != 0.0:
        raise RuntimeError("A taker-only schedule should not charge a resting bid.")
    if abs(maker_fee(0.40, 0.05, False) - strategies._poly_fee(0.40, 0.05)) > 1e-9:
        raise RuntimeError("A schedule that charges everyone charges the resting bid too.")

    above = [{"t": 70, "p": 0.60, "s": 100, "side": "BUY", "token": "home"}]
    if vwap_through(above, "home", 60, FILL_WINDOW, 0.52, STAKE) is not None:
        raise RuntimeError("Trades above the resting bid do not fill it.")
    short = [{"t": 70, "p": 0.50, "s": 80, "side": "BUY", "token": "home"}]
    if vwap_through(short, "home", 60, FILL_WINDOW, 0.52, STAKE) is not None:
        raise RuntimeError("$40 is not $50.")
    mixed = [
        {"t": 70, "p": 0.50, "s": 60, "side": "SELL", "token": "home"},
        {"t": 80, "p": 0.52, "s": 40, "side": "BUY", "token": "home"},
    ]
    filled = vwap_through(mixed, "home", 60, FILL_WINDOW, 0.52, STAKE)
    if filled is None or abs(filled["price"] - 0.52) > 1e-9 or filled.get("fill_model") != "bid":
        raise RuntimeError("The resting bid should fill at our bid on the prints that crossed 0.52, sales included.")
    sweep = [
        {"t": 70, "p": 0.15, "s": 80, "side": "SELL", "token": "home"},
        {"t": 80, "p": 0.32, "s": 200, "side": "BUY", "token": "home"},
    ]
    swept = vwap_through(sweep, "home", 60, FILL_WINDOW, 0.40, STAKE)
    if swept is None or abs(swept["price"] - 0.40) > 1e-9 or swept["t"] != 80:
        raise RuntimeError("A sweep that printed below the bid did not fill at our bid.")
    above_bid = [{"t": 70, "p": 0.41, "s": 500, "side": "BUY", "token": "home"}]
    if vwap_through(above_bid, "home", 60, FILL_WINDOW, 0.40, STAKE) is not None:
        raise RuntimeError("A print above the bid filled it.")
    on_the_second = [{"t": 60, "p": 0.50, "s": 200, "side": "BUY", "token": "home"}]
    if vwap_through(on_the_second, "home", 60, FILL_WINDOW, 0.52, STAKE) is None:
        raise RuntimeError("A print on the opening second no longer fills.")

    trades = [
        {"t": 30, "p": 0.50, "s": 10, "side": "BUY", "token": "home"},
        {"t": 100, "p": 0.50, "s": 200, "side": "BUY", "token": "home"},
    ]
    outcome = decide_rest(trades, 0.70, 90, None)
    if not outcome["filled"] or outcome["our_price"] != 0.62 or outcome["price"] != 0.62 or outcome["side"] != "home":
        raise RuntimeError("A last trade 20 cents under the model should post a bid at model minus 8 cents and fill there.")
    if outcome.get("fill_model") != "bid":
        raise RuntimeError("A new resting fill was not marked fill_model bid.")
    if later_goal(100, [100, 200]) is not True or later_goal(100, [100, 230]) is not False:
        raise RuntimeError("Another goal within 2 minutes cancels the resting bid. One after that does not.")

    jump_trades = [
        {"t": 0, "p": 0.40, "s": 10, "side": "BUY", "token": "home"},
        {"t": 40, "p": 0.55, "s": 10, "side": "BUY", "token": "home"},
        {"t": 90, "p": 0.50, "s": 200, "side": "BUY", "token": "home"},
    ]
    marks = jump_marks(jump_trades, [], faceoff=-10, reg_end=1000, start_at=None)
    if len(marks) != 1 or marks[0]["t"] != 40:
        raise RuntimeError("A 15 cent move inside 30 to 90 seconds is a price jump.")
    if jump_marks(jump_trades, [40], faceoff=-10, reg_end=1000, start_at=None)[0]["blocked"] is not True:
        raise RuntimeError("A goal on the jump is not a price-jump bet.")
    taken = decide_taker(jump_trades, 0.70, 85, None)
    if not taken["filled"] or taken["our_price"] != 0.50:
        raise RuntimeError("The price jump takes the first ask that is 8 cents under the model.")

    two_fills = {
        "game_id": 1, "away": "A", "home": "B", "date": "2026-12-03",
        "strength": 0.0, "fee_rate": 0.05, "taker_only": True, "multiplier": 1.0,
        "final": True, "give_up": False, "joined": None, "cursor": None,
        "faceoff": 0, "reg_end": 5000, "game_end": 5000,
        "plays": [], "timeline": {1: [(60, "1551", None)]},
        "goal_times": [1000, 2000], "open_goals": [],
        "skip_rest": [], "skip_jump": [], "have_rest": False, "have_jump": False,
        "trades": [
            {"t": 900, "p": 0.40, "s": 10, "side": "BUY", "token": "home"},
            {"t": 1100, "p": 0.40, "s": 200, "side": "BUY", "token": "home"},
            {"t": 1900, "p": 0.40, "s": 10, "side": "BUY", "token": "home"},
            {"t": 2100, "p": 0.40, "s": 200, "side": "BUY", "token": "home"},
        ],
        "kalshi": None,
        "goals": [
            {"event_id": "g1", "goal_time": 1000, "detect_time": 1000, "period": 1, "clock": "1:00", "home_score": 1, "away_score": 0},
            {"event_id": "g2", "goal_time": 2000, "detect_time": 2000, "period": 1, "clock": "2:00", "home_score": 2, "away_score": 0},
        ],
    }
    decided, _waiting = records_for(two_fills, 9000)
    rest_rows = [row for row in decided if row["strategy"] == REST]
    if sum(1 for row in rest_rows if row["bet"]) != 1 or rest_rows[0]["fee"] != 0.0:
        raise RuntimeError("One resting fill per game, and a taker-only market does not charge the bid.")
    if rest_rows[0]["filled"] is not True or rest_rows[1]["filled"] is not True:
        raise RuntimeError("Both moments filled. Only the earliest one is the bet.")
    if rest_rows[0].get("fill_model") != "bid" or rest_rows[0]["price"] != rest_rows[0]["our_price"]:
        raise RuntimeError("The logged resting bet was not filled at our bid.")
    jump_rows = [row for row in decided if row["strategy"] == JUMP]
    if any(row.get("fill_model") == "bid" for row in jump_rows):
        raise RuntimeError("A taker fill was marked as a bid fill.")

    log = alert.blank_log()
    log["edges"].append({
        "strategy": REST, "status": "settled", "profit": 1.0, "bet": True, "filled": True,
    })
    alert.summarize(log)
    if log["summary"]["alerts"] != 0 or log["summary"]["roi"] is not None:
        raise RuntimeError("The goal alert scoreboard counted a paper strategy.")
    tally(log)
    if log["edge_summary"][REST]["bets"] != 1:
        raise RuntimeError("The paper tally should count the resting bid on its own.")


def _replay_bundle():
    """One cached game. None when this machine has no study cache."""
    import cache

    event = cache.load_json("edgehunt/event/nhl-chi-stl-2025-10-15.json")
    schedule = cache.load_json("nhl/schedule/20252026/CHI.json") or {}
    if not event or event.get("miss") or not schedule:
        return None
    game = None
    for row in schedule.get("games") or []:
        if row.get("id") == 2025020059:
            game = row
            break
    if game is None:
        return None
    poly = cache.load_json(f"edgehunt/poly/{event['condition']}.json") or {}
    if not poly.get("complete"):
        return None
    espn_id = None
    for day in ("2025-10-15", "2025-10-16"):
        board = cache.load_json(f"espn/scoreboard/{day}.json") or {}
        for item in board.get("events") or []:
            competition = (item.get("competitions") or [{}])[0]
            names = {}
            for competitor in competition.get("competitors") or []:
                abbrev = live._canon((competitor.get("team") or {}).get("abbreviation") or "")
                names[competitor.get("homeAway")] = abbrev
            if names.get("away") == "CHI" and names.get("home") == "STL":
                espn_id = str(item.get("id"))
                break
        if espn_id:
            break
    if not espn_id:
        return None
    summary = cache.load_json(f"espn/summary/{espn_id}.json")
    pbp = cache.load_json("nhl/pbp/2025020059.json")
    if not summary or not pbp:
        return None
    plays = summary.get("plays") or []
    faceoff, reg_end, game_end = bounds(plays)
    goals = []
    for play in plays:
        period = (play.get("period") or {}).get("number") or 0
        if not play.get("scoringPlay") or period < 1 or period > 3 or not play.get("wallclock"):
            continue
        moment = live._unix(play["wallclock"])
        goals.append({
            "event_id": moment,
            "goal_time": moment,
            "detect_time": moment,
            "period": period,
            "clock": (play.get("clock") or {}).get("displayValue") or "",
            "home_score": play.get("homeScore"),
            "away_score": play.get("awayScore"),
        })
    opening = last_price(
        sorted(poly.get("trades") or [], key=lambda trade: trade["t"]),
        (faceoff or 0) - 1,
        (faceoff or 0) - 1 - 6 * 3600,
        "home",
    )
    strength = None if opening is None else live.strength_for(opening)
    return {
        "label": "Chicago at St. Louis, 15 October 2025",
        "game_id": game["id"],
        "away": "CHI",
        "home": "STL",
        "date": "2025-10-15",
        "strength": strength,
        "fee_rate": float(event.get("fee_rate") or 0.0),
        "taker_only": bool(event.get("taker_only")),
        "multiplier": 1.0,
        "trades": sorted(poly.get("trades") or [], key=lambda trade: trade["t"]),
        "kalshi": None,
        "plays": plays,
        "timeline": live._timeline((pbp or {}).get("plays")),
        "goals": goals,
        "open_goals": [],
        "goal_times": scoring_times(plays),
        "faceoff": faceoff,
        "reg_end": reg_end,
        "game_end": game_end,
        "final": True,
        "give_up": False,
        "joined": None,
        "cursor": None,
        "skip_rest": [],
        "skip_jump": [],
        "have_rest": False,
        "have_jump": False,
    }


def replay_cached() -> dict | None:
    """Run the frozen rules on one past game. Writes nothing to the paper log."""
    game = _replay_bundle()
    if game is None:
        print("No cached past game on this machine, so the dry run skipped the tape.")
        return None
    horizon = (game.get("game_end") or 0) + SHOCK_GOAL_PAD + 10
    rows, waiting = records_for(game, horizon)
    counts = {}
    for name in (REST, JUMP):
        mine = [row for row in rows if row["strategy"] == name]
        counts[name] = {
            "decisions": len(mine),
            "bets": sum(1 for row in mine if row["bet"]),
            "no_fills": sum(1 for row in mine if not row["filled"]),
        }
    print(f"Dry run on {game['label']}. Not written to the paper log.")
    print(f"Still waiting: {waiting}. Opening price in the model: {game['strength'] is not None}.")
    for name in (REST, JUMP):
        row = counts[name]
        print(f"{name}: {row['decisions']} decisions, {row['bets']} bets, {row['no_fills']} no-fills")
    shown = 0
    for row in rows:
        if shown >= 6:
            break
        print(
            f"  {row['strategy']} at {row['event_at']}: our price {row['our_price']}, "
            f"fair {row['fair']}, filled {row['filled']}, bet {row['bet']}, {row['reason']}"
        )
        shown += 1
    return {"rows": len(rows), "counts": counts, "waiting": waiting}


if __name__ == "__main__":
    self_check()
    print("Self-check passed. The goal alert cutoffs are unchanged.")
    replay_cached()
