"""ESPN clocks are filled from a US runner and merged without clobbering the watcher."""

import json
import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import sys

_ice_root = Path(__file__).resolve().parents[1]
if str(_ice_root) not in sys.path:
    sys.path.insert(0, str(_ice_root))
import icepath  # noqa: F401

import espn_backfill
import fetch
import paper_edges

NOW = datetime(2026, 12, 17, 9, 0, tzinfo=timezone.utc).timestamp()
WALL = "2026-12-17T02:14:00Z"
WALL_LATER = "2026-12-17T02:40:00Z"


def check(ok, message):
    if not ok:
        raise SystemExit(message)


def _play(clock, home, away, wall):
    return {
        "scoringPlay": True,
        "period": {"number": 1 if clock == "12:00" else 2},
        "clock": {"displayValue": clock},
        "homeScore": home,
        "awayScore": away,
        "wallclock": wall,
    }


def _event(event_id="401892943"):
    return {
        "id": event_id,
        "competitions": [{
            "competitors": [
                {"homeAway": "away", "team": {"abbreviation": "NYI"}},
                {"homeAway": "home", "team": {"abbreviation": "COL"}},
            ],
        }],
    }


def _goal(event_id, clock, home, away, fair=None):
    wall = WALL if event_id == 12 else WALL_LATER
    detect = datetime.fromisoformat(wall.replace("Z", "+00:00")).timestamp() + 20
    return {
        "game_id": 2026020548,
        "event_id": event_id,
        "away": "NYI",
        "home": "COL",
        "date": "2026-12-16",
        "period": 1 if clock == "12:00" else 2,
        "clock": clock,
        "home_score": home,
        "away_score": away,
        "detect_time": detect,
        "goal_at": None,
        "goal_time": None,
        "fair": fair,
        "situation": "EV",
    }


def _log():
    goal = _goal(12, "12:00", 1, 0)
    later = _goal(13, "8:00", 2, 1, fair=0.4)
    old = _goal(1, "12:00", 1, 0)
    old["game_id"] = 2026020001
    old["date"] = "2026-12-01"
    old["detect_time"] = datetime(2026, 12, 1, 2, 0, tzinfo=timezone.utc).timestamp()
    return {
        "games": {
            "2026020548": {
                "game_id": 2026020548,
                "away": "NYI",
                "home": "COL",
                "date": "2026-12-16",
                "start": "2026-12-17T00:00:00Z",
                "espn_id": None,
                "espn_try": NOW + 3600,
                "strength": {"home": 1},
            },
            "2026020001": {
                "game_id": 2026020001,
                "away": "BOS",
                "home": "NYR",
                "date": "2026-12-01",
                "espn_id": None,
                "espn_try": NOW + 3600,
            },
        },
        "goals": [goal, later, old],
        "alerts": [
            {"id": "2026020548:12", "game_id": 2026020548, "side": "home", "fair": None, "goal_at": None},
            {"id": "2026020548:13", "game_id": 2026020548, "side": "home", "fair": 0.4, "goal_at": None},
        ],
        "edges": [
            {
                "id": "2026020548:resting bid:12",
                "game_id": 2026020548,
                "strategy": "resting bid",
                "reason": "no wall clock",
                "bet": False,
            },
            {
                "id": "2026020548:resting bid:13",
                "game_id": 2026020548,
                "strategy": "resting bid",
                "reason": "no clock",
                "bet": False,
            },
        ],
        "edge_decided": {"2026020548": {"rest": ["12"]}},
        "fast_state": {
            "2026020548": {"pending": [{"t": 100}, {"t": 200}]},
        },
        "fetch": {"espn_block_until": NOW + 3600},
    }


def _fetch(calls):
    def fetch_json(url, source="API", timeout=None, attempts=None):
        calls.append(url)
        check(fetch.FAST_ESPN is False, "cooldown still blocks ESPN")
        if "scoreboard" in url:
            return {"events": [_event()]}
        if "summary" in url:
            return {"plays": [_play("12:00", 1, 0, WALL), _play("8:00", 2, 1, WALL_LATER)]}
        if "schedule" in url:
            return {"gameWeek": [{"games": [{
                "id": 2026020548,
                "gameType": 2,
                "gameState": "OFF",
                "homeTeam": {"abbrev": "COL", "score": 4},
                "awayTeam": {"abbrev": "NYI", "score": 2},
            }]}]}
        raise RuntimeError(f"unexpected {url}")

    return fetch_json


def _runner(seen):
    def advance(log, games, now):
        seen.append(games)
        log["edges"].append({
            "id": "2026020548:resting bid:12",
            "game_id": 2026020548,
            "strategy": "resting bid",
            "reason": "filled",
            "bet": False,
        })
        box = log["edge_decided"]["2026020548"]
        if "88" not in box["rest"]:
            box["rest"].append("88")
        pending = log["fast_state"]["2026020548"]["pending"]
        log["fast_state"]["2026020548"]["pending"] = [row for row in pending if row.get("t") != 100]

    return advance


def test_clocks_merge_and_ignore_the_mac_cooldown():
    """A 403 cooldown does not stop the US read, and a later watcher row stays."""
    calls = []
    seen = []
    real_fair = paper_edges.fair_at
    paper_edges.fair_at = lambda *args, **kwargs: 0.61
    saved_fast = fetch.FAST_ESPN
    saved_until = fetch.espn_block_until
    fetch.FAST_ESPN = True
    fetch.espn_block_until = NOW + 99999
    original = _log()
    log = json.loads(json.dumps(original))
    try:
        result = espn_backfill.backfill(
            log,
            _fetch(calls),
            NOW,
            days=3,
            runners=(("edges", _runner(seen), None),),
            schedule=True,
        )
    finally:
        paper_edges.fair_at = real_fair
        fetch.FAST_ESPN = saved_fast
        fetch.espn_block_until = saved_until
    check(any("scoreboard" in url for url in calls), "scoreboard was skipped")
    check(result["changed"] is True, "nothing changed")
    check(bool(seen), "runner was not called")
    game = seen[0][0]
    check(game["homeTeam"]["score"] == 4 and game["awayTeam"]["score"] == 2, "final score was invented")
    filled = next(goal for goal in log["goals"] if goal["event_id"] == 12)
    kept = next(goal for goal in log["goals"] if goal["event_id"] == 13)
    old = next(goal for goal in log["goals"] if goal["game_id"] == 2026020001)
    check(log["games"]["2026020548"]["espn_id"] == "401892943", "espn id")
    check(filled["goal_at"] == WALL, "goal_at")
    check(filled["lag_seconds"] == 20 and filled["delay_seconds"] == 20, "lag")
    check(filled["fair"] == 0.61, "fair filled")
    check(kept["fair"] == 0.4 and kept["goal_at"] == WALL_LATER, "existing fair stays")
    check(old["goal_at"] is None, "old game was backfilled")
    check(log["games"]["2026020001"]["espn_try"] == NOW + 3600, "old cooldown was cleared")
    check("espn_try" not in log["games"]["2026020548"], "filled game still cooling")
    reasons = {row["id"]: row["reason"] for row in log["edges"]}
    check(reasons["2026020548:resting bid:12"] == "filled", "clock-wait edge was not regraded")
    check(reasons["2026020548:resting bid:13"] == "no clock", "model miss was reopened")
    alert = next(row for row in log["alerts"] if row["id"] == "2026020548:12")
    check(alert["goal_at"] == WALL and alert["fair"] == 0.61 and alert["lag_seconds"] == 20, "alert clock")

    latest = json.loads(json.dumps(original))
    latest["goals"].append({
        "game_id": 2026020548,
        "event_id": 99,
        "goal_at": None,
        "clock": "1:00",
    })
    latest["goals"][1]["goal_at"] = "2026-12-17T01:00:00Z"
    latest["alerts"][0]["fair"] = 0.55
    latest["edges"].append({
        "id": "2026020548:price jump:99",
        "game_id": 2026020548,
        "strategy": "price jump",
        "reason": "filled",
    })
    latest["edge_decided"]["2026020548"]["rest"].append("99")
    latest["fast_state"]["2026020548"]["pending"].append({"t": 300})
    check(espn_backfill.apply_patch(latest, result["patch"]) is True, "patch did not apply")
    by_event = {goal["event_id"]: goal for goal in latest["goals"]}
    check(by_event[12]["goal_at"] == WALL and by_event[12]["fair"] == 0.61, "blank clock filled")
    check(by_event[13]["goal_at"] == "2026-12-17T01:00:00Z", "published clock was replaced")
    check(by_event[13]["fair"] == 0.4, "published fair was replaced")
    check(by_event[99]["goal_at"] is None, "concurrent goal was dropped")
    fresh = next(row for row in latest["alerts"] if row["id"] == "2026020548:12")
    check(fresh["fair"] == 0.55 and fresh["goal_at"] == WALL, "published alert fair was replaced")
    ids = [row["id"] for row in latest["edges"]]
    check(ids.count("2026020548:resting bid:12") == 1, "edge duplicated")
    check("2026020548:price jump:99" in ids, "concurrent edge dropped")
    check(
        next(row["reason"] for row in latest["edges"] if row["id"] == "2026020548:resting bid:12") == "filled",
        "clock-wait edge stayed",
    )
    check(
        next(row["reason"] for row in latest["edges"] if row["id"] == "2026020548:resting bid:13") == "no clock",
        "no clock edge replaced",
    )
    decided = latest["edge_decided"]["2026020548"]["rest"]
    check(decided.count("12") == 1 and "88" in decided and "99" in decided, "decided ids")
    pending = [row["t"] for row in latest["fast_state"]["2026020548"]["pending"]]
    check(pending == [200, 300], f"pending {pending}")
    check("espn_block_until" not in latest["fetch"], "block flag stayed")
    check(espn_backfill.apply_patch(latest, result["patch"]) is False, "second apply changed the log")
    check([row["id"] for row in latest["edges"]].count("2026020548:resting bid:12") == 1, "second apply duplicated")


def test_403_does_not_invent_a_clock_and_a_failed_regrade_keeps_the_edge():
    log = _log()
    log["games"]["2026020548"]["strength"] = None

    def denied(url, source="API", timeout=None, attempts=None):
        raise RuntimeError(f"ESPN returned HTTP 403 for {url}")

    result = espn_backfill.backfill(log, denied, NOW, days=3, runners=(("edges", _unused, None),), schedule=False)
    check(result["changed"] is False, "403 invented a change")
    check(all(goal.get("goal_at") is None for goal in log["goals"]), "403 invented goal_at")
    check(log["games"]["2026020548"]["espn_id"] is None, "403 invented espn_id")

    calls = []
    seen = []

    def boom(log, games, now):
        seen.append(games)
        raise RuntimeError("strategy down")

    real_fair = paper_edges.fair_at
    paper_edges.fair_at = lambda *args, **kwargs: None
    original = _log()
    log = json.loads(json.dumps(original))
    try:
        result = espn_backfill.backfill(
            log, _fetch(calls), NOW, days=3, runners=(("edges", boom, None),), schedule=False,
        )
    finally:
        paper_edges.fair_at = real_fair
    check(bool(seen), "failed runner was skipped")
    reasons = [row["reason"] for row in log["edges"] if row["id"] == "2026020548:resting bid:12"]
    check(reasons == ["no wall clock"], "failed regrade dropped the edge")
    check(any(goal.get("goal_at") == WALL for goal in log["goals"]), "clock was rolled back with the edge")
    check(result["changed"] is True, "clock was not published")
    stubs = espn_backfill.games_for(log, ["2026020548"], _fetch([]), schedule=False)
    check("score" not in stubs[0]["homeTeam"], "stub invented a score")


def _unused(log, games, now):
    raise AssertionError("runner called after a 403")


def _git(args, cwd):
    subprocess.run(args, cwd=cwd, check=True, text=True, capture_output=True)


def test_publish_merges_onto_ice_paper():
    """The push commits only alerts, keeps a concurrent goal, and does not commit twice."""
    folder = Path(tempfile.mkdtemp(prefix="ice-espn-git-"))
    bare = folder / "remote.git"
    repo = folder / "src"
    work = folder / "work"
    try:
        _git(["git", "init", "--bare", "-b", "main", str(bare)], folder)
        _git(["git", "init", "-b", "main", str(repo)], folder)
        _git(["git", "config", "user.email", "test@example.com"], repo)
        _git(["git", "config", "user.name", "test"], repo)
        (repo / "README").write_text("x\n", encoding="utf-8")
        _git(["git", "add", "README"], repo)
        _git(["git", "commit", "-m", "init"], repo)
        _git(["git", "remote", "add", "origin", str(bare)], repo)
        _git(["git", "push", "origin", "main"], repo)
        _git(["git", "checkout", "-b", "ice-paper"], repo)
        original = _log()
        (repo / "paper").mkdir()
        (repo / "paper" / "alerts.json").write_text(json.dumps(original, indent=2) + "\n", encoding="utf-8")
        _git(["git", "add", "paper/alerts.json"], repo)
        _git(["git", "commit", "-m", "log"], repo)
        _git(["git", "push", "origin", "ice-paper"], repo)
        _git(["git", "checkout", "main"], repo)

        calls = []
        seen = []
        real_fair = paper_edges.fair_at
        paper_edges.fair_at = lambda *args, **kwargs: 0.61
        log = json.loads(json.dumps(original))
        try:
            result = espn_backfill.backfill(
                log, _fetch(calls), NOW, days=3, runners=(("edges", _runner(seen), None),), schedule=False,
            )
        finally:
            paper_edges.fair_at = real_fair

        _git(["git", "fetch", "origin", "ice-paper"], repo)
        _git(["git", "checkout", "-B", "ice-paper", "origin/ice-paper"], repo)
        latest = json.loads((repo / "paper" / "alerts.json").read_text(encoding="utf-8"))
        latest["goals"].append({"game_id": 2026020999, "event_id": 1, "goal_at": None, "note": "concurrent"})
        (repo / "paper" / "alerts.json").write_text(json.dumps(latest, indent=2) + "\n", encoding="utf-8")
        _git(["git", "add", "paper/alerts.json"], repo)
        _git(["git", "commit", "-m", "concurrent goal"], repo)
        _git(["git", "push", "origin", "ice-paper"], repo)
        _git(["git", "checkout", "main"], repo)

        saved_work = os.environ.get("ESPN_WORKTREE")
        os.environ["ESPN_WORKTREE"] = str(work)
        try:
            first = espn_backfill.publish(repo, result["patch"])
            second = espn_backfill.publish(repo, result["patch"])
        finally:
            if saved_work is None:
                os.environ.pop("ESPN_WORKTREE", None)
            else:
                os.environ["ESPN_WORKTREE"] = saved_work
        check(first == "pushed", first)
        check(second == "unchanged", second)
        shown = subprocess.run(
            ["git", "show", "ice-paper:paper/alerts.json"],
            cwd=bare, check=True, text=True, capture_output=True,
        )
        published = json.loads(shown.stdout)
        filled = next(goal for goal in published["goals"] if goal.get("event_id") == 12)
        check(filled["goal_at"] == WALL, "published clock")
        check(any(goal.get("note") == "concurrent" for goal in published["goals"]), "concurrent goal lost")
        names = subprocess.run(
            ["git", "show", "--name-only", "--format=", "ice-paper"],
            cwd=bare, check=True, text=True, capture_output=True,
        )
        check(names.stdout.strip() == "paper/alerts.json", names.stdout)
        head = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=repo, check=True, text=True, capture_output=True,
        )
        check(head.stdout.strip() == "main", "publish switched the checkout")
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def test_cli_writes_the_file_and_does_not_push():
    folder = Path(tempfile.mkdtemp(prefix="ice-espn-cli-"))
    path = folder / "alerts.json"
    path.write_text(json.dumps(_log()), encoding="utf-8")
    calls = []
    real = fetch.fetch_json
    real_runners = espn_backfill.live_runners
    real_fair = paper_edges.fair_at
    fetch.fetch_json = _fetch(calls)
    paper_edges.fair_at = lambda *args, **kwargs: 0.61
    espn_backfill.live_runners = lambda: (("edges", _runner([]), None),)
    saved = {}
    try:
        code = espn_backfill.main(["--alerts", str(path), "--now", str(NOW), "--days", "3"])
        saved = json.loads(path.read_text(encoding="utf-8"))
    finally:
        fetch.fetch_json = real
        espn_backfill.live_runners = real_runners
        paper_edges.fair_at = real_fair
        shutil.rmtree(folder, ignore_errors=True)
    check(code == 0, "cli failed")
    check(saved["goals"][0]["goal_at"] == WALL, "cli did not write the clock")


def main():
    test_clocks_merge_and_ignore_the_mac_cooldown()
    test_403_does_not_invent_a_clock_and_a_failed_regrade_keeps_the_edge()
    test_publish_merges_onto_ice_paper()
    test_cli_writes_the_file_and_does_not_push()
    print("espn backfill checks passed")


if __name__ == "__main__":
    main()
