"""The watcher merge keeps every section it was given to apply."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import io
import json
import os
import sys
import tempfile
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(__file__))

import paper_merge


def check(ok, message):
    if not ok:
        raise SystemExit(message)


def _dump(directory, name, payload):
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle)
    return path


def test_watcher_merge_keeps_an_added_even_visitor_row():
    meet = {
        "id": "2026020123:meeting-visitor",
        "strategy": "meeting visitor",
        "game_id": 2026020123,
        "date": "2026-12-13",
        "away": "BOS",
        "home": "CAR",
    }
    row = {
        "id": "2026020123:even-visitor",
        "strategy": "even visitor",
        "game_id": 2026020123,
        "date": "2026-12-13",
        "away": "BOS",
        "home": "CAR",
        "side": "away",
        "filled": False,
        "bet": False,
        "status": "open",
    }
    start = {"meeting_visitor": [meet], "bets": []}
    ours = {"meeting_visitor": [meet], "even_visitor": [row], "bets": []}
    latest = {"meeting_visitor": [meet], "bets": [{"id": "fade-bos-car"}]}
    with tempfile.TemporaryDirectory() as directory:
        start_path = _dump(directory, "start.json", start)
        ours_path = _dump(directory, "ours.json", ours)
        latest_path = _dump(directory, "latest.json", latest)
        output = io.StringIO()
        with redirect_stdout(output):
            code = paper_merge.main([
                "watcher",
                "--start",
                start_path,
                "--ours",
                ours_path,
                "--latest",
                latest_path,
            ])
        check(code == 0, "the watcher merge failed")
        check(output.getvalue().strip() == "write", "the even visitor row was left off the log")
        with open(latest_path, encoding="utf-8") as handle:
            merged = json.load(handle)
    rows = merged.get("even_visitor") or []
    check(rows == [row], "the merged log does not have the even visitor row")
    check(merged.get("meeting_visitor") == [meet], "the meeting visitor row was dropped")
    check(merged.get("bets") == [{"id": "fade-bos-car"}], "the fade bets were replaced")


def test_watcher_merge_keeps_an_added_middle_visitor_row():
    even = {
        "id": "2026020124:even-visitor",
        "strategy": "even visitor",
        "game_id": 2026020124,
        "date": "2026-12-14",
        "away": "FLA",
        "home": "BOS",
    }
    row = {
        "id": "2026020124:middle-visitor",
        "strategy": "middle visitor",
        "game_id": 2026020124,
        "date": "2026-12-14",
        "away": "FLA",
        "home": "BOS",
        "side": "away",
        "filled": False,
        "bet": False,
        "status": "open",
    }
    start = {"even_visitor": [even], "bets": []}
    ours = {"even_visitor": [even], "middle_visitor": [row], "bets": []}
    latest = {"even_visitor": [even], "bets": [{"id": "fade-fla-bos"}]}
    with tempfile.TemporaryDirectory() as directory:
        start_path = _dump(directory, "start.json", start)
        ours_path = _dump(directory, "ours.json", ours)
        latest_path = _dump(directory, "latest.json", latest)
        output = io.StringIO()
        with redirect_stdout(output):
            code = paper_merge.main([
                "watcher",
                "--start",
                start_path,
                "--ours",
                ours_path,
                "--latest",
                latest_path,
            ])
        check(code == 0, "the watcher merge failed")
        check(output.getvalue().strip() == "write", "the middle visitor row was left off the log")
        with open(latest_path, encoding="utf-8") as handle:
            merged = json.load(handle)
    rows = merged.get("middle_visitor") or []
    check(rows == [row], "the merged log does not have the middle visitor row")
    check(merged.get("even_visitor") == [even], "the even visitor row was dropped")
    check(merged.get("bets") == [{"id": "fade-fla-bos"}], "the fade bets were replaced")


if __name__ == "__main__":
    test_watcher_merge_keeps_an_added_even_visitor_row()
    test_watcher_merge_keeps_an_added_middle_visitor_row()
    print("paper merge checks passed")
