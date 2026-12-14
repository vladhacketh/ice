"""Kalshi shares the pre-puck window. Confirm bids open at detection."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

from pathlib import Path

import paper
import paper_edges
import paper_fast


def check(ok, message):
    if not ok:
        raise SystemExit(message)


def test_kalshi_uses_the_polymarket_window():
    ticket = {"id": "1:kalshi"}
    action, reason = paper.kalshi_call(True, ticket, None)
    check(action == "open" and reason is None, "a 24-hour Kalshi price was not opened in the window")
    action, reason = paper.kalshi_call(True, None, paper.KALSHI_MARK_REASON)
    check(action == "wait" and reason is None, "a missing Kalshi trade was locked before puck drop")
    action, reason = paper.kalshi_call(True, None, paper.KALSHI_NONE_REASON)
    check(action == "wait", "a missing Kalshi market was locked before puck drop")
    action, reason = paper.kalshi_call(True, None, paper.KALSHI_BAND_REASON)
    check(action == "miss" and reason == paper.KALSHI_BAND_REASON, "an out-of-band 24-hour price was left open")
    action, reason = paper.kalshi_call(False, ticket, None)
    check(action == "miss" and reason == paper.KALSHI_LATE_REASON, "a Kalshi ticket was backfilled after puck drop")
    check("already started" not in reason.lower(), "the late Kalshi reason says the game had started")
    action, reason = paper.kalshi_call(False, None, paper.KALSHI_MARK_REASON)
    check(reason == paper.KALSHI_MARK_REASON, "a missing 24-hour Kalshi trade was renamed")
    check("already started" not in reason.lower(), "the missing-trade reason says the game had started")
    action, reason = paper.kalshi_call(False, None, paper.KALSHI_NONE_REASON)
    check(reason == paper.KALSHI_NONE_REASON, "a missing Kalshi market was renamed")
    action, reason = paper.kalshi_call(False, None, paper.STARTED_REASON)
    check("already started" not in (reason or "").lower(), "Kalshi kept the already-started miss")
    check(paper.ENTRY_SECONDS == 24 * 3600, "the 24-hour cutoff moved")
    check(paper.miss_reason(True) == paper.STARTED_REASON, "the Polymarket late miss changed")
    check("A later trade is not the entry" in paper.__doc__, "the frozen entry sentence was edited")


def test_confirm_action_is_not_before_detection():
    check(paper_fast.NAME == "fast goal", "the old fast goal name changed")
    check(paper_fast.CONFIRM_NAME == "fast goal at confirm", "the confirm strategy was not named")
    check(paper_fast.EDGE == 0.08 and paper_fast.STAKE == 50.0 and paper_fast.FILL_WINDOW == 60, "the frozen bid changed")
    rows = paper_fast.prove_confirm()
    check(rows, "the confirm dry run wrote no rows")
    for row in rows:
        check(row["strategy"] == paper_fast.CONFIRM_NAME, "a confirm row used the old strategy name")
        action = paper_edges.unix_of(row["action_at"])
        detect = paper_edges.unix_of(row["detect_at"])
        check(detect is not None and action is not None and action >= detect, f"{row['id']} acted before detection")
        if row.get("filled"):
            check(paper_edges.unix_of(row["fill_at"]) >= detect, f"{row['id']} filled before detection")
    log = {"edges": []}
    trigger = {"t": 980, "move": 0.08}
    goal = {"detect_time": 1000, "goal_time": 996, "period": 1}
    paper_fast._write(
        log, {"id": "old", "gameDate": "2026-12-10"}, {"date": "2026-12-10"},
        trigger, goal, "moneyline", {"filled": False, "reason": "dry"}, False,
    )
    old = log["edges"][0]
    check(old["strategy"] == "fast goal", "the old fast goal row was renamed")
    check(paper_edges.unix_of(old["action_at"]) == 980, "the old fast goal clock moved off the jump")


def test_readme_marks_the_rows():
    readme = (Path(__file__).resolve().parents[1] / "docs" / "paper-rules.md").read_text()
    fast = readme.split("## Fast goal\n", 1)[1].split("## Fast goal at confirm", 1)[0]
    check("not tradable: fills before detection" in fast, "the old fast goal row was not marked")
    check("The bets are placed on the jump's clock" in fast, "the old fast goal rule was rewritten")
    confirm = readme.split("## Fast goal at confirm\n", 1)[1].split("## Period winner", 1)[0]
    check("before any of these rows are scored" in confirm, "the confirm rule was written after scoring")
    check("fast goal at confirm" in confirm, "the confirm strategy name is missing")
    check("8 cents" in confirm and "$50" in confirm and "60" in confirm, "the confirm bid size changed")
    check("roi" not in confirm.lower(), "the confirm section already has a score")
    check(
        "not tradable live: acts before detection" in readme,
        "the 1-second period bid was not marked",
    )
    check("This detection row is the counted one." in readme, "the detection variant was not marked as counted")


if __name__ == "__main__":
    test_kalshi_uses_the_polymarket_window()
    test_confirm_action_is_not_before_detection()
    test_readme_marks_the_rows()
    print("confirm and fade checks passed")
