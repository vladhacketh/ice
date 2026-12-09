"""Live events for the watcher. Paper rules are not changed.

Posts JSON to ICE_WEBHOOK_URL with Authorization: Bearer
ICE_WEBHOOK_SECRET. No secret, no post. A post times out after 5
seconds. A failure is printed and swallowed. The queue is a daemon
thread, so the watcher does not wait on the network except when it
flushes at the end of a run.
"""

import json
import os
import queue
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

urlopen = urllib.request.urlopen

TIMEOUT = 5
MAX_BYTES = 20000
GOAL_WAIT = 120

STRATEGIES = (
    "goal alert",
    "resting bid",
    "price jump",
    "period winner",
    "period total",
    "kalshi moneyline",
    "puck line",
    "Period 1 total at the start",
    "Third-period winner after a goal",
    "goal alert 6c",
    "resting bid 6c",
    "price jump 4c",
    "Period winner after a goal in periods 1-2",
    "Period winner after a goal P1-2 at detection",
    "fast goal",
    "fast goal at confirm",
    "intermission",
    "stale travel",
    "power play",
    "road b2b",
    "home dog",
)

_PERIOD_ONLY = {
    "Third-period winner after a goal": (3,),
    "Period 1 total at the start": (1,),
    "Period winner after a goal in periods 1-2": (1, 2),
    "Period winner after a goal P1-2 at detection": (1, 2),
}
_JUMPS = {"price jump", "price jump 4c"}
# These are not decided on a goal. The goal event does not wait on them.
_NOT_ON_GOAL = {"intermission", "stale travel", "power play", "road b2b", "home dog"}

_queue = None
_thread = None
_lock = threading.Lock()
_started = False


def _iso(stamp=None):
    moment = datetime.now(timezone.utc) if stamp is None else datetime.fromtimestamp(int(stamp), timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _run_id():
    return os.environ.get("GITHUB_RUN_ID") or os.environ.get("ALERT_RUN_ID") or ""


def _sha():
    return os.environ.get("GITHUB_SHA") or os.environ.get("ALERT_SHA") or ""


def _secret():
    return (os.environ.get("ICE_WEBHOOK_SECRET") or "").strip()


def _url():
    return (os.environ.get("ICE_WEBHOOK_URL") or "").strip()


def _home_price(trade):
    try:
        price = float(trade["p"])
    except (TypeError, ValueError, KeyError):
        return None
    if trade.get("token") == "away":
        return 1.0 - price
    if trade.get("token") == "home":
        return price
    return None


def _last_before(tape, moment):
    found = {}
    for trade in tape or []:
        venue = trade.get("venue")
        if venue not in ("polymarket", "kalshi"):
            continue
        try:
            stamp = int(trade["t"])
        except (TypeError, ValueError):
            continue
        if stamp > moment:
            continue
        price = _home_price(trade)
        if price is None:
            continue
        previous = found.get(venue)
        if previous is None or stamp >= previous[0]:
            found[venue] = (stamp, round(price, 4))
    return {venue: row[1] for venue, row in found.items()}


def _first_after(tape, moment, horizon):
    found = {}
    for trade in tape or []:
        venue = trade.get("venue")
        if venue not in ("polymarket", "kalshi"):
            continue
        try:
            stamp = int(trade["t"])
        except (TypeError, ValueError):
            continue
        if stamp <= moment or stamp > moment + horizon:
            continue
        price = _home_price(trade)
        if price is None:
            continue
        previous = found.get(venue)
        if previous is None or stamp < previous[0]:
            found[venue] = (stamp, round(price, 4))
    return {venue: row[1] for venue, row in found.items()}


def _tape(log, game_id):
    box = (log.get("fast_state") or {}).get(str(game_id)) or {}
    return box.get("tape") or []


def remember_before(log, goal) -> None:
    """Home prices already on the tape when the goal is first seen."""
    try:
        goal["prices_before"] = _last_before(_tape(log, goal.get("game_id")), int(goal["detect_time"]))
    except Exception as error:
        print(f"webhook price snapshot failed: {error}", flush=True)


def _mark(log, key) -> bool:
    sent = log.setdefault("webhook_sent", [])
    if key in sent:
        return False
    sent.append(key)
    if len(sent) > 4000:
        del sent[:-3000]
    return True


def _fit(event: dict) -> bytes:
    event = dict(event)
    event.setdefault("at", _iso())
    raw = json.dumps(event, separators=(",", ":"), default=str).encode("utf-8")
    if len(raw) <= MAX_BYTES:
        return raw
    strategies = event.get("strategies")
    if isinstance(strategies, list):
        for row in strategies:
            if isinstance(row, dict) and row.get("reason"):
                row["reason"] = str(row["reason"])[:40]
        raw = json.dumps(event, separators=(",", ":"), default=str).encode("utf-8")
    if len(raw) > MAX_BYTES:
        event.pop("strategies", None)
        event["truncated"] = True
        raw = json.dumps(event, separators=(",", ":"), default=str).encode("utf-8")
    return raw[:MAX_BYTES]


def _post(body: bytes) -> int | None:
    url = _url()
    secret = _secret()
    if not url or not secret:
        return None
    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + secret,
            "User-Agent": "ice-paper",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=TIMEOUT) as response:
            return int(response.status)
    except urllib.error.HTTPError as error:
        print(f"webhook HTTP {error.code}", flush=True)
        return int(error.code)
    except Exception as error:
        print(f"webhook failed: {error.__class__.__name__}", flush=True)
        return None


def _worker(box: queue.Queue) -> None:
    while True:
        body = box.get()
        try:
            if body is None:
                return
            kind = ""
            try:
                kind = json.loads(body.decode("utf-8")).get("type") or ""
            except Exception:
                kind = ""
            code = _post(body)
            if code is not None:
                print(f"webhook {kind} HTTP {code}", flush=True)
        except Exception as error:
            print(f"webhook worker failed: {error.__class__.__name__}", flush=True)
        finally:
            box.task_done()


def _ensure() -> queue.Queue | None:
    global _queue, _thread
    if not _secret() or not _url():
        return None
    with _lock:
        if _queue is None:
            _queue = queue.Queue(maxsize=100)
            _thread = threading.Thread(target=_worker, args=(_queue,), daemon=True)
            _thread.start()
        return _queue


def emit(event: dict) -> None:
    """Queue one event. Returns immediately. Never raises."""
    try:
        box = _ensure()
        if box is None:
            return
        body = _fit(event)
        try:
            box.put_nowait(body)
        except queue.Full:
            print(f"webhook dropped {event.get('type')}", flush=True)
    except Exception as error:
        print(f"webhook emit failed: {error.__class__.__name__}", flush=True)


def flush(seconds: float = 8) -> None:
    """Wait for queued posts. Used when a run is about to exit."""
    box = _queue
    if box is None:
        return
    deadline = time.time() + seconds
    while box.unfinished_tasks and time.time() < deadline:
        time.sleep(0.05)


def post_now(event: dict) -> int | None:
    """Send one event on this thread. Used by the delivery test."""
    if not _secret() or not _url():
        return None
    return _post(_fit(event))


def watcher_start(games: list) -> None:
    global _started
    if _started:
        return
    _started = True
    rows = []
    for game in games or []:
        away = (game.get("awayTeam") or {}).get("abbrev") or game.get("away")
        home = (game.get("homeTeam") or {}).get("abbrev") or game.get("home")
        if not away or not home:
            continue
        rows.append({"game": f"{away}@{home}", "start": game.get("startTimeUTC") or game.get("start")})
    emit({"type": "watcher_start", "run_id": _run_id(), "sha": _sha(), "games": rows[:20]})


def watcher_stop(reason: str, games: list) -> None:
    live = []
    for game in games or []:
        if (game.get("gameState") or "") not in ("LIVE", "CRIT"):
            continue
        away = (game.get("awayTeam") or {}).get("abbrev")
        home = (game.get("homeTeam") or {}).get("abbrev")
        if away and home:
            live.append(f"{away}@{home}")
    emit({
        "type": "watcher_stop",
        "run_id": _run_id(),
        "sha": _sha(),
        "reason": reason,
        "live": live[:20],
    })


def error(where: str, message: str, game: str | None = None) -> None:
    emit({
        "type": "error",
        "run_id": _run_id(),
        "sha": _sha(),
        "where": where,
        "game": game,
        "message": str(message)[:300],
    })


def bet(row: dict) -> None:
    emit({
        "type": "bet",
        "run_id": _run_id(),
        "sha": _sha(),
        "strategy": row.get("strategy"),
        "game": row.get("game"),
        "market": row.get("market"),
        "side": row.get("side"),
        "price": row.get("price"),
        "fair": row.get("fair"),
        "stake": row.get("stake"),
    })


def fade_run(opened: int, settled: int, misses: list) -> None:
    slim = []
    for item in misses or []:
        slim.append({
            "game": f"{item.get('away')}@{item.get('home')}",
            "book": item.get("book"),
            "reason": str(item.get("reason") or "")[:160],
        })
        if len(slim) >= 20:
            break
    emit({
        "type": "fade_run",
        "run_id": _run_id(),
        "sha": _sha(),
        "opened": opened,
        "settled": settled,
        "misses": slim,
    })


def _game_label(goal) -> str:
    return f"{goal.get('away')}@{goal.get('home')}"


def _period(goal):
    try:
        return int(goal.get("period"))
    except (TypeError, ValueError):
        return None


def _close(row, goal) -> bool:
    event_id = str(goal.get("event_id") or "")
    if event_id and event_id in str(row.get("id") or ""):
        return True
    if goal.get("detect_at") and row.get("detect_at") == goal.get("detect_at"):
        return True
    return False


def _near_jump(row, goal) -> bool:
    detect = goal.get("detect_time")
    if detect is None:
        return False
    text = row.get("action_at") or row.get("event_at") or ""
    if text == "" or text is None:
        return _close(row, goal)
    if isinstance(text, (int, float)):
        moment = float(text)
    else:
        try:
            moment = datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
        except ValueError:
            return False
    return abs(moment - int(detect)) <= GOAL_WAIT


def _entry(name, decision, reason, price, fair, liquidity) -> dict:
    return {
        "strategy": name,
        "decision": decision,
        "reason": None if not reason else str(reason)[:160],
        "price": price,
        "fair": fair,
        "liquidity": liquidity,
    }


def _goal_alert_entry(goal, alerts) -> dict:
    if goal.get("skip") == "not regulation":
        return _entry("goal alert", "not-applicable", goal.get("skip"), None, None, None)
    match = None
    for alert in alerts or []:
        if alert.get("id") and alert.get("id") == goal.get("alert_id"):
            match = alert
            break
    if match:
        return _entry(
            "goal alert", "bet", None, match.get("price"), match.get("fair"), match.get("dollars"),
        )
    if goal.get("skip"):
        return _entry("goal alert", "skip", goal.get("skip"), None, None, None)
    return _entry("goal alert", "pending", "size window still open", None, None, None)


def _strategy_entry(name, goal, rows) -> dict:
    if name in _NOT_ON_GOAL:
        return _entry(name, "not-applicable", None, None, None, None)
    period = _period(goal)
    allowed = _PERIOD_ONLY.get(name)
    if allowed is not None and period not in allowed:
        return _entry(name, "not-applicable", None, None, None, None)
    if name in _JUMPS:
        matched = [row for row in rows if row.get("strategy") == name and _near_jump(row, goal)]
        if not matched:
            return _entry(name, "not-applicable", "no jump on this goal", None, None, None)
    else:
        matched = [row for row in rows if row.get("strategy") == name and _close(row, goal)]
        if not matched and name == "fast goal":
            matched = [row for row in rows if row.get("strategy") == name and _near_jump(row, goal)]
        if not matched:
            return _entry(name, "pending", "waiting on the strategy", None, None, None)
    chosen = next((row for row in matched if row.get("bet")), matched[-1])
    if chosen.get("bet"):
        decision = "bet"
        reason = None
    else:
        decision = "skip"
        reason = chosen.get("reason") or "no fill"
    liquidity = chosen.get("stake") if chosen.get("bet") else None
    return _entry(name, decision, reason, chosen.get("price"), chosen.get("fair"), liquidity)


def _fast_pending(log, goal) -> bool:
    box = (log.get("fast_state") or {}).get(str(goal.get("game_id"))) or {}
    return bool(box.get("pending"))


def _scorer(goal, earlier) -> str | None:
    try:
        home = int(goal.get("home_score"))
        away = int(goal.get("away_score"))
    except (TypeError, ValueError):
        return None
    previous_home = previous_away = 0
    if earlier:
        try:
            previous_home = int(earlier.get("home_score") or 0)
            previous_away = int(earlier.get("away_score") or 0)
        except (TypeError, ValueError):
            previous_home = previous_away = 0
    if home > previous_home:
        return goal.get("home")
    if away > previous_away:
        return goal.get("away")
    return None


def _fair(goal, rows, alerts) -> float | None:
    for name in ("resting bid", "resting bid 6c", "period winner"):
        for row in rows:
            if row.get("strategy") == name and row.get("fair") is not None and _close(row, goal):
                return row.get("fair")
    for alert in alerts or []:
        if alert.get("id") and alert.get("id") == goal.get("alert_id") and alert.get("fair") is not None:
            if alert.get("side") == "away":
                return round(1.0 - float(alert["fair"]), 4)
            return alert.get("fair")
    return None


def _fast_jump(goal, rows):
    found = [
        row for row in rows
        if row.get("strategy") == "fast goal" and row.get("move") is not None and (_close(row, goal) or _near_jump(row, goal))
    ]
    if not found:
        return None
    found.sort(key=lambda row: abs(row.get("lead_seconds") or 10**6))
    row = found[0]
    return {
        "move": row.get("move"),
        "lead_seconds": row.get("lead_seconds"),
        "market": row.get("market"),
    }


def goal_event(log, goal, earlier=None) -> dict:
    """One goal report. Built from the log. No network."""
    rows = [
        row for row in (log.get("edges") or [])
        if str(row.get("game_id")) == str(goal.get("game_id")) and not row.get("replay")
    ]
    alerts = log.get("alerts") or []
    before = goal.get("prices_before") or {}
    after = _first_after(_tape(log, goal.get("game_id")), int(goal.get("detect_time") or 0), GOAL_WAIT)
    strategies = [_goal_alert_entry(goal, alerts)]
    for name in STRATEGIES:
        if name == "goal alert":
            continue
        entry = _strategy_entry(name, goal, rows)
        if name in ("fast goal", "fast goal at confirm") and entry["decision"] == "pending" and not _fast_pending(log, goal) and entry["reason"] == "waiting on the strategy":
            entry = _entry(name, "skip", "no jump confirmed", None, None, None)
        strategies.append(entry)
    return {
        "type": "goal",
        "run_id": _run_id(),
        "sha": _sha(),
        "game": _game_label(goal),
        "period": goal.get("period"),
        "clock": goal.get("clock") or "",
        "team": _scorer(goal, earlier),
        "goal_at": goal.get("goal_at"),
        "detect_at": goal.get("detect_at"),
        "lag_seconds": goal.get("delay_seconds"),
        "polymarket_before": before.get("polymarket"),
        "polymarket_after": after.get("polymarket"),
        "kalshi_before": before.get("kalshi"),
        "kalshi_after": after.get("kalshi"),
        "fair": _fair(goal, rows, alerts),
        "fast_goal": _fast_jump(goal, rows),
        "strategies": strategies,
    }


def _goal_key(goal) -> str:
    return f"goal:{goal.get('game_id')}:{goal.get('event_id') or goal.get('detect_time')}"


def note_feed(log, game, ok: bool, now: float) -> None:
    """Remember a play-by-play miss. One error after 60 seconds."""
    try:
        key = str(game.get("id"))
        down = log.setdefault("feed_down", {})
        label = f"{(game.get('awayTeam') or {}).get('abbrev')}@{(game.get('homeTeam') or {}).get('abbrev')}"
        if ok:
            down.pop(key, None)
            return
        started = down.get(key)
        if started is None:
            down[key] = now
            return
        if now - float(started) >= 60 and _mark(log, f"feed:{key}"):
            error("nhl-feed", "play-by-play failed for more than 60 seconds", label)
    except Exception as failure:
        print(f"webhook feed note failed: {failure.__class__.__name__}", flush=True)


def note_market(log, game, info) -> None:
    try:
        if (game.get("gameState") or "") in ("OFF", "FINAL"):
            return
        if info.get("token") or info.get("ticker"):
            return
        label = f"{game['awayTeam']['abbrev']}@{game['homeTeam']['abbrev']}"
        if _mark(log, f"nomarket:{game.get('id')}"):
            error("market", "no market found for a game in the window", label)
    except Exception as failure:
        print(f"webhook market note failed: {failure.__class__.__name__}", flush=True)


def note_exception(where: str, failure: BaseException) -> None:
    try:
        error(where, str(failure)[:300])
    except Exception:
        print("webhook exception note failed", flush=True)


def _emit_bets(log) -> None:
    for alert in log.get("alerts") or []:
        if not alert.get("id"):
            continue
        key = f"bet:{alert['id']}"
        if not _mark(log, key):
            continue
        bet({
            "strategy": "goal alert",
            "game": f"{alert.get('away')}@{alert.get('home')}",
            "market": "moneyline",
            "side": alert.get("side"),
            "price": alert.get("price"),
            "fair": alert.get("fair"),
            "stake": alert.get("stake"),
        })
    for row in log.get("edges") or []:
        if not row.get("bet") or row.get("replay") or not row.get("id"):
            continue
        key = f"bet:{row['id']}"
        if not _mark(log, key):
            continue
        bet({
            "strategy": row.get("strategy"),
            "game": f"{row.get('away')}@{row.get('home')}",
            "market": row.get("market") or row.get("strategy"),
            "side": row.get("side"),
            "price": row.get("price"),
            "fair": row.get("fair"),
            "stake": row.get("stake"),
        })


def _emit_goals(log, now: float) -> None:
    goals = log.get("goals") or []
    by_game = {}
    for goal in goals:
        by_game.setdefault(str(goal.get("game_id")), []).append(goal)
    for goal in goals:
        detect = goal.get("detect_time")
        if detect is None or now < int(detect) + GOAL_WAIT:
            continue
        key = _goal_key(goal)
        if not _mark(log, key):
            continue
        earlier = None
        same = by_game.get(str(goal.get("game_id"))) or []
        for other in same:
            if other is goal:
                continue
            other_detect = other.get("detect_time") or 0
            if other_detect <= detect and (earlier is None or other_detect > (earlier.get("detect_time") or 0)):
                earlier = other
        emit(goal_event(log, goal, earlier))


def _emit_logged_errors(log) -> None:
    for key in ("edge_error", "period_error", "wave8_error", "wave10_error", "line_error", "clv_error", "fast_error"):
        message = log.get(key)
        if message and _mark(log, f"err:{key}:{str(message)[:80]}"):
            error(key, message)


def _seed(log, now: float) -> None:
    """Mark history already on the log so a restart does not replay it."""
    if log.get("webhook_seeded"):
        return
    for alert in log.get("alerts") or []:
        if alert.get("id"):
            _mark(log, f"bet:{alert['id']}")
    for row in log.get("edges") or []:
        if row.get("id"):
            _mark(log, f"bet:{row['id']}")
    for goal in log.get("goals") or []:
        detect = goal.get("detect_time") or 0
        try:
            old = now >= int(detect) + GOAL_WAIT
        except (TypeError, ValueError):
            old = True
        if old:
            _mark(log, _goal_key(goal))
    for name in (
        "edge_error", "period_error", "wave8_error", "wave10_error",
        "line_error", "clv_error", "fast_error",
    ):
        text = log.get(name)
        if text:
            _mark(log, f"err:{name}:{str(text)[:80]}")
    log["webhook_seeded"] = True


def tick(log, games, now: float) -> None:
    """Start, goals that are 120 seconds old, new bets, and logged errors."""
    try:
        _seed(log, now)
        watcher_start(games)
        _emit_goals(log, now)
        _emit_bets(log)
        _emit_logged_errors(log)
    except Exception as failure:
        print(f"webhook tick failed: {failure.__class__.__name__}", flush=True)


def report_billing(status, elapsed, steps_ran, runner_id) -> bool:
    """Whether a finished job should post a billing error.

    A gate that succeeds in a few seconds is normal. A failure always
    reports. A cancel reports only when the runner never started:
    under five seconds, no steps, runner id 0.
    """
    state = (status or "").lower()
    if state == "success":
        return False
    if state == "failure":
        return True
    if state not in ("cancelled", "canceled"):
        return False
    try:
        fast = float(elapsed) < 5
        bare = (not steps_ran) and int(runner_id or 0) == 0
    except (TypeError, ValueError):
        return False
    return fast and bare


def unstarted_messages(jobs) -> list:
    """Billing notes for jobs whose runner never started."""
    notes = []
    for job in jobs or []:
        steps = job.get("steps") or []
        if steps:
            continue
        conclusion = job.get("conclusion") or ""
        elapsed = _job_seconds(job)
        runner = job.get("runner_id") or 0
        if not report_billing(conclusion, elapsed, False, runner):
            continue
        name = job.get("name") or ""
        notes.append(f"job {name} ended in {elapsed}s with status {conclusion} and runner_id 0")
    return notes


def _job_seconds(job) -> int:
    start = job.get("started_at") or ""
    end = job.get("completed_at") or ""
    if not start or not end:
        return 0
    try:
        opened = datetime.fromisoformat(start.replace("Z", "+00:00"))
        closed = datetime.fromisoformat(end.replace("Z", "+00:00"))
    except ValueError:
        return 0
    return max(0, int((closed - opened).total_seconds()))


def scan_unstarted() -> None:
    """Post a billing error for the newest other run whose runner never started."""
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
    repo = os.environ.get("GITHUB_REPOSITORY") or ""
    me = os.environ.get("GITHUB_RUN_ID") or ""
    workflow = os.environ.get("GITHUB_WORKFLOW") or ""
    if not token or not repo:
        print("billing scan skipped")
        return
    try:
        listed = _github(
            f"https://api.github.com/repos/{repo}/actions/runs?per_page=8",
            token,
        )
    except Exception as failure:
        print(f"billing scan failed: {failure.__class__.__name__}")
        return
    chosen = None
    for run in (listed or {}).get("workflow_runs") or []:
        if str(run.get("id")) == str(me):
            continue
        if workflow and run.get("name") != workflow:
            continue
        if run.get("status") != "completed":
            continue
        chosen = run
        break
    if chosen is None:
        return
    try:
        detail = _github(
            f"https://api.github.com/repos/{repo}/actions/runs/{chosen['id']}/jobs",
            token,
        )
    except Exception as failure:
        print(f"billing scan failed: {failure.__class__.__name__}")
        return
    for note in unstarted_messages((detail or {}).get("jobs") or []):
        error("billing", note[:300])
    flush()


def _github(url, token):
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "ice-paper",
        },
    )
    with urlopen(request, timeout=TIMEOUT) as response:
        return json.loads(response.read().decode("utf-8"))


def test_event() -> int:
    code = post_now({
        "type": "test",
        "run_id": _run_id(),
        "sha": _sha(),
        "note": "delivery check",
    })
    if code is None:
        print("webhook test skipped: ICE_WEBHOOK_SECRET or ICE_WEBHOOK_URL is not set", flush=True)
        return 1
    print(f"webhook test HTTP {code}", flush=True)
    if 200 <= code < 300:
        return 0
    return 1


if __name__ == "__main__":
    if "--test" in sys.argv:
        sys.exit(test_event())
    if "--billing-scan" in sys.argv:
        scan_unstarted()
        sys.exit(0)
    print("webhook idle")
