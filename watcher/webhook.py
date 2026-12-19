"""Live events for the watcher. Paper rules are not changed.

Posts JSON to ICE_WEBHOOK_URL with Authorization: Bearer
ICE_WEBHOOK_SECRET. No secret, no post. A post times out after 5
seconds. A failure is printed and swallowed. The queue is a daemon
thread, so the watcher does not wait on the network except when it
flushes at the end of a run.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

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
    "rested visitor",
    "sunday home",
    "wednesday visitor",
    "friday visitor",
    "slate visitor",
    "meeting visitor",
    "even visitor",
    "middle visitor",
)

_PERIOD_ONLY = {
    "Third-period winner after a goal": (3,),
    "Period 1 total at the start": (1,),
    "Period winner after a goal in periods 1-2": (1, 2),
    "Period winner after a goal P1-2 at detection": (1, 2),
}
_JUMPS = {"price jump", "price jump 4c"}
# These are not decided on a goal. The goal event does not wait on them.
_NOT_ON_GOAL = {"intermission", "stale travel", "power play", "road b2b", "home dog", "rested visitor", "sunday home", "wednesday visitor", "friday visitor", "slate visitor", "meeting visitor", "even visitor", "middle visitor"}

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


CLOB = "https://clob.polymarket.com"
TRADES = "https://data-api.polymarket.com/v2/trades"
# Ask or mid is a live quote. A last trade is the fallback when the book is empty.
# The before price is retried until the goal is 120 seconds old. The after
# price is retried from 60 seconds to 120 seconds, which is when the goal
# event goes out.
BEFORE_BOOK_SECONDS = 20
RETRY_GAP = 15
# A restart can miss the two-minute window. One later pass still records a
# reason, so the goal is not a silent null. Older goals are left alone.
CAPTURE_LATE = 10 * 60


def _num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _read_json(url: str):
    """One GET. A miss is a reason, not a raise. The watcher must not stall."""
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "ice-paper"},
    )
    try:
        with urlopen(request, timeout=TIMEOUT) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return {"error": "not found"}
        return {"error": f"HTTP {error.code}"}
    except Exception as error:
        return {"error": error.__class__.__name__}


def _level(rows, pick):
    found = []
    for row in rows or []:
        price = _num(row.get("price")) if isinstance(row, dict) else _num(row)
        if price is not None:
            found.append(price)
    if not found:
        return None
    return pick(found)


def _book_quote(token) -> dict:
    """Best ask on the home token, or the mid when the ask is missing."""
    if not token:
        return {"reason": "no moneyline token"}
    book = _read_json(f"{CLOB}/book?token_id={token}")
    if not isinstance(book, dict):
        book = {"error": "bad book"}
    if not book.get("error"):
        ask = _level(book.get("asks"), min)
        if ask is not None:
            return {"price": round(ask, 4), "source": "ask"}
    mid_payload = _read_json(f"{CLOB}/midpoint?token_id={token}")
    mid = None
    if isinstance(mid_payload, dict) and not mid_payload.get("error"):
        mid = _num(mid_payload.get("mid"))
    if mid is not None:
        return {"price": round(mid, 4), "source": "mid"}
    if book.get("error") and book.get("error") != "not found":
        return {"reason": f"book {book['error']}"}
    return {"reason": "empty book and no last trade"}


def _condition_trades(condition):
    if not condition:
        return [], "no condition id"
    payload = _read_json(f"{TRADES}?condition={condition}&limit=200")
    if not isinstance(payload, dict) or payload.get("error"):
        return [], (payload or {}).get("error") if isinstance(payload, dict) else "trade list failed"
    return payload.get("data") or [], None


def _home_from_row(row, home_token, away_token):
    token = str(row.get("token_id") or "")
    price = _num(row.get("price"))
    if price is None:
        return None
    if home_token and token == str(home_token):
        return price
    if away_token and token == str(away_token):
        return round(1.0 - price, 4)
    return None


def _trade_price(rows, home_token, away_token, detect, after: bool):
    """Home price from public trades. `after` keeps prints newer than the goal."""
    best = None
    for row in rows or []:
        try:
            stamp = int(row.get("timestamp"))
        except (TypeError, ValueError):
            continue
        if after:
            if stamp <= detect or stamp > detect + GOAL_WAIT:
                continue
        elif stamp > detect:
            continue
        price = _home_from_row(row, home_token, away_token)
        if price is None:
            continue
        if best is None or stamp >= best[0]:
            best = (stamp, price)
    if best is None:
        return None
    return round(best[1], 4)


def before_quote(info, tape, detect, now) -> dict:
    """Price at or before the goal. A live ask is only used in the first seconds."""
    taped = _last_before(tape, detect).get("polymarket")
    if taped is not None:
        return {"price": taped, "source": "last_trade"}
    rows, err = _condition_trades(info.get("condition"))
    traded = _trade_price(rows, info.get("token"), info.get("away_token"), detect, False)
    if traded is not None:
        return {"price": traded, "source": "last_trade"}
    if now - detect <= BEFORE_BOOK_SECONDS:
        live = _book_quote(info.get("token"))
        if live.get("price") is not None:
            return live
        return {"reason": live.get("reason") or err or "no polymarket price before the goal"}
    if err:
        return {"reason": f"trades {err}"}
    return {"reason": "no trade at or before the goal"}


def after_quote(info, tape, detect, now) -> dict:
    """Price after the goal. Ask, then mid, then a trade that printed after it."""
    live = _book_quote(info.get("token"))
    if live.get("source") in ("ask", "mid"):
        return live
    horizon = max(1, int(now) - int(detect))
    taped = _first_after(tape, detect, horizon).get("polymarket")
    if taped is not None:
        return {"price": taped, "source": "last_trade"}
    rows, err = _condition_trades(info.get("condition"))
    traded = _trade_price(rows, info.get("token"), info.get("away_token"), detect, True)
    if traded is not None:
        return {"price": traded, "source": "last_trade"}
    if live.get("reason"):
        return {"reason": live["reason"]}
    if err:
        return {"reason": f"trades {err}"}
    return {"reason": "no post-goal ask, mid, or trade"}


def _ready(goal, key, now, gap) -> bool:
    meta = goal.setdefault("polymarket_capture", {})
    last = meta.get(key) or 0
    if now - float(last) < gap:
        return False
    meta[key] = int(now)
    return True


def _apply_before(goal, info, tape, detect, now, final: bool) -> None:
    result = before_quote(info, tape, detect, now)
    if result.get("price") is not None:
        goal["polymarket_before"] = result["price"]
        goal["polymarket_before_source"] = result["source"]
        goal.pop("polymarket_before_reason", None)
        prices = goal.setdefault("prices_before", {})
        if isinstance(prices, dict) and prices.get("polymarket") is None:
            prices["polymarket"] = result["price"]
        return
    if final:
        goal["polymarket_before"] = None
        goal["polymarket_before_reason"] = result.get("reason") or "no polymarket price before the goal"


def _apply_after(goal, info, tape, detect, now, final: bool) -> None:
    result = after_quote(info, tape, detect, now)
    if result.get("source") in ("ask", "mid"):
        goal["polymarket_after"] = result["price"]
        goal["polymarket_after_source"] = result["source"]
        goal.pop("polymarket_after_reason", None)
        return
    if result.get("source") == "last_trade" and goal.get("polymarket_after_source") not in ("ask", "mid"):
        goal["polymarket_after"] = result["price"]
        goal["polymarket_after_source"] = "last_trade"
        goal.pop("polymarket_after_reason", None)
        return
    if final and goal.get("polymarket_after") is None:
        goal["polymarket_after"] = None
        goal["polymarket_after_reason"] = result.get("reason") or "no post-goal ask, mid, or trade"


def capture_goal_prices(log, now: float) -> None:
    """Fill the Polymarket price around a goal. Does not touch a bet.

    The tape only keeps three minutes of prints. Polymarket often has no
    print in that window, so the old snapshot was null. This reads the
    book, then the public trades, and retries until the goal event is due.
    """
    games = log.get("games") or {}
    for goal in log.get("goals") or []:
        detect = goal.get("detect_time")
        if detect is None:
            continue
        try:
            detect = int(detect)
        except (TypeError, ValueError):
            continue
        if now < detect or now > detect + CAPTURE_LATE:
            continue
        try:
            info = games.get(str(goal.get("game_id"))) or {}
            tape = _tape(log, goal.get("game_id"))
            final = now >= detect + GOAL_WAIT
            if goal.get("polymarket_before") is None and not goal.get("polymarket_before_reason"):
                if final or _ready(goal, "before", now, RETRY_GAP):
                    _apply_before(goal, info, tape, detect, now, final)
            if now >= detect + 60 and goal.get("polymarket_after_source") not in ("ask", "mid"):
                if goal.get("polymarket_after_reason"):
                    continue
                if final or _ready(goal, "after", now, RETRY_GAP):
                    _apply_after(goal, info, tape, detect, now, final)
        except Exception as error:
            print(f"webhook price capture failed: {error.__class__.__name__}", flush=True)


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


# Finished states. OFF and FINAL are the ones the slate feed uses.
# OFFICIAL and OVER show up on the scoreboard after the horn.
FINISHED = {"OFF", "FINAL", "OFFICIAL", "OVER"}


def watcher_rows(games, now=None) -> list:
    """Live games and ones that have not started. Finished games stay off.

    The schedule is fetched by UTC date, and a final whose puck drop was
    inside the last six hours stays on the grading list. After midnight
    Eastern (05:00 UTC in December) that list is still yesterday's slate:
    the games started after midnight UTC, so they look like today. The
    start event does not list them. A game that is still live stays,
    even when its slate date is already yesterday in the East.
    """
    import slate_due

    slate = None if now is None else slate_due.slate_day(now)
    rows = []
    for game in games or []:
        state = (game.get("gameState") or game.get("state") or "").upper()
        if state in FINISHED:
            continue
        # A non-live game from the previous Eastern slate is not upcoming.
        # A live game is, even when the date has rolled.
        day = game.get("gameDate") or ""
        if slate and day and day < slate and state not in slate_due.LIVE:
            continue
        start = game.get("startTimeUTC") or game.get("start")
        if now is not None and start and state not in slate_due.LIVE:
            try:
                moment = datetime.fromisoformat(str(start).replace("Z", "+00:00")).timestamp()
            except ValueError:
                moment = None
            if moment is not None and moment > now + slate_due.LEAD_SECONDS:
                continue
        away = (game.get("awayTeam") or {}).get("abbrev") or game.get("away")
        home = (game.get("homeTeam") or {}).get("abbrev") or game.get("home")
        if not away or not home:
            continue
        rows.append({"game": f"{away}@{home}", "start": start})
    return rows


def watcher_start(games: list, now=None) -> None:
    global _started
    if _started:
        return
    _started = True
    emit({
        "type": "watcher_start",
        "run_id": _run_id(),
        "sha": _sha(),
        "games": watcher_rows(games, now)[:20],
    })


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


def error(where: str, message: str, game: str | None = None, book: str | None = None) -> None:
    event = {
        "type": "error",
        "run_id": _run_id(),
        "sha": _sha(),
        "where": where,
        "game": game,
        "message": str(message)[:300],
    }
    if book:
        event["book"] = book
    emit(event)


def bet(row: dict) -> None:
    event = {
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
    }
    if "liquidity" in row:
        event["liquidity"] = row.get("liquidity")
    if row.get("fair_reason"):
        event["fair_reason"] = row.get("fair_reason")
    if row.get("liquidity_reason"):
        event["liquidity_reason"] = row.get("liquidity_reason")
    emit(event)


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


def _row_event(row) -> str:
    """NHL event id on a strategy row. A whole token, never a substring of another id."""
    if row.get("event_id") not in (None, ""):
        return str(row.get("event_id"))
    parts = [part for part in str(row.get("id") or "").split(":") if part != ""]
    if len(parts) == 3:
        return parts[-1]
    return ""


def _row_game(row) -> str:
    if row.get("game_id") not in (None, ""):
        return str(row.get("game_id"))
    parts = [part for part in str(row.get("id") or "").split(":") if part != ""]
    return parts[0] if parts else ""


def _close(row, goal) -> bool:
    """The row belongs to this goal's NHL event. detect_at is not an identity."""
    event_id = str(goal.get("event_id") or "")
    if not event_id or _row_event(row) != event_id:
        return False
    game_id = str(goal.get("game_id") or "")
    row_game = _row_game(row)
    if game_id and row_game and row_game != game_id:
        return False
    return True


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
        # Fast-goal rows are keyed by the jump or the detect time, not the NHL event.
        if not matched and name in ("fast goal", "fast goal at confirm"):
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


def _clock(goal):
    """ESPN wall clock, or detect_time when the wall clock is still missing."""
    wall = (goal or {}).get("goal_time")
    if wall is None:
        wall = (goal or {}).get("detect_time")
    return wall


def _earlier_goal(goal, same) -> dict | None:
    """The previous goal in this game by the goal clock, not by detect_at."""
    wall = _clock(goal)
    if wall is None:
        return None
    best = None
    best_wall = None
    try:
        current = int(wall)
    except (TypeError, ValueError):
        return None
    for other in same or []:
        if other is goal or str(other.get("event_id")) == str(goal.get("event_id")):
            continue
        other_wall = _clock(other)
        if other_wall is None:
            continue
        try:
            stamp = int(other_wall)
        except (TypeError, ValueError):
            continue
        if stamp >= current:
            continue
        if best is None or stamp > best_wall:
            best = other
            best_wall = stamp
    return best


def _scorer(goal, earlier) -> str | None:
    """Who scored. The play names the club. The score is only a fallback."""
    team = goal.get("team")
    if team:
        return str(team)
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
    detect = int(goal.get("detect_time") or 0)
    tape = _tape(log, goal.get("game_id"))
    before_price = goal.get("polymarket_before")
    before_source = goal.get("polymarket_before_source")
    before_reason = goal.get("polymarket_before_reason")
    if before_price is None and not before_reason:
        before_price = (goal.get("prices_before") or {}).get("polymarket")
        if before_price is None:
            before_price = _last_before(tape, detect).get("polymarket")
        if before_price is not None:
            before_source = before_source or "last_trade"
        else:
            before_reason = "no polymarket trade on the tape"
    after_price = goal.get("polymarket_after")
    after_source = goal.get("polymarket_after_source")
    after_reason = goal.get("polymarket_after_reason")
    if after_price is None and not after_reason:
        after_price = _first_after(tape, detect, GOAL_WAIT).get("polymarket")
        if after_price is not None:
            after_source = after_source or "last_trade"
        else:
            after_reason = "no polymarket trade in the 120 seconds after the goal"
    before = goal.get("prices_before") or {}
    after = {
        "polymarket": after_price,
        "kalshi": _first_after(tape, detect, GOAL_WAIT).get("kalshi"),
    }
    strategies = [_goal_alert_entry(goal, alerts)]
    for name in STRATEGIES:
        if name == "goal alert":
            continue
        entry = _strategy_entry(name, goal, rows)
        if name in ("fast goal", "fast goal at confirm") and entry["decision"] == "pending" and not _fast_pending(log, goal) and entry["reason"] == "waiting on the strategy":
            entry = _entry(name, "skip", "no jump confirmed", None, None, None)
        strategies.append(entry)
    goal_at = goal.get("goal_at")
    clock_source = None
    if not goal_at:
        try:
            import alert
            moment, source = alert.effective_goal_time(goal, log, time.time())
        except Exception:
            moment, source = None, None
        if source == "detect_time":
            goal_at = goal.get("detect_at")
            if not goal_at and moment is not None:
                goal_at = datetime.fromtimestamp(int(moment), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            clock_source = source
    event = {
        "type": "goal",
        "run_id": _run_id(),
        "sha": _sha(),
        "game": _game_label(goal),
        "period": goal.get("period"),
        "clock": goal.get("clock") or "",
        "team": _scorer(goal, earlier),
        "goal_at": goal_at,
        "detect_at": goal.get("detect_at"),
        "lag_seconds": goal.get("delay_seconds"),
        "polymarket_before": before_price,
        "polymarket_before_source": before_source,
        "polymarket_before_reason": before_reason,
        "polymarket_after": after_price,
        "polymarket_after_source": after_source,
        "polymarket_after_reason": after_reason,
        "kalshi_before": before.get("kalshi"),
        "kalshi_after": after.get("kalshi"),
        "fair": _fair(goal, rows, alerts),
        "fast_goal": _fast_jump(goal, rows),
        "strategies": strategies,
    }
    if clock_source:
        event["clock_source"] = clock_source
    return event


def _goal_key(goal) -> str:
    return f"goal:{goal.get('game_id')}:{goal.get('event_id') or goal.get('detect_time')}"


def goal_retracted(goal) -> None:
    """The sheet took a recorded goal back. This is its own event type."""
    try:
        emit({
            "type": "goal retracted",
            "run_id": _run_id(),
            "sha": _sha(),
            "game": _game_label(goal),
            "game_id": goal.get("game_id"),
            "event_id": goal.get("event_id"),
            "period": goal.get("period"),
            "clock": goal.get("clock") or "",
            "team": goal.get("team"),
            "goal_at": goal.get("goal_at"),
            "detect_at": goal.get("detect_at"),
            "retracted_at": goal.get("retracted_at"),
            "reason": goal.get("retract_reason"),
            "home_score": goal.get("home_score"),
            "away_score": goal.get("away_score"),
        })
    except Exception as failure:
        print(f"webhook retract failed: {failure.__class__.__name__}", flush=True)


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


def _hand_bot(log, row, strategy=None) -> None:
    """Hand one new paper bet to the bot. A bot failure stays here."""
    try:
        from pathlib import Path

        root = str(Path(__file__).resolve().parents[1])
        if root not in sys.path:
            sys.path.insert(0, root)
        import bot.hook as bot_hook

        bot_hook.on_paper_bet(log, row, strategy)
    except Exception as failure:
        print(f"bot hook failed: {failure.__class__.__name__}", flush=True)


def _hand_bot_rest(log) -> None:
    """Pregame rows. A bot failure stays here and the paper log still saves."""
    try:
        from pathlib import Path

        root = str(Path(__file__).resolve().parents[1])
        if root not in sys.path:
            sys.path.insert(0, root)
        import bot.hook as bot_hook

        bot_hook.on_unmarked(log)
    except Exception as failure:
        print(f"bot hook failed: {failure.__class__.__name__}", flush=True)


def _hand_bot_live(log, games, now: float) -> None:
    """Action-time live orders, then cancel a window that has expired.

    A bot failure stays here. The paper log still saves.
    """
    try:
        from pathlib import Path

        root = str(Path(__file__).resolve().parents[1])
        if root not in sys.path:
            sys.path.insert(0, root)
        import bot.hook as bot_hook

        bot_hook.maintain(log, games, now)
    except Exception as failure:
        print(f"bot live failed: {failure.__class__.__name__}", flush=True)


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
        _hand_bot(log, alert, "goal alert")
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
        _hand_bot(log, row)


def _emit_goals(log, now: float) -> None:
    goals = log.get("goals") or []
    by_game = {}
    for goal in goals:
        by_game.setdefault(str(goal.get("game_id")), []).append(goal)
    for goal in goals:
        detect = goal.get("detect_time")
        if detect is None or now < int(detect) + GOAL_WAIT:
            continue
        if goal.get("skip") == "seen before restart" or goal.get("status") == "retracted":
            _mark(log, _goal_key(goal))
            continue
        key = _goal_key(goal)
        if not _mark(log, key):
            continue
        same = by_game.get(str(goal.get("game_id"))) or []
        emit(goal_event(log, goal, _earlier_goal(goal, same)))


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
        watcher_start(games, now)
        capture_goal_prices(log, now)
        _emit_goals(log, now)
        _hand_bot_live(log, games, now)
        _emit_bets(log)
        _emit_logged_errors(log)
        _hand_bot_rest(log)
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
