"""The runner matches the frozen rules. The rules themselves stay put."""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import alert
import paper
import paper_edges
import paper_fast
import paper_periods
import webhook


def check(ok, message):
    if not ok:
        raise SystemExit(message)


def test_fill_skips_the_signal_second():
    trade = [{"t": 60, "p": 0.40, "s": 200, "token": "home"}]
    kept = paper_edges.vwap_through(trade, "home", 60, 60, 0.50, 50)
    check(kept is not None and kept["t"] == 60, "the opening second stopped counting")
    dropped = paper_fast._without_jump(trade, 60)
    check(paper_edges.vwap_through(dropped, "home", 60, 60, 0.50, 50) is None, "the jump second filled")
    trade.append({"t": 61, "p": 0.40, "s": 200, "token": "home"})
    filled = paper_edges.vwap_through(paper_fast._without_jump(trade, 60), "home", 60, 60, 0.50, 50)
    check(filled is not None and filled["t"] == 61, "the next second did not fill")


def test_fast_goal_lead_is_forward():
    goal = {"goal_time": 1_000, "detect_time": 1_020, "event_id": 1, "home_score": 1, "away_score": 0}
    check(paper_fast._matches({"t": 1_010, "move": 0.08}, goal), "a jump 10 seconds before the feed was ignored")
    check(not paper_fast._matches({"t": 1_030, "move": 0.08}, goal), "a jump after the feed still confirmed")
    early = {"goal_time": 1_000, "detect_time": 1_120, "event_id": 1, "home_score": 1, "away_score": 0}
    check(not paper_fast._matches({"t": 995, "move": 0.08}, early), "a jump more than 120 seconds early confirmed")


def test_phantom_does_not_cancel():
    sheet = {"plays": [
        {"typeDescKey": "goal", "eventId": 535, "details": {"homeScore": 1, "awayScore": 0}},
        {"typeDescKey": "stoppage", "eventId": 536, "details": {"homeScore": 1, "awayScore": 0}},
    ]}
    first = {"event_id": 535, "goal_time": 1_000}
    phantom = {"event_id": 536, "goal_time": 1_009}
    check(not paper_edges.later_goal(1_000, [first, phantom], sheet, 60), "a review that is not a goal cancelled the goal")
    check(paper_edges.later_goal(100, [100, 200]) is True, "the clock test moved")
    check("535" in paper_edges.real_goal_ids(sheet), "the real goal was dropped")
    check("536" not in paper_edges.real_goal_ids(sheet), "the phantom stayed a goal")


def test_repair_drops_the_phantom_and_reopens_the_goal():
    sheet = {"plays": [
        {"typeDescKey": "goal", "eventId": 500, "details": {"homeScore": 1, "awayScore": 0}},
        {"typeDescKey": "goal", "eventId": 535, "details": {"homeScore": 2, "awayScore": 0}},
        {"typeDescKey": "stoppage", "eventId": 536, "details": {"homeScore": 2, "awayScore": 0}},
    ]}
    log = {
        "goals": [
            {"game_id": 1, "event_id": 500, "goal_time": 900, "home_score": 1, "away_score": 2},
            {"game_id": 1, "event_id": 535, "goal_time": 1000, "skip": "another goal within 2 minutes"},
            {"game_id": 1, "event_id": 536, "goal_time": 1009},
        ],
        "edges": [
            {"id": "1:resting bid:535", "game_id": 1, "strategy": "resting bid", "reason": "another goal within 2 minutes"},
            {"id": "1:period winner:535", "game_id": 1, "strategy": "period winner", "reason": "another goal within 60 seconds"},
            {"id": "1:period total:535", "game_id": 1, "strategy": "period total", "reason": "already decided"},
            {"id": "1:resting bid:536", "game_id": 1, "strategy": "resting bid", "reason": "goal not on the play-by-play"},
            {"id": "1:resting bid:500", "game_id": 1, "strategy": "resting bid", "reason": "filled"},
        ],
        "edge_decided": {"1": {"rest": ["535", "536", "500"], "closed": True}},
        "period_decided": {"1": {"winner": ["535"], "total": ["535"]}},
    }
    dropped = paper_edges.repair_phantoms(log, 1, sheet)
    check(dropped == ["536"], "the phantom goal stayed on the sheet")
    check(all(str(goal.get("event_id")) != "536" for goal in log["goals"]), "the phantom goal was not deleted")
    reasons = {(row["strategy"], row["reason"]) for row in log["edges"]}
    check(("resting bid", "another goal within 2 minutes") not in reasons, "the false 2-minute cancel stayed")
    check(("period winner", "another goal within 60 seconds") not in reasons, "the false 60-second cancel stayed")
    check(("period total", "already decided") in reasons, "an unrelated row was deleted")
    check(("resting bid", "filled") in reasons, "an earlier goal's row was deleted")
    check("535" not in log["edge_decided"]["1"]["rest"], "the resting bid stayed decided")
    check("500" in log["edge_decided"]["1"]["rest"], "the earlier goal was forgotten")
    check("535" not in log["period_decided"]["1"]["winner"], "the period winner stayed decided")
    check("535" in log["period_decided"]["1"]["total"], "the period total was forgotten")
    check(log["goals"][1]["skip"] is None, "the alert skip stayed on the real goal")


def test_schedule_asks_for_yesterday():
    source = open(paper.__file__, encoding="utf-8").read()
    check("for shift in (-1, 0, 7):" in source, "the fade schedule still skips yesterday")
    check(paper.KALSHI_MARK_REASON == "no trade at the 24h mark", "the Kalshi miss sentence moved")


def test_billing_ignores_a_fast_success():
    check(not webhook.report_billing("success", 3, True, 1), "a fast gate was called a billing kill")
    check(webhook.report_billing("failure", 40, True, 9), "a failed job was ignored")
    check(webhook.report_billing("cancelled", 2, False, 0), "a runner that never started was ignored")
    check(not webhook.report_billing("cancelled", 2, True, 0), "a cancel that ran steps was a billing kill")
    check(not webhook.report_billing("cancelled", 30, False, 0), "a long cancel with no steps was a billing kill")
    notes = webhook.unstarted_messages([
        {"name": "gate", "conclusion": "failure", "runner_id": 0, "steps": [], "started_at": "2026-12-09T08:00:00Z", "completed_at": "2026-12-09T08:00:02Z"},
        {"name": "watch", "conclusion": "success", "runner_id": 0, "steps": [], "started_at": "2026-12-09T08:00:00Z", "completed_at": "2026-12-09T08:00:02Z"},
    ])
    check(len(notes) == 1 and "gate" in notes[0], "the unstarted failure was not the only note")


def test_goal_row_receives_the_skip():
    log = {"goals": [{"game_id": 1, "event_id": 9}], "pending": [], "alerts": []}
    pending = {"game_id": 1, "event_id": 9, "skip": "no fill at the ask", "alert_id": "1:goal"}
    alert._stamp_goal(log, pending)
    check(log["goals"][0]["skip"] == "no fill at the ask", "the goals row kept a blank skip")
    check(log["goals"][0]["alert_id"] == "1:goal", "the goals row missed the alert id")
    check(alert.LINGER_SECONDS >= 120, "the sheet is dropped the moment the game leaves live")
    log = {"joined": {"7": {}}, "left_live": {}, "saw_live": {}}
    scheduled = {"id": 7, "gameState": "FUT"}
    check(not alert._lingering(log, scheduled, 1_000), "a game that has not started is still polled")
    live = {"id": 7, "gameState": "LIVE"}
    check(not alert._lingering(log, live, 1_000), "a live game was treated as lingering")
    final = {"id": 7, "gameState": "OFF"}
    check(alert._lingering(log, final, 1_010), "the sheet was dropped as soon as the game left live")
    check(not alert._lingering(log, final, 1_010 + alert.LINGER_SECONDS + 1), "the sheet was polled long after the buzzer")


def test_period_decide_posts_without_a_three_minute_quote():
    sides = paper_periods.winner_sides((0.40, 0.35, 0.25), {"home": "H", "away": "A", "tie": "T"})
    check(len(sides) == 6, "a period bid did not post all six sides")
    prints = [{"t": 70, "token": "H:yes", "p": 0.30, "s": 200}]
    filled = paper_periods.decide(prints, sides, 60, 60)
    check(filled.get("filled") and filled.get("label") == "home", "the period bid ignored a print with no older quote")
    cut = paper_periods.decide(prints, sides, 60, 5)
    check(not cut.get("filled"), "a print after the horn still filled")


if __name__ == "__main__":
    test_fill_skips_the_signal_second()
    test_fast_goal_lead_is_forward()
    test_phantom_does_not_cancel()
    test_repair_drops_the_phantom_and_reopens_the_goal()
    test_schedule_asks_for_yesterday()
    test_billing_ignores_a_fast_success()
    test_goal_row_receives_the_skip()
    test_period_decide_posts_without_a_three_minute_quote()
    print("rule match checks passed")
