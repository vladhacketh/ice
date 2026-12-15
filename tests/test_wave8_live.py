"""Wave 8 live rows. These do not place a bet or move an older cutoff."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

from pathlib import Path

import alert
import paper_edges
import paper_periods
import paper_wave8

ROOT = Path(__file__).resolve().parents[1]


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def side(token, fair, rank, label="over", which="yes"):
    return {
        "token": token,
        "bid": fair - paper_wave8.EDGE,
        "fair": fair,
        "rank": rank,
        "side": which,
        "label": label,
        "ticker": token.split(":")[0],
    }


def test_quote_must_be_more_than_8_cents():
    token = "T:yes"
    act = 1_000
    cheap = [
        {"t": 900, "token": token, "p": 0.20, "s": 10},
        {"t": 1_010, "token": token, "p": 0.30, "s": 200},
    ]
    filled = paper_wave8.offer(cheap, [side(token, 0.40, 0)], act, 2_000)
    check(filled["filled"], "an 8-cent-plus quote with $50 behind it did not fill")
    check(abs(filled["price"] - 0.32) < 1e-9, "the fill price is not our bid")
    check(filled.get("fill_model") == "bid", "the wave 8 fill was not marked")
    check(abs(filled["our_price"] - 0.32) < 1e-9, "the bid is not the model minus 8 cents")

    exact = [
        {"t": 900, "token": token, "p": 0.32, "s": 10},
        {"t": 1_010, "token": token, "p": 0.20, "s": 500},
    ]
    closed = paper_wave8.offer(exact, [side(token, 0.40, 0)], act, 2_000)
    check(not closed["filled"], "a quote exactly 8 cents under was posted")
    check(closed["reason"] == "not 8 cents under", "the exact-8-cent quote got the wrong reason")


def test_goal_second_does_not_fill():
    token = "T:yes"
    prints = [
        {"t": 900, "token": token, "p": 0.20, "s": 10},
        {"t": 1_000, "token": token, "p": 0.20, "s": 500},
    ]
    # The winner bid is read from one second after the wall clock.
    missed = paper_wave8.offer(prints, [side(token, 0.40, 0)], 1_001, 2_000)
    check(not missed["filled"], "a print on the goal's own second filled the winner")
    prints.append({"t": 1_001, "token": token, "p": 0.20, "s": 500})
    hit = paper_wave8.offer(prints, [side(token, 0.40, 0)], 1_001, 2_000)
    check(hit["filled"] and hit["fill_at"] == 1_001, "the next second did not fill")


def test_period_start_counts_its_own_second():
    token = "T:yes"
    prints = [
        {"t": 900, "token": token, "p": 0.20, "s": 10},
        {"t": 1_000, "token": token, "p": 0.25, "s": 250},
    ]
    hit = paper_wave8.offer(prints, [side(token, 0.40, 0)], 1_000, 2_000)
    check(hit["filled"] and hit["fill_at"] == 1_000, "the period-start second did not count")


def test_earlier_fill_then_wider_gap():
    yes = "T:yes"
    no = "T:no"
    sides = [side(yes, 0.40, 0, "over", "yes"), side(no, 0.70, 1, "under", "no")]
    same_time = [
        {"t": 900, "token": yes, "p": 0.20, "s": 10},
        {"t": 900, "token": no, "p": 0.40, "s": 10},
        {"t": 1_010, "token": yes, "p": 0.30, "s": 200},
        {"t": 1_010, "token": no, "p": 0.50, "s": 200},
    ]
    wider = paper_wave8.offer(same_time, sides, 1_000, 2_000)
    check(wider["label"] == "under", "the wider gap did not win a tie")
    earlier = [
        {"t": 900, "token": yes, "p": 0.20, "s": 10},
        {"t": 900, "token": no, "p": 0.40, "s": 10},
        {"t": 1_005, "token": yes, "p": 0.30, "s": 200},
        {"t": 1_020, "token": no, "p": 0.50, "s": 200},
    ]
    first = paper_wave8.offer(earlier, sides, 1_000, 2_000)
    check(first["label"] == "over", "a later wider gap beat the earlier fill")


def test_horn_cuts_the_bid():
    token = "T:yes"
    prints = [
        {"t": 900, "token": token, "p": 0.20, "s": 10},
        {"t": 1_040, "token": token, "p": 0.20, "s": 500},
    ]
    cut = paper_wave8.offer(prints, [side(token, 0.40, 0)], 1_000, 1_030)
    check(not cut["filled"], "a print after the horn filled")
    check(paper_wave8.offer(prints, [side(token, 0.40, 0)], 1_000, 1_000)["reason"] == "late", "a dead window was not late")


def _allow(name):
    """The verdict may have stopped this rule. The decision test still opens it."""
    import stopped
    previous = stopped.STOPPED
    stopped.STOPPED = frozenset(item for item in previous if item != name)
    return previous


def _restore(previous):
    import stopped
    stopped.STOPPED = previous


def test_one_bet_and_a_miss_does_not_block():
    previous = _allow(paper_wave8.P3_WINNER)
    game = {"id": 7, "awayTeam": {"abbrev": "AAA"}, "homeTeam": {"abbrev": "BBB"}, "gameDate": "2026-12-05"}
    log = {"edges": [], "wave8_fees": {"KXNHL3P": ["quadratic", 1.0]}}
    miss = {"filled": False, "reason": "less than $50 traded at our price"}
    check(paper_wave8._write(log, game, paper_wave8.P3_WINNER, "1", 1_000, miss, 3, "1"), "the miss was not logged")
    check(not log["edges"][-1]["bet"], "a no-fill was counted as the bet")
    hit = {"filled": True, "price": 0.30, "side": "yes", "label": "home", "ticker": "KXNHL3P-X", "fill_at": 1_100}
    paper_wave8._write(log, game, paper_wave8.P3_WINNER, "2", 1_100, hit, 3, "2")
    check(log["edges"][-1]["bet"], "the later fill was blocked by the miss")
    check(log["edges"][-1]["fee"] == 0.0, "a quadratic series charged the resting bid")
    check(log["edges"][-1].get("fill_model") == "bid", "the logged wave 8 bet was not marked")
    check("fill_model" not in log["edges"][-2], "a no-fill was marked as a bid fill")
    paper_wave8._write(log, game, paper_wave8.P3_WINNER, "3", 1_200, dict(hit, fill_at=1_200), 3, "3")
    check(not log["edges"][-1]["bet"], "a second fill became a second bet")
    _restore(previous)


def test_cancel_and_clock_gates():
    first = {"event_id": 1, "goal_time": 1_000}
    twin = {"event_id": 2, "goal_time": 1_002}
    real = {"event_id": 3, "goal_time": 1_009}
    later = {"event_id": 4, "goal_time": 1_061}
    check(not paper_wave8._cancelled(first, [first, twin]), "a 2-second twin cancelled the goal")
    check(paper_wave8._cancelled(first, [first, real]), "a goal 9 seconds later did not cancel")
    check(not paper_wave8._cancelled(first, [first, later]), "a goal after 60 seconds still cancelled")
    check(not paper_wave8._window_ready(1_059, 1_000, None, 20.0, False), "the period-start bid closed early")
    check(paper_wave8._window_ready(1_060, 1_000, None, 20.0, False), "the period-start bid did not open for 60 seconds")
    check(not paper_wave8._window_ready(1_060, 1_000, None, 1.5, False), "a short clock ignored the horn")
    check(paper_wave8._window_ready(1_090, 1_000, 1_090, 1.5, False), "a known horn did not release the bid")
    left = 20.0 - (19 * 60 + 1) / 60.0
    check(left < paper_wave8.MIN_LEFT, "under a minute left was still a bet")
    check(not (20.0 - (19 * 60) / 60.0) < paper_wave8.MIN_LEFT, "exactly one minute left was skipped")


def test_period_start_clock():
    plays = [
        {"type": {"text": "Period Start"}, "period": {"number": 1}, "wallclock": "2026-12-05T00:00:10Z"},
        {"type": {"text": "Goal"}, "period": {"number": 1}, "wallclock": "2026-12-05T00:04:00Z", "scoringPlay": True},
        {"type": {"text": "Period End"}, "period": {"number": 1}, "wallclock": "2026-12-05T00:40:00Z"},
        {"type": {"text": "Period End"}, "period": {"number": 3}, "wallclock": "2026-12-05T02:10:00Z"},
    ]
    starts, ends = paper_wave8.period_marks(plays)
    check(starts[1] == paper_edges.unix_of(plays[0]["wallclock"]), "period 1 did not open at its start clock")
    check(starts[1] != paper_edges.unix_of(plays[1]["wallclock"]), "period 1 opened at the first goal")
    check(ends[1] < ends[3], "the period horns were swapped")


def test_finished_slate_is_not_live():
    log = {"edges": [
        {
            "strategy": paper_wave8.P1_TOTAL, "date": "2026-12-04", "away": "SJS", "home": "NYI",
            "bet": True, "filled": True, "status": "settled", "profit": 1.6028,
        },
        {
            "strategy": paper_wave8.P1_TOTAL, "date": "2026-12-04", "away": "SEA", "home": "ANA",
            "bet": True, "filled": True, "status": "settled", "profit": -1.0,
        },
        {
            "strategy": paper_wave8.P3_WINNER, "date": "2026-12-04", "away": "SJS", "home": "NYI",
            "bet": True, "filled": True, "status": "settled", "profit": 0.2555,
        },
        {
            "strategy": paper_wave8.P1_TOTAL, "date": "2026-12-04", "bet": False, "filled": False,
            "status": "no-fill",
        },
        {
            "strategy": paper_wave8.P1_TOTAL, "date": "2026-12-05", "bet": True, "filled": True,
            "status": "settled", "profit": 0.5,
        },
    ]}
    paper_wave8.tally(log)
    for row in log["edges"]:
        if row.get("date") == "2026-12-04":
            check(row.get("replay") is True, "a finished 4 Dec row was left as a live result")
    check(log["edges"][-1].get("replay") is not True, "a 5 Dec row was marked as a replay")
    opened = log["wave8_summary"][paper_wave8.P1_TOTAL]
    winner = log["wave8_summary"][paper_wave8.P3_WINNER]
    check(opened["bets"] == 1 and opened["settled"] == 1, "the 5 Dec total did not stay live")
    check(winner["bets"] == 0 and winner["roi"] is None, "the 4 Dec winner still has a live tally")
    log["edges"].pop()
    paper_wave8.tally(log)
    check(log["wave8_summary"][paper_wave8.P1_TOTAL]["bets"] == 0, "the 4 Dec totals still count as live bets")
    check(log["wave8_summary"][paper_wave8.P3_WINNER]["bets"] == 0, "the 4 Dec winner still counts as a live bet")
    check(log["wave8_summary"][paper_wave8.P1_TOTAL]["no_fills"] == 0, "a 4 Dec no-fill stayed in the live tally")


def test_missed_final_game_stays_replay():
    log = {
        "edges": [],
        "joined": {},
        "games": {"9": {"opening": 0.55, "date": "2026-12-05"}},
        "_wave8_force_replay": ["9"],
    }
    game = {
        "id": 9,
        "gameState": "OFF",
        "gameDate": "2026-12-05",
        "awayTeam": {"abbrev": "TBL"},
        "homeTeam": {"abbrev": "OTT"},
    }
    check(paper_wave8.missed_final(log, game), "a booked final game we never joined was not a replay")
    joined = dict(log)
    joined["joined"] = {"9": "seen"}
    check(not paper_wave8.missed_final(joined, game), "a game we watched was treated as missed")
    previous = _allow(paper_wave8.P1_TOTAL)
    paper_wave8._write(
        log, game, paper_wave8.P1_TOTAL, "start", 1_000,
        {"filled": False, "reason": "not 8 cents under"}, 1, "start",
    )
    _restore(previous)
    check(log["edges"][-1]["replay"] is True, "a missed-game row was stored as live")
    check(not log["edges"][-1]["bet"], "a missed-game no-fill became a live bet")
    paper_wave8.tally(log)
    row = log["wave8_summary"][paper_wave8.P1_TOTAL]
    check(row["bets"] == 0 and row["decisions"] == 0, "a replay row entered the live tally")
    pbp = {"plays": [{
        "typeDescKey": "goal",
        "eventId": 10,
        "periodDescriptor": {"number": 3, "periodType": "REG"},
        "timeInPeriod": "05:00",
        "details": {"homeScore": 1, "awayScore": 0},
    }]}
    plays = [{
        "scoringPlay": True,
        "period": {"number": 3},
        "clock": {"displayValue": "5:00"},
        "homeScore": 1,
        "awayScore": 0,
        "wallclock": "2026-12-06T01:10:00Z",
    }]
    goals = paper_wave8._tape_goals(game, pbp, plays)
    check(len(goals) == 1 and goals[0]["goal_time"], "the tape did not rebuild the goal clock")
    check(goals[0]["event_id"] == 10, "the tape goal lost its event id")


def test_rules_were_not_edited():
    text = (ROOT / "docs" / "paper-rules.md").read_text(encoding="utf-8")
    check(text.count("Frozen on 3 December 2026") == 3, "an older frozen section was edited")
    check("Frozen on 5 December 2026" in text, "the 5 December rule text is missing")
    check("Period 1 total at the start" in text and "Third-period winner after a goal" in text, "a strategy name is missing")
    check(alert.ALERT_DELAY == 30, "the goal alert delay moved")
    paper_wave8.self_check()


if __name__ == "__main__":
    test_quote_must_be_more_than_8_cents()
    test_goal_second_does_not_fill()
    test_period_start_counts_its_own_second()
    test_earlier_fill_then_wider_gap()
    test_horn_cuts_the_bid()
    test_one_bet_and_a_miss_does_not_block()
    test_cancel_and_clock_gates()
    test_period_start_clock()
    test_finished_slate_is_not_live()
    test_missed_final_game_stays_replay()
    test_rules_were_not_edited()
    print("wave 8 live checks passed")
