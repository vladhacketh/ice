"""The 2-3 Dec clock bugs. These do not place a bet or change a cutoff."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import alert
import live
import paper_edges

# Tampa Bay at Montreal, period 2, 15:13. ESPN later showed 15:15.
TBL_STORED = 1_796_264_188
# Pittsburgh at St. Louis, period 2. 04:38 and 04:47, nine seconds apart.
PIT_FIRST = 1_796_263_778
PIT_SECOND = 1_796_263_787


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def test_tbl_twin():
    clocks = paper_edges.goal_clocks([TBL_STORED], [TBL_STORED + 2])
    check(clocks == [TBL_STORED], "the Tampa Bay at Montreal twin was kept as a second goal")
    check(not paper_edges.later_goal(TBL_STORED, clocks), "the twin still trips the 2-minute filter")


def test_pit_pair_stays():
    clocks = paper_edges.goal_clocks(
        [PIT_FIRST, PIT_SECOND],
        [PIT_FIRST + 2, PIT_SECOND + 1],
    )
    check(PIT_SECOND - PIT_FIRST == 9, "the Pittsburgh pair is not the logged 9 seconds")
    check(clocks == [PIT_FIRST, PIT_SECOND], "the 9-second pair was collapsed with its twins")
    check(paper_edges.later_goal(PIT_FIRST, clocks), "the real 9-second pair no longer blocks")
    check(not paper_edges.later_goal(PIT_SECOND, clocks), "the later Pittsburgh goal invented a follower")


def test_cbj_wallclock():
    # Columbus at Carolina, NHL 1:29, ESPN 1:31, score 0-1.
    plays = [{
        "scoringPlay": True,
        "period": {"number": 1},
        "clock": {"displayValue": "1:31"},
        "homeScore": 1,
        "awayScore": 0,
        "wallclock": "2026-12-04T00:08:31Z",
    }]
    wall = alert.match_wallclock(plays, 1, "01:29", 1, 0)
    check(wall == live._unix("2026-12-04T00:08:31Z"), "Columbus at Carolina 1:29 did not match ESPN 1:31")
    plays[0]["clock"]["displayValue"] = "1:29"
    check(alert.match_wallclock(plays, 1, "01:29", 1, 0) == wall, "an exact clock stopped matching")
    plays[0]["clock"]["displayValue"] = "1:35"
    check(alert.match_wallclock(plays, 1, "01:29", 1, 0) is None, "a 6-second gap was accepted")
    plays[0]["clock"]["displayValue"] = "1:31"
    check(alert.match_wallclock(plays, 1, "01:29", 0, 0) is None, "a different score was accepted")
    goal = {"detect_time": wall + 40, "goal_time": None}
    check(alert.remember_wallclock(goal, wall), "the first wall clock was not stored")
    check(alert.remember_wallclock(goal, wall + 2), "a 2-second refresh was ignored")
    check(goal["goal_time"] == wall + 2, "the refresh kept both clocks")
    check(not alert.remember_wallclock(goal, wall + 9), "a 9-second clock replaced the stored goal")
    check(goal["goal_time"] == wall + 2, "the stored goal moved to the other goal")


def test_manpower_1541():
    home, away = live.situation_multipliers("1541")
    check((home, away) == (live.PK_RATE, live.PP_RATE), "1541 was read as a home power play")
    check((home, away) == paper_edges.multipliers("1541"), "the goal alert still disagrees with the resting bid")
    check(live.situation_multipliers("1451") == (live.PP_RATE, live.PK_RATE), "1451 is not a home power play")
    check(live.situation_multipliers("1551") == (1.0, 1.0), "1551 is not even strength")


def test_alert_delay_unchanged():
    check(alert.ALERT_DELAY == 30, "the 30-second detect delay moved")
    check(alert.action_time(1_000) == 1_030, "the action time is no longer 30 seconds after detection")


if __name__ == "__main__":
    test_tbl_twin()
    test_pit_pair_stays()
    test_cbj_wallclock()
    test_manpower_1541()
    test_alert_delay_unchanged()
    print("live clock checks passed")
