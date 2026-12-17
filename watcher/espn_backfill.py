"""Fill ESPN goal clocks that the VPN could not read, then publish them.

The Mac watches from a Ukraine VPN, and ESPN answers that with HTTP 403.
paper/alerts.json can keep goal_at null. This runs on a GitHub-hosted
runner, where site.api.espn.com returns 200. It fills espn_id and the
wall clock, writes the lag and a missing fair, and lets the paper
strategies that were waiting on that clock decide. The push retries
onto ice-paper the same way the live publish does.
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
import time
from datetime import datetime, timezone

import alert
import fetch
import live
import paper_merge
import paper_publish

# A goal from the night before last is still in this window the next morning.
RECENT_DAYS = 2
PLACEHOLDER = {"no wall clock", "no wall clock on a nearby goal"}
DECIDED = ("edge_decided", "period_decided", "wave10_decided", "wave8_seen", "line_decided")
SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard?dates="
SUMMARY = "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/summary?event="
COMMIT_MESSAGE = "Backfill ESPN goal clocks."


def _worktree() -> Path:
    return Path(os.environ.get("ESPN_WORKTREE", "/tmp/ice-espn-backfill"))


def default_fetch(url: str):
    if "espn.com" in url:
        source = "ESPN"
    elif "nhle.com" in url:
        source = "NHL"
    else:
        source = "API"
    return fetch.fetch_json(url, source, timeout=30, attempts=3)


def _date(value):
    text = str(value or "")
    if len(text) < 10 or text[4] != "-" or text[7] != "-":
        return None
    try:
        return datetime.fromisoformat(text[:10]).date()
    except ValueError:
        return None


def game_info(log: dict, game_id) -> dict:
    games = log.get("games") or {}
    info = games.get(str(game_id))
    if info is None:
        info = games.get(game_id)
    return info if isinstance(info, dict) else {}


def is_recent(goal: dict, info: dict, now: float) -> bool:
    """True when this goal is from the last few days. Older null clocks stay put."""
    moment = datetime.fromtimestamp(now, timezone.utc).date()
    found = []
    for value in (info.get("date"), info.get("start"), goal.get("date"), goal.get("detect_at")):
        day = _date(value)
        if day is not None:
            found.append(day)
    detect = goal.get("detect_time")
    if isinstance(detect, (int, float)):
        found.append(datetime.fromtimestamp(float(detect), timezone.utc).date())
    if not found:
        return False
    return any(abs((moment - day).days) <= RECENT_DAYS for day in found)


def _forbidden(error) -> bool:
    return alert._espn_forbidden(error)


def _index(dates, fetch_json) -> dict:
    """Matchup to ESPN id. The first board that names a pair wins."""
    found = {}
    for day in dates:
        if not day:
            continue
        url = SCOREBOARD + str(day).replace("-", "")
        try:
            payload = fetch_json(url)
        except Exception as error:
            if _forbidden(error):
                raise
            continue
        for event in (payload or {}).get("events") or []:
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


def ensure_espn_id(info: dict, fetch_json) -> str:
    """The saved id, or the id from the scoreboard. Empty when the board has no pair."""
    if info.get("espn_id"):
        return str(info["espn_id"])
    away = live._canon(info.get("away") or "")
    home = live._canon(info.get("home") or "")
    if not away or not home:
        return ""
    found = _index(alert._espn_dates(info), fetch_json).get((away, home))
    return found or ""


def stamp_lag(goal: dict) -> None:
    """Seconds from the wall clock to detection. A restart still keeps the lag."""
    lag = alert.delay_seconds(goal.get("detect_time"), goal.get("goal_time"))
    if lag is None:
        return
    goal["lag_seconds"] = lag
    if goal.get("skip") != alert.RESTART_SKIP:
        goal["delay_seconds"] = lag


def _same_alert(row: dict, goal: dict) -> bool:
    if str(row.get("game_id") or "") != str(goal.get("game_id")):
        return False
    event = goal.get("event_id")
    if row.get("event_id") is not None and str(row.get("event_id")) == str(event):
        return True
    if goal.get("alert_id") and str(row.get("id")) == str(goal.get("alert_id")):
        return True
    return str(row.get("id") or "") == f"{goal.get('game_id')}:{event}"


def copy_clock(log: dict, goal: dict) -> None:
    for row in log.get("alerts") or []:
        if not isinstance(row, dict) or not _same_alert(row, goal):
            continue
        row["goal_at"] = goal.get("goal_at")
        row["delay_seconds"] = goal.get("delay_seconds")
        if goal.get("lag_seconds") is not None:
            row["lag_seconds"] = goal.get("lag_seconds")


def refresh_fair(log: dict, game_ids) -> None:
    """Fill a blank alert fair for a game whose clock we just read."""
    wanted = {str(game_id) for game_id in game_ids}
    if not wanted:
        return
    goals = {}
    for goal in log.get("goals") or []:
        if isinstance(goal, dict):
            goals[(str(goal.get("game_id")), str(goal.get("event_id")))] = goal
    games = log.get("games") or {}
    for row in log.get("alerts") or []:
        if not isinstance(row, dict) or row.get("fair") is not None:
            continue
        key = None
        parts = [part for part in str(row.get("id") or "").split(":") if part != ""]
        if len(parts) >= 2:
            key = (parts[0], parts[1])
        if key is None:
            key = (str(row.get("game_id")), str(row.get("event_id")))
        if key[0] not in wanted and str(row.get("game_id") or "") not in wanted:
            continue
        goal = goals.get(key)
        info = games.get(str(row.get("game_id"))) or games.get(row.get("game_id")) or {}
        if goal is None or not isinstance(info, dict):
            continue
        try:
            model = alert._model_for(info, goal)
        except Exception:
            model = None
        if model is None:
            continue
        fair = float(model) if row.get("side") == "home" else 1.0 - float(model)
        row["fair"] = round(fair, 4)


def missing_goals(log: dict, now: float) -> dict:
    """Recent goals with no wall clock, grouped by game id."""
    grouped = {}
    for goal in log.get("goals") or []:
        if not isinstance(goal, dict) or goal.get("goal_at"):
            continue
        info = game_info(log, goal.get("game_id"))
        if not is_recent(goal, info, now):
            continue
        grouped.setdefault(str(goal.get("game_id")), []).append(goal)
    return grouped


def apply_clocks(log: dict, fetch_json, now=None) -> dict:
    """Fill espn_id and goal_at. Returns game ids and a 403 message, if one stopped us."""
    moment = time.time() if now is None else now
    changed = []
    blocked = None
    for key, goals in missing_goals(log, moment).items():
        info = game_info(log, key)
        if not info:
            continue
        try:
            espn_id = ensure_espn_id(info, fetch_json)
        except Exception as error:
            if _forbidden(error):
                blocked = str(error)
                break
            print(f"espn backfill: scoreboard failed for {key}: {type(error).__name__}", flush=True)
            continue
        if not espn_id:
            away = info.get("away") or ""
            home = info.get("home") or ""
            print(f"espn backfill: no id for {away}@{home}", flush=True)
            continue
        if not info.get("espn_id"):
            info["espn_id"] = espn_id
            changed.append(key)
        try:
            payload = fetch_json(SUMMARY + espn_id)
        except Exception as error:
            if _forbidden(error):
                blocked = str(error)
                break
            print(f"espn backfill: summary failed for {espn_id}: {type(error).__name__}", flush=True)
            continue
        plays = (payload or {}).get("plays") or []
        touched = False
        for goal in goals:
            if goal.get("period") is None or goal.get("home_score") is None or goal.get("away_score") is None:
                continue
            wall = alert.match_wallclock(
                plays,
                int(goal["period"]),
                goal.get("clock") or "",
                goal["home_score"],
                goal["away_score"],
            )
            if not alert.remember_wallclock(goal, wall):
                continue
            stamp_lag(goal)
            copy_clock(log, goal)
            touched = True
        if touched and key not in changed:
            changed.append(key)
    refresh_fair(log, changed)
    return {"games": changed, "blocked": blocked}


def reopen(log: dict, game_ids) -> int:
    """Drop no-wall-clock rows so a strategy can decide now that the clock is in."""
    import paper_edges

    wanted = {str(game_id) for game_id in game_ids}
    if not wanted:
        return 0
    kept = []
    dropped = 0
    for row in log.get("edges") or []:
        if (
            isinstance(row, dict)
            and str(row.get("game_id")) in wanted
            and row.get("reason") in PLACEHOLDER
            and not row.get("bet")
        ):
            event = str(row.get("id") or "").split(":")[-1]
            paper_edges._forget_decided(log, row.get("game_id"), {(row.get("strategy"), event)})
            dropped += 1
            continue
        kept.append(row)
    log["edges"] = kept
    return dropped


def _default_graders():
    """The strategies that wait on a wall clock. Imports stay inside each one."""

    def edges(log, games, now):
        import paper_edges

        try:
            multiplier = alert._fee_multiplier()
        except Exception:
            multiplier = 1.0
        paper_edges.advance(log, games, now, multiplier)
        paper_edges.settle(log, games)

    def periods(log, games, now):
        import paper_periods

        paper_periods.advance(log, games, now)
        paper_periods.settle(log, games)

    def wave8(log, games, now):
        import paper_wave8

        paper_wave8.advance(log, games, now)
        paper_wave8.settle(log, games)

    def wave10(log, games, now):
        import paper_wave10

        paper_wave10.advance(log, games, now)
        paper_wave10.settle(log, games)

    def lines(log, games, now):
        import paper_lines

        paper_lines.advance(log, games, now)
        paper_lines.settle(log, games)

    def fast(log, games, now):
        import paper_fast

        paper_fast.advance(log, games, now)
        paper_fast.settle(log, games)

    return (
        ("edges", edges),
        ("periods", periods),
        ("wave8", wave8),
        ("wave10", wave10),
        ("lines", lines),
        ("fast", fast),
    )


def grade_pending(log: dict, games, now: float, graders=None) -> list:
    """Run the strategies that wait on a wall clock. One failure does not stop the others.

    The names that failed come back to the caller. They are not written
    onto the alert log, so a publish cannot commit them.
    """
    steps = _default_graders() if graders is None else graders
    failed = []
    for name, run in steps:
        try:
            run(log, games, now)
        except Exception as error:
            failed.append(name)
            print(f"backfill {name} failed: {type(error).__name__}: {error}", flush=True)
    return failed


def dates_for(log: dict, game_ids) -> list:
    found = []
    for game_id in game_ids:
        info = game_info(log, game_id)
        for value in (info.get("date"), str(info.get("start") or "")[:10]):
            day = _date(value)
            if day is None:
                continue
            text = day.isoformat()
            if text not in found:
                found.append(text)
    return found


def games_for(dates, fetch_json) -> list:
    """NHL games for these dates. One id, one game."""
    games = []
    seen = set()
    for day in dates:
        payload = fetch_json(f"https://api-web.nhle.com/v1/schedule/{day}")
        for block in (payload or {}).get("gameWeek") or []:
            for game in block.get("games") or []:
                if game.get("id") in seen:
                    continue
                seen.add(game.get("id"))
                games.append(game)
    return games


def backfill(log: dict, fetch_json, now=None, games=None, graders=None) -> dict:
    """Fill clocks, reopen placeholder rows, and grade what was waiting."""
    moment = time.time() if now is None else now
    filled = apply_clocks(log, fetch_json, now=moment)
    reopened = reopen(log, filled["games"])
    errors = []
    if filled["games"]:
        slate = games
        if slate is None:
            slate = games_for(dates_for(log, filled["games"]), fetch_json)
        errors = grade_pending(log, slate or [], moment, graders=graders)
    return {
        "games": filled["games"],
        "reopened": reopened,
        "blocked": filled["blocked"],
        "errors": errors,
    }


def merge_backfill(latest, ours, game_ids=None) -> dict:
    """Latest alerts, plus clocks and decisions this run filled.

    A published goal_at stays. A null one takes ours. A no-wall-clock
    placeholder takes the decision we just wrote. Decisions for every
    other game stay with the tip.
    """
    merged = paper_merge.merge_tree(latest or {}, ours or {})
    ours_edges = {}
    for row in (ours or {}).get("edges") or []:
        if isinstance(row, dict) and row.get("id"):
            ours_edges[str(row["id"])] = row
    edges = []
    for row in merged.get("edges") or []:
        if not isinstance(row, dict):
            edges.append(row)
            continue
        replacement = ours_edges.get(str(row.get("id") or ""))
        if (
            replacement is not None
            and row.get("reason") in PLACEHOLDER
            and replacement.get("reason") not in PLACEHOLDER
        ):
            edges.append(copy.deepcopy(replacement))
            continue
        edges.append(row)
    wanted = {str(game_id) for game_id in (game_ids or [])}
    if isinstance(merged.get("edges"), list):
        kept = []
        for row in edges:
            if (
                isinstance(row, dict)
                and str(row.get("game_id")) in wanted
                and row.get("reason") in PLACEHOLDER
                and str(row.get("id") or "") not in ours_edges
            ):
                continue
            kept.append(row)
        merged["edges"] = kept
    for name in DECIDED:
        ours_store = (ours or {}).get(name)
        if not isinstance(ours_store, dict) or not wanted:
            continue
        store = merged.setdefault(name, {})
        for game_id in wanted:
            if game_id in ours_store:
                store[game_id] = copy.deepcopy(ours_store[game_id])
    return merged


def load_alerts(repo: Path) -> dict:
    paper_publish._run(["git", "fetch", "origin", "ice-paper"], repo)
    completed = paper_publish._run(["git", "show", "origin/ice-paper:paper/alerts.json"], repo)
    payload = json.loads(completed.stdout)
    if not isinstance(payload, dict):
        raise RuntimeError("paper/alerts.json was not an object")
    return payload


def publish(updated, game_ids, root: Path | None = None) -> str:
    """Merge onto the ice-paper tip and push paper/alerts.json. Retries re-merge."""
    repo = root or paper_publish.repo_root()
    dest = _worktree()
    last = "no alerts"
    for attempt in range(1, paper_publish.ATTEMPTS + 1):
        try:
            paper_publish._prepare(repo, dest)
            latest = paper_publish.read_json(dest / "paper" / "alerts.json") or {}
            merged = merge_backfill(latest, updated, game_ids)
            if merged == (latest or {}):
                print("espn backfill: nothing new", flush=True)
                return "unchanged"
            paper_publish.write_json(dest / "paper" / "alerts.json", merged)
            paper_publish._run(["git", "config", "user.name", "ice-paper"], dest)
            paper_publish._run(
                ["git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"],
                dest,
            )
            paper_publish._run(["git", "add", "--", "paper/alerts.json"], dest)
            staged = paper_publish._run(["git", "diff", "--cached", "--quiet"], dest, check=False)
            if staged.returncode == 0:
                print("espn backfill: nothing new", flush=True)
                return "unchanged"
            branch = paper_publish._run(["git", "rev-parse", "--abbrev-ref", "HEAD"], dest).stdout.strip()
            if branch == "main":
                raise RuntimeError("refusing to commit alerts on main")
            paper_publish._run(["git", "commit", "-m", COMMIT_MESSAGE], dest)
            pushed = paper_publish._run(["git", "push", "origin", "HEAD:ice-paper"], dest, check=False)
            if pushed.returncode == 0:
                print("espn backfill: pushed", flush=True)
                return "pushed"
            detail = (pushed.stderr or pushed.stdout or "").strip()
            last = detail or "push failed"
            print(f"espn backfill push failed, attempt {attempt}: {last}", flush=True)
        except Exception as error:
            last = str(error).strip() or type(error).__name__
            print(f"espn backfill failed, attempt {attempt}: {last}", flush=True)
        if attempt != paper_publish.ATTEMPTS:
            time.sleep(attempt * 5)
    print(f"::error::ice-paper push failed: {last}", flush=True)
    raise RuntimeError(f"ice-paper push failed: {last}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Backfill ESPN goal clocks onto ice-paper.")
    parser.add_argument("--now", type=float, default=None, help="Unix time for the recent-game window.")
    args = parser.parse_args(argv)
    repo = paper_publish.repo_root()
    log = load_alerts(repo)
    result = backfill(log, default_fetch, now=args.now)
    print(
        f"espn backfill: {len(result['games'])} games, {result['reopened']} rows reopened",
        flush=True,
    )
    if result["games"]:
        publish(log, result["games"], repo)
    elif not result["blocked"] and not result["errors"]:
        print("espn backfill: nothing new", flush=True)
    problems = []
    if result["blocked"]:
        problems.append(result["blocked"])
    if result["errors"]:
        problems.append("grading failed: " + ", ".join(result["errors"]))
    if problems:
        raise RuntimeError("; ".join(problems))
    return 0


if __name__ == "__main__":
    sys.exit(main())
