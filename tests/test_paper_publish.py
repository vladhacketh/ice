"""A retried publish keeps fade rows and does not duplicate watcher rows."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import paper_merge
import paper_publish


def check(ok, message):
    if not ok:
        raise SystemExit(message)


def _ids(rows):
    return [row.get("id") for row in rows or []]


def test_a_retried_push_keeps_fade_rows_and_does_not_duplicate():
    """The fade job lands a bet while this snapshot is in flight.

    The first merge keeps that bet and the watcher's new row. Merging
    the same snapshot again, now that the row is already on the tip,
    still has one copy of the row and both bets.
    """
    start = {"bets": [{"id": "fade-old", "price": 0.4}], "even_visitor": []}
    row = {
        "id": "2026020534:even-visitor",
        "strategy": "even visitor",
        "game_id": 2026020534,
        "away": "UTA",
        "home": "COL",
    }
    ours = {
        "bets": [{"id": "fade-old", "price": 0.4}],
        "even_visitor": [row],
        "slate_visitor": [{"id": "2026020534:slate-visitor", "price": 0.54}],
    }
    latest = {
        "bets": [
            {"id": "fade-old", "price": 0.41},
            {"id": "fade-new", "price": 0.33},
        ],
        "even_visitor": [],
        "missed": [{"id": "fade-miss"}],
    }
    first, alerts, bot = paper_publish.combine(start, ours, latest, None, None, None, None)
    check(_ids(first["bets"]) == ["fade-old", "fade-new"], "a fade bet was dropped")
    check(first["bets"][0]["price"] == 0.41, "the fade job's price was overwritten")
    check(_ids(first["even_visitor"]) == ["2026020534:even-visitor"], "the watcher row was dropped")
    check(_ids(first["slate_visitor"]) == ["2026020534:slate-visitor"], "the slate row was dropped")
    check(first["missed"] == [{"id": "fade-miss"}], "a fade miss was dropped")
    check(alerts is None and bot is None, "a missing file was invented")

    # The push landed, then the fade job added another bet before the retry.
    tipped = {
        "bets": first["bets"] + [{"id": "fade-later", "price": 0.2}],
        "even_visitor": list(first["even_visitor"]),
        "slate_visitor": list(first["slate_visitor"]),
        "missed": list(first["missed"]),
    }
    second, _alerts, _bot = paper_publish.combine(start, ours, tipped, None, None, None, None)
    check(_ids(second["even_visitor"]) == ["2026020534:even-visitor"], "the retry duplicated the even row")
    check(_ids(second["slate_visitor"]) == ["2026020534:slate-visitor"], "the retry duplicated the slate row")
    check(_ids(second["bets"]) == ["fade-old", "fade-new", "fade-later"], "the retry dropped a fade bet")
    check(second["missed"] == [{"id": "fade-miss"}], "the retry dropped a fade miss")


def test_alerts_and_bot_rows_merge_without_loss_or_duplicates():
    goal = {"game_id": 2026020534, "event_id": "g1", "skip": "no opening price"}
    updated = {"game_id": 2026020534, "event_id": "g1", "skip": "no opening price", "backfill": True}
    other = {"game_id": 2026020535, "event_id": "g9", "away": "VAN", "home": "SJS"}
    latest_alerts = {"goals": [goal, other], "seen": {"2026020535": ["g9"]}, "summary": {"goals_seen": 2}}
    our_alerts = {"goals": [updated], "seen": {"2026020534": ["g1"]}, "summary": {"goals_seen": 1}}
    merged = paper_merge.merge_tree(latest_alerts, our_alerts)
    check(len(merged["goals"]) == 2, "a goal was dropped or duplicated")
    by_event = {row["event_id"]: row for row in merged["goals"]}
    check(by_event["g1"]["backfill"] is True, "the retried goal did not keep our update")
    check(by_event["g9"]["home"] == "SJS", "the other game's goal was dropped")
    check(merged["seen"]["2026020535"] == ["g9"], "a seen list that only the tip had was dropped")
    check(merged["seen"]["2026020534"] == ["g1"], "our seen list was dropped")
    again = paper_merge.merge_tree(merged, our_alerts)
    check(len(again["goals"]) == 2, "merging the alerts again duplicated a goal")

    latest_bot = {
        "entries": [{"paper_id": "fade-row", "kind": "skip", "at": "t0", "reason": "old"}],
        "seen": ["fade-row"],
    }
    our_bot = {
        "entries": [
            {"paper_id": "uta-row", "kind": "skip", "at": "t1", "reason": "no opening price"},
            {"paper_id": "fade-row", "kind": "skip", "at": "t0", "reason": "old"},
        ],
        "seen": ["uta-row"],
    }
    bot = paper_merge.merge_tree(latest_bot, our_bot)
    check(len(bot["entries"]) == 2, "a bot entry was dropped or duplicated")
    check(bot["seen"] == ["fade-row", "uta-row"], "a seen key was dropped or duplicated")
    bot_again = paper_merge.merge_tree(bot, our_bot)
    check(len(bot_again["entries"]) == 2, "merging the bot log again duplicated an entry")
    check(bot_again["seen"] == ["fade-row", "uta-row"], "merging the bot log again duplicated a seen key")


def test_the_watch_step_publishes_during_the_run_and_commits_at_the_end():
    text = (_ice_root / ".github" / "workflows" / "goal-alert.yml").read_text(encoding="utf-8")
    check("python3 watcher/paper_publish.py --every 300" in text, "the watch step does not publish every five minutes")
    check("python3 watcher/paper_publish.py --once" in text, "the window does not keep its final commit")
    check("name: Commit the log on ice-paper" in text, "the final commit step was renamed")


if __name__ == "__main__":
    test_a_retried_push_keeps_fade_rows_and_does_not_duplicate()
    test_alerts_and_bot_rows_merge_without_loss_or_duplicates()
    test_the_watch_step_publishes_during_the_run_and_commits_at_the_end()
    print("paper publish checks passed")
