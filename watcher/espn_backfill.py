"""Fill ESPN goal clocks from a US runner and push them to ice-paper.

The watcher runs on a VPN where site.api.espn.com answers HTTP 403.
This job runs on a GitHub-hosted runner, where that host answers. It
fills espn_id and goal_at on recent goals, writes the lag and the fair
price, regrades paper rows that were waiting on the clock, and commits
paper/alerts.json. A push that loses the race merges again by record.
It does not replace a clock, a fair, or an edge the watcher already wrote.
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
import os
import shutil
import subprocess
import time
from datetime import datetime, timedelta, timezone

import alert
import fetch
import live
import paper_merge

LOOKBACK_DAYS = 3
GOAL_LISTS = ("goals", "confirming", "pending")
CLOCK_FIELDS = ("goal_time", "goal_at", "delay_seconds", "lag_seconds", "fair")
# These reasons are the strategies giving up because the wall clock never
# arrived. "no clock" is a missing model, and it stays decided.
CLOCK_WAIT = ("no wall clock", "no wall clock on a nearby goal")
DECIDED_STORES = (
    "edge_decided",
    "period_decided",
    "line_decided",
    "wave10_decided",
    "wave8_seen",
)
STATE_KEYS = ("edges", "fast_state") + DECIDED_STORES
ESPN_BOARD = "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard?dates="
ESPN_SUMMARY = "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/summary?event="
NHL_SCHEDULE = "https://api-web.nhle.com/v1/schedule/"
ATTEMPTS = 3
GIT_TIMEOUT = 90
COMMIT_MESSAGE = "Backfill ESPN goal clocks."


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def worktree_path() -> Path:
    return Path(os.environ.get("ESPN_WORKTREE", "/tmp/ice-espn-backfill"))


def _blank(value) -> bool:
    return value is None or value == ""


def _run(args, cwd, check=True):
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        completed = subprocess.run(
            args, cwd=cwd, text=True, capture_output=True, env=env, timeout=GIT_TIMEOUT,
        )
    except subprocess.TimeoutExpired as error:
        if not check:
            return subprocess.CompletedProcess(args, 1, "", "timed out")
        raise RuntimeError(f"{' '.join(args)} timed out") from error
    if check and completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise RuntimeError(f"{' '.join(args)} failed: {detail}")
    return completed


def _info(log, goal) -> tuple:
    games = log.get("games") if isinstance(log.get("games"), dict) else {}
    key = str(goal.get("game_id"))
    info = games.get(key)
    if not isinstance(info, dict) and key.isdigit():
        info = games.get(int(key))
    return key, info if isinstance(info, dict) else {}


def _goals(log):
    for name in GOAL_LISTS:
        for goal in log.get(name) or []:
            if isinstance(goal, dict):
                yield name, goal


def _recent(goal, info, now: float, days: int) -> bool:
    """True for a game from the last few nights. The rest of the season stays put."""
    detect = goal.get("detect_time")
    window = days * 86400
    if isinstance(detect, (int, float)) and 0 <= now - float(detect) <= window:
        return True
    moment = datetime.fromtimestamp(now, timezone.utc)
    texts = (info.get("date"), goal.get("date"), str(info.get("start") or "")[:10])
    for text in texts:
        day = str(text or "")[:10]
        if len(day) != 10 or day[4] != "-":
            continue
        try:
            stamp = datetime.fromisoformat(day).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        delta = moment - stamp
        if timedelta(days=-1) <= delta <= timedelta(days=days):
            return True
    return False


def _open_fetch(fetch_json):
    """Call ESPN even when the Mac's 403 cooldown is still armed."""

    def wrapped(url, source="API", timeout=None, attempts=None):
        saved_fast = fetch.FAST_ESPN
        saved_until = fetch.espn_block_until
        fetch.FAST_ESPN = False
        fetch.espn_block_until = 0.0
        try:
            return fetch_json(url, source, timeout=timeout, attempts=attempts)
        finally:
            fetch.FAST_ESPN = saved_fast
            fetch.espn_block_until = saved_until

    return wrapped


def _index(dates, fetch_json) -> dict:
    found = {}
    for day in dates:
        if not day:
            continue
        url = ESPN_BOARD + str(day).replace("-", "")
        try:
            payload = fetch_json(url, "ESPN", timeout=20, attempts=3)
        except Exception as error:
            if alert._espn_forbidden(error):
                break
            continue
        for event in (payload or {}).get("events") or []:
            if not isinstance(event, dict):
                continue
            competition = (event.get("competitions") or [{}])[0]
            away = home = None
            for competitor in competition.get("competitors") or []:
                abbrev = live._canon((competitor.get("team") or {}).get("abbreviation") or "")
                if competitor.get("homeAway") == "home":
                    home = abbrev
                else:
                    away = abbrev
            event_id = event.get("id")
            if away and home and event_id not in (None, ""):
                found.setdefault((away, home), str(event_id))
    return found


def _summary(espn_id, fetch_json, cache: dict):
    key = str(espn_id)
    if key in cache:
        return cache[key]
    try:
        payload = fetch_json(ESPN_SUMMARY + key, "ESPN", timeout=20, attempts=3)
    except Exception as error:
        cache[key] = error
        return error
    cache[key] = payload if isinstance(payload, dict) else {}
    return cache[key]


def _fill_fair(goal, info) -> bool:
    if not _blank(goal.get("fair")):
        return False
    import paper_edges

    try:
        model = paper_edges.fair_at(
            info.get("strength"),
            goal.get("period"),
            goal.get("clock"),
            goal.get("home_score"),
            goal.get("away_score"),
            {},
            goal.get("situation"),
        )
    except Exception as error:
        print(f"espn backfill fair failed: {error}", flush=True)
        return False
    if model is None:
        return False
    goal["fair"] = round(float(model), 4)
    return True


def _touch_alert(log, goal) -> None:
    wanted = goal.get("alert_id") or f"{goal.get('game_id')}:{goal.get('event_id')}"
    for row in log.get("alerts") or []:
        if not isinstance(row, dict):
            continue
        same = str(row.get("id") or "") == str(wanted)
        if not same:
            same = (
                str(row.get("game_id")) == str(goal.get("game_id"))
                and str(row.get("event_id")) == str(goal.get("event_id"))
            )
        if not same:
            continue
        for field in ("goal_at", "delay_seconds", "lag_seconds"):
            if _blank(row.get(field)) and not _blank(goal.get(field)):
                row[field] = goal[field]
        if _blank(row.get("fair")) and not _blank(goal.get("fair")):
            fair = float(goal["fair"])
            if row.get("side") == "away":
                fair = round(1.0 - fair, 4)
            else:
                fair = round(fair, 4)
            row["fair"] = fair


def fill_clocks(log, fetch_json, now: float, days: int = LOOKBACK_DAYS) -> dict:
    """Fill blank clocks on recent goals. A 403 does not invent a time."""
    wanted = []
    dates = []
    for _name, goal in _goals(log):
        key, info = _info(log, goal)
        if not _recent(goal, info, now, days):
            continue
        if not info:
            games = log.setdefault("games", {})
            if isinstance(games, dict):
                info = {
                    "game_id": goal.get("game_id"),
                    "away": goal.get("away") or "",
                    "home": goal.get("home") or "",
                    "date": goal.get("date"),
                    "start": goal.get("start"),
                }
                games[key] = info
        if _blank(info.get("espn_id")):
            for day in alert._espn_dates(info):
                if day not in dates:
                    dates.append(day)
        wanted.append((goal, key, info))
    index = _index(dates, fetch_json) if dates else {}
    summaries = {}
    clock_games = []
    for goal, key, info in wanted:
        if _blank(info.get("espn_id")):
            found = index.get((live._canon(info.get("away") or ""), live._canon(info.get("home") or "")))
            if found:
                info["espn_id"] = found
                info.pop("espn_try", None)
        had_clock = not _blank(goal.get("goal_time"))
        if not _blank(info.get("espn_id")) and not had_clock and goal.get("period") is not None:
            if goal.get("home_score") is not None and goal.get("away_score") is not None:
                payload = _summary(info["espn_id"], fetch_json, summaries)
                plays = payload.get("plays") if isinstance(payload, dict) else None
                wall = None
                if isinstance(plays, list):
                    wall = alert.match_wallclock(
                        plays,
                        int(goal["period"]),
                        goal.get("clock") or "",
                        goal["home_score"],
                        goal["away_score"],
                    )
                if alert.remember_wallclock(goal, wall) and key not in clock_games:
                    clock_games.append(key)
        if _blank(goal.get("goal_at")) and not _blank(goal.get("goal_time")):
            goal["goal_at"] = alert.iso(goal["goal_time"])
        if _blank(goal.get("lag_seconds")) and not _blank(goal.get("delay_seconds")):
            goal["lag_seconds"] = goal["delay_seconds"]
        _fill_fair(goal, info)
        _touch_alert(log, goal)
    return {"clock_games": clock_games}


def _event_of(row) -> str:
    text = str(row.get("id") or "")
    if ":" in text:
        return text.split(":")[-1]
    if row.get("event_id") is not None:
        return str(row["event_id"])
    return ""


def _clock_wait(row) -> bool:
    return isinstance(row, dict) and row.get("reason") in CLOCK_WAIT


def _ready_games(log, now: float, days: int) -> set:
    ready = set()
    for _name, goal in _goals(log):
        key, info = _info(log, goal)
        if _recent(goal, info, now, days) and not _blank(goal.get("goal_time")):
            ready.add(key)
    return ready


def reopen_clock_waits(log, game_ids) -> list:
    """Drop clock-wait edges so the strategy can decide them again.

    The returned game ids are the ones that had such an edge. A row that
    already bet, or that settled, stays.
    """
    wanted = {str(game_id) for game_id in game_ids}
    import paper_edges

    erased = {}
    kept = []
    opened = []
    for row in log.get("edges") or []:
        if not isinstance(row, dict):
            kept.append(row)
            continue
        game_id = str(row.get("game_id"))
        if game_id not in wanted or not _clock_wait(row) or row.get("bet") or row.get("status") == "settled":
            kept.append(row)
            continue
        erased.setdefault(game_id, set()).add((row.get("strategy"), _event_of(row)))
        if game_id not in opened:
            opened.append(game_id)
    log["edges"] = kept
    for game_id, pairs in erased.items():
        paper_edges._forget_decided(log, game_id, pairs)
    return opened


def _snap_state(log) -> dict:
    return {key: copy.deepcopy(log.get(key)) for key in STATE_KEYS}


def _restore(log, snap) -> None:
    for key, value in snap.items():
        if value is None:
            log.pop(key, None)
        else:
            log[key] = value


def live_runners():
    """The paper strategies that wait on a wall clock, then settle."""
    import paper_edges
    import paper_fast
    import paper_lines
    import paper_periods
    import paper_wave8
    import paper_wave10

    def edges(log, games, now):
        paper_edges.advance(log, games, now, alert._fee_multiplier())

    return (
        ("edges", edges, paper_edges.settle),
        ("periods", paper_periods.advance, paper_periods.settle),
        ("lines", paper_lines.advance, paper_lines.settle),
        ("wave8", paper_wave8.advance, paper_wave8.settle),
        ("wave10", paper_wave10.advance, paper_wave10.settle),
        ("fast", paper_fast.advance, paper_fast.settle),
    )


def regrade(log, games, now, runners=None) -> list:
    """Run each strategy. A failure rolls that strategy back. Clocks stay."""
    if runners is None:
        runners = live_runners()
    notes = []
    for name, advance, settle in runners:
        snap = _snap_state(log)
        try:
            advance(log, games, now)
            graded = settle(log, games) if settle else 0
        except Exception as error:
            _restore(log, snap)
            text = str(error).strip() or error.__class__.__name__
            print(f"espn backfill {name} failed: {text[:300]}", flush=True)
            notes.append({"name": name, "error": text[:300]})
            continue
        notes.append({"name": name, "graded": graded})
    return notes


def schedule_games(dates, fetch_json) -> dict:
    """NHL games for these dates, keyed by id. The feed's score is the score."""
    found = {}
    for day in dates:
        if not day:
            continue
        try:
            payload = fetch_json(NHL_SCHEDULE + str(day), "NHL", timeout=20, attempts=3)
        except Exception as error:
            print(f"nhl schedule failed: {error}", flush=True)
            continue
        if not isinstance(payload, dict):
            continue
        for block in payload.get("gameWeek") or []:
            for game in block.get("games") or []:
                if isinstance(game, dict) and game.get("id") is not None:
                    found[str(game["id"])] = game
    return found


def _dates_for(log, game_ids) -> list:
    found = []
    games = log.get("games") if isinstance(log.get("games"), dict) else {}
    for game_id in game_ids:
        info = games.get(str(game_id)) or {}
        for text in (info.get("date"), str(info.get("start") or "")[:10]):
            day = str(text or "")[:10]
            if len(day) == 10 and day[4] == "-" and day not in found:
                found.append(day)
    return found


def _stub(game_id, info) -> dict:
    raw = info.get("game_id") or game_id
    try:
        raw = int(str(raw))
    except (TypeError, ValueError):
        pass
    game = {
        "id": raw,
        "gameType": info.get("gameType") or 2,
        "gameDate": info.get("date"),
        "startTimeUTC": info.get("start"),
        "awayTeam": {"abbrev": info.get("away") or ""},
        "homeTeam": {"abbrev": info.get("home") or ""},
    }
    if info.get("gameState"):
        game["gameState"] = info["gameState"]
    return game


def games_for(log, game_ids, fetch_json, schedule: bool) -> list:
    slate = schedule_games(_dates_for(log, game_ids), fetch_json) if schedule else {}
    games = []
    stored = log.get("games") if isinstance(log.get("games"), dict) else {}
    for game_id in game_ids:
        found = slate.get(str(game_id))
        if found:
            games.append(found)
            continue
        info = stored.get(str(game_id)) or {}
        games.append(_stub(game_id, info))
    return games


def _goal_key(goal) -> tuple | None:
    """Game id and event id. An alert stores the event in its id."""
    if not isinstance(goal, dict):
        return None
    if goal.get("game_id") is not None and goal.get("event_id") is not None:
        return (str(goal.get("game_id")), str(goal.get("event_id")))
    text = str(goal.get("id") or "")
    game, sep, event = text.partition(":")
    if sep and game and event and ":" not in event:
        return (game, event)
    return None


def _index_rows(rows) -> dict:
    found = {}
    for row in rows or []:
        key = _goal_key(row)
        if key is not None:
            found[key] = row
    return found


def _clock_delta(before, after) -> dict:
    fields = {}
    before = before or {}
    for field in CLOCK_FIELDS:
        if _blank(before.get(field)) and not _blank(after.get(field)):
            fields[field] = copy.deepcopy(after.get(field))
    return fields


def _pending_times(box) -> set:
    found = set()
    for trigger in (box or {}).get("pending") or []:
        if not isinstance(trigger, dict) or trigger.get("t") is None:
            continue
        try:
            found.add(int(trigger["t"]))
        except (TypeError, ValueError):
            continue
    return found


def make_patch(before, after) -> dict:
    """Clock fields and regraded edges. Nothing else from the snapshot."""
    patch = {
        "goals": {},
        "alerts": {},
        "games": {},
        "edges": [],
        "drop_edges": [],
        "decided": {},
        "fast_drop": {},
    }
    for name in GOAL_LISTS:
        before_rows = _index_rows(before.get(name))
        painted = {}
        for key, goal in _index_rows(after.get(name)).items():
            fields = _clock_delta(before_rows.get(key), goal)
            if fields:
                painted[key] = fields
        if painted:
            patch["goals"][name] = painted
    before_alerts = _index_rows(before.get("alerts"))
    for key, row in _index_rows(after.get("alerts")).items():
        fields = _clock_delta(before_alerts.get(key), row)
        if fields:
            patch["alerts"][key] = fields
    before_games = before.get("games") if isinstance(before.get("games"), dict) else {}
    after_games = after.get("games") if isinstance(after.get("games"), dict) else {}
    for key, info in after_games.items():
        if not isinstance(info, dict):
            continue
        old = before_games.get(key) or {}
        if _blank(old.get("espn_id")) and not _blank(info.get("espn_id")):
            patch["games"][str(key)] = {"espn_id": info["espn_id"], "clear_try": True}
    before_edges = {
        paper_merge.row_identity(row): row
        for row in before.get("edges") or []
        if isinstance(row, dict)
    }
    after_edges = {
        paper_merge.row_identity(row): row
        for row in after.get("edges") or []
        if isinstance(row, dict)
    }
    for key, row in before_edges.items():
        if key not in after_edges and _clock_wait(row):
            patch["drop_edges"].append(copy.deepcopy(row))
    for key, row in after_edges.items():
        old = before_edges.get(key)
        if old is None or (_clock_wait(old) and not _clock_wait(row)):
            patch["edges"].append(copy.deepcopy(row))
    for store in DECIDED_STORES:
        old_box = before.get(store) if isinstance(before.get(store), dict) else {}
        new_box = after.get(store) if isinstance(after.get(store), dict) else {}
        for game_id, fields in new_box.items():
            if fields != old_box.get(game_id) and isinstance(fields, dict):
                lists = {
                    name: copy.deepcopy(values)
                    for name, values in fields.items()
                    if isinstance(values, list)
                }
                if lists:
                    patch["decided"].setdefault(store, {})[str(game_id)] = lists
    old_fast = before.get("fast_state") if isinstance(before.get("fast_state"), dict) else {}
    new_fast = after.get("fast_state") if isinstance(after.get("fast_state"), dict) else {}
    for key in set(old_fast) | set(new_fast):
        gone = _pending_times(old_fast.get(key)) - _pending_times(new_fast.get(key))
        if gone:
            patch["fast_drop"][str(key)] = sorted(gone)
    return patch


def patch_empty(patch) -> bool:
    if not patch:
        return True
    return not any(patch.get(name) for name in (
        "goals", "alerts", "games", "edges", "drop_edges", "decided", "fast_drop",
    ))


def _paint(row, fields) -> bool:
    changed = False
    for field, value in (fields or {}).items():
        if field not in CLOCK_FIELDS or _blank(value) or not _blank(row.get(field)):
            continue
        row[field] = copy.deepcopy(value)
        changed = True
    return changed


def _union_ids(current, extra) -> tuple:
    base = list(current) if isinstance(current, list) else []
    seen = {str(item) for item in base}
    changed = not isinstance(current, list)
    for item in extra or []:
        if str(item) in seen:
            continue
        base.append(copy.deepcopy(item))
        seen.add(str(item))
        changed = True
    return base, changed


def apply_patch(latest, patch) -> bool:
    """Paint clocks into blanks and replace only clock-wait edges.

    A goal or an edge the watcher wrote after this snapshot stays. Applying
    the same patch twice does not insert a second copy.
    """
    if patch_empty(patch):
        return False
    changed = False
    for name, painted in (patch.get("goals") or {}).items():
        rows = latest.get(name)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            fields = painted.get(_goal_key(row))
            if fields and _paint(row, fields):
                changed = True
    for row in latest.get("alerts") or []:
        if not isinstance(row, dict):
            continue
        fields = (patch.get("alerts") or {}).get(_goal_key(row))
        if fields and _paint(row, fields):
            changed = True
    games = latest.get("games") if isinstance(latest.get("games"), dict) else None
    if isinstance(games, dict):
        for key, fields in (patch.get("games") or {}).items():
            info = games.get(key)
            if not isinstance(info, dict) and str(key).isdigit():
                info = games.get(int(key))
            if not isinstance(info, dict):
                continue
            if _blank(info.get("espn_id")) and fields.get("espn_id"):
                info["espn_id"] = fields["espn_id"]
                changed = True
            if fields.get("clear_try") and "espn_try" in info:
                info.pop("espn_try", None)
                changed = True
    fetch_box = latest.get("fetch")
    if isinstance(fetch_box, dict) and patch.get("games") and "espn_block_until" in fetch_box:
        fetch_box.pop("espn_block_until", None)
        changed = True
    edges = [row for row in (latest.get("edges") or []) if isinstance(row, dict)]
    drop_keys = {paper_merge.row_identity(row) for row in patch.get("drop_edges") or []}
    kept = []
    edges_changed = False
    for row in edges:
        if paper_merge.row_identity(row) in drop_keys and _clock_wait(row):
            edges_changed = True
            continue
        kept.append(row)
    index = {paper_merge.row_identity(row): spot for spot, row in enumerate(kept)}
    for row in patch.get("edges") or []:
        key = paper_merge.row_identity(row)
        spot = index.get(key)
        if spot is None:
            kept.append(copy.deepcopy(row))
            index[key] = len(kept) - 1
            edges_changed = True
            continue
        current = kept[spot]
        if current == row:
            continue
        if _clock_wait(current):
            kept[spot] = copy.deepcopy(row)
            edges_changed = True
    if edges_changed:
        latest["edges"] = kept
        changed = True
    for store, games_box in (patch.get("decided") or {}).items():
        box = latest.setdefault(store, {})
        for game_id, fields in games_box.items():
            current = box.get(str(game_id))
            if not isinstance(current, dict):
                current = {}
                box[str(game_id)] = current
                changed = True
            for field, values in fields.items():
                if not isinstance(values, list):
                    continue
                merged, did = _union_ids(current.get(field), values)
                if did:
                    current[field] = merged
                    changed = True
    state = latest.get("fast_state")
    if isinstance(state, dict):
        for game_id, times in (patch.get("fast_drop") or {}).items():
            box = state.get(str(game_id))
            if not isinstance(box, dict) or not isinstance(box.get("pending"), list):
                continue
            drop = set()
            for item in times:
                try:
                    drop.add(int(item))
                except (TypeError, ValueError):
                    continue
            pending = []
            removed = False
            for trigger in box["pending"]:
                stamp = trigger.get("t") if isinstance(trigger, dict) else None
                try:
                    stamp = int(stamp)
                except (TypeError, ValueError):
                    pending.append(trigger)
                    continue
                if stamp in drop:
                    removed = True
                    continue
                pending.append(trigger)
            if removed:
                box["pending"] = pending
                changed = True
    return changed


def backfill(log, fetch_json, now: float, days: int = LOOKBACK_DAYS, runners=None, schedule: bool = True) -> dict:
    """Fill clocks, regrade rows that were waiting, and return a merge patch."""
    fetch_json = _open_fetch(fetch_json)
    before = copy.deepcopy(log)
    filled = fill_clocks(log, fetch_json, now, days)
    ready = _ready_games(log, now, days)
    pre = _snap_state(log)
    opened = reopen_clock_waits(log, ready)
    run_ids = []
    for game_id in list(filled["clock_games"]) + list(opened):
        if game_id not in run_ids:
            run_ids.append(game_id)
    notes = []
    if run_ids:
        games = games_for(log, run_ids, fetch_json, schedule)
        notes = regrade(log, games, now, runners)
        if notes and all(note.get("error") for note in notes):
            _restore(log, pre)
            opened = []
    patch = make_patch(before, log)
    clocks = 0
    for name in GOAL_LISTS:
        clocks += len((patch.get("goals") or {}).get(name) or {})
    return {
        "changed": not patch_empty(patch),
        "clocks": clocks,
        "reopened": len(opened),
        "runners": notes,
        "patch": patch,
    }


def _drop_worktree(repo: Path, dest: Path) -> None:
    _run(["git", "worktree", "remove", "--force", str(dest)], repo, check=False)
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    _run(["git", "worktree", "prune"], repo, check=False)


def _prepare(repo: Path, dest: Path) -> None:
    """Point a side worktree at the current ice-paper tip. main stays checked out."""
    _run(["git", "fetch", "origin", "ice-paper"], repo)
    if dest.exists() and (dest / ".git").exists():
        try:
            _run(["git", "fetch", "origin", "ice-paper"], dest)
            _run(["git", "reset", "--hard", "origin/ice-paper"], dest)
            _run(["git", "clean", "-fd"], dest)
            return
        except RuntimeError as error:
            print(f"espn backfill resetting the worktree: {error}", flush=True)
            _drop_worktree(repo, dest)
    elif dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    _run(["git", "worktree", "add", "--detach", str(dest), "origin/ice-paper"], repo)


def _on_ice_paper(dest: Path) -> None:
    branch = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], dest).stdout.strip()
    if branch in ("main", "master"):
        raise RuntimeError("refusing to commit alerts on main")
    head = _run(["git", "rev-parse", "HEAD"], dest).stdout.strip()
    tip = _run(["git", "rev-parse", "origin/ice-paper"], dest).stdout.strip()
    if head != tip:
        raise RuntimeError("worktree is not on ice-paper")


def publish(repo: Path, patch: dict) -> str:
    """Commit paper/alerts.json on ice-paper. Retry by merging onto the new tip."""
    if patch_empty(patch):
        print("espn backfill: nothing new", flush=True)
        return "unchanged"
    dest = worktree_path()
    last = "no change"
    for attempt in range(1, ATTEMPTS + 1):
        try:
            _prepare(repo, dest)
            _on_ice_paper(dest)
            path = dest / "paper" / "alerts.json"
            latest = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
            if not apply_patch(latest, patch):
                print("espn backfill: nothing new", flush=True)
                return "unchanged"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(latest, indent=2) + "\n", encoding="utf-8")
            _run(["git", "config", "user.name", "ice-paper"], dest)
            _run(["git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"], dest)
            _run(["git", "add", "--", "paper/alerts.json"], dest)
            staged = _run(["git", "diff", "--cached", "--quiet"], dest, check=False)
            if staged.returncode == 0:
                print("espn backfill: nothing new", flush=True)
                return "unchanged"
            _run(["git", "commit", "-m", COMMIT_MESSAGE], dest)
            pushed = _run(["git", "push", "origin", "HEAD:ice-paper"], dest, check=False)
            if pushed.returncode == 0:
                print("espn backfill: pushed", flush=True)
                return "pushed"
            last = (pushed.stderr or pushed.stdout or "").strip() or "push failed"
            print(f"espn backfill push failed, attempt {attempt}: {last}", flush=True)
        except Exception as error:
            last = str(error).strip() or error.__class__.__name__
            print(f"espn backfill failed, attempt {attempt}: {last}", flush=True)
        if attempt != ATTEMPTS:
            time.sleep(attempt * 5)
    print(f"::error::ice-paper push failed: {last}", flush=True)
    raise RuntimeError(f"ice-paper push failed: {last}")


def _report(result) -> None:
    print(
        f"espn backfill: clocks {result.get('clocks')} reopened {result.get('reopened')}",
        flush=True,
    )
    for note in result.get("runners") or []:
        if note.get("error"):
            print(f"espn backfill {note['name']}: {note['error']}", flush=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Backfill ESPN goal clocks onto ice-paper.")
    parser.add_argument("--alerts", help="Read and write this file. Do not push.")
    parser.add_argument("--days", type=int, default=LOOKBACK_DAYS)
    parser.add_argument("--now", type=float, default=0)
    args = parser.parse_args(argv)
    now = args.now or time.time()
    if args.alerts:
        path = Path(args.alerts)
        log = json.loads(path.read_text(encoding="utf-8"))
        result = backfill(log, fetch.fetch_json, now, days=args.days)
        _report(result)
        if result.get("changed"):
            path.write_text(json.dumps(log, indent=2) + "\n", encoding="utf-8")
        return 0
    repo = repo_root()
    _run(["git", "fetch", "origin", "ice-paper"], repo)
    shown = _run(["git", "show", "origin/ice-paper:paper/alerts.json"], repo)
    log = json.loads(shown.stdout)
    result = backfill(log, fetch.fetch_json, now, days=args.days)
    _report(result)
    if result.get("changed"):
        publish(repo, result["patch"])
    else:
        print("espn backfill: nothing new", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
