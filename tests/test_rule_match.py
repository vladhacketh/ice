"""The runner matches the frozen rules. The rules themselves stay put."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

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


def test_sweep_fills_at_our_bid():
    bid = 0.40
    sweep = [
        {"t": 70, "p": 0.15, "s": 80, "side": "SELL", "token": "home"},
        {"t": 80, "p": 0.32, "s": 200, "side": "BUY", "token": "home"},
    ]
    filled = paper_edges.vwap_through(sweep, "home", 60, 60, bid, 50)
    check(filled is not None and abs(filled["price"] - bid) < 1e-9, "a sweep below the bid did not fill at our bid")
    check(filled["t"] == 80 and filled.get("fill_model") == "bid", "the sweep did not fill when the size was met")
    above = [{"t": 70, "p": 0.41, "s": 500, "side": "BUY", "token": "home"}]
    check(paper_edges.vwap_through(above, "home", 60, 60, bid, 50) is None, "a print above the bid filled")
    trades = [
        {"t": 30, "p": 0.30, "s": 10, "side": "BUY", "token": "home"},
        {"t": 70, "p": 0.15, "s": 100, "side": "SELL", "token": "home"},
        {"t": 80, "p": 0.32, "s": 200, "side": "BUY", "token": "home"},
    ]
    outcome = paper_edges.decide_rest(trades, 0.48, 60, None)
    check(outcome.get("filled") and outcome["price"] == outcome["our_price"] == 0.40, "the resting bid did not fill at our bid")
    check(outcome.get("fill_model") == "bid", "the resting fill was not marked")
    game = {
        "game_id": 1, "away": "A", "home": "B", "date": "2026-12-14",
        "fee_rate": 0.0, "taker_only": True, "multiplier": 1.0,
    }
    row = paper_edges._row("resting bid", game, "g", 10, 60, 60, outcome, True, True, None)
    check(row.get("fill_model") == "bid" and row["price"] == 0.40, "the logged bet was not marked fill_model bid")
    ask = [
        {"t": 10, "p": 0.40, "s": 10, "side": "BUY", "token": "home"},
        {"t": 70, "p": 0.30, "s": 200, "side": "BUY", "token": "home"},
    ]
    taken = paper_edges.decide_taker(ask, 0.50, 60, None)
    check(taken.get("filled") and taken["price"] == 0.30 and "fill_model" not in taken, "a taker fill moved to the bid")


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


def _sheet(game_id):
    log = alert.blank_log()
    log["joined"][str(game_id)] = "seen"
    log["edge_waiting"] = False
    return log


def test_a_late_flip_keeps_polling_through_the_grace_window():
    source = open(alert.__file__, encoding="utf-8").read()
    check(
        "live_games = _to_poll(watched, log, now)" in source,
        "the watcher no longer uses the sheet picker",
    )
    start = 1_700_000_000
    for live_state, final_state, game_id in (("LIVE", "OFF", 7), ("CRIT", "FINAL", 8)):
        log = _sheet(game_id)
        game = {"id": game_id, "gameState": live_state}
        cold = {"id": game_id + 20, "gameState": final_state}
        polled = alert._to_poll([game, cold], log, start)
        check([item["id"] for item in polled] == [game_id], "a live game was not the one polled")
        check(log["saw_live"].get(str(game_id)) is True, "a live game left saw_live empty")
        check(str(game_id) not in log["left_live"], "a live game was marked as having left")

        game["gameState"] = final_state
        flip = start + 5
        polled = alert._to_poll([game, cold], log, flip)
        check([item["id"] for item in polled] == [game_id], "the sheet dropped the moment the game left live")
        check(log["left_live"].get(str(game_id)) == flip, "the grace window started at the wrong moment")
        check(alert._still_needed([game, cold], log, flip, start, 1), "the job exited inside the grace window")
        check(alert._pause([game, cold], log, flip) == alert.FAST_SECONDS, "the grace window slowed to a minute")

        alert._to_poll([game], log, flip + 50)
        check(log["left_live"].get(str(game_id)) == flip, "a later poll restarted the grace window")

        edge = flip + alert.LINGER_SECONDS
        check(alert._to_poll([game], log, edge), "polling stopped on the last second of the grace window")
        check(alert._still_needed([game], log, edge, start, 1), "the job exited on the last second of the grace window")
        check(
            alert._pause([game], log, edge) == alert.FAST_SECONDS,
            "the last second of the grace window slowed down",
        )

        after = edge + 1
        check(not alert._to_poll([game, cold], log, after), "polling continued after the grace window")
        check(not alert._still_needed([game, cold], log, after, start, 1), "the job stayed up after the grace window")
        check(alert._pause([game, cold], log, after) == 60, "the fast loop kept running after the grace window")

    missed = _sheet(4)
    gone = {"id": 4, "gameState": "OFF"}
    check(not alert._to_poll([gone], missed, start), "a final that was never live was polled")
    check(not missed["saw_live"], "a final that was never live wrote saw_live")
    check(not alert._still_needed([gone], missed, start, start, 1), "a final that was never live held the job")
    check(alert._pause([gone], missed, start) == 60, "a final that was never live stayed on the fast loop")


def test_a_lingering_game_holds_the_chain_and_reloads():
    now = time.time()
    log = _sheet(11)
    game = {"id": 11, "gameState": "LIVE"}
    check(alert._to_poll([game], log, now), "a live game was not polled")
    game["gameState"] = "FINAL"
    check(
        [item["id"] for item in alert._to_poll([game], log, now)] == [11],
        "the sheet dropped when the game went final",
    )

    previous_flag = alert.CHAIN_FLAG
    previous_log = alert.LOG_PATH
    folder = tempfile.mkdtemp(prefix="alert-linger-")
    flag = os.path.join(folder, "continue")
    alert.CHAIN_FLAG = flag
    alert.LOG_PATH = Path(folder) / "alerts.json"
    try:
        alert._chain(now - 100, 10, False, 0, [game], log)
        check(os.path.exists(flag), "a game inside the grace window did not chain")
        check(open(flag, encoding="utf-8").read().strip() == "1", "the chain asked for the wrong window")

        alert._chain(now - 100, 10, False, alert.MAX_CHAIN, [game], log)
        check(not os.path.exists(flag), "the last allowed window chained from the grace period")

        stale = _sheet(11)
        stale["saw_live"]["11"] = True
        stale["left_live"]["11"] = time.time() - alert.LINGER_SECONDS - 2
        alert._chain(time.time() - 100, 10, False, 0, [game], stale)
        check(not os.path.exists(flag), "a game past the grace window chained")

        alert.save_log(log)
        loaded = alert.load_log()
        check(loaded["saw_live"].get("11") is True, "the next window lost saw_live")
        check(float(loaded["left_live"]["11"]) == float(log["left_live"]["11"]), "the next window lost left_live")
        check(alert._to_poll([game], loaded, now + 10), "the next window dropped a game still in the grace period")
        check(alert._still_needed([game], loaded, now + 10, now, 1), "the next window exited inside the grace period")
        check(
            alert._pause([game], loaded, now + 10) == alert.FAST_SECONDS,
            "the next window slowed inside the grace period",
        )
        past = float(loaded["left_live"]["11"]) + alert.LINGER_SECONDS + 1
        check(not alert._to_poll([game], loaded, past), "the next window polled after the grace period")
        check(not alert._still_needed([game], loaded, past, now, 1), "the next window stayed up after the grace period")
        check(alert._pause([game], loaded, past) == 60, "the next window stayed fast after the grace period")
    finally:
        alert.CHAIN_FLAG = previous_flag
        alert.LOG_PATH = previous_log
        shutil.rmtree(folder, ignore_errors=True)


def test_a_decided_or_far_book_is_not_a_period_fill():
    sides = [{
        "token": "M:no", "bid": 0.2304, "fair": 0.3104, "rank": 1,
        "side": "no", "label": "under", "ticker": "M",
    }]
    prints = [{"t": 70, "token": "M:no", "p": 0.07, "s": 1000}]
    plain = paper_periods.decide(prints, sides, 60)
    check(plain.get("filled") and plain.get("price") == 0.2304, "prints at or below the bid did not fill")
    decided = {"best_bid": None, "best_ask": 0.01}
    blocked = paper_periods.decide(prints, sides, 60, book=decided)
    check(not blocked.get("filled") and blocked.get("reason") == "decided market", "a 1 cent book still filled")
    far = {"best_bid": 0.40, "best_ask": 0.42}
    stale = paper_periods.decide(prints, sides, 60, book=far)
    check(not stale.get("filled") and stale.get("reason") == "stale price", "a book 17 cents away still filled")
    touch = {"best_bid": 0.1304, "best_ask": 0.1304}
    check(paper_periods.decide(prints, sides, 60, book=touch).get("filled"), "a book 10 cents away was dropped")
    near = {"best_bid": 0.22, "best_ask": 0.24}
    kept = paper_periods.decide(prints, sides, 60, book=near)
    check(kept.get("filled") and kept.get("price") == 0.2304, "a book next to the bid was dropped")
    other = {
        "id": "1:period total:9", "strategy": "period total", "filled": True, "bet": True,
        "status": "settled", "price": 0.40, "our_price": 0.40, "won": True, "profit": 1.5,
        "fill_model": "bid",
    }
    stale_row = {
        "id": "2026020531:period total:144", "strategy": "period total", "filled": True, "bet": True,
        "status": "settled", "price": 0.2304, "our_price": 0.2304, "fair": 0.3104,
        "won": False, "profit": -1.0, "fill_model": "bid", "fill_at": "2026-12-14T19:17:19Z",
        "price_5m": 0.01,
    }
    log = {"edges": [dict(stale_row), dict(other)]}
    check(paper_periods.correct_stale_fill(log), "the stale under was left as a fill")
    marked = log["edges"][0]
    untouched = log["edges"][1]
    check(
        not marked["filled"] and marked["bet"] is False and marked["reason"] == "decided market",
        "the stale under was not unmarked",
    )
    check(
        marked["status"] == "no-fill" and marked["price"] is None and "fill_model" not in marked,
        "the stale under still looks filled",
    )
    check(marked["our_price"] == 0.2304 and marked["price_5m"] == 0.01, "the recorded prices were erased")
    check(untouched["filled"] and untouched["bet"] and untouched["profit"] == 1.5, "another period total was rewritten")
    check(not paper_periods.correct_stale_fill(log), "the correction ran twice")


def test_period_decide_posts_without_a_three_minute_quote():
    sides = paper_periods.winner_sides((0.40, 0.35, 0.25), {"home": "H", "away": "A", "tie": "T"})
    check(len(sides) == 6, "a period bid did not post all six sides")
    prints = [{"t": 70, "token": "H:yes", "p": 0.30, "s": 200}]
    filled = paper_periods.decide(prints, sides, 60, 60)
    check(filled.get("filled") and filled.get("label") == "home", "the period bid ignored a print with no older quote")
    check(filled.get("price") == filled.get("our_price") and filled.get("fill_model") == "bid", "the period fill was not our bid")
    cut = paper_periods.decide(prints, sides, 60, 5)
    check(not cut.get("filled"), "a print after the horn still filled")


def _play(event_id, owner, away, home, clock):
    return {
        "typeDescKey": "goal",
        "eventId": event_id,
        "periodDescriptor": {"number": 1, "periodType": "REG"},
        "timeInPeriod": clock,
        "situationCode": "1551",
        "details": {"homeScore": home, "awayScore": away, "eventOwnerTeamId": owner},
    }


def test_the_scoring_team_comes_from_the_play():
    payload = {
        "homeTeam": {"id": 29, "abbrev": "CBJ"},
        "awayTeam": {"id": 12, "abbrev": "CAR"},
        "plays": [_play(364, 12, 4, 1, "16:04"), _play(378, 29, 4, 2, "17:57")],
    }
    goals = alert.nhl_goals(payload)
    check(goals[0]["team"] == "CAR", "event 364 was not Carolina")
    check(goals[1]["team"] == "CBJ", "event 378 was not Columbus")
    check(goals[0]["event_id"] == 364, "the event id was dropped")


def test_a_restart_seeds_seen_goals_and_does_not_score_an_old_one():
    log = alert.blank_log()
    log["goals"] = [{
        "game_id": 2026020536,
        "event_id": 181,
        "detect_time": 1797380783,
        "goal_time": 1797380718,
        "delay_seconds": 65,
        "skip": "no fill at the ask",
    }]
    log["edges"] = [{"id": "2026020541:resting bid:87", "game_id": 2026020541}]
    book = {"entries": [{"paper_id": "2026020540:resting bid:190"}], "seen": ["2026020539:179"]}
    alert.seed_seen(log, book)
    check("181" in {str(item) for item in log["seen"]["2026020536"]}, "the paper goal was not seeded")
    check("87" in {str(item) for item in log["seen"]["2026020541"]}, "the edge was not seeded")
    check("190" in {str(item) for item in log["seen"]["2026020540"]}, "the bot row was not seeded")
    check("179" in {str(item) for item in log["seen"]["2026020539"]}, "the bot seen key was not seeded")

    now = 1_797_381_745
    log["joined"]["2026020541"] = "earlier"
    log["games"]["2026020541"] = {
        "game_id": 2026020541,
        "strength": 0.5,
        "kalshi_opening": 0.4,
        "poly_opening": 0.4,
    }
    game = {"id": 2026020541, "awayTeam": {"abbrev": "CAR"}, "homeTeam": {"abbrev": "CBJ"}, "gameState": "LIVE"}
    payload = {
        "homeTeam": {"id": 29, "abbrev": "CBJ"},
        "awayTeam": {"id": 12, "abbrev": "CAR"},
        "plays": [_play(134, 12, 2, 0, "07:02"), _play(378, 29, 4, 2, "17:57")],
    }

    def stamp(sheet, info):
        for goal in sheet["goals"]:
            if goal.get("event_id") == 134:
                goal["goal_time"] = now - 1392
            if goal.get("event_id") == 378:
                goal["goal_time"] = now - 59

    original = alert._attach_clocks
    alert._attach_clocks = stamp
    try:
        alert.watch_game(log, game, now, payload)
        alert.watch_game(log, game, now + alert.CONFIRM_SECONDS, payload)
    finally:
        alert._attach_clocks = original
    by_event = {row["event_id"]: row for row in log["goals"] if row.get("game_id") == 2026020541}
    check(by_event[134]["skip"] == "seen before restart", "the old goal was scored")
    check(by_event[134]["delay_seconds"] is None, "the old goal kept a 1392s lag")
    check(by_event[134]["team"] == "CAR", "the old goal lost its club")
    check(134 not in [row.get("event_id") for row in log["pending"]], "the old goal was queued")
    check(by_event[378]["skip"] is None, "a one-minute goal was treated as a replay")
    check(378 in [row.get("event_id") for row in log["pending"]], "a one-minute goal was not queued")
    check(sum(1 for row in log["goals"] if row.get("event_id") == 181) == 1, "the seeded goal was logged again")


if __name__ == "__main__":
    test_sweep_fills_at_our_bid()
    test_fill_skips_the_signal_second()
    test_fast_goal_lead_is_forward()
    test_phantom_does_not_cancel()
    test_repair_drops_the_phantom_and_reopens_the_goal()
    test_schedule_asks_for_yesterday()
    test_billing_ignores_a_fast_success()
    test_goal_row_receives_the_skip()
    test_a_late_flip_keeps_polling_through_the_grace_window()
    test_a_lingering_game_holds_the_chain_and_reloads()
    test_a_decided_or_far_book_is_not_a_period_fill()
    test_period_decide_posts_without_a_three_minute_quote()
    test_the_scoring_team_comes_from_the_play()
    test_a_restart_seeds_seen_goals_and_does_not_score_an_old_one()
    print("rule match checks passed")
