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


def test_a_replay_does_not_replace_a_goals_detection_or_fair():
    """The restarted watcher saw CAR@CBJ 134 again at 00:42:25Z.

    The published detection, the before prices, and the fair stay.
    A team learned later can still fill a blank.
    """
    latest = {
        "goals": [{
            "game_id": 2026020541,
            "event_id": 134,
            "detect_at": "2026-12-16T00:20:16Z",
            "detect_time": 1797380416,
            "delay_seconds": 63,
            "polymarket_before": 0.11,
            "prices_before": {"kalshi": 0.11, "polymarket": 0.11},
            "skip": "no fill at the ask",
            "team": None,
        }],
        "edges": [{
            "id": "2026020541:resting bid:134",
            "game_id": 2026020541,
            "strategy": "resting bid",
            "detect_at": "2026-12-16T00:20:16Z",
            "fair": 0.0817,
            "reason": "not 8 cents under the model",
        }],
    }
    ours = {
        "goals": [{
            "game_id": 2026020541,
            "event_id": 134,
            "detect_at": "2026-12-16T00:42:25Z",
            "detect_time": 1797381745,
            "delay_seconds": 1392,
            "polymarket_before": 0.09,
            "prices_before": {"kalshi": 0.18, "polymarket": 0.23},
            "skip": "seen before restart",
            "team": "CAR",
        }],
        "edges": [{
            "id": "2026020541:resting bid:134",
            "game_id": 2026020541,
            "strategy": "resting bid",
            "detect_at": "2026-12-16T00:42:25Z",
            "fair": 0.0806,
            "reason": "another goal within 2 minutes",
        }],
    }
    merged = paper_merge.merge_tree(latest, ours)
    goal = merged["goals"][0]
    check(goal["detect_at"] == "2026-12-16T00:20:16Z", "a replay replaced detect_at")
    check(goal["delay_seconds"] == 63, "a replay replaced the lag")
    check(goal["polymarket_before"] == 0.11, "a replay replaced the Polymarket price")
    check(goal["prices_before"]["kalshi"] == 0.11, "a replay replaced the Kalshi price")
    check(goal["skip"] == "no fill at the ask", "a replay replaced the skip")
    check(goal["team"] == "CAR", "a blank team was not filled")
    edge = merged["edges"][0]
    check(edge["fair"] == 0.0817, "a replay replaced the fair")
    check(edge["detect_at"] == "2026-12-16T00:20:16Z", "a replay replaced the edge detect_at")
    check(edge["reason"] == "not 8 cents under the model", "a replay replaced the edge reason")
    check(len(merged["goals"]) == 1, "the replay duplicated the goal")


def test_one_goal_keeps_both_bot_orders():
    """NYR@PHI goal 85. The two resting bids share an event id.

    The publish used to keep one row and both seen ids, so the other
    strategy looked finished and was never logged.
    """
    latest = {"entries": [], "seen": []}
    ours = {
        "entries": [
            {
                "paper_id": "2026020547:resting bid:85",
                "kind": "intent",
                "at": "2026-12-17T00:43:01Z",
                "game_id": 2026020547,
                "event_id": 85,
                "strategy": "resting bid",
            },
            {
                "paper_id": "2026020547:resting bid:85",
                "kind": "skip",
                "at": "2026-12-17T00:43:01Z",
                "reason": "ImportError",
                "game_id": 2026020547,
                "event_id": 85,
                "strategy": "resting bid",
            },
            {
                "paper_id": "2026020547:resting bid 6c:85",
                "kind": "skip",
                "at": "2026-12-17T00:43:01Z",
                "reason": "ImportError",
                "game_id": 2026020547,
                "event_id": 85,
                "strategy": "resting bid 6c",
            },
        ],
        "seen": ["2026020547:resting bid:85", "2026020547:resting bid 6c:85"],
    }
    merged = paper_merge.merge_tree(latest, ours)
    ids = {row["paper_id"] for row in merged["entries"]}
    check(ids == {
        "2026020547:resting bid:85",
        "2026020547:resting bid 6c:85",
    }, "one goal's two orders collapsed")
    kinds = {(row["paper_id"], row["kind"]) for row in merged["entries"]}
    check(("2026020547:resting bid:85", "intent") in kinds, "the intent row was dropped")
    check(("2026020547:resting bid:85", "skip") in kinds, "the skip row was dropped")
    check(merged["seen"] == ours["seen"], "a seen id was dropped")
    again = paper_merge.merge_tree(merged, ours)
    check(len(again["entries"]) == 3, "merging the same orders duplicated a row")


def test_the_watch_step_publishes_during_the_run_and_commits_at_the_end():
    text = (_ice_root / ".github" / "workflows" / "goal-alert.yml").read_text(encoding="utf-8")
    check("bash watcher/job_python.sh client" in text, "the watch job does not install polymarket-client")
    check("b._load_secure_client()" in text, "the watch job does not prove the client import")
    check("python3 watcher/paper_publish.py --every 300" in text, "the watch step does not publish every five minutes")
    check("python3 watcher/paper_publish.py --once" in text, "the window does not keep its final commit")
    check("name: Commit the log on ice-paper" in text, "the final commit step was renamed")
    check("git pull --rebase" not in text, "the goal log push still rebases and can drop a non-fast-forward")
    check("watch-kick has to carry this file" in text, "a kick can still run a workflow that never publishes")


def _git(args, cwd):
    import subprocess
    completed = subprocess.run(["git", *args], cwd=cwd, text=True, capture_output=True)
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise RuntimeError(f"git {' '.join(args)} failed: {detail}")
    return completed


def _write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(__import__("json").dumps(payload, indent=2) + "\n", encoding="utf-8")


def _tip_alerts(origin):
    import json
    import subprocess
    text = subprocess.check_output(
        ["git", "--git-dir", str(origin), "show", "ice-paper:paper/alerts.json"],
        text=True,
    )
    return json.loads(text)


def test_a_rejected_push_merges_onto_the_tip_that_moved():
    """ice-paper moves after the snapshot is committed. The retry keeps both goals."""
    import os
    import tempfile
    from pathlib import Path

    sleep = paper_publish.time.sleep
    paper_publish.time.sleep = lambda *_args, **_kwargs: None
    previous_alert = os.environ.get("ALERT_LOG")
    previous_bot = os.environ.get("BOT_LOG")
    previous_tree = paper_publish.WORKTREE
    previous_start = paper_publish.START_LOG
    try:
        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            origin = tmp / "origin.git"
            seed = tmp / "seed"
            _git(["init", "-b", "ice-paper", str(seed)], tmp)
            _git(["config", "user.email", "test@example.com"], seed)
            _git(["config", "user.name", "test"], seed)
            old = {"goals": [{"game_id": 2026020539, "event_id": "old"}]}
            _write(seed / "paper" / "alerts.json", old)
            _write(seed / "paper" / "log.json", {"bets": []})
            _write(seed / "bot" / "log.json", {"entries": [], "seen": []})
            _git(["add", "paper", "bot"], seed)
            _git(["commit", "-m", "base"], seed)
            _git(["init", "--bare", str(origin)], tmp)
            _git(["remote", "add", "origin", str(origin)], seed)
            _git(["push", "-u", "origin", "ice-paper"], seed)
            _git(["symbolic-ref", "HEAD", "refs/heads/ice-paper"], origin)

            watcher = tmp / "watcher"
            _git(["clone", str(origin), str(watcher)], tmp)
            live = {
                "goals": [
                    {"game_id": 2026020539, "event_id": "old"},
                    {"game_id": 2026020539, "event_id": "since-0016"},
                ],
            }
            _write(watcher / "paper" / "alerts.json", live)
            os.environ["ALERT_LOG"] = str(watcher / "paper" / "alerts.json")
            os.environ["BOT_LOG"] = str(watcher / "bot" / "log.json")
            paper_publish.WORKTREE = tmp / "publish-wt"
            paper_publish.START_LOG = tmp / "no-start.json"

            mover = tmp / "mover"
            _git(["clone", str(origin), str(mover)], tmp)
            _git(["config", "user.email", "test@example.com"], mover)
            _git(["config", "user.name", "test"], mover)
            _git(["checkout", "-B", "ice-paper", "origin/ice-paper"], mover)
            moved = {
                "goals": [
                    {"game_id": 2026020539, "event_id": "old"},
                    {"game_id": 2026020539, "event_id": "backfill"},
                ],
            }

            real_run = paper_publish._run
            seen = {"pushes": 0}

            def wrapped(args, cwd, check=True):
                if args[:3] == ["git", "push", "origin"] and "HEAD:ice-paper" in args:
                    seen["pushes"] += 1
                    if seen["pushes"] == 1:
                        _write(mover / "paper" / "alerts.json", moved)
                        _git(["add", "paper/alerts.json"], mover)
                        _git(["commit", "-m", "Backfill the Rangers at New Jersey Polymarket opening."], mover)
                        _git(["push", "origin", "ice-paper"], mover)
                return real_run(args, cwd, check=check)

            paper_publish._run = wrapped
            try:
                result = paper_publish.publish_once(watcher)
            finally:
                paper_publish._run = real_run
            check(result == "pushed", "a rejected push was not published on the retry")
            check(seen["pushes"] == 2, "the rejected push was not retried")
            ids = [row["event_id"] for row in _tip_alerts(origin)["goals"]]
            check(ids == ["old", "backfill", "since-0016"], f"the retry dropped or duplicated a goal: {ids}")

            torn = tmp / "torn-alerts.json"
            torn.write_text("{", encoding="utf-8")
            os.environ["ALERT_LOG"] = str(torn)
            paper_publish.READ_SECONDS = 0.2
            try:
                paper_publish.publish_once(watcher)
            except RuntimeError as error:
                check("could not read" in str(error) or "unreadable" in str(error).lower() or "torn" in str(error), str(error))
            else:
                raise SystemExit("a torn alerts file was treated as nothing to publish")
            check(_tip_alerts(origin)["goals"][-1]["event_id"] == "since-0016", "a torn read still moved ice-paper")
    finally:
        paper_publish.time.sleep = sleep
        paper_publish.WORKTREE = previous_tree
        paper_publish.START_LOG = previous_start
        paper_publish.READ_SECONDS = 3
        paper_publish._run = real_run if "real_run" in dir() else paper_publish._run
        if previous_alert is None:
            os.environ.pop("ALERT_LOG", None)
        else:
            os.environ["ALERT_LOG"] = previous_alert
        if previous_bot is None:
            os.environ.pop("BOT_LOG", None)
        else:
            os.environ["BOT_LOG"] = previous_bot


def test_a_retraction_survives_republish_and_other_goals_stay():
    """Void and retracted stay. Another goal's detect time and fair do not move."""
    latest = {
        "goals": [
            {
                "game_id": 2026020539,
                "event_id": 853,
                "detect_at": "2026-12-16T02:08:24Z",
                "detect_time": 1797386904,
                "fair": 0.9847,
                "home_score": 3,
                "away_score": 1,
                "status": "retracted",
                "retracted_at": "2026-12-16T02:12:00Z",
            },
            {
                "game_id": 2026020539,
                "event_id": 788,
                "detect_at": "2026-12-16T01:58:17Z",
                "fair": 0.8595,
            },
        ],
        "edges": [{
            "id": "2026020539:kalshi moneyline:853",
            "game_id": 2026020539,
            "detect_at": "2026-12-16T02:08:24Z",
            "fair": 0.9847,
            "price": 0.9047,
            "status": "void",
            "voided_at": "2026-12-16T02:12:00Z",
        }],
    }
    ours = {
        "goals": [
            {
                "game_id": 2026020539,
                "event_id": 853,
                "detect_at": "2026-12-16T02:20:00Z",
                "detect_time": 1797387600,
                "fair": 0.5,
                "home_score": 2,
                "away_score": 1,
                "status": "open",
            },
            {
                "game_id": 2026020539,
                "event_id": 788,
                "detect_at": "2026-12-16T02:20:00Z",
                "fair": 0.1,
            },
        ],
        "edges": [{
            "id": "2026020539:kalshi moneyline:853",
            "game_id": 2026020539,
            "detect_at": "2026-12-16T02:20:00Z",
            "fair": 0.5,
            "price": 0.4,
            "status": "open",
        }],
    }
    bot_latest = {"entries": [{
        "paper_id": "2026020539:kalshi moneyline:853",
        "kind": "dry-run",
        "at": "2026-12-16T02:10:13Z",
        "status": "void",
        "voided_at": "2026-12-16T02:12:00Z",
        "paper_price": 0.9047,
    }]}
    bot_ours = {"entries": [{
        "paper_id": "2026020539:kalshi moneyline:853",
        "kind": "dry-run",
        "at": "2026-12-16T02:10:13Z",
        "status": "open",
        "paper_price": 0.9047,
    }]}
    merged = paper_merge.merge_tree(latest, ours)
    goal = merged["goals"][0]
    other = merged["goals"][1]
    check(goal["status"] == "retracted", "a republish cleared the retraction")
    check(goal["detect_at"] == "2026-12-16T02:08:24Z", "a republish replaced detect_at")
    check(goal["fair"] == 0.9847, "a republish replaced fair")
    check(goal["home_score"] == 3, "a republish replaced the score")
    check(other["detect_at"] == "2026-12-16T01:58:17Z", "another goal's detect_at moved")
    check(other["fair"] == 0.8595, "another goal's fair moved")
    edge = merged["edges"][0]
    check(edge["status"] == "void", "a republish reopened the void bet")
    check(edge["fair"] == 0.9847 and edge["price"] == 0.9047, "the void bet lost its price")
    bot = paper_merge.merge_tree(bot_latest, bot_ours)
    check(bot["entries"][0]["status"] == "void", "a republish reopened the dry-run")
    check(bot["entries"][0]["paper_price"] == 0.9047, "the dry-run price moved")


def test_a_promoted_goal_leaves_confirming_and_espn_id_is_kept():
    """Event 434 moved into goals. The union must not leave it confirming.

    A null espn_id on one side must not wipe an id the other side has.
    """
    waiting = {"game_id": 2026020544, "event_id": 990, "detect_time": 2}
    latest = {
        "confirming": [
            {"game_id": 2026020547, "event_id": 434, "detect_time": 1},
            waiting,
            {"game_id": 2026020537, "event_id": 1093, "detect_time": 3},
        ],
        "goals": [{"game_id": 2026020547, "event_id": 85, "detect_time": 4, "detect_at": "t0"}],
        "games": {"2026020547": {"away": "NYR", "home": "PHI", "espn_id": None, "date": "2026-12-16"}},
    }
    ours = {
        "confirming": [waiting],
        "goals": [
            {"game_id": 2026020547, "event_id": 85, "detect_time": 9, "detect_at": "t1"},
            {"game_id": 2026020547, "event_id": 434, "detect_time": 1, "skip": "no fill at the ask"},
        ],
        "games": {"2026020547": {"away": "NYR", "home": "PHI", "espn_id": "401892942", "date": "2026-12-16"}},
    }
    merged = paper_merge.merge_tree(latest, ours)
    confirming = [(row["game_id"], row["event_id"]) for row in merged["confirming"]]
    check(confirming == [(2026020544, 990), (2026020537, 1093)], "a promoted goal stayed in confirming")
    goal_ids = [row["event_id"] for row in merged["goals"]]
    check(goal_ids == [85, 434], "the promoted goal was dropped from goals")
    check(merged["goals"][0]["detect_at"] == "t0", "a replay replaced detect_at")
    check(merged["games"]["2026020547"]["espn_id"] == "401892942", "publish dropped espn_id")
    wiped = paper_merge.merge_tree(
        merged,
        {"games": {"2026020547": {"espn_id": None}}},
    )
    check(wiped["games"]["2026020547"]["espn_id"] == "401892942", "a null espn_id wiped the published id")
    check(
        [(row["game_id"], row["event_id"]) for row in wiped["confirming"]] == confirming,
        "merging again put the promoted goal back in confirming",
    )


if __name__ == "__main__":
    test_a_retried_push_keeps_fade_rows_and_does_not_duplicate()
    test_alerts_and_bot_rows_merge_without_loss_or_duplicates()
    test_one_goal_keeps_both_bot_orders()
    test_a_replay_does_not_replace_a_goals_detection_or_fair()
    test_the_watch_step_publishes_during_the_run_and_commits_at_the_end()
    test_a_rejected_push_merges_onto_the_tip_that_moved()
    test_a_retraction_survives_republish_and_other_goals_stay()
    test_a_promoted_goal_leaves_confirming_and_espn_id_is_kept()
    print("paper publish checks passed")
