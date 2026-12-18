"""Paper alerts for a live goal. No real orders.

These rules were frozen on 2 December 2026, before this file watched a
game. Do not retune them because a week looks good or bad.

The NHL play-by-play has no wall clock. The goal time is the ESPN wall
clock for the same goal. Detect time is when this job first sees that
goal on the NHL feed. The delay is detect time minus goal time.

- Regular-season games only, from 2 December 2026. A game that is
  already final is not backfilled. Goals already on the board when we
  first see a live game are not alerts.
- Regulation goals only. One alert per game.
- The model is the frozen live win model. The fair price is that
  probability after the goal, from the score, the clock, and the
  manpower on the goal.
- We act 30 seconds after we detect the goal. The price is the first
  taker buy of that token in the 30 seconds after we can act. A last
  print is not a fill. A sale is not a buy.
- Buy the home token when the model is more than 8 cents above that
  ask. Buy the away token when the away chance is more than 8 cents
  above that ask. If both clear, take the wider gap. Skip a price
  outside 5 to 95 cents.
- Log the alert only when at least $50 traded at or below that ask
  from the moment we can act through the next 60 seconds.
- If another regulation goal shows up before the alert is logged, and
  it falls within 2 minutes of this goal, this goal is not an alert.
  An alert that is already logged stays logged.
- Polymarket is the alert. Kalshi is the same moment, written beside
  it, not a second alert. The published fee is charged. On these
  Polymarket moneylines that fee is zero unless the market says so.
- Grade at the final, overtime and shootout included. Profit is on $1
  at the filled price. The $50 is the size we required.
- deliver() is where a message would go. It sends nothing.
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
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import cache
import download
import evaluate
import fetch
import kalshi
import lines
import live
import nhl
import paper
import polymarket
import slate_due
import strategies

# Frozen on 2 December 2026. The 30 seconds is the delay that still
# cleared the fill study. The 60-second row is not used.
ALERT_DELAY = 30
FILL_WAIT = 30
SIZE_WINDOW = 60
STAKE = 50.0
TRACK_FROM = datetime(2026, 12, 2, tzinfo=timezone.utc)
POLL_SECONDS = 20
# Live games are polled this often. The older paper books still run
# about every HEAVY_SECONDS, so the goal check is not stuck behind them.
# The public trade list is the same prints a socket would see, a few
# seconds later, so the fast loop polls that list instead of opening one.
FAST_SECONDS = 3
# A new goal is not acted on until a later sheet, a few seconds on,
# still has that event and the same score.
CONFIRM_SECONDS = FAST_SECONDS
HEAVY_SECONDS = 15
BUDGET_SECONDS = 5 * 3600 + 15 * 60
MAX_CHAIN = 6
PAGE_CAP = 5
SEED = 6500
# A price older than this is not the price at puck drop. A hole longer
# than this in front of the last print is not one either: the history
# API can stamp a bucket on the puck minute after hours of silence.
OPEN_NEAR = 30 * 60
OPEN_RETRY = 30
# A missing ESPN id is not looked up on every 3-second tick. HTTP 403
# quiets the host for 15 minutes. Any other miss waits 5 minutes.
# The request itself is one short try, not fetch_json's 60s × 5.
ESPN_TIMEOUT = fetch.ESPN_TIMEOUT
ESPN_BLOCK_SECONDS = fetch.ESPN_BLOCK_SECONDS
ESPN_MISS_SECONDS = fetch.ESPN_MISS_SECONDS
# History can go quiet while the book is still two-sided. A midpoint
# from the public CLOB book fills that hole. The quote has to be taken
# in the ten minutes before the drop, or in the minute after it, and
# the spread has to be 3 cents or less.
BOOK_BEFORE = 10 * 60
BOOK_AFTER = 60
BOOK_SPREAD = 0.03
BOOK_SOURCE = "polymarket_book"
CLOB = "https://clob.polymarket.com"

LOG_PATH = cache.REPO_ROOT / os.environ.get("ALERT_LOG", "web/alerts.json")
CHAIN_FLAG = os.environ.get("ALERT_CHAIN_FLAG", "/tmp/alert-continue")
FINAL_FLAG = os.environ.get("ALERT_FINAL_FLAG", "/tmp/alert-final")

LIVE_STATES = {"LIVE", "CRIT"}
# After a game leaves LIVE or CRIT, keep reading the sheet. A buzzer
# goal can land on the play-by-play a couple of minutes later.
LINGER_SECONDS = 180
FINAL_STATES = {"OFF", "FINAL"}

RULES_PLAIN = (
    "Paper only. On a regulation goal, 30 seconds after we detect it on the NHL feed, "
    "buy the first taker ask that is more than 8 cents under the live win model, "
    "one alert per game, and only when $50 traded at or below that ask. "
    "Polymarket is the alert. Kalshi is written beside it. Nothing is sent, and no order is placed."
)


def deliver(alert: dict) -> None:
    """The place a message would leave.

    This build writes the log and stops. It does not send email, Telegram,
    or an order. A later change can send `alert` from here. A token for
    that sender stays in the environment, not in this file.
    """
    return None


def _report_error(where: str, error: BaseException) -> None:
    """Tell the webhook. A failure here must not change the alert."""
    try:
        import webhook
        webhook.note_exception(where, error)
    except Exception:
        print(f"webhook note failed for {where}", flush=True)


def iso(stamp):
    if stamp is None:
        return None
    return datetime.fromtimestamp(int(stamp), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def delay_seconds(detect, goal):
    """Seconds from the goal's clock to the moment we saw it. None if either is missing."""
    if detect is None or goal is None:
        return None
    return int(round(detect - goal))


def action_time(detect: float) -> float:
    return detect + ALERT_DELAY


def clock_seconds(text: str):
    return live.elapsed_seconds((text or "").strip())


# A goal first noticed this long after it happened was already on the
# board before this process started. It is not a new detection.
RESTART_SECONDS = 180
RESTART_SKIP = "seen before restart"


def fresh_goals(already: list, goals: list, joined: bool):
    """Goals that appeared after we started watching.

    The first look at a live game only records what is already on the
    board. Those goals are not alerts, because we did not see them arrive.
    Event ids are compared as text so a seeded int matches the feed.
    """
    ids = [goal["event_id"] for goal in goals]
    if not joined:
        return [], ids, True
    known = {str(item) for item in already}
    fresh = [goal for goal in goals if str(goal["event_id"]) not in known]
    return fresh, already + [goal["event_id"] for goal in fresh], True


def _remember_event(seen: dict, game_id, event_id) -> None:
    if game_id is None or event_id is None or event_id == "":
        return
    key = str(game_id)
    ids = seen.setdefault(key, [])
    if str(event_id) not in {str(item) for item in ids}:
        ids.append(event_id)


def _paper_event(text) -> tuple:
    """game id and NHL event id from `game:event` or `game:strategy:event`.

    A longer id, such as a fast-goal stamp, is not an event id.
    """
    parts = [part for part in str(text or "").split(":") if part != ""]
    if len(parts) not in (2, 3) or not parts[0].isdigit() or not parts[-1].isdigit():
        return None, None
    return parts[0], parts[-1]


def _bot_book():
    """The bot log on disk. bot/ is not on the import path."""
    raw = os.environ.get("BOT_LOG") or ""
    file = Path(raw) if raw else Path(__file__).resolve().parents[1] / "bot" / "log.json"
    if not file.is_file():
        return None
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def seed_seen(log: dict, book=None) -> None:
    """Mark goals this process already inherited, so a restart does not re-score them.

    The paper log is the previous run. The bot log is the same games.
    A goal id is the NHL event, not the time we happened to notice it.
    """
    seen = log.setdefault("seen", {})
    for goal in list(log.get("goals") or []) + list(log.get("confirming") or []):
        _remember_event(seen, goal.get("game_id"), goal.get("event_id"))
    for alert in log.get("alerts") or []:
        game_id, event_id = _paper_event(alert.get("id"))
        _remember_event(seen, game_id or alert.get("game_id"), event_id)
    for row in log.get("edges") or []:
        game_id, event_id = _paper_event(row.get("id"))
        _remember_event(seen, game_id or row.get("game_id"), event_id or row.get("event_id"))
    for entry in (book or {}).get("entries") or []:
        game_id, event_id = _paper_event(entry.get("paper_id"))
        _remember_event(seen, game_id or entry.get("game_id"), event_id or entry.get("event_id"))
    for key in (book or {}).get("seen") or []:
        game_id, event_id = _paper_event(key)
        _remember_event(seen, game_id, event_id)


def replay_of_restart(goal: dict) -> bool:
    """True when the first look is more than three minutes after the goal."""
    detect = goal.get("detect_time")
    wall = goal.get("goal_time")
    if detect is None or wall is None:
        return False
    try:
        return int(detect) - int(wall) > RESTART_SECONDS
    except (TypeError, ValueError):
        return False


def mark_restart(goal: dict) -> bool:
    """Log an old first look. Do not keep the late lag as a detection delay."""
    if goal.get("skip") not in (None, RESTART_SKIP):
        return False
    if not replay_of_restart(goal):
        return False
    goal["skip"] = RESTART_SKIP
    goal["delay_seconds"] = None
    return True


def drop_restart_pending(log: dict) -> None:
    still = []
    for goal in log.get("pending") or []:
        if mark_restart(goal):
            continue
        still.append(goal)
    log["pending"] = still


def other_goal_in_window(goal: dict, others: list) -> bool:
    """True when another regulation goal falls within 2 minutes and we have already seen it."""
    start = goal.get("goal_time") or goal["detect_time"]
    for other in others:
        if other["event_id"] == goal["event_id"]:
            continue
        if withheld(other):
            continue
        if (other.get("period_type") or "REG") != "REG":
            continue
        when = other.get("goal_time") or other["detect_time"]
        if when is None or start is None:
            continue
        if start < when <= start + live.BET_WINDOW:
            return True
    return False


def first_buy(trades: list[dict], token: str, start: int, wait: int):
    """First taker buy of `token` at or after `start`, within `wait` seconds.

    Same rule as the fill study. A trade before `start` is not a fill.
    """
    found = None
    deadline = start + wait
    for trade in trades:
        if trade["token"] != token or trade["side"] != "BUY":
            continue
        stamp = trade["t"]
        if stamp < start or stamp > deadline:
            continue
        if found is None or stamp < found["t"]:
            found = trade
    return found


def notional_at_or_better(trades: list[dict], token: str, start: int, window: int, limit: float) -> float:
    """Dollars of taker buys at or below `limit` in the window after `start`."""
    total = 0.0
    deadline = start + window
    for trade in trades:
        if trade["token"] != token or trade["side"] != "BUY":
            continue
        stamp = trade["t"]
        if stamp < start or stamp > deadline:
            continue
        if trade["p"] <= limit + 1e-9:
            total += trade["s"] * trade["p"]
    return total


def choose_side(model: float, home_ask, away_ask):
    """Home or away when that ask is more than 8 cents under the model."""
    return live_choose(model, home_ask, away_ask)


def live_choose(model: float, home_ask, away_ask):
    best = None
    if home_ask is not None and live.PRICE_FLOOR <= home_ask <= 1.0 - live.PRICE_FLOOR:
        gap = model - home_ask
        if gap > live.LIVE_EDGE:
            best = ("home", home_ask, gap)
    if away_ask is not None and live.PRICE_FLOOR <= away_ask <= 1.0 - live.PRICE_FLOOR:
        gap = (1.0 - model) - away_ask
        if gap > live.LIVE_EDGE and (best is None or gap > best[2]):
            best = ("away", away_ask, gap)
    return best


def fill_alert(trades: list[dict], model: float, action: int):
    """The paper fill, or None when the ask, the gap, or the size is not there."""
    home = first_buy(trades, "home", action, FILL_WAIT)
    away = first_buy(trades, "away", action, FILL_WAIT)
    chosen = live_choose(
        model,
        None if home is None else home["p"],
        None if away is None else away["p"],
    )
    if chosen is None:
        return None
    side, price, gap = chosen
    fill = home if side == "home" else away
    dollars = notional_at_or_better(trades, side, action, SIZE_WINDOW, price)
    if dollars + 1e-9 < STAKE:
        return None
    return {
        "side": side,
        "price": price,
        "gap": gap,
        "fill_time": fill["t"],
        "dollars": dollars,
    }


# ESPN's clock and the NHL clock for one goal differed by 1 to 3 seconds
# on 3 Dec. A different goal was at least 9 seconds away.
CLOCK_SLACK = 5


def match_wallclock(plays: list, period: int, clock: str, home_score: int, away_score: int):
    """ESPN wall clock for the scoring play with this period, score, and clock.

    The clocks have to be within 5 seconds. The closest one wins. A score
    of 0 is a real score.
    """
    wanted = clock_seconds(clock)
    if wanted is None:
        return None
    best = None
    best_gap = None
    for play in plays or []:
        if not play.get("scoringPlay"):
            continue
        number = (play.get("period") or {}).get("number")
        if number != period:
            continue
        shown = clock_seconds((play.get("clock") or {}).get("displayValue") or "")
        if shown is None or abs(shown - wanted) > CLOCK_SLACK:
            continue
        if play.get("homeScore") is None or int(play.get("homeScore")) != int(home_score):
            continue
        if play.get("awayScore") is None or int(play.get("awayScore")) != int(away_score):
            continue
        wall = play.get("wallclock")
        if not wall:
            continue
        gap = abs(shown - wanted)
        if best_gap is None or gap < best_gap:
            best = live._unix(wall)
            best_gap = gap
    return best


def remember_wallclock(goal: dict, wall) -> bool:
    """Keep one wall clock. A later read a few seconds off replaces it."""
    if wall is None:
        return False
    wall = int(wall)
    stored = goal.get("goal_time")
    if stored is not None and abs(int(stored) - wall) > CLOCK_SLACK:
        return False
    if stored is not None and int(stored) == wall:
        return False
    goal["goal_time"] = wall
    goal["goal_at"] = iso(wall)
    if goal.get("detect_time") is not None and goal.get("skip") != RESTART_SKIP:
        goal["delay_seconds"] = delay_seconds(goal["detect_time"], wall)
    mark_restart(goal)
    return True


def scoring_team(payload: dict, play: dict):
    """The club that scored this play, from eventOwnerTeamId. Not the score delta."""
    details = (play or {}).get("details") or {}
    owner = details.get("eventOwnerTeamId")
    if owner is None:
        return None
    for side in ("homeTeam", "awayTeam"):
        club = (payload or {}).get(side) or {}
        if club.get("id") is not None and club.get("id") == owner:
            return club.get("abbrev") or club.get("abbreviation")
    return None


def nhl_goals(payload: dict) -> list[dict]:
    rows = []
    for play in (payload or {}).get("plays") or []:
        if play.get("typeDescKey") != "goal":
            continue
        period = play.get("periodDescriptor") or {}
        details = play.get("details") or {}
        rows.append({
            "event_id": play.get("eventId"),
            "period": period.get("number"),
            "period_type": period.get("periodType") or "",
            "clock": play.get("timeInPeriod") or "",
            "situation": play.get("situationCode"),
            "home_score": details.get("homeScore"),
            "away_score": details.get("awayScore"),
            "team": scoring_team(payload, play),
        })
    return rows


def retracted(goal) -> bool:
    """True when the sheet took this goal back."""
    return isinstance(goal, dict) and goal.get("status") == "retracted"


def withheld(goal) -> bool:
    """A retracted goal, or one already marked void. Strategies do not bet it."""
    return isinstance(goal, dict) and goal.get("status") in ("retracted", "void")


def regulation(goal: dict) -> bool:
    if withheld(goal):
        return False
    if (goal.get("period_type") or "") != "REG":
        return False
    period = goal.get("period") or 0
    return 1 <= period <= 3


def has_alert(alerts: list, game_id) -> bool:
    return any(alert["game_id"] == game_id for alert in alerts)


def blank_log() -> dict:
    return {
        "rules": RULES_PLAIN,
        "alerts": [],
        "goals": [],
        "confirming": [],
        "pending": [],
        "seen": {},
        "joined": {},
        "games": {},
        # Which games this watcher has seen live, and when each left.
        # A chained window reads these back from the log.
        "saw_live": {},
        "left_live": {},
        "runs": [],
        "summary": {},
        # The two paper strategies. Kept off the goal-alert list on purpose.
        "edges": [],
        "edge_decided": {},
        "edge_summary": {},
        "wave8_seen": {},
        "wave8_summary": {},
    }


def load_log() -> dict:
    if not LOG_PATH.exists():
        return blank_log()
    data = json.loads(LOG_PATH.read_text())
    base = blank_log()
    base.update(data)
    for key in ("alerts", "goals", "confirming", "pending", "runs", "edges"):
        base[key] = data.get(key) or []
    for key in ("seen", "joined", "games", "edge_decided", "saw_live", "left_live"):
        base[key] = data.get(key) or {}
    base["rules"] = RULES_PLAIN
    return base


def summarize(log: dict) -> None:
    profits = [
        alert["profit"]
        for alert in log["alerts"]
        if alert.get("status") == "settled" and alert.get("profit") is not None
    ]
    money = strategies._money(profits, None, SEED)
    delays = [
        goal["delay_seconds"]
        for goal in log["goals"]
        if goal.get("delay_seconds") is not None and not withheld(goal)
    ]
    average = round(sum(delays) / len(delays), 1) if delays else None
    log["summary"] = {
        "alerts": len(log["alerts"]),
        "settled": len(profits),
        "roi": money["roi"],
        "roi_low": money["roi_low"],
        "roi_high": money["roi_high"],
        "avg_detection_delay": average,
        "goals_seen": len(log["goals"]),
    }


def save_log(log: dict) -> None:
    summarize(log)
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOG_PATH.write_text(json.dumps(log, indent=2) + "\n")


def load_slate(now: datetime) -> list:
    """Games on today's NHL week and on yesterday's.

    After midnight UTC the week feed starts on the new day and drops the
    slate whose games are just starting. A 00:30 UTC puck drop is still
    yesterday's date.
    """
    seen = set()
    games = []
    for shift in (-1, 0):
        for game in paper._schedule_days(now + timedelta(days=shift)):
            if game["id"] in seen:
                continue
            seen.add(game["id"])
            games.append(game)
    return games


def start_of(game: dict):
    text = game.get("startTimeUTC") or ""
    if not text:
        return None
    return paper._unix(text)


def in_window(game: dict, now: float) -> bool:
    """A live game, one that has started, or one that drops within twenty minutes.

    A listed start that has passed stays here until the game is final.
    The scoreboard can sit on pregame for a minute after puck drop.
    A game that is still hours away does not keep the job up.
    """
    if game.get("gameType") not in (None, 2):
        return False
    start = start_of(game)
    if start is None:
        return False
    moment = datetime.fromtimestamp(start, timezone.utc)
    if moment < TRACK_FROM:
        return False
    state = game.get("gameState") or ""
    # The gate does not start for a finished game. A watcher that is
    # already up still grades one that ended inside the lookback.
    if state in slate_due.FINAL:
        return now - slate_due.LOOKBACK_SECONDS <= start <= now
    return slate_due.due_state(state, start, now)


def _strip_poly(row: dict, home_token: str, away_token: str):
    token = str(row.get("token_id") or "")
    if token == home_token:
        which = "home"
    elif token == away_token:
        which = "away"
    else:
        return None
    side = row.get("side") or ""
    if side not in ("BUY", "SELL"):
        return None
    try:
        return {
            "t": int(row["timestamp"]),
            "p": float(row["price"]),
            "s": float(row["size"]),
            "side": side,
            "token": which,
        }
    except (TypeError, ValueError, KeyError):
        return None


def _strip_kalshi(row: dict):
    side = (row.get("taker_side") or "").lower()
    if side not in ("yes", "no"):
        return None
    raw_count = row.get("count_fp")
    if raw_count is None:
        raw_count = row.get("count")
    try:
        count = float(raw_count)
        yes = float(row["yes_price_dollars"])
        no = float(row["no_price_dollars"])
        moment = datetime.fromisoformat(row["created_time"].replace("Z", "+00:00"))
    except (TypeError, ValueError, KeyError):
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    if side == "yes":
        token, price = "home", yes
    else:
        token, price = "away", no
    return {"t": int(moment.timestamp()), "p": price, "s": count, "side": "BUY", "token": token}


def _trades(url: str, source: str, window_start: int, window_end: int, strip):
    """Newest-first trades inside the window. Drops wallet fields. Returns (trades, complete)."""
    kept = []
    cursor = None
    complete = False
    for _page in range(PAGE_CAP):
        page_url = url
        if cursor:
            joiner = "&" if "?" in url else "?"
            page_url = f"{url}{joiner}cursor={urllib.parse.quote(cursor, safe='')}"
        if source == "Polymarket":
            payload = fetch.fetch_json(page_url, source)
            rows = payload.get("data") or []
            page = payload.get("pagination") or {}
            cursor = page.get("next_cursor") or ""
            has_more = bool(page.get("has_more")) and bool(cursor)
        else:
            payload = kalshi._get(page_url) or {}
            rows = payload.get("trades") or []
            cursor = payload.get("cursor") or ""
            has_more = bool(cursor) and bool(rows)
        stamps = []
        for row in rows:
            item = strip(row)
            if item is None:
                continue
            stamps.append(item["t"])
            if window_start <= item["t"] <= window_end:
                kept.append(item)
        if not rows or not has_more:
            complete = True
            break
        if stamps and min(stamps) < window_start:
            complete = True
            break
    else:
        complete = False
    kept.sort(key=lambda item: item["t"])
    return kept, complete


def _espn_dates(info: dict) -> list:
    """Scoreboard dates for one game. ESPN files the slate by Eastern date.

    A puck drop at 00:30 UTC is still the previous Eastern date. The NHL
    gameDate is that slate date when it is present. The UTC date of the
    start is the next slate, and a failure on that date must not throw
    away the Eastern board.
    """
    found = []

    def add(value):
        text = str(value or "")[:10]
        if len(text) == 10 and text[4] == "-" and text not in found:
            found.append(text)

    add(info.get("date"))
    start = str(info.get("start") or "")
    add(start[:10])
    if start:
        try:
            moment = datetime.fromisoformat(start.replace("Z", "+00:00"))
        except ValueError:
            moment = None
        if moment is not None:
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=timezone.utc)
            add(moment.astimezone(slate_due.EASTERN).date().isoformat())
    return found


def _remember_espn(log, error) -> None:
    """Keep the last ESPN failure on the log. A success clears it."""
    if not isinstance(log, dict):
        return
    if error is None:
        log["espn_error"] = None
        return
    log["espn_error"] = str(error)[:300]


def _espn_forbidden(error) -> bool:
    """True when ESPN refused the request. The VPN sees this as HTTP 403."""
    cause = getattr(error, "__cause__", None)
    if getattr(error, "code", None) == 403 or getattr(cause, "code", None) == 403:
        return True
    return "HTTP 403" in str(error or "")


def _espn_unreachable(error) -> bool:
    """True when the host did not answer. A 403 is handled on its own."""
    text = str(error or "").lower()
    return "could not reach" in text or "timed out" in text or "timeout" in text


def _espn_cooling(info: dict, now: float) -> bool:
    """True when this game, or a blocked ESPN host, is still inside the backoff."""
    if now < fetch.espn_block_until:
        return True
    raw = info.get("espn_try") if isinstance(info, dict) else None
    if raw in (None, ""):
        return False
    try:
        return now < float(raw)
    except (TypeError, ValueError):
        return False


def _arm_espn(info: dict, now: float, error) -> None:
    """Stamp the next time this game may ask. A dead host quiets every game.

    espn_try is that next time, not the moment of the failed call. HTTP 403
    waits ESPN_BLOCK_SECONDS. Anything else, including a board that does
    not name the game, waits ESPN_MISS_SECONDS.
    """
    wait = ESPN_BLOCK_SECONDS if _espn_forbidden(error) else ESPN_MISS_SECONDS
    if isinstance(info, dict):
        info["espn_try"] = now + wait
    if error is not None and (_espn_forbidden(error) or _espn_unreachable(error)):
        until = now + wait
        if until > fetch.espn_block_until:
            fetch.espn_block_until = until


def _espn_clear(info: dict) -> None:
    """ESPN answered. This game and the host may be asked again."""
    if isinstance(info, dict):
        info.pop("espn_try", None)
    fetch.espn_block_until = 0.0


# When ESPN has not returned a wall clock this long after detection, and
# the last ESPN read failed, paper scoring may use detect_time.
CLOCK_FALLBACK = 45
ESPN_ORIGIN = "https://site.api.espn.com"


def _espn_relay_target():
    """Relay base, token, and whether ESPN_RELAY_URL was set on purpose.

    ESPN_RELAY_URL wins. Otherwise POLYMARKET_RELAY_URL is the fallback,
    and that path is used only after a direct HTTP 403.
    """
    explicit = (os.environ.get("ESPN_RELAY_URL") or "").strip().rstrip("/")
    poly = (os.environ.get("POLYMARKET_RELAY_URL") or "").strip().rstrip("/")
    token = (
        (os.environ.get("ESPN_RELAY_TOKEN") or "").strip()
        or (os.environ.get("POLYMARKET_RELAY_TOKEN") or "").strip()
    )
    url = explicit or poly
    if url and token:
        return url, token, bool(explicit)
    return "", "", False


def _espn_relay_url(espn_url: str, relay: str) -> str:
    parsed = urllib.parse.urlparse(espn_url)
    path = parsed.path or "/"
    if not path.startswith("/"):
        path = "/" + path
    target = relay.rstrip("/") + "/espn" + path
    if parsed.query:
        target += "?" + parsed.query
    return target


def _espn_relay_json(url: str, relay: str, token: str):
    """GET one ESPN URL through the relay. Same timeout as the direct read."""
    target = _espn_relay_url(url, relay)
    request = urllib.request.Request(
        target,
        headers={
            "Accept": "application/json",
            "User-Agent": fetch.USER_AGENT,
            "x-ice-relay": token,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=ESPN_TIMEOUT) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"ESPN relay returned HTTP {error.code} for {target}") from error
    except (urllib.error.URLError, TimeoutError) as error:
        reason = getattr(error, "reason", error)
        raise RuntimeError(f"Could not reach ESPN relay ({target}): {reason}") from error


def _espn_get(url: str):
    """One scoreboard or summary GET. Eight seconds, and no second try.

    Direct ESPN stays the default. An explicit ESPN_RELAY_URL goes through
    the relay. A direct HTTP 403 retries `<relay>/espn/...` when a relay
    URL and token are both set. A cooling host does the same, so the
    15-minute ESPN backoff does not hide a working relay.
    """
    relay, token, explicit = _espn_relay_target()
    if explicit and relay and token:
        return _espn_relay_json(url, relay, token)
    try:
        return fetch.fetch_json(url, "ESPN", timeout=ESPN_TIMEOUT, attempts=1)
    except Exception as error:
        blocked = _espn_forbidden(error) or "cooling down" in str(error).lower()
        if blocked and relay and token:
            try:
                return _espn_relay_json(url, relay, token)
            except Exception:
                raise error
        raise


def effective_goal_time(goal, log=None, now=None):
    """Wall clock for scoring. detect_time when ESPN failed and the clock is still missing.

    The stored goal_time is left alone so the morning backfill can still
    fill the ESPN clock. Returns (unix, source) where source is
    "goal_time" or "detect_time".
    """
    if not isinstance(goal, dict):
        return None, None
    wall = goal.get("goal_time")
    if wall is not None:
        try:
            return int(wall), "goal_time"
        except (TypeError, ValueError):
            return None, None
    detect = goal.get("detect_time")
    if detect is None:
        return None, None
    try:
        detect = int(detect)
    except (TypeError, ValueError):
        return None, None
    if now is None:
        now = time.time()
    try:
        waited = float(now) >= detect + CLOCK_FALLBACK
    except (TypeError, ValueError):
        return None, None
    if not waited:
        return None, None
    if (log or {}).get("espn_error"):
        return detect, "detect_time"
    return None, None


def clocked_goal(goal, log=None, now=None):
    """A scoring view of the goal. The log row keeps goal_time empty."""
    if not isinstance(goal, dict) or goal.get("goal_time") is not None:
        return goal
    moment, source = effective_goal_time(goal, log, now)
    if source != "detect_time" or moment is None:
        return goal
    view = dict(goal)
    view["goal_time"] = moment
    view["clock_source"] = source
    return view


def stamp_clock_source(row, goal) -> None:
    """Record that a scored row used detect_time instead of the ESPN clock."""
    if not isinstance(row, dict) or not isinstance(goal, dict):
        return
    source = goal.get("clock_source")
    if source:
        row["clock_source"] = source
        row["goal_time_source"] = source


def _espn_index(dates: list[str], errors: list | None = None) -> dict:
    """Matchup to ESPN id. The first board that names a pair wins.

    `_espn_dates` puts the NHL `date` first. For NYR@PHI that is
    2026-12-16, and the UTC board on 2026-12-17 must not replace it.
    A failed fetch is recorded and the other dates are still read.
    """
    found = {}
    for day in dates:
        if not day:
            continue
        try:
            payload = _espn_get(
                "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard?dates=" + day.replace("-", ""),
            )
            for event in payload.get("events") or []:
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
        except Exception as error:
            if errors is not None:
                errors.append(error)
            # A refused or dead host will fail the next date the same way.
            if _espn_forbidden(error) or _espn_unreachable(error):
                break
            continue
    return found


def _ensure_espn(info: dict, log: dict | None = None, now: float | None = None) -> None:
    """Fill espn_id from the Eastern slate. Leave a known id alone.

    A missing id is asked at most once per backoff, not on every tick.
    """
    if not isinstance(info, dict) or info.get("espn_id"):
        return
    away = live._canon(info.get("away") or "")
    home = live._canon(info.get("home") or "")
    if not away or not home:
        return
    if now is None:
        now = time.time()
    if _espn_cooling(info, now):
        return
    errors = []
    found = _espn_index(_espn_dates(info), errors).get((away, home))
    if found:
        info["espn_id"] = found
        _espn_clear(info)
        _remember_espn(log, None)
        return
    error = errors[0] if errors else None
    _remember_espn(log, error)
    _arm_espn(info, now, error)


def _in_band(price) -> bool:
    try:
        number = float(price)
    except (TypeError, ValueError):
        return False
    return live.PRICE_FLOOR <= number <= 1.0 - live.PRICE_FLOOR


def _history_open(points, puck: int):
    """Last price at or before puck, when that print is the price at the drop.

    None when the last print is more than 30 minutes early, when a hole
    longer than 30 minutes sits in front of it, or when the only print
    is on the puck minute itself. That last shape is a history gap, not
    an opening.
    """
    chosen = None
    previous = None
    for stamp, price in sorted(points, key=lambda item: item[0]):
        if stamp > puck:
            break
        previous = chosen
        chosen = (int(stamp), float(price))
    if chosen is None:
        return None
    stamp, price = chosen
    if puck - stamp > OPEN_NEAR:
        return None
    if previous is not None and stamp - previous[0] > OPEN_NEAR:
        return None
    if previous is None and puck - stamp <= 60:
        return None
    if not _in_band(price):
        return None
    return price


def _poly_fallback_points(token: str, puck: int):
    """Polymarket v2 prices-history for the day of the drop. Not the 6-hour cache."""
    history = polymarket.fetch_price_history(token, puck - 24 * 3600, puck + 60, fidelity=1)
    points = []
    for item in history or []:
        if item.get("t") is None or item.get("p") is None:
            continue
        points.append((int(item["t"]), float(item["p"])))
    points.sort()
    return points


def _candle_close(block) -> float | None:
    """A candle close. Live markets say close_dollars, older files say close."""
    if not isinstance(block, dict):
        return None
    for name in ("close", "close_dollars", "previous", "previous_dollars"):
        raw = block.get(name)
        if raw is None:
            continue
        try:
            return float(raw)
        except (TypeError, ValueError):
            continue
    return None


def _kalshi_open_price(ticker: str, puck: int):
    """Home price at or before puck from Kalshi candles, then from trades."""
    start = puck - 6 * 3600
    end = puck + 60
    query = f"start_ts={start}&end_ts={end}&period_interval=1"
    url = f"{kalshi.BASE}/series/{kalshi.SERIES}/markets/{ticker}/candlesticks?{query}"
    payload = kalshi._get(url) or {}
    last = None
    last_stamp = None
    candles = sorted(payload.get("candlesticks") or [], key=lambda candle: candle.get("end_period_ts") or 0)
    for candle in candles:
        try:
            stamp = int(candle.get("end_period_ts"))
        except (TypeError, ValueError):
            continue
        if stamp > puck:
            break
        price = _candle_close(candle.get("price") or {})
        if price is None:
            continue
        last = price
        last_stamp = stamp
    if last_stamp is not None and puck - last_stamp <= OPEN_NEAR and _in_band(last):
        return last
    trade_url = (
        f"{kalshi.BASE}/markets/trades?ticker={urllib.parse.quote(ticker)}"
        f"&min_ts={puck - OPEN_NEAR}&max_ts={puck}&limit=1000"
    )
    trades = (kalshi._get(trade_url) or {}).get("trades") or []
    best = None
    for row in trades:
        try:
            moment = datetime.fromisoformat(str(row["created_time"]).replace("Z", "+00:00"))
            price = float(row["yes_price_dollars"])
        except (TypeError, ValueError, KeyError):
            continue
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        stamp = int(moment.timestamp())
        if stamp > puck or puck - stamp > OPEN_NEAR:
            continue
        if best is None or stamp >= best[0]:
            best = (stamp, price)
    if best is not None and _in_band(best[1]):
        return best[1]
    return None


def _due(info: dict, key: str, now: float, force: bool) -> bool:
    last = info.get(key) or 0
    try:
        waited = now - float(last)
    except (TypeError, ValueError):
        waited = OPEN_RETRY
    if not force and waited < OPEN_RETRY:
        return False
    info[key] = now
    return True


def _price_level(rows, pick):
    """Best price on one side. The CLOB book is not sorted best-first."""
    found = []
    for row in rows or []:
        raw = row.get("price") if isinstance(row, dict) else row
        try:
            found.append(float(raw))
        except (TypeError, ValueError):
            continue
    if not found:
        return None
    return pick(found)


def _fetch_book(token: str):
    """Public CLOB book for one token. A miss is None. The watcher must not stall."""
    url = f"{CLOB}/book?token_id={urllib.parse.quote(str(token))}"
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "ice-paper"},
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception:
        return None
    if not isinstance(payload, dict) or payload.get("error"):
        return None
    return payload


def _book_quote(payload) -> dict | None:
    """Best bid, best ask, and the midpoint. None when either side is missing."""
    if not isinstance(payload, dict):
        return None
    bid = _price_level(payload.get("bids"), max)
    ask = _price_level(payload.get("asks"), min)
    if bid is None or ask is None or ask < bid:
        return None
    return {
        "bid": round(bid, 4),
        "ask": round(ask, 4),
        "mid": round((bid + ask) / 2.0, 4),
        "spread": round(ask - bid, 4),
    }


def _read_book(token: str):
    return _book_quote(_fetch_book(token))


def _capture_one(info: dict, token_key: str, snap_key: str, now: float) -> None:
    token = info.get(token_key)
    if not token:
        return
    previous = info.get(snap_key) or {}
    try:
        prev_t = float(previous.get("t") or 0)
    except (TypeError, ValueError):
        prev_t = 0
    if prev_t and now - prev_t < 15:
        return
    quote = _read_book(token)
    if not quote:
        return
    info[snap_key] = {"t": int(now), "token": str(token), **quote}


def _capture_book(info: dict, puck: int, now: float) -> None:
    """Latest book inside the opening window, for the home token and the away token."""
    if puck is None or now < puck - BOOK_BEFORE or now > puck + BOOK_AFTER:
        return
    _capture_one(info, "token", "book_snap", now)
    _capture_one(info, "away_token", "away_snap", now)


def _snap_mid(snap, puck) -> float | None:
    """Midpoint of a stored book, when it was taken in the window and the spread is tight."""
    if not isinstance(snap, dict) or puck is None:
        return None
    try:
        stamp = int(snap.get("t"))
        bid = float(snap.get("bid"))
        ask = float(snap.get("ask"))
        mid = float(snap.get("mid"))
    except (TypeError, ValueError):
        return None
    if stamp < puck - BOOK_BEFORE or stamp > puck + BOOK_AFTER:
        return None
    if ask < bid or round(ask - bid, 4) > BOOK_SPREAD:
        return None
    if not _in_band(mid):
        return None
    return mid


def _snap_price(info: dict, puck: int) -> float | None:
    """Home midpoint. The away book is the complement when the home book is not usable."""
    home = _snap_mid(info.get("book_snap"), puck)
    if home is not None:
        return home
    away = _snap_mid(info.get("away_snap"), puck)
    if away is None:
        return None
    home_mid = round(1.0 - away, 4)
    if not _in_band(home_mid):
        return None
    return home_mid


def _use_open(info: dict, price, source: str) -> None:
    info["opening"] = price
    info["opening_source"] = source
    info["strength"] = live.strength_for(price)
    info.pop("opening_reason", None)


def _fill_openings(info: dict, puck: int, now: float, force: bool) -> None:
    """The 6-hour read missed. Day of history, then the live book, then Kalshi."""
    if info.get("poly_opening") is None and info.get("token"):
        if _due(info, "poly_try", now, force):
            try:
                points = _poly_fallback_points(info["token"], puck)
            except RuntimeError:
                points = []
            price = _history_open(points, puck)
            if price is not None:
                info["poly_opening"] = price
                _use_open(info, price, "polymarket")
            else:
                info["opening_reason"] = "no Polymarket price within 30 minutes of puck drop"
        if info.get("poly_opening") is None:
            mid = _snap_price(info, puck)
            if mid is not None:
                info["poly_opening"] = mid
                _use_open(info, mid, BOOK_SOURCE)
    if info.get("kalshi_opening") is None and info.get("ticker") and _due(info, "kalshi_try", now, force):
        try:
            price = _kalshi_open_price(info["ticker"], puck)
        except RuntimeError:
            price = None
        if price is not None:
            info["kalshi_opening"] = price
            info.pop("kalshi_reason", None)
        else:
            info["kalshi_reason"] = "no Kalshi candle or trade at or before puck drop"
    if info.get("strength") is None and _in_band(info.get("kalshi_opening")):
        _use_open(info, float(info["kalshi_opening"]), "kalshi")


def _book(log: dict, game: dict, now: float | None = None, force: bool = False) -> dict:
    """The market handles for one game. Fetched once, then reused.

    The opening is the Polymarket price at puck drop. A history print
    within 30 minutes, with no hole longer than that in front of it,
    wins. When history is empty or gappy, the live book midpoint is
    used if it was taken in the ten minutes before the drop (or the
    minute after) and the spread is 3 cents or less. Kalshi's price
    at the drop is next. A goal needs the strength before it is scored.
    """
    if now is None:
        now = time.time()
    key = str(game["id"])
    saved = log["games"].get(key)
    if (
        not force
        and saved
        and saved.get("strength") is not None
        and saved.get("kalshi_opening") is not None
        and (saved.get("poly_opening") is not None or saved.get("openings_checked"))
    ):
        if not saved.get("espn_id"):
            _ensure_espn(saved, log, now)
            log["games"][key] = saved
        return saved
    info = saved or {
        "game_id": game["id"],
        "away": game["awayTeam"]["abbrev"],
        "home": game["homeTeam"]["abbrev"],
        "date": game.get("gameDate") or (game.get("startTimeUTC") or "")[:10],
        "start": game.get("startTimeUTC"),
    }
    if not info.get("token"):
        event = paper._poly_event(game)
        market = polymarket.moneyline(event) if event else None
        if market:
            home_name = game["homeTeam"]["commonName"]["default"]
            away_name = game["awayTeam"]["commonName"]["default"]
            token = download.home_token(market, home_name, away_name)
            tokens = polymarket.parse_json_list(market.get("clobTokenIds"))
            away_token = None
            for item in tokens:
                if str(item) != str(token):
                    away_token = str(item)
                    break
            info["token"] = token
            info["away_token"] = away_token
            info["condition"] = market.get("conditionId")
            info["fee_rate"] = lines._fee_rate(market)
            schedule = market.get("feeSchedule") or {}
            if isinstance(schedule, str):
                try:
                    schedule = json.loads(schedule)
                except ValueError:
                    schedule = {}
            info["taker_only"] = bool(schedule.get("takerOnly")) if market.get("feesEnabled") else False
    puck = start_of(game)
    if info.get("token") and info.get("poly_opening") is None and puck:
        _capture_book(info, puck, now)
        points = paper._poly_points(info["token"], puck - 6 * 3600, puck + 60)
        price = _history_open(points, puck)
        if price is not None:
            info["poly_opening"] = price
            _use_open(info, price, "polymarket")
    if not info.get("ticker"):
        info["ticker"] = kalshi.ticker(info["date"], info["away"], info["home"], info["home"])
    if puck and (info.get("poly_opening") is None or info.get("kalshi_opening") is None or info.get("strength") is None):
        _fill_openings(info, puck, now, force)
    _ensure_espn(info, log, now)
    log["games"][key] = info
    return info


def audit_openings(log: dict, games: list, now: float) -> None:
    """One minute after puck drop, both books must have an opening price.

    The fallback has already run. A book that is still empty posts one
    error, so the miss is known then and not at the first goal.
    """
    checked = log.setdefault("openings_checked", {})
    for game in games:
        key = str(game.get("id"))
        if checked.get(key):
            continue
        puck = start_of(game)
        if puck is None or now < puck + 60:
            continue
        if (game.get("gameState") or "") in FINAL_STATES:
            checked[key] = True
            continue
        info = _book(log, game, now, force=True)
        info["openings_checked"] = True
        checked[key] = True
        label = f"{info.get('away')}@{info.get('home')}"
        try:
            import webhook
        except Exception:
            return
        if info.get("poly_opening") is None:
            webhook.error(
                "opening",
                info.get("opening_reason") or "no Polymarket price within 30 minutes of puck drop",
                game=label,
                book="polymarket",
            )
        if info.get("kalshi_opening") is None:
            webhook.error(
                "opening",
                info.get("kalshi_reason") or "no Kalshi candle or trade at or before puck drop",
                game=label,
                book="kalshi",
            )


def _model_for(info: dict, goal: dict):
    strength = info.get("strength")
    if strength is None:
        return None
    if goal.get("home_score") is None or goal.get("away_score") is None:
        return None
    elapsed = clock_seconds(goal.get("clock") or "")
    if elapsed is None:
        return None
    minutes = live.minutes_left(int(goal["period"]), elapsed, "REG")
    if minutes is None:
        return None
    return live._state_probability(
        strength,
        int(goal["home_score"]),
        int(goal["away_score"]),
        minutes,
        goal.get("situation"),
        "reg",
    )


def _attach_clocks(log: dict, info: dict) -> None:
    ours = [goal for goal in log["goals"] if str(goal["game_id"]) == str(info["game_id"])]
    changed = set()
    need = [
        goal for goal in ours
        if goal.get("goal_time") is None
        and goal.get("home_score") is not None
        and goal.get("away_score") is not None
        and goal.get("period") is not None
    ]
    if need and info.get("espn_id"):
        now = time.time()
        if _espn_cooling(info, now):
            payload = {}
        else:
            try:
                payload = _espn_get(
                    "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/summary?event=" + str(info["espn_id"]),
                )
            except Exception as error:
                _remember_espn(log, error)
                _arm_espn(info, now, error)
                payload = {}
            else:
                _espn_clear(info)
                _remember_espn(log, None)
        plays = payload.get("plays") or []
        for goal in need:
            wall = match_wallclock(
                plays, int(goal["period"]), goal.get("clock") or "", goal["home_score"], goal["away_score"]
            )
            if remember_wallclock(goal, wall):
                changed.add(id(goal))
    for alert in log["alerts"]:
        for goal in log["goals"]:
            if goal.get("alert_id") != alert["id"] or goal.get("delay_seconds") is None:
                continue
            if alert.get("delay_seconds") is None or id(goal) in changed:
                alert["delay_seconds"] = goal["delay_seconds"]
                alert["goal_at"] = goal.get("goal_at")


def _queue(log: dict, game: dict, goal: dict, detect: float) -> dict:
    record = {
        "game_id": game["id"],
        "event_id": goal["event_id"],
        "away": game["awayTeam"]["abbrev"],
        "home": game["homeTeam"]["abbrev"],
        "date": game.get("gameDate") or (game.get("startTimeUTC") or "")[:10],
        "detect_time": int(detect),
        "detect_at": iso(detect),
        "goal_time": None,
        "goal_at": None,
        "delay_seconds": None,
        "period": goal.get("period"),
        "period_type": goal.get("period_type") or "",
        "clock": goal.get("clock") or "",
        "situation": goal.get("situation"),
        "home_score": goal.get("home_score"),
        "away_score": goal.get("away_score"),
        "team": goal.get("team"),
        "alert_id": None,
        "skip": None,
    }
    if not regulation(goal):
        record["skip"] = "not regulation"
    elif goal.get("home_score") is None or goal.get("away_score") is None:
        record["skip"] = "no score on the play"
    elif has_alert(log["alerts"], game["id"]):
        record["skip"] = "one alert per game"
    return record


def _ready(goal: dict, now: float) -> bool:
    return now >= action_time(goal["detect_time"]) + SIZE_WINDOW


def _kalshi_fill(info: dict, action: int, multiplier: float):
    ticker = info.get("ticker")
    if not ticker:
        return None
    try:
        trades, _complete = _trades(
            f"{kalshi.BASE}/markets/trades?ticker={ticker}&limit=1000",
            "Kalshi",
            action,
            action + SIZE_WINDOW,
            _strip_kalshi,
        )
    except RuntimeError:
        return None
    home = first_buy(trades, "home", action, FILL_WAIT)
    away = first_buy(trades, "away", action, FILL_WAIT)
    fill = home or away
    if fill is None:
        return None
    return {
        "price": round(fill["p"], 4),
        "side": fill["token"],
        "at": iso(fill["t"]),
        "fee": round(kalshi.taker_fee_on_stake(fill["p"], multiplier), 4),
    }


def _open_alert(log: dict, goal: dict, info: dict, model: float, fill: dict, multiplier: float) -> dict:
    side = fill["side"]
    price = fill["price"]
    fair = model if side == "home" else 1.0 - model
    fee = strategies._poly_fee(price, float(info.get("fee_rate") or 0.0))
    alert = {
        "id": f"{goal['game_id']}:{goal['event_id']}",
        "game_id": goal["game_id"],
        "away": goal["away"],
        "home": goal["home"],
        "date": goal["date"],
        "goal_at": goal.get("goal_at"),
        "detect_at": goal.get("detect_at"),
        "delay_seconds": goal.get("delay_seconds"),
        "action_at": iso(action_time(goal["detect_time"])),
        "fill_at": iso(fill["fill_time"]),
        "side": side,
        "price": round(price, 4),
        "fair": round(fair, 4),
        "gap": round(fill["gap"], 4),
        "dollars": round(fill["dollars"], 2),
        "stake": STAKE,
        "fee": round(fee, 4),
        "status": "open",
        "won": None,
        "profit": None,
        "home_goals": None,
        "away_goals": None,
        "kalshi": _kalshi_fill(info, int(action_time(goal["detect_time"])), multiplier),
        "delivery": "log",
    }
    deliver(alert)
    return alert


def _stamp_goal(log: dict, goal: dict) -> None:
    """Copy skip and alert_id onto the goals row. Pending is a separate copy after a reload."""
    for row in log.get("goals") or []:
        if row.get("game_id") != goal.get("game_id"):
            continue
        if str(row.get("event_id")) != str(goal.get("event_id")):
            continue
        if goal.get("skip") is not None:
            row["skip"] = goal.get("skip")
        if goal.get("alert_id") is not None:
            row["alert_id"] = goal.get("alert_id")
        return


def _lingering(log: dict, game: dict, now: float) -> bool:
    """True for a few minutes after a watched game leaves LIVE or CRIT."""
    key = str(game.get("id"))
    if key not in (log.get("joined") or {}):
        return False
    left = log.setdefault("left_live", {})
    seen = log.setdefault("saw_live", {})
    state = game.get("gameState") or ""
    if state in LIVE_STATES:
        seen[key] = True
        left.pop(key, None)
        return False
    if not seen.get(key):
        return False
    if key not in left:
        left[key] = now
    try:
        return now - float(left[key]) <= LINGER_SECONDS
    except (TypeError, ValueError):
        return False


def finalize(log: dict, now: float, multiplier: float) -> int:
    """Turn a goal whose size window has closed into an alert, or a skip."""
    opened = 0
    still = []
    for goal in log["pending"]:
        if not _ready(goal, now):
            still.append(goal)
            continue
        if withheld(goal):
            continue
        info = log["games"].get(str(goal["game_id"])) or {}
        same_game = [item for item in log["goals"] if item["game_id"] == goal["game_id"]]
        if goal.get("skip"):
            _stamp_goal(log, goal)
            continue
        if other_goal_in_window(goal, same_game):
            goal["skip"] = "another goal within 2 minutes"
            _stamp_goal(log, goal)
            continue
        if has_alert(log["alerts"], goal["game_id"]):
            goal["skip"] = "one alert per game"
            _stamp_goal(log, goal)
            continue
        model = _model_for(info, goal)
        if model is None:
            goal["skip"] = "no opening price" if info.get("strength") is None else "no clock"
            _stamp_goal(log, goal)
            continue
        if not info.get("condition") or not info.get("token"):
            goal["skip"] = "no Polymarket moneyline"
            _stamp_goal(log, goal)
            continue
        import stopped
        if not stopped.opens("goal alert"):
            goal["skip"] = "stopped"
            _stamp_goal(log, goal)
            continue
        action = int(action_time(goal["detect_time"]))
        try:
            trades, complete = _trades(
                f"https://data-api.polymarket.com/v2/trades?condition={info['condition']}&limit=1000",
                "Polymarket",
                action,
                action + SIZE_WINDOW,
                lambda row: _strip_poly(row, info["token"], info.get("away_token") or ""),
            )
        except RuntimeError:
            still.append(goal)
            continue
        if not complete:
            goal["skip"] = "trade list incomplete"
            _stamp_goal(log, goal)
            continue
        fill = fill_alert(trades, model, action)
        if fill is None:
            goal["skip"] = "no fill at the ask"
            _stamp_goal(log, goal)
            continue
        alert = _open_alert(log, goal, info, model, fill, multiplier)
        log["alerts"].append(alert)
        goal["alert_id"] = alert["id"]
        _stamp_goal(log, goal)
        opened += 1
    log["pending"] = still
    return opened


def _board_score(game, payload):
    """Home and away goals on the slate, or on the play-by-play if the slate has none."""
    home = _score((game or {}).get("homeTeam"))
    away = _score((game or {}).get("awayTeam"))
    if home is None:
        home = _score((payload or {}).get("homeTeam"))
    if away is None:
        away = _score((payload or {}).get("awayTeam"))
    return home, away


def _score_pair(goal):
    try:
        return int(goal.get("home_score")), int(goal.get("away_score"))
    except (TypeError, ValueError):
        return None


def _same_score(goal, play) -> bool:
    """The goal event still shows the score we stored."""
    pair = _score_pair(goal)
    if pair is None or not play:
        return False
    try:
        return int(play.get("home_score")) == pair[0] and int(play.get("away_score")) == pair[1]
    except (TypeError, ValueError):
        return False


def _score_fell(goal, home, away) -> bool:
    """True when the board is lower than the score on this goal."""
    pair = _score_pair(goal)
    if pair is None:
        return False
    if home is not None and int(home) < pair[0]:
        return True
    if away is not None and int(away) < pair[1]:
        return True
    return False


def _by_event(goals) -> dict:
    found = {}
    for goal in goals or []:
        if goal.get("event_id") is None:
            continue
        found[str(goal["event_id"])] = goal
    return found


def _same_event(row, goal) -> bool:
    """A paper or bot row written for this NHL event. Game id plus event id."""
    game_id, event_id = _paper_event(row.get("id") or row.get("paper_id"))
    if game_id is None and row.get("game_id") is not None:
        game_id = str(row.get("game_id"))
    if event_id is None and row.get("event_id") is not None and str(row.get("event_id")).isdigit():
        event_id = str(row.get("event_id"))
    return str(game_id or "") == str(goal.get("game_id")) and str(event_id or "") == str(goal.get("event_id"))


def _void_row(row, when: str) -> bool:
    """Mark one paper row void. Prices, fair, and detect time stay."""
    if not isinstance(row, dict) or row.get("status") == "void":
        return False
    row["status"] = "void"
    row["voided_at"] = when
    row["won"] = None
    row["profit"] = None
    return True


def _void_bot(goal, when: str) -> None:
    """Paper and dry-run rows for this goal are not graded.

    An open live order is cancelled. A fill that already matched stays
    open so settlement can grade the shares. A settled fill is left alone.
    """
    try:
        import bot.hook as bot_hook
        import bot.logbook as logbook
    except Exception:
        return
    saved = logbook.load()
    changed = False
    try:
        if bot_hook.cancel_open_for_goal(saved, goal, when):
            changed = True
    except Exception as failure:
        print(f"order cancel failed: {failure.__class__.__name__}", flush=True)
    for entry in saved.get("entries") or []:
        if not _same_event(entry, goal):
            continue
        if entry.get("kind") == "live" or entry.get("kind") == "fill":
            continue
        if _void_row(entry, when):
            changed = True
    if changed:
        logbook.save(saved)


def _void_bets(log, goal, when: str) -> None:
    """Paper rows from this goal, then the bot rows that followed them."""
    for bucket in ("alerts", "edges"):
        for row in log.get(bucket) or []:
            if _same_event(row, goal):
                _void_row(row, when)
    pending = []
    for row in log.get("pending") or []:
        if _same_event(row, goal):
            continue
        pending.append(row)
    log["pending"] = pending
    _void_bot(goal, when)


def confirm_ready(log, game, payload, goals, now: float) -> list:
    """Goals whose second sheet still has the event and the same score.

    Anything else is dropped and never queued. The wait is a few seconds.
    """
    home, away = _board_score(game, payload)
    plays = _by_event(goals)
    ready = []
    still = []
    for record in log.get("confirming") or []:
        if str(record.get("game_id")) != str(game.get("id")):
            still.append(record)
            continue
        try:
            due = float(record.get("confirm_after") or 0)
        except (TypeError, ValueError):
            due = 0
        if now < due:
            still.append(record)
            continue
        play = plays.get(str(record.get("event_id")))
        if play is None or not _same_score(record, play) or _score_fell(record, home, away):
            continue
        record.pop("confirm_after", None)
        log.setdefault("goals", []).append(record)
        ready.append(record)
    log["confirming"] = still
    return ready


def retract_missing(log, game, payload, goals, now: float) -> list:
    """Recorded goals whose event left the sheet, or whose score fell.

    An empty play list is a feed miss, not a retraction. The goal stays
    in the log with status retracted. Paper and dry-run bets from it are void.
    """
    if not (payload or {}).get("plays"):
        return []
    home, away = _board_score(game, payload)
    plays = _by_event(goals)
    when = iso(now)
    pulled = []
    for goal in log.get("goals") or []:
        if str(goal.get("game_id")) != str(game.get("id")) or retracted(goal):
            continue
        if goal.get("event_id") is None:
            continue
        play = plays.get(str(goal.get("event_id")))
        gone = play is None
        if not gone and not _score_fell(goal, home, away) and not _lower_play(goal, play):
            continue
        goal["status"] = "retracted"
        goal["retracted_at"] = when
        if gone:
            goal["retract_reason"] = "event left the play-by-play"
        else:
            goal["retract_reason"] = "score went back down"
        _void_bets(log, goal, when)
        pulled.append(goal)
    for goal in pulled:
        try:
            import webhook
            webhook.goal_retracted(goal)
        except Exception:
            pass
    return pulled


def _lower_play(goal, play) -> bool:
    """The event is still listed, but its own score is lower than the one we stored."""
    if not play or _score_pair(goal) is None:
        return False
    try:
        home = int(play.get("home_score"))
        away = int(play.get("away_score"))
    except (TypeError, ValueError):
        return False
    recorded_home, recorded_away = _score_pair(goal)
    return home < recorded_home or away < recorded_away


def watch_game(log: dict, game: dict, now: float, payload=None) -> None:
    """One live game. The first play-by-play only marks the goals already there.

    A new goal waits for the next sheet. It is queued only when that sheet
    still has the event and the same score. A goal already queued is
    retracted when the event disappears or the score goes back down.

    `payload` is a play-by-play already fetched. None means fetch it here.
    """
    key = str(game["id"])
    if payload is None:
        try:
            payload = nhl.fetch_play_by_play(game["id"])
        except RuntimeError:
            try:
                import webhook
                webhook.note_feed(log, game, False, now)
            except Exception:
                pass
            return
    try:
        import webhook
        webhook.note_feed(log, game, True, now)
    except Exception:
        pass
    goals = nhl_goals(payload)
    retract_missing(log, game, payload, goals, now)
    fresh, seen, _joined = fresh_goals(log["seen"].get(key) or [], goals, key in log["joined"])
    log["seen"][key] = seen
    if key not in log["joined"]:
        log["joined"][key] = iso(now)
        return
    promoted = confirm_ready(log, game, payload, goals, now)
    info = _book(log, game, now)
    for goal in fresh:
        record = _queue(log, game, goal, now)
        record["confirm_after"] = now + CONFIRM_SECONDS
        log.setdefault("confirming", []).append(record)
    _attach_clocks(log, info)
    for record in promoted:
        if mark_restart(record):
            continue
        try:
            import webhook
            webhook.remember_before(log, record)
        except Exception:
            pass
        if record.get("skip") is None and not retracted(record):
            log["pending"].append(record)


def _score(team: dict | None):
    value = (team or {}).get("score")
    if isinstance(value, dict):
        value = value.get("default")
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def note_final(seen: dict, game: dict) -> bool:
    """True the first time a game this run already saw reaches FINAL or OFF."""
    key = game.get("id")
    state = game.get("gameState") or ""
    previous = seen.get(key)
    seen[key] = state
    if previous is None:
        return False
    return previous not in FINAL_STATES and state in FINAL_STATES


def mark_finished() -> None:
    """The puck-line job should run after this window. A no-op watch does not."""
    if os.path.exists(FINAL_FLAG):
        return
    with open(FINAL_FLAG, "w", encoding="utf-8") as handle:
        handle.write("1\n")


def settle(log: dict, games: list) -> int:
    by_id = {game["id"]: game for game in games}
    graded = 0
    for alert in log["alerts"]:
        if alert.get("status") in ("settled", "void"):
            continue
        game = by_id.get(alert["game_id"])
        if not game or game.get("gameState") not in FINAL_STATES:
            continue
        home = _score(game.get("homeTeam"))
        away = _score(game.get("awayTeam"))
        if home is None or away is None:
            continue
        won = home > away if alert["side"] == "home" else away > home
        alert["won"] = bool(won)
        alert["home_goals"] = home
        alert["away_goals"] = away
        alert["profit"] = round(evaluate._bet_profit(alert["price"], won) - alert["fee"], 4)
        alert["status"] = "settled"
        graded += 1
    return graded


def _fee_multiplier() -> float:
    fees = lines._series_fee("KXNHLGAME")
    if (fees.get("fee_type") or "").startswith("quadratic"):
        return float(fees.get("fee_multiplier") or 1.0)
    return 1.0


def _note(games: list, new_goals: int, opened: int) -> str:
    live_games = [game for game in games if game.get("gameState") in LIVE_STATES]
    names = ", ".join(
        f"{game['awayTeam']['abbrev']} at {game['homeTeam']['abbrev']}" for game in games[:8]
    )
    if not games:
        return "No regular-season game is live or starting in this window."
    if not live_games and new_goals == 0 and opened == 0:
        return f"No game was live. Watched the slate ({names}). No goal, so no detection delay."
    if new_goals == 0:
        return f"Watched {names}. No new goal in this pass."
    return f"Watched {names}. New goals: {new_goals}. Alerts opened: {opened}."


def _to_poll(games: list, log: dict, now: float) -> list:
    """Play-by-play still worth a fetch.

    `_lingering` runs first. That call is what records a live game in
    `saw_live`. A game that then flips to FINAL or OFF stays on the sheet
    for LINGER_SECONDS, long enough for an overtime or last-minute goal.
    """
    return [
        game for game in games
        if _lingering(log, game, now) or game.get("gameState") in LIVE_STATES
    ]


def _still_needed(games: list, log: dict, now: float, started: float, budget: float) -> bool:
    """Stay up while a game is live, already started, or due within twenty minutes.

    A game that just left live stays up through the grace window, so the
    last pass still has a sheet for a late goal. A fill that is still open
    keeps the job up too. A puck drop that is further out does not. When
    the budget runs out with a game still on, the chain starts the next
    window. `started` and `budget` belong to that chain clock.
    """
    del started, budget
    if log["pending"] or log.get("edge_waiting"):
        for game in games:
            _lingering(log, game, now)
        return True
    needed = False
    for game in games:
        if _lingering(log, game, now):
            needed = True
            continue
        if (game.get("gameState") or "") in FINAL_STATES:
            continue
        if in_window(game, now):
            needed = True
    return needed


def _pause(games: list, log: dict, now: float | None = None) -> int:
    """Once a minute before the games, and every few seconds once one has started.

    A game inside the post-live grace window stays on the fast loop.
    """
    if now is None:
        now = time.time()
    fast = bool(log.get("edge_waiting") or log["pending"])
    for game in games:
        # `_lingering` first so a LIVE or CRIT game writes saw_live.
        if _lingering(log, game, now) or game.get("gameState") in LIVE_STATES:
            fast = True
    if fast:
        return FAST_SECONDS
    for game in games:
        if (game.get("gameState") or "") in FINAL_STATES:
            continue
        start = start_of(game)
        if start is not None and start <= now:
            return FAST_SECONDS
    return 60


def _prefetch_pbp(games: list) -> dict:
    """Play-by-play for every live game at once. A miss stays None."""
    from concurrent.futures import ThreadPoolExecutor

    def fetch_one(game):
        try:
            return game["id"], nhl.fetch_play_by_play(game["id"])
        except RuntimeError:
            return game["id"], None

    found = {}
    with ThreadPoolExecutor(max_workers=min(8, len(games))) as pool:
        for game_id, payload in pool.map(fetch_one, games):
            found[game_id] = payload
    return found


def _chain(started: float, budget: float, once: bool, chain: int, games: list, log: dict) -> None:
    if os.path.exists(CHAIN_FLAG):
        os.remove(CHAIN_FLAG)
    if once or budget <= 0 or chain >= MAX_CHAIN:
        return
    if time.time() - started + 30 < budget:
        return
    now = time.time()
    still = [
        game for game in games
        if _lingering(log, game, now)
        or (game.get("gameState") not in FINAL_STATES and in_window(game, now))
    ]
    if not still and not log["pending"]:
        return
    with open(CHAIN_FLAG, "w", encoding="utf-8") as handle:
        handle.write(str(chain + 1))


def run() -> dict:
    """Poll the slate once, or through the window when a budget is set."""
    log = load_log()
    seed_seen(log, _bot_book())
    drop_restart_pending(log)
    once = os.environ.get("ALERT_ONCE", "") in ("1", "true", "True")
    budget = 0.0 if once else float(os.environ.get("ALERT_BUDGET_SECONDS", BUDGET_SECONDS))
    chain = int(os.environ.get("ALERT_CHAIN", "0") or 0)
    runner = os.environ.get("ALERT_RUNNER", "local")
    started = time.time()
    before = len(log["goals"])
    opened = 0
    settled_now = 0
    watched = []
    multiplier = _fee_multiplier()
    announced = False
    heavy_at = 0.0
    crashed = False
    seen_states = {}
    if os.path.exists(FINAL_FLAG):
        os.remove(FINAL_FLAG)
    fetch.FAST_ESPN = True
    try:
        while True:
            now = time.time()
            try:
                games = load_slate(datetime.now(timezone.utc))
            except RuntimeError as error:
                if once:
                    watched = []
                    log["runs"].append({
                        "at": iso(now),
                        "runner": runner,
                        "mode": "once",
                        "games": [],
                        "goals_seen": 0,
                        "opened": 0,
                        "settled_now": 0,
                        "note": f"The schedule did not answer. {error}",
                    })
                    save_log(log)
                    return log
                time.sleep(30)
                if time.time() - started >= budget:
                    break
                continue
            for game in games:
                if note_final(seen_states, game):
                    mark_finished()
            watched = [game for game in games if in_window(game, now)]
            if not announced:
                print(_note(watched, 0, 0), flush=True)
                announced = True
            live_games = _to_poll(watched, log, now)
            payloads = _prefetch_pbp(live_games) if len(live_games) > 1 else {}
            polling = {game.get("id") for game in live_games}
            # Promote confirming goals before the ESPN scoreboard. A missing
            # id is not on this path's critical section; the lookup backs off
            # on its own, and it must not sit in front of watch_game.
            for game in watched:
                if game.get("id") in polling:
                    fetched = payloads.get(game["id"])
                    if fetched is not None:
                        watch_game(log, game, now, fetched)
                    else:
                        watch_game(log, game, now)
                if game.get("gameState") in LIVE_STATES or game.get("gameState") not in FINAL_STATES:
                    info = _book(log, game, now)
                    try:
                        import webhook
                        webhook.note_market(log, game, info)
                    except Exception:
                        pass
            opened += finalize(log, now, multiplier)
            run_heavy = now - heavy_at >= HEAVY_SECONDS
            if run_heavy:
                heavy_at = now
                try:
                    import paper_edges
                    paper_edges.advance(log, games, now, multiplier)
                    if paper_edges.settle(log, games):
                        mark_finished()
                except Exception as error:
                    # A failure here must not stop the goal alert.
                    log["edge_error"] = str(error)[:300]
                    _report_error("edge_error", error)
                try:
                    import paper_periods
                    paper_periods.advance(log, games, now)
                    if paper_periods.settle(log, games):
                        mark_finished()
                except Exception as error:
                    # A failure here must not stop the goal alert.
                    log["period_error"] = str(error)[:300]
                    _report_error("period_error", error)
                try:
                    import paper_wave8
                    paper_wave8.advance(log, games, now)
                    if paper_wave8.settle(log, games):
                        mark_finished()
                except Exception as error:
                    # A failure here must not stop the goal alert.
                    log["wave8_error"] = str(error)[:300]
                    _report_error("wave8_error", error)
                try:
                    import paper_wave10
                    paper_wave10.advance(log, games, now)
                    if paper_wave10.settle(log, games):
                        mark_finished()
                except Exception as error:
                    # A failure here must not stop the goal alert.
                    log["wave10_error"] = str(error)[:300]
                    _report_error("wave10_error", error)
                try:
                    import paper_lines
                    paper_lines.advance(log, games, now)
                    if paper_lines.settle(log, games):
                        mark_finished()
                except Exception as error:
                    # A failure here must not stop the goal alert.
                    log["line_error"] = str(error)[:300]
                    _report_error("line_error", error)
                try:
                    import paper_clv
                    paper_clv.stamp(log, now)
                except Exception as error:
                    # A missing later price must not stop the goal alert.
                    log["clv_error"] = str(error)[:300]
                    _report_error("clv_error", error)
                try:
                    import paper_collect
                    paper_collect.advance_intermission(log, games, now)
                    if paper_collect.settle_intermission(log, games):
                        mark_finished()
                    paper_collect.advance_power(log, games, now)
                    if paper_collect.settle_power(log, games):
                        mark_finished()
                    paper_collect.travel_from_watcher(games, now, log)
                except Exception as error:
                    # A failure here must not stop the goal alert.
                    log["collect_error"] = str(error)[:300]
                    _report_error("collect_error", error)
            try:
                import paper_fast
                paper_fast.advance(log, games, now)
            except Exception as error:
                # A failure here must not stop the goal alert.
                log["fast_error"] = str(error)[:300]
                _report_error("fast_error", error)
            graded = settle(log, games)
            settled_now += graded
            if graded:
                mark_finished()
            try:
                import webhook
                webhook.tick(log, watched, now)
            except Exception as error:
                print(f"webhook tick failed: {error.__class__.__name__}", flush=True)
            try:
                audit_openings(log, watched, now)
            except Exception as error:
                log["opening_error"] = str(error)[:300]
                _report_error("opening_error", error)
            save_log(log)
            if once or budget <= 0 or time.time() - started >= budget:
                break
            if not _still_needed(watched, log, now, started, budget):
                break
            time.sleep(_pause(watched, log))
    except Exception as error:
        crashed = True
        _report_error("watcher", error)
        raise
    finally:
        fetch.FAST_ESPN = False
        if crashed:
            try:
                import webhook
                webhook.watcher_stop("crash", watched)
                webhook.flush()
            except Exception as error:
                print(f"webhook stop failed: {error.__class__.__name__}", flush=True)
    new_goals = len(log["goals"]) - before
    log["runs"].append({
        "at": iso(time.time()),
        "runner": runner,
        "mode": "once" if once else "window",
        "chain": chain,
        "games": [
            {
                "id": game["id"],
                "away": game["awayTeam"]["abbrev"],
                "home": game["homeTeam"]["abbrev"],
                "state": game.get("gameState"),
                "start": game.get("startTimeUTC"),
            }
            for game in watched
        ],
        "goals_seen": new_goals,
        "opened": opened,
        "settled_now": settled_now,
        "note": _note(watched, new_goals, opened),
    })
    save_log(log)
    _chain(started, budget, once, chain, watched, log)
    try:
        import webhook
        reason = "chaining next run" if os.path.exists(CHAIN_FLAG) else "window end"
        webhook.watcher_stop(reason, watched)
        webhook.flush()
    except Exception as error:
        print(f"webhook stop failed: {error.__class__.__name__}", flush=True)
    print(log["runs"][-1]["note"])
    summary = log["summary"]
    delay = summary.get("avg_detection_delay")
    delay_text = "no goal yet" if delay is None else f"{delay} seconds"
    print(
        f"alerts {summary['alerts']}, settled {summary['settled']}, "
        f"goals seen {summary['goals_seen']}, detection delay {delay_text}"
    )
    try:
        import paper_edges
        paper_edges.report(log)
    except Exception as error:
        print(f"Paper strategies did not report. {error}")
    try:
        import paper_periods
        paper_periods.report(log)
    except Exception as error:
        print(f"Period strategies did not report. {error}")
    try:
        import paper_wave8
        paper_wave8.report(log)
    except Exception as error:
        print(f"Wave 8 strategies did not report. {error}")
    try:
        import paper_wave10
        paper_wave10.report(log)
    except Exception as error:
        print(f"Wave 10 strategies did not report. {error}")
    try:
        import paper_fast
        paper_fast.report(log)
    except Exception as error:
        print(f"Fast goal did not report. {error}")
    try:
        import paper_lines
        paper_lines.report(log)
    except Exception as error:
        print(f"Line strategies did not report. {error}")
    try:
        import paper_clv
        paper_clv.report(log)
    except Exception as error:
        print(f"Closing line did not report. {error}")
    try:
        import paper_collect
        paper_collect.report(log)
    except Exception as error:
        print(f"Intermission and travel paper did not report. {error}")
    return log


if __name__ == "__main__":
    run()
