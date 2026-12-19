"""Fast goal still confirms a jump when ESPN leaves goal_time empty."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if str(_ice_root) not in sys.path:
    sys.path.insert(0, str(_ice_root))
import icepath  # noqa: F401

import alert
import paper_fast


JUMP = 1_800_000_000
DETECT = JUMP + 22
ESPN_403 = "ESPN returned HTTP 403"


def _goal(**extra):
    goal = {
        "game_id": 1,
        "event_id": 77,
        "goal_time": None,
        "detect_time": DETECT,
        "period": 1,
        "period_type": "REG",
        "clock": "17:14",
        "home_score": 0,
        "away_score": 1,
    }
    goal.update(extra)
    return goal


def _trigger(stamp=JUMP, move=-0.09):
    return {"t": stamp, "move": move, "price": 0.41, "prior": 0.50, "age": 20}


def _game():
    return {
        "id": 1,
        "gameState": "LIVE",
        "gameDate": "2026-12-18",
        "awayTeam": {"abbrev": "DET"},
        "homeTeam": {"abbrev": "PHI"},
    }


def _log(goal, trigger, espn_error=None):
    log = {
        "joined": {"1": "seen"},
        "games": {
            "1": {
                "away": "DET",
                "home": "PHI",
                "date": "2026-12-18",
                "strength": 0.5,
                "kalshi_opening": 0.5,
                "poly_opening": 0.5,
                "openings_checked": True,
                "espn_id": "401",
            },
        },
        "goals": [goal],
        "edges": [],
        "fast_state": {
            "1": {
                "cursor": trigger["t"],
                "tape": [],
                "pending": [dict(trigger)],
                "done": [],
            },
        },
    }
    if espn_error:
        log["espn_error"] = espn_error
    return log


def _record_place(log, game, trigger, goal, goals, now, final, *, confirm=False):
    info = {"away": "DET", "home": "PHI", "date": "2026-12-18"}
    box = paper_fast._box(log, str(game["id"]))
    strategy = paper_fast.CONFIRM_NAME if confirm else paper_fast.NAME
    act = int(goal["detect_time"] if confirm else trigger["t"])
    for market in ("moneyline", "period"):
        paper_fast._write(
            log, game, info, trigger, goal, market,
            {"filled": False, "reason": "dry"}, False,
            strategy=strategy, act=act,
        )
        if confirm:
            paper_fast._confirm_mark(box, trigger["t"], market)
        else:
            paper_fast._mark(box, trigger["t"], market)
    return True


def test_fallback_matches_on_detect_lead_when_espn_error_is_set():
    trigger = _trigger()
    goal = _goal(espn_error=ESPN_403)
    assert paper_fast._matches(trigger, goal)
    assert paper_fast.confirm_goal(trigger, [goal]) is goal
    assert not paper_fast._matches(_trigger(DETECT + 1), goal)
    assert not paper_fast._matches(_trigger(DETECT - paper_fast.CONFIRM - 1), goal)
    home_jump = _trigger(move=0.09)
    assert paper_fast.confirm_goal(home_jump, [goal]) is None


def test_goal_time_keeps_the_wall_clock_window():
    trigger = _trigger(JUMP)
    goal = _goal(goal_time=JUMP - 10, detect_time=DETECT, espn_error=ESPN_403)
    assert paper_fast._matches(trigger, goal)
    late = _goal(goal_time=JUMP - paper_fast.HIT_AFTER - 1, detect_time=DETECT, espn_error=ESPN_403)
    assert not paper_fast._matches(trigger, late)


def test_fast_goal_keeps_a_jump_when_espn_returns_403(monkeypatch):
    trigger = _trigger()
    goal = _goal()
    log = _log(goal, trigger, espn_error=ESPN_403)
    game = _game()
    now = DETECT + alert.CLOCK_FALLBACK

    monkeypatch.setattr(
        paper_fast, "_place",
        lambda *args, **kwargs: _record_place(*args, **kwargs, confirm=False),
    )
    monkeypatch.setattr(
        paper_fast, "_place_confirm",
        lambda *args, **kwargs: _record_place(*args, **kwargs, confirm=True),
    )
    paper_fast._resolve(log, [game], now)

    assert log["goals"][0]["goal_time"] is None
    assert log["fast_state"]["1"]["pending"] == []
    reasons = {row.get("reason") for row in log["edges"]}
    assert "no goal on the feed" not in reasons
    by_strategy = {}
    for row in log["edges"]:
        by_strategy.setdefault(row["strategy"], []).append(row)
    assert set(by_strategy) == {paper_fast.NAME, paper_fast.CONFIRM_NAME}
    for strategy, rows in by_strategy.items():
        assert {row["market"] for row in rows} == {"moneyline", "period"}
        for row in rows:
            assert row["lead_seconds"] == DETECT - JUMP
            assert row["reason"] != "no goal on the feed"
            assert row["clock_source"] == "detect_time"


def test_missing_clock_still_waits_without_espn_error():
    trigger = _trigger()
    goal = _goal()
    waiting_until = JUMP + paper_fast.CONFIRM + 30
    assert paper_fast._clock_pending(trigger, [goal], waiting_until, False)
    assert not paper_fast._clock_pending(trigger, [goal], waiting_until + 1, False)
    assert not paper_fast._matches(trigger, goal)

    log = _log(goal, trigger)
    game = _game()
    paper_fast._resolve(log, [game], JUMP + paper_fast.CONFIRM + 10)
    assert log["fast_state"]["1"]["pending"] == [trigger]
    assert log["edges"] == []

    paper_fast._resolve(log, [game], waiting_until + 1)
    assert log["fast_state"]["1"]["pending"] == []
    assert log["edges"]
    assert all(row["reason"] == "no goal on the feed" for row in log["edges"])


def test_clock_pending_stops_when_espn_error_is_set():
    trigger = _trigger()
    goal = _goal(espn_error=ESPN_403)
    assert not paper_fast._clock_pending(trigger, [goal], DETECT + 10, False)


def test_later_uses_detect_time_when_goal_time_is_missing():
    first = _goal(event_id=1, detect_time=DETECT)
    second = _goal(event_id=2, detect_time=DETECT + 50, home_score=0, away_score=2)
    goals = [first, second]
    assert paper_fast._later(first, goals, 60)
    assert paper_fast._later(first, goals, paper_fast.CONFIRM)
    assert not paper_fast._later(first, goals, 40)
    twin = _goal(event_id=3, detect_time=DETECT + 3, home_score=0, away_score=2)
    assert not paper_fast._later(first, [first, twin], 60)
