"""The live webhook payload builds, stays small, and never posts without a secret."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import webhook


def check(name, ok):
    if not ok:
        raise SystemExit(name)


class _Response:
    status = 204

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return b""


def test_goal_payload():
    detect = 1_700_000_000
    log = {
        "goals": [
            {
                "game_id": "game",
                "event_id": "g1",
                "away": "DET",
                "home": "NJD",
                "alert_id": "game:goal alert:g1",
                "detect_time": detect,
                "detect_at": "2026-12-09T00:02:00+00:00",
                "goal_time": "00:02",
                "goal_at": "2026-12-09T00:01:50+00:00",
                "delay_seconds": 10,
                "period": 2,
                "clock": "12:00",
                "home_score": 1,
                "away_score": 0,
                "skip": None,
                "prices_before": {"polymarket": 0.48, "kalshi": 0.47},
            }
        ],
        "alerts": [
            {
                "id": "game:goal alert:g1",
                "goal_id": "g1",
                "side": "home",
                "price": 0.55,
                "fair": 0.6,
                "dollars": 50,
            }
        ],
        "edges": [
            {
                "id": "game:resting bid:g1",
                "game_id": "game",
                "strategy": "resting bid",
                "detect_at": "2026-12-09T00:02:00+00:00",
                "bet": True,
                "reason": "filled",
                "price": 0.52,
                "fair": 0.6,
                "stake": 50,
            },
            {
                "id": "game:fast goal:moneyline:1",
                "game_id": "game",
                "strategy": "fast goal",
                "action_at": detect + 30,
                "event_at": detect + 20,
                "bet": True,
                "reason": "filled",
                "price": 0.56,
                "fair": 0.6,
                "stake": 50,
                "move": 0.08,
                "lead_seconds": 15,
                "market": "moneyline",
            },
        ],
        "fast_state": {
            "game": {
                "tape": [
                    {"t": detect - 5, "token": "home", "p": 0.48, "venue": "polymarket"},
                    {"t": detect + 20, "token": "home", "p": 0.56, "venue": "polymarket"},
                    {"t": detect + 25, "token": "home", "p": 0.50, "venue": "kalshi"},
                ]
            }
        },
    }
    goal = log["goals"][0]
    payload = webhook.goal_event(
        log,
        goal,
        {"id": "game", "awayTeam": {"abbrev": "DET"}, "homeTeam": {"abbrev": "NJD"}},
    )
    check("type", payload["type"] == "goal")
    check("game", payload["game"] == "DET@NJD")
    check("scorer", payload["team"] == "NJD")
    check("before", payload["polymarket_before"] == 0.48)
    check("after", payload["polymarket_after"] == 0.56)
    check("kalshi after", payload["kalshi_after"] == 0.5)
    check("fast", payload["fast_goal"]["lead_seconds"] == 15)
    names = [row["strategy"] for row in payload["strategies"]]
    check("every strategy", names == list(webhook.STRATEGIES))
    by_name = {row["strategy"]: row for row in payload["strategies"]}
    check("goal bet", by_name["goal alert"]["decision"] == "bet")
    check("resting bet", by_name["resting bid"]["decision"] == "bet")
    check("p3 skip period", by_name["Third-period winner after a goal"]["decision"] == "not-applicable")
    check("p1 total", by_name["Period 1 total at the start"]["decision"] == "not-applicable")
    raw = json.dumps(payload).encode("utf-8")
    check("small", len(raw) < webhook.MAX_BYTES)
    print("goal payload", len(raw), "bytes")


def test_fair_and_team_follow_the_event_not_the_detect_time():
    """CAR@CBJ event 364 shares a detect_at with event 134. It does not share a fair or a team."""
    detect = "2026-12-16T00:42:25Z"
    earlier = {
        "game_id": 2026020541,
        "event_id": 134,
        "away": "CAR",
        "home": "CBJ",
        "home_score": 0,
        "away_score": 2,
        "detect_at": detect,
        "detect_time": 1797381745,
        "goal_time": 1797380353,
        "period": 1,
        "clock": "07:02",
        "team": "CAR",
    }
    goal = {
        "game_id": 2026020541,
        "event_id": 364,
        "away": "CAR",
        "home": "CBJ",
        "home_score": 1,
        "away_score": 4,
        "detect_at": detect,
        "detect_time": 1797381745,
        "goal_time": 1797381663,
        "goal_at": "2026-12-16T00:41:03Z",
        "delay_seconds": 82,
        "period": 1,
        "clock": "16:04",
        "team": "CAR",
        "skip": "no fill at the ask",
        "polymarket_before": 0.09,
        "prices_before": {"kalshi": 0.18, "polymarket": 0.09},
    }
    log = {
        "goals": [earlier, goal],
        "alerts": [],
        "edges": [
            {
                "id": "2026020541:resting bid:134",
                "game_id": 2026020541,
                "strategy": "resting bid",
                "detect_at": detect,
                "fair": 0.0817,
                "bet": False,
                "reason": "not 8 cents under the model",
            },
            {
                "id": "2026020541:resting bid:364",
                "game_id": 2026020541,
                "strategy": "resting bid",
                "detect_at": detect,
                "fair": 0.0282,
                "bet": False,
                "reason": "not 8 cents under the model",
            },
            {
                "id": "2026020541:resting bid:34",
                "game_id": 2026020541,
                "strategy": "resting bid",
                "detect_at": detect,
                "fair": 0.5,
                "bet": False,
            },
        ],
        "fast_state": {},
    }
    bare = dict(goal)
    bare.pop("team")
    check("score delta picks the home club", webhook._scorer(bare, earlier) == "CBJ")
    check("134 is not 364", webhook._close(log["edges"][0], goal) is False)
    check("34 is not 134", webhook._close(log["edges"][2], earlier) is False)
    check("364 matches its own row", webhook._close(log["edges"][1], goal) is True)
    payload = webhook.goal_event(log, goal)
    check("team is the play's club", payload["team"] == "CAR")
    check("fair is this event", payload["fair"] == 0.0282)
    check("lag stays on the goal", payload["lag_seconds"] == 82)


def test_a_restart_goal_is_not_emitted():
    now = 1_700_000_300
    goal = {
        "game_id": 1,
        "event_id": 9,
        "detect_time": now - 200,
        "goal_time": now - 200 - 1027,
        "skip": "seen before restart",
        "away": "FLA",
        "home": "BOS",
    }
    log = {"goals": [goal], "edges": [], "alerts": [], "fast_state": {}}
    sent = []
    real = webhook.emit
    webhook.emit = lambda event: sent.append(event)
    try:
        webhook._emit_goals(log, now)
    finally:
        webhook.emit = real
    check("no emit", sent == [])
    check("marked", "goal:1:9" in log["webhook_sent"])


def test_no_secret_does_not_post(monkey_urlopen):
    os.environ.pop("ICE_WEBHOOK_SECRET", None)
    os.environ["ICE_WEBHOOK_URL"] = "https://example.invalid/hook"
    webhook.emit({"type": "bet", "strategy": "goal alert"})
    webhook.flush(1)
    check("no post", monkey_urlopen == [])


def test_bearer_header():
    calls = []

    def urlopen(request, timeout):
        calls.append((request, timeout))
        return _Response()

    os.environ["ICE_WEBHOOK_SECRET"] = "test-secret"
    os.environ["ICE_WEBHOOK_URL"] = "https://example.invalid/hook"
    webhook.urlopen = urlopen
    code = webhook._post(json.dumps({"type": "test"}).encode("utf-8"))
    check("status", code == 204)
    request, timeout = calls[0]
    check("timeout", timeout == 5)
    check("bearer", request.get_header("Authorization") == "Bearer test-secret")
    body = json.loads(request.data.decode("utf-8"))
    check("body type", body["type"] == "test")
    os.environ.pop("ICE_WEBHOOK_SECRET", None)


def main():
    # Patch urlopen before the bearer test. The no-secret test uses a list.
    calls = []
    real = webhook.urlopen

    def capture(request, timeout):
        calls.append((request, timeout))
        raise AssertionError("posted without a secret")

    webhook.urlopen = capture
    test_goal_payload()
    test_fair_and_team_follow_the_event_not_the_detect_time()
    test_a_restart_goal_is_not_emitted()
    test_no_secret_does_not_post(calls)
    webhook.urlopen = real
    test_bearer_header()
    print("webhook checks passed")


if __name__ == "__main__":
    main()
