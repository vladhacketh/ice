"""ESPN clocks that the VPN could not read, filled on a US runner."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if str(_ice_root) not in sys.path:
    sys.path.insert(0, str(_ice_root))
import icepath  # noqa: F401

import json
import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone

import alert
import espn_backfill


def check(ok, message):
    if not ok:
        raise SystemExit(message)


NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc).timestamp()
WALL = "2026-12-17T00:43:00Z"
WALL_UNIX = int(datetime(2026, 12, 17, 0, 43, tzinfo=timezone.utc).timestamp())
OLD_UNIX = int(datetime(2026, 12, 1, 0, 43, tzinfo=timezone.utc).timestamp())


def _play(wall, clock, home, away):
    return {
        "scoringPlay": True,
        "period": {"number": 1},
        "clock": {"displayValue": clock},
        "homeScore": home,
        "awayScore": away,
        "wallclock": wall,
    }


def _event(event_id, away, home):
    return {
        "id": event_id,
        "competitions": [{
            "competitors": [
                {"homeAway": "away", "team": {"abbreviation": away}},
                {"homeAway": "home", "team": {"abbreviation": home}},
            ],
        }],
    }


def _goal(game_id, event_id, clock, home, away, detect, date="2026-12-16"):
    return {
        "game_id": game_id,
        "event_id": event_id,
        "period": 1,
        "clock": clock,
        "home_score": home,
        "away_score": away,
        "detect_time": detect,
        "detect_at": datetime.fromtimestamp(detect, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "date": date,
        "goal_at": None,
    }


def _log():
    return {
        "games": {
            "501": {
                "away": "NYI",
                "home": "COL",
                "date": "2026-12-16",
                "start": "2026-12-17T00:30:00Z",
                "espn_try": NOW + 100000,
                "strength": 0.5,
            },
            "503": {
                "away": "VAN",
                "home": "ANA",
                "date": "2026-12-16",
                "start": "2026-12-17T03:00:00Z",
                "espn_id": "402",
                "espn_try": NOW + 100000,
            },
            "504": {
                "away": "BOS",
                "home": "DET",
                "date": "2026-12-01",
                "start": "2026-12-01T00:00:00Z",
            },
        },
        "goals": [
            _goal("501", "12", "02:22", 1, 0, WALL_UNIX + 40),
            _goal("503", "9", "10:00", 2, 0, WALL_UNIX + 200),
            _goal("504", "1", "05:00", 1, 0, OLD_UNIX, date="2026-12-01"),
        ],
        "alerts": [
            {"id": "501:12", "game_id": "501", "event_id": "12", "side": "home", "fair": None},
            {"id": "501:99", "game_id": "501", "event_id": "99", "side": "away", "fair": 0.55},
            {"id": "503:9", "game_id": "503", "event_id": "9", "side": "away", "fair": None},
            {"id": "504:1", "game_id": "504", "event_id": "1", "side": "home", "fair": None},
        ],
        "edges": [
            {
                "id": "501:resting bid:12",
                "game_id": "501",
                "event_id": "12",
                "strategy": "resting bid",
                "reason": "no wall clock",
                "bet": False,
            },
            {
                "id": "501:resting bid:8",
                "game_id": "501",
                "event_id": "8",
                "strategy": "resting bid",
                "reason": "no wall clock on a nearby goal",
                "bet": False,
            },
            {
                "id": "501:kept",
                "game_id": "501",
                "strategy": "resting bid",
                "reason": "no wall clock",
                "bet": True,
            },
        ],
        "edge_decided": {"501": {"rest": ["12", "99"], "closed": True}},
    }


def _fetch(calls, summary_error=None):
    def fetch(url):
        calls.append(url)
        if "scoreboard" in url:
            if summary_error == "board":
                raise RuntimeError("ESPN returned HTTP 403 for the scoreboard")
            return {"events": [_event("401", "NYI", "COL"), _event("402", "VAN", "ANA")]}
        if "summary?event=401" in url:
            if summary_error == "403":
                raise RuntimeError("ESPN returned HTTP 403 for the summary")
            if summary_error == "500":
                raise RuntimeError("ESPN returned HTTP 500 for the summary")
            return {"plays": [_play(WALL, "2:22", 1, 0)]}
        if "summary?event=402" in url:
            if summary_error == "403-late":
                raise RuntimeError("ESPN returned HTTP 403 for the summary")
            return {"plays": [_play(WALL, "10:00", 2, 0)]}
        if "/schedule/" in url:
            return {"gameWeek": [{"games": [{"id": 501, "away": "NYI"}, {"id": 501}]}]}
        raise AssertionError(url)

    return fetch


def test_recent_null_clocks_are_filled():
    """A recent null clock gets its wall time. An old one, and a stored fair, stay."""
    calls = []
    log = _log()
    real = alert._model_for
    alert._model_for = lambda info, goal: 0.62
    try:
        result = espn_backfill.backfill(log, _fetch(calls), now=NOW, games=[], graders=[])
    finally:
        alert._model_for = real
    goal = log["goals"][0]
    late = log["goals"][1]
    old = log["goals"][2]
    check(goal["goal_at"] == WALL, "the wall clock was not stored")
    check(goal["lag_seconds"] == 40 and goal["delay_seconds"] == 40, "the lag was not 40 seconds")
    check(log["games"]["501"]["espn_id"] == "401", "the scoreboard id was not stored")
    check(log["games"]["501"]["espn_try"] == NOW + 100000, "the vpn backoff was rewritten")
    check(log["alerts"][0]["goal_at"] == WALL and log["alerts"][0]["fair"] == 0.62, "the alert clock and fair were not filled")
    check(log["alerts"][1]["fair"] == 0.55, "a published fair was rewritten")
    check(late["lag_seconds"] == 200 and late.get("delay_seconds") is None, "a restart lag was stored as a delay")
    check(late.get("skip") == alert.RESTART_SKIP, "a late first look was not marked")
    check(log["alerts"][2]["fair"] == 0.38, "the away fair was not one minus the model")
    check(old["goal_at"] is None and log["alerts"][3]["fair"] is None, "an old game was backfilled")
    check(not any("20261201" in url or "2026-12-01" in url for url in calls), "the old game was fetched")
    check(any("summary?event=401" in url for url in calls), "the summary was not fetched")
    check(any("scoreboard" in url for url in calls), "a missing id did not read the scoreboard")
    check("501" in result["games"] and "503" in result["games"], "the filled games were not reported")
    check(result["blocked"] is None, "a 200 was treated as a block")
    ids = [row.get("id") for row in log["edges"]]
    check("501:resting bid:12" not in ids and "501:resting bid:8" not in ids, "a placeholder row stayed")
    check("501:kept" in ids, "a real bet was dropped")
    check(log["edge_decided"]["501"]["rest"] == ["99"], "the decided event was not cleared")
    check(log["edge_decided"]["501"]["closed"] is False, "the game stayed closed")
    check("espn_try" not in log, "the backoff was written onto the log")


def test_a_403_does_not_invent_a_clock_and_a_500_does_not_stop_the_next_game():
    calls = []
    blocked = _log()
    result = espn_backfill.apply_clocks(blocked, _fetch(calls, "board"), now=NOW)
    check(blocked["goals"][0]["goal_at"] is None, "a 403 invented a clock")
    check(result["blocked"] and "403" in result["blocked"], "the 403 was not reported")
    check(result["games"] == [], "a blocked board was published as filled")

    calls.clear()
    mixed = _log()
    mixed["games"]["501"]["espn_id"] = "401"
    result = espn_backfill.apply_clocks(mixed, _fetch(calls, "500"), now=NOW)
    check(mixed["goals"][0]["goal_at"] is None, "a 500 invented a clock")
    check(mixed["goals"][1]["goal_at"] == WALL, "the next game was skipped after a 500")
    check(result["blocked"] is None, "a 500 stopped the run")

    calls.clear()
    late = _log()
    late["games"]["501"]["espn_id"] = "401"
    result = espn_backfill.apply_clocks(late, _fetch(calls, "403-late"), now=NOW)
    check(late["goals"][0]["goal_at"] == WALL, "a clock read before the 403 was dropped")
    check(late["goals"][1]["goal_at"] is None, "a 403 on the second game invented a clock")
    check(result["blocked"] and "403" in result["blocked"], "the later 403 was not reported")
    check("501" in result["games"], "the clock read before the 403 was not kept")


def test_one_grader_failing_does_not_stop_the_others():
    log = {}
    seen = []

    def bad(log, games, now):
        del log, games, now
        raise RuntimeError("nope")

    def good(log, games, now):
        del games, now
        seen.append("good")
        log["graded"] = True

    failed = espn_backfill.grade_pending(log, [], NOW, graders=(("edges", bad), ("fast", good)))
    check(log["graded"] is True and seen == ["good"], "a failed grader stopped the next one")
    check(failed == ["edges"] and "edges_error" not in log, "the grader error was written onto the log")


def test_the_paper_strategies_can_be_graded():
    """An empty log does not stop the strategies, and a failure stays off the file."""
    names = [name for name, _run in espn_backfill._default_graders()]
    check(
        names == ["edges", "periods", "wave8", "wave10", "lines", "fast"],
        "a paper strategy was dropped from the backfill",
    )
    log = {"edges": [], "goals": [], "games": {}, "alerts": []}
    failed = espn_backfill.grade_pending(log, [], NOW)
    check(failed == [] and "edges_error" not in log, "grading an empty log failed")


def test_schedule_ids_are_one_each():
    def fetch(url):
        if url.endswith("2026-12-16"):
            return {"gameWeek": [{"games": [{"id": 1}, {"id": 2, "away": "A"}]}]}
        return {"gameWeek": [{"games": [{"id": 2, "away": "B"}, {"id": 3}]}]}

    games = espn_backfill.games_for(["2026-12-16", "2026-12-17"], fetch)
    check([game["id"] for game in games] == [1, 2, 3], "a game id was repeated")
    check(games[1]["away"] == "A", "the second copy of a game replaced the first")


def test_merge_keeps_published_clocks_and_replaces_placeholders():
    latest = {
        "goals": [
            {"game_id": "501", "event_id": "12", "goal_at": None, "detect_at": "2026-12-17T00:43:40Z"},
            {"game_id": "900", "event_id": "1", "goal_at": "2026-12-16T01:00:00Z", "fair": 0.4},
        ],
        "alerts": [
            {"id": "501:12", "fair": None},
            {"id": "900:1", "fair": 0.4},
        ],
        "edges": [{
            "id": "501:resting bid:12",
            "game_id": "501",
            "event_id": "12",
            "strategy": "resting bid",
            "reason": "no wall clock",
            "bet": False,
        }],
        "edge_decided": {
            "501": {"rest": ["12"], "closed": True},
            "900": {"rest": ["1"]},
        },
    }
    ours = {
        "goals": [{
            "game_id": "501",
            "event_id": "12",
            "goal_at": WALL,
            "goal_time": WALL_UNIX,
            "lag_seconds": 40,
            "delay_seconds": 40,
            "detect_at": "2026-12-17T00:44:00Z",
            "fair": 0.9,
        }],
        "alerts": [{"id": "501:12", "fair": 0.62}],
        "edges": [{
            "id": "501:resting bid:12",
            "game_id": "501",
            "event_id": "12",
            "strategy": "resting bid",
            "reason": "no fill",
            "bet": False,
        }],
        "edge_decided": {"501": {"rest": [], "closed": False}},
    }
    merged = espn_backfill.merge_backfill(latest, ours, ["501"])
    goals = {(str(row["game_id"]), str(row["event_id"])): row for row in merged["goals"]}
    check(goals[("501", "12")]["goal_at"] == WALL, "a null clock did not take the backfill")
    check(goals[("501", "12")]["detect_at"] == "2026-12-17T00:43:40Z", "a published detect time was replaced")
    check(goals[("900", "1")]["goal_at"] == "2026-12-16T01:00:00Z", "a published clock was replaced")
    check(goals[("900", "1")]["fair"] == 0.4, "a published fair was replaced")
    check(merged["edges"][0]["reason"] == "no fill", "the placeholder reason stayed")
    check(merged["edge_decided"]["501"]["rest"] == [], "a cleared decision was unioned back")
    check(merged["edge_decided"]["900"]["rest"] == ["1"], "another game's decisions were replaced")
    again = espn_backfill.merge_backfill(merged, ours, ["501"])
    check(len(again["goals"]) == 2, "the retry duplicated a goal")
    check(len(again["edges"]) == 1 and again["edges"][0]["reason"] == "no fill", "the retry duplicated an edge")
    tipped = json.loads(json.dumps(merged))
    tipped["goals"].append({"game_id": "901", "event_id": "2", "goal_at": "2026-12-16T02:00:00Z"})
    retry = espn_backfill.merge_backfill(tipped, ours, ["501"])
    ids = [(str(row["game_id"]), str(row["event_id"])) for row in retry["goals"]]
    check(ids.count(("501", "12")) == 1 and ("901", "2") in ids, "a goal added on the tip was dropped")

    dropped = json.loads(json.dumps(latest))
    emptied = json.loads(json.dumps(ours))
    emptied["edges"] = []
    emptied["edge_decided"] = {"501": {"rest": [], "closed": False}}
    cleared = espn_backfill.merge_backfill(dropped, emptied, ["501"])
    check(cleared["edges"] == [], "a deleted placeholder came back")


def _git(args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


def test_publish_pushes_alerts_and_a_retry_does_not_duplicate():
    """The ice-paper tip gains the clock, and pushing the same snapshot again is a no-op."""
    root = Path(tempfile.mkdtemp(prefix="ice-espn-backfill-"))
    remote = root / "remote"
    local = root / "local"
    work = root / "work"
    remote.mkdir()
    local.mkdir()
    saved = os.environ.get("ESPN_WORKTREE")
    os.environ["ESPN_WORKTREE"] = str(work)
    try:
        _git(["init", "--bare"], remote)
        _git(["init", "-b", "main"], local)
        _git(["config", "user.email", "t@example.com"], local)
        _git(["config", "user.name", "t"], local)
        latest = {
            "goals": [
                {"game_id": "501", "event_id": "12", "goal_at": None},
                {"game_id": "900", "event_id": "1", "goal_at": "2026-12-16T01:00:00Z", "fair": 0.4},
            ],
            "edges": [{
                "id": "501:resting bid:12",
                "game_id": "501",
                "event_id": "12",
                "reason": "no wall clock",
                "bet": False,
            }],
        }
        (local / "paper").mkdir()
        (local / "paper" / "alerts.json").write_text(json.dumps(latest) + "\n", encoding="utf-8")
        (local / "README.md").write_text("code\n", encoding="utf-8")
        _git(["add", "paper/alerts.json", "README.md"], local)
        _git(["commit", "-m", "base"], local)
        _git(["branch", "ice-paper"], local)
        _git(["remote", "add", "origin", str(remote)], local)
        _git(["push", "origin", "main", "ice-paper"], local)
        ours = {
            "goals": [{
                "game_id": "501",
                "event_id": "12",
                "goal_at": WALL,
                "lag_seconds": 40,
                "fair": 0.9,
            }],
            "edges": [{
                "id": "501:resting bid:12",
                "game_id": "501",
                "event_id": "12",
                "reason": "no fill",
                "bet": False,
            }],
            "edge_decided": {"501": {"rest": [], "closed": False}},
        }
        status = espn_backfill.publish(ours, ["501"], local)
        check(status == "pushed", "the backfill did not push")
        _git(["fetch", "origin", "ice-paper"], local)
        shown = subprocess.run(
            ["git", "show", "origin/ice-paper:paper/alerts.json"],
            cwd=local, check=True, capture_output=True, text=True,
        )
        payload = json.loads(shown.stdout)
        goals = {(str(row["game_id"]), str(row["event_id"])): row for row in payload["goals"]}
        check(goals[("501", "12")]["goal_at"] == WALL, "the pushed clock was not the backfill")
        check(goals[("900", "1")]["fair"] == 0.4, "the pushed file replaced a published fair")
        check(payload["edges"][0]["reason"] == "no fill", "the pushed edge was still a placeholder")
        names = subprocess.run(
            ["git", "diff-tree", "--no-commit-id", "--name-only", "-r", "origin/ice-paper"],
            cwd=local, check=True, capture_output=True, text=True,
        )
        check(names.stdout.strip() == "paper/alerts.json", "the backfill committed more than the alerts")
        message = subprocess.run(
            ["git", "log", "-1", "--format=%s", "origin/ice-paper"],
            cwd=local, check=True, capture_output=True, text=True,
        )
        check(message.stdout.strip() == espn_backfill.COMMIT_MESSAGE, "the backfill commit message changed")
        again = espn_backfill.publish(ours, ["501"], local)
        check(again == "unchanged", "the same snapshot was pushed twice")
    finally:
        if saved is None:
            os.environ.pop("ESPN_WORKTREE", None)
        else:
            os.environ["ESPN_WORKTREE"] = saved
        subprocess.run(["git", "worktree", "remove", "--force", str(work)], cwd=local, capture_output=True)
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    test_recent_null_clocks_are_filled()
    test_a_403_does_not_invent_a_clock_and_a_500_does_not_stop_the_next_game()
    test_one_grader_failing_does_not_stop_the_others()
    test_the_paper_strategies_can_be_graded()
    test_schedule_ids_are_one_each()
    test_merge_keeps_published_clocks_and_replaces_placeholders()
    test_publish_pushes_alerts_and_a_retry_does_not_duplicate()
    print("espn backfill checks passed")
