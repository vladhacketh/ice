"""Called by the watcher when a paper bet is ready. Failures stay in here."""

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import bot.intent as intent
import bot.logbook as logbook
import bot.risk as risk
import bot.run as run

# Rows with no id, and the pregame file, are not in the watcher's bet event.
# Anything older than this was already on the log before the bot started.
REST_WINDOW = 6 * 3600

PREGAME = (
    "intermission",
    "power_play",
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
)


def on_paper_bet(alert_log, row, strategy=None, now=None, config=None, venue=None):
    """One new paper bet. The row itself is not changed."""
    if strategy and not row.get("strategy"):
        row = dict(row)
        row["strategy"] = strategy
    return run.handle(alert_log, row, config=config, now=now, venue=venue)


def settle_open(alert_log, now=None) -> None:
    """Copy a graded paper result onto the bot's open order.

    The paper profit is for a $1 stake. The bot scales it to the stake it reserved.
    """
    if isinstance(now, datetime):
        moment = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    else:
        moment = datetime.now(timezone.utc)
    moment = moment.astimezone(timezone.utc)
    day = moment.strftime("%Y-%m-%d")
    stamp = moment.strftime("%Y-%m-%dT%H:%M:%SZ")
    saved = logbook.load()
    rows = {}
    for row in (alert_log or {}).get("edges") or []:
        rows[intent.paper_key(row)] = row
    for row in (alert_log or {}).get("alerts") or []:
        copied = dict(row)
        copied.setdefault("strategy", "goal alert")
        rows[intent.paper_key(copied)] = copied
    for row in _pregame():
        rows[intent.paper_key(row)] = row
    changed = False
    for entry in list(saved.get("entries") or []):
        if entry.get("status") != "open" or entry.get("kind") not in ("dry-run", "live"):
            continue
        row = rows.get(entry.get("paper_id"))
        if not row or row.get("status") != "settled" or row.get("profit") is None:
            continue
        profit = round(float(row["profit"]) * float(entry.get("stake") or 0), 2)
        risk.note_fill(saved, entry["paper_id"], profit, day, stamp)
        changed = True
    if changed:
        logbook.save(saved)


def on_unmarked(alert_log, now=None) -> None:
    """Pregame rows and paper bets that have no id.

    The first pass remembers old rows and does not order them. A row from
    the last six hours is still ordered, including on that first pass.
    """
    settle_open(alert_log, now)
    moment = now if isinstance(now, (int, float)) else time.time()
    rows = _idless(alert_log) + _pregame()
    saved = logbook.load()
    if not saved.get("rest_seeded"):
        for row in rows:
            age = _age(row, moment)
            if age is None or age > REST_WINDOW:
                logbook.mark(saved, intent.paper_key(row))
        saved["rest_seeded"] = True
        logbook.save(saved)
    for row in rows:
        age = _age(row, moment)
        if age is None or age > REST_WINDOW:
            continue
        on_paper_bet(alert_log, row)


def _idless(alert_log) -> list:
    rows = []
    for row in (alert_log or {}).get("edges") or []:
        if row.get("bet") and not row.get("replay") and not row.get("id"):
            rows.append(row)
    return rows


def _pregame() -> list:
    alert = os.environ.get("ALERT_LOG") or ""
    if not alert:
        return []
    path = Path(alert).resolve().parent / "log.json"
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows = []
    for name in PREGAME:
        for row in data.get(name) or []:
            if isinstance(row, dict) and row.get("bet") and not row.get("replay"):
                rows.append(row)
    return rows


def _age(row: dict, now: float):
    when = row.get("action")
    if isinstance(when, (int, float)):
        return float(now) - float(when)
    text = row.get("action_at") or ""
    if not text:
        return None
    try:
        return float(now) - datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None
