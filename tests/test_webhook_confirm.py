"""Goal webhooks report the logged fast goal at confirm row, not a missing jump."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if str(_ice_root) not in sys.path:
    sys.path.insert(0, str(_ice_root))
import icepath  # noqa: F401

import paper_edges
import paper_fast
import webhook


DETECT = 1797656545
JUMP = DETECT - 18
GOAL_TIME = DETECT - 22
GAME_ID = 2026020999
EVENT_ID = 777


def _goal(**extra):
    goal = {
        "game_id": GAME_ID,
        "event_id": EVENT_ID,
        "away": "NYI",
        "home": "VGK",
        "detect_time": DETECT,
        "detect_at": paper_edges.iso(DETECT),
        "goal_time": GOAL_TIME,
        "goal_at": paper_edges.iso(GOAL_TIME),
        "period": 3,
        "clock": "00:22",
        "home_score": 3,
        "away_score": 2,
        "team": "VGK",
        "skip": None,
    }
    goal.update(extra)
    return goal


def _write_confirm(goal, outcomes):
    """Write the same confirm rows ice-paper logs: keyed by detect time, no event_id."""
    log = {"edges": []}
    trigger = {"t": JUMP, "move": 0.09}
    game = {"id": GAME_ID, "gameDate": "2026-12-19"}
    info = {"away": "NYI", "home": "VGK", "date": "2026-12-19"}
    act = int(goal["detect_time"])
    for market, outcome, bet in outcomes:
        paper_fast._write(
            log, game, info, trigger, goal, market, outcome, bet,
            strategy=paper_fast.CONFIRM_NAME, act=act,
        )
    return log["edges"]


def _payload(goal, edges):
    log = {
        "goals": [goal],
        "edges": edges,
        "alerts": [],
        "fast_state": {str(goal.get("game_id")): {"pending": []}},
    }
    return webhook.goal_event(log, goal)


def _confirm(payload):
    return next(row for row in payload["strategies"] if row["strategy"] == "fast goal at confirm")


def test_confirm_skip_rows_are_reported_from_the_logged_edges():
    goal = _goal()
    edges = _write_confirm(goal, [
        ("moneyline", {"filled": False, "reason": "not 8 cents under the model", "price": 0.41, "fair": 0.55}, False),
        ("period", {"filled": False, "reason": "less than $50 traded at our price", "price": 0.38, "fair": 0.52}, False),
    ])
    assert all(row.get("event_id") in (None, "") for row in edges)
    assert all(str(DETECT) in row["id"] for row in edges)
    assert all(str(EVENT_ID) not in row["id"] for row in edges)
    assert all(webhook._close(row, goal) is False for row in edges)
    assert all(webhook._near_jump(row, goal) is True for row in edges)

    entry = _confirm(_payload(goal, edges))
    assert entry["decision"] == "skip"
    assert entry["reason"] in {
        "not 8 cents under the model",
        "less than $50 traded at our price",
    }
    assert entry["reason"] != "no jump confirmed"


def test_confirm_prefers_a_bet_when_moneyline_and_period_rows_exist():
    goal = _goal()
    edges = _write_confirm(goal, [
        ("moneyline", {"filled": False, "reason": "not 8 cents under the model", "price": 0.41, "fair": 0.55}, False),
        ("period", {
            "filled": True, "reason": "filled", "price": 0.44, "fair": 0.58,
            "side": "home", "fill_at": DETECT + 8,
        }, True),
    ])
    entry = _confirm(_payload(goal, edges))
    assert entry["decision"] == "bet"
    assert entry["reason"] is None
    assert entry["price"] == 0.44
    assert entry["fair"] == 0.58
    assert entry["liquidity"] == paper_fast.STAKE


def test_confirm_matches_when_the_goal_has_no_event_id():
    goal = _goal()
    goal.pop("event_id")
    edges = _write_confirm(goal, [
        ("moneyline", {"filled": False, "reason": "not 8 cents under the model"}, False),
        ("period", {"filled": False, "reason": "less than $50 traded at our price"}, False),
    ])
    entry = _confirm(_payload(goal, edges))
    assert entry["decision"] == "skip"
    assert entry["reason"] != "no jump confirmed"
    assert entry["reason"] in {
        "not 8 cents under the model",
        "less than $50 traded at our price",
    }


def test_confirm_matches_when_espn_403_leaves_goal_time_empty():
    goal = _goal(goal_time=None, goal_at=None, clock_source="detect_time", espn_error="ESPN returned HTTP 403")
    edges = _write_confirm(goal, [
        ("moneyline", {"filled": False, "reason": "not 8 cents under the model", "price": 0.41, "fair": 0.55}, False),
        ("period", {"filled": False, "reason": "less than $50 traded at our price", "price": 0.38, "fair": 0.52}, False),
    ])
    assert all(row["event_at"] == paper_edges.iso(DETECT) for row in edges)
    assert all(row["action_at"] == paper_edges.iso(DETECT) for row in edges)
    assert all(row.get("clock_source") == "detect_time" for row in edges)

    entry = _confirm(_payload(goal, edges))
    assert entry["decision"] == "skip"
    assert entry["reason"] != "no jump confirmed"
    assert entry["reason"] in {
        "not 8 cents under the model",
        "less than $50 traded at our price",
    }


def test_confirm_reports_no_jump_only_when_no_confirm_row_exists():
    goal = _goal()
    entry = _confirm(_payload(goal, []))
    assert entry["decision"] == "skip"
    assert entry["reason"] == "no jump confirmed"

    far = _goal(detect_time=DETECT + webhook.GOAL_WAIT + 30, detect_at=paper_edges.iso(DETECT + webhook.GOAL_WAIT + 30))
    stale = _write_confirm(_goal(), [
        ("moneyline", {"filled": False, "reason": "not 8 cents under the model"}, False),
    ])
    missed = _confirm(_payload(far, stale))
    assert missed["decision"] == "skip"
    assert missed["reason"] == "no jump confirmed"
