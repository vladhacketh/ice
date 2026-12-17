"""Merge paper/log.json when the goal watcher and the fade job overlap.

The fade job owns bets, missed, runs, and summary. The watcher owns the
pregame lists, intermission, and power play, including their summaries.
A commit applies only the sections that job changed, on top of the latest
ice-paper file, matched by row id.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import argparse
import copy
import json
import sys

# Lists the watcher writes. Summaries use the same names plus "_summary".
WATCHER_LISTS = (
    "travel",
    "road_b2b",
    "home_dog",
    "rested_visitor",
    "sunday_home",
    "wednesday_visitor",
    "friday_visitor",
    "slate_visitor",
    "meeting_visitor",
    "even_visitor",
    "middle_visitor",
    "intermission",
    "power_play",
)
WATCHER_SUMMARIES = tuple(name + "_summary" for name in WATCHER_LISTS)


def _load(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _row_key(row):
    """Identity for one log row.

    Pregame rows carry an id. Intermission and power-play rows do not, so
    those match on the horn or whistle itself. The fill fields stay out of
    the key so an update to the same row still lines up.
    """
    if not isinstance(row, dict):
        return ("raw", json.dumps(row, sort_keys=True, default=str))
    if row.get("id"):
        return ("id", row["id"])
    return (
        "event",
        row.get("strategy"),
        row.get("game_id"),
        row.get("period"),
        row.get("wall"),
        row.get("side"),
        row.get("elapsed"),
    )


def _indexed(rows):
    counts = {}
    indexed = []
    for row in rows or []:
        key = _row_key(row)
        seen = counts.get(key, 0)
        counts[key] = seen + 1
        indexed.append((key, seen, row))
    return indexed


def merge_rows(start_rows, ours_rows, latest_rows):
    """Apply our row edits on top of the latest list.

    A row the latest file has, and the copy we started from does not, stays.
    A row we did not touch keeps the latest version. A row we added or edited
    uses our version. A row we removed, and that was already in the starting
    copy, drops out.
    """
    start = {(key, seen): row for key, seen, row in _indexed(start_rows)}
    ours_indexed = _indexed(ours_rows)
    ours = {(key, seen): row for key, seen, row in ours_indexed}
    latest_indexed = _indexed(latest_rows)

    merged = []
    emitted = set()
    for key, seen, latest_row in latest_indexed:
        ident = (key, seen)
        emitted.add(ident)
        start_row = start.get(ident)
        ours_row = ours.get(ident)
        if start_row is None:
            if ours_row is None or ours_row == latest_row:
                merged.append(copy.deepcopy(latest_row))
            else:
                merged.append(copy.deepcopy(ours_row))
            continue
        if ours_row is None:
            continue
        if ours_row == start_row:
            merged.append(copy.deepcopy(latest_row))
        else:
            merged.append(copy.deepcopy(ours_row))

    for key, seen, ours_row in ours_indexed:
        ident = (key, seen)
        if ident in emitted:
            continue
        start_row = start.get(ident)
        if start_row is None or ours_row != start_row:
            merged.append(copy.deepcopy(ours_row))
    return merged


def _overlay(result, start, ours, latest):
    for key in WATCHER_LISTS:
        if key not in start and key not in ours and key not in latest:
            continue
        result[key] = merge_rows(start.get(key), ours.get(key), latest.get(key))
    for key in WATCHER_SUMMARIES:
        start_has = key in start
        ours_has = key in ours
        if start_has == ours_has and start.get(key) == ours.get(key):
            if key in latest:
                result[key] = copy.deepcopy(latest[key])
            continue
        if ours_has:
            result[key] = copy.deepcopy(ours[key])
        else:
            result.pop(key, None)


def merge_watcher(start, ours, latest):
    """Latest fade log, plus the sections this watch changed."""
    result = copy.deepcopy(latest)
    _overlay(result, start, ours, latest)
    return result


def row_identity(row):
    """Stable identity for one record in any of the three live logs.

    A bot row is the paper id plus the kind and time. It also carries the
    goal's event id, and that must not collapse two strategies for one
    goal into a single row. The seen list would keep both ids and the
    order log would keep one.
    """
    if not isinstance(row, dict):
        return ("raw", json.dumps(row, sort_keys=True, default=str))
    if row.get("paper_id"):
        return ("bot", str(row["paper_id"]), str(row.get("kind") or ""), str(row.get("at") or ""))
    if row.get("id"):
        return ("id", str(row["id"]))
    if row.get("event_id") is not None and row.get("game_id") is not None:
        return ("event", str(row["game_id"]), str(row["event_id"]))
    return ("raw", json.dumps(row, sort_keys=True, default=str))


# Once a goal is published, a later snapshot must not replace these.
# A restarted watcher re-detects the same NHL event and would otherwise
# stamp a new detect_at, a long lag, and the prices it saw at restart.
DETECTION_FIELDS = (
    "detect_at",
    "detect_time",
    "detected_at",
    "delay_seconds",
    "action_at",
    "goal_at",
    "goal_time",
    "clock",
    "period",
    "period_type",
    "polymarket_before",
    "polymarket_before_source",
    "polymarket_before_reason",
    "polymarket_after",
    "polymarket_after_source",
    "polymarket_after_reason",
    "prices_before",
    "fair",
    "price",
    "our_price",
    "side",
    "gap",
    "fill_at_detection",
    "kalshi",
    "line_side",
    "reason",
    "skip",
    "alert_id",
    "home_score",
    "away_score",
)


def _keeps_detection(row) -> bool:
    """A goal, or a strategy row written for one goal.

    A bot order also stores the event id. Its reason and status are the
    order log, not the goal's published detection, so a later cancel has
    to replace the published copy.
    """
    if not isinstance(row, dict):
        return False
    if row.get("paper_id"):
        return False
    if row.get("event_id") is not None and row.get("game_id") is not None:
        return True
    return row.get("detect_at") is not None or row.get("detect_time") is not None


def _stick_status(latest_row, merged):
    """A published retraction or void stays. A later snapshot must not reopen it."""
    if not isinstance(latest_row, dict) or not isinstance(merged, dict):
        return merged
    if latest_row.get("status") not in ("retracted", "void"):
        return merged
    merged["status"] = latest_row["status"]
    for field in ("retracted_at", "voided_at", "retract_reason"):
        if latest_row.get(field) is not None:
            merged[field] = copy.deepcopy(latest_row[field])
    return merged


def _merge_detection(latest_row, our_row):
    """Keep the published detection, prices, and fair. Fill only what was blank."""
    merged = copy.deepcopy(our_row)
    if not isinstance(latest_row, dict):
        return merged
    for field in DETECTION_FIELDS:
        if latest_row.get(field) is not None:
            merged[field] = copy.deepcopy(latest_row[field])
    for field, value in latest_row.items():
        if field not in merged or merged.get(field) is None:
            merged[field] = copy.deepcopy(value)
    return _stick_status(latest_row, merged)


def union_rows(latest_rows, ours_rows):
    """Latest rows, then ours. One identity, one row.

    A goal is the NHL event (game id + event id). Its published
    detect_at, prices, and fair stay. A row that is not a goal still
    lets ours replace the latest copy. A new identity is appended.
    """
    merged = []
    index = {}
    for row in latest_rows or []:
        key = row_identity(row)
        if key in index:
            continue
        index[key] = len(merged)
        merged.append(copy.deepcopy(row))
    for row in ours_rows or []:
        key = row_identity(row)
        if key in index:
            current = merged[index[key]]
            if _keeps_detection(current) or _keeps_detection(row):
                merged[index[key]] = _merge_detection(current, row)
            else:
                merged[index[key]] = _stick_status(current, copy.deepcopy(row))
        else:
            index[key] = len(merged)
            merged.append(copy.deepcopy(row))
    return merged


def _union_scalars(latest_rows, ours_rows):
    merged = []
    seen = set()
    for row in list(latest_rows or []) + list(ours_rows or []):
        key = json.dumps(row, sort_keys=True, default=str)
        if key in seen:
            continue
        seen.add(key)
        merged.append(copy.deepcopy(row))
    return merged


def _drop_promoted(result) -> None:
    """A goal that has moved into goals is no longer confirming.

    The list merge keeps a row an older publish still has. Once that
    event is in goals, the confirming copy is stale.
    """
    if not isinstance(result, dict):
        return
    goals = result.get("goals")
    confirming = result.get("confirming")
    if not isinstance(goals, list) or not isinstance(confirming, list):
        return
    promoted = set()
    for row in goals:
        if isinstance(row, dict) and row.get("game_id") is not None and row.get("event_id") is not None:
            promoted.add((str(row["game_id"]), str(row["event_id"])))
    if not promoted:
        return
    result["confirming"] = [
        row for row in confirming
        if not (
            isinstance(row, dict)
            and row.get("game_id") is not None
            and row.get("event_id") is not None
            and (str(row["game_id"]), str(row["event_id"])) in promoted
        )
    ]


def merge_tree(latest, ours):
    """Union two JSON values. A list of records matches on identity.

    A goal keeps the published detect_at, prices, and fair. Any other
    record lets ours replace the latest copy. A record that is only on
    the latest side stays. A retried merge of the same ours does not
    add a second copy. A confirming row whose event is already in goals
    is dropped.
    """
    if ours is None:
        return copy.deepcopy(latest)
    if latest is None:
        return copy.deepcopy(ours)
    if isinstance(latest, dict) and isinstance(ours, dict):
        result = copy.deepcopy(latest)
        for key, value in ours.items():
            if key in result:
                result[key] = merge_tree(result[key], value)
            else:
                result[key] = copy.deepcopy(value)
        _drop_promoted(result)
        return result
    if isinstance(latest, list) and isinstance(ours, list):
        rows = any(isinstance(item, dict) for item in latest) or any(isinstance(item, dict) for item in ours)
        if rows:
            return union_rows(latest, ours)
        return _union_scalars(latest, ours)
    return copy.deepcopy(ours)


def merge_fade(start, ours, latest):
    """This fade run's bets, missed, runs, and summary.

    Watcher-owned sections come from the latest file when this run left
    them alone, and otherwise keep this run's edits without dropping rows
    the latest file added.
    """
    result = copy.deepcopy(ours)
    _overlay(result, start, ours, latest)
    return result


def main(argv):
    parser = argparse.ArgumentParser(description="Merge a paper log onto the latest ice-paper copy.")
    parser.add_argument("mode", choices=("watcher", "fade"))
    parser.add_argument("--start", required=True)
    parser.add_argument("--ours", required=True)
    parser.add_argument("--latest", required=True)
    args = parser.parse_args(argv)
    start = _load(args.start)
    ours = _load(args.ours)
    latest = _load(args.latest)
    if args.mode == "watcher":
        result = merge_watcher(start, ours, latest)
    else:
        result = merge_fade(start, ours, latest)
    if result == latest:
        print("keep")
        return 0
    with open(args.latest, "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2)
        handle.write("\n")
    print("write")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
