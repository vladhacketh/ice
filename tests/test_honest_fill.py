"""The honest score sits beside the frozen one, and the new bid opens at detection."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import paper_edges
import paper_honest
import paper_wave10
import paper_wave8

GOAL = 1_000
DETECT = GOAL + 50


def check(ok, message):
    if not ok:
        raise SystemExit(message)


def test_frozen_fill_stays_and_the_honest_score_waits_for_detection():
    trades = [
        {"t": GOAL + 40, "token": "home", "p": 0.40, "s": 10, "side": "BUY"},
        {"t": GOAL + 46, "token": "home", "p": 0.40, "s": 200, "side": "BUY"},
        {"t": DETECT, "token": "home", "p": 0.20, "s": 500, "side": "BUY"},
        {"t": DETECT + 1, "token": "home", "p": 0.42, "s": 200, "side": "BUY"},
    ]
    frozen = paper_edges.decide_rest(trades, 0.55, GOAL + paper_edges.ACT_DELAY, None)
    honest = paper_edges.decide_rest(
        paper_honest.fills_after(trades, DETECT), 0.55, DETECT, None,
    )
    check(frozen.get("filled") and frozen.get("fill_at") == GOAL + 46, "the frozen bid did not fill on its own window")
    check(not honest.get("filled") or honest.get("fill_at") != DETECT, "the detection second filled the honest bid")
    check(honest.get("filled") and honest.get("fill_at") == DETECT + 1, "a print after detection did not fill")
    row = {
        "strategy": "resting bid",
        "price": frozen.get("price"),
        "filled": True,
        "reason": frozen.get("reason"),
        "fill_at": frozen.get("fill_at"),
    }
    paper_honest.attach(row, DETECT, honest)
    check(row["price"] == frozen["price"] and row["filled"] is True, "the frozen price moved")
    check(row["reason"] == frozen["reason"] and row["fill_at"] == GOAL + 46, "the frozen fill moved")
    check(row["detected_at"].endswith("Z"), "detected_at was not logged")
    check(row["fill_at_detection"]["filled"] is True, "fill_at_detection did not log the later fill")
    check(row["fill_at_detection"]["fill_at"] != row["detected_at"], "fill_at_detection used the detection second")
    check(frozen["price"] == frozen["our_price"] and honest["price"] == honest["our_price"], "a bid fill was not scored at our bid")
    check(frozen.get("fill_model") == "bid" and row["fill_at_detection"].get("fill_model") == "bid", "the bid fill was not marked")
    check(row["fill_at_detection"]["fill_at"] != paper_edges.iso(frozen["fill_at"]), "the honest fill used the frozen second")


def test_detection_bid_ignores_the_detection_second():
    paper_wave10.self_check()
    side = {"token": "yes", "bid": 0.40, "fair": 0.55, "rank": 0, "side": "yes", "label": "yes", "ticker": "T"}
    prints = [
        {"t": GOAL, "token": "yes", "p": 0.40, "s": 10},
        {"t": DETECT, "token": "yes", "p": 0.20, "s": 500},
        {"t": DETECT + 5, "token": "yes", "p": 0.40, "s": 200},
    ]
    frozen = paper_wave8.offer(prints, [side], GOAL + 1, None)
    honest = paper_wave10.at_detection_offer(prints, [side], DETECT, None)
    check(frozen.get("filled") and frozen.get("fill_at") == DETECT, "the published bid did not count its own window")
    check(honest.get("filled") and honest.get("fill_at") == DETECT + 5, "the detection bid did not open at detection")
    check(honest.get("fill_at") != DETECT, "the detection second counted")


def test_new_strategy_starts_with_no_live_bets():
    log = {"edges": [{
        "strategy": paper_wave10.DETECT,
        "date": "2026-12-06",
        "replay": True,
        "bet": True,
        "filled": True,
        "status": "settled",
        "profit": 1.0,
        "detected_at": "2026-12-06T20:29:00Z",
        "fill_at_detection": {"filled": True, "price": 0.4},
    }]}
    paper_wave10.tally(log)
    row = log["wave10_summary"][paper_wave10.DETECT]
    check(row["bets"] == 0 and row["decisions"] == 0, "a replay detection row entered the live tally")
    check(paper_wave10.DETECT_FROM == "2026-12-07", "the live start moved")


if __name__ == "__main__":
    test_frozen_fill_stays_and_the_honest_score_waits_for_detection()
    test_detection_bid_ignores_the_detection_second()
    test_new_strategy_starts_with_no_live_bets()
    print("honest fill checks passed")
