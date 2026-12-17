"""One paper bet comes in. The bot logs what it would do, or sends the order.

Dry-run logs the exact order and the public book, and does not call the venue.
Every paper strategy is logged. The allowlist is checked only for a live order.
"""

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import bot.books as books
import bot.gate as gate
import bot.intent as intent
import bot.logbook as logbook
import bot.risk as risk
import bot.shadow as shadow

CONFIG_PATH = Path(__file__).resolve().parent / "config.json"

DEFAULTS = {
    "mode": "dry-run",
    "stake": 5,
    "daily_loss_cap": 20,
    "max_open_exposure": 50,
    "allowlist": [],
}


def load_config() -> dict:
    config = dict(DEFAULTS)
    if CONFIG_PATH.is_file():
        loaded = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            config.update(loaded)
    if not isinstance(config.get("allowlist"), list):
        config["allowlist"] = []
    config["stake"] = float(config.get("stake") if config.get("stake") is not None else 5)
    return config


def _now(now) -> datetime:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _base(row: dict, key: str, moment: datetime) -> dict:
    away = row.get("away") or ""
    home = row.get("home") or ""
    base = {
        "at": _stamp(moment),
        "day": moment.strftime("%Y-%m-%d"),
        "paper_id": key,
        "strategy": row.get("strategy") or "",
        "game": f"{away}@{home}" if away or home else "",
        "game_id": row.get("game_id"),
        "market": row.get("market") or "",
    }
    if row.get("event_id") is not None:
        base["event_id"] = row.get("event_id")
    if row.get("window_end") is not None:
        try:
            base["window_end"] = int(row["window_end"])
        except (TypeError, ValueError):
            pass
    return base


def handle(alert_log: dict, row: dict, config=None, now=None, venue=None) -> dict | None:
    """Log this bet and, when live is allowed, send the limit order."""
    moment = _now(now)
    config = config if config is not None else load_config()
    saved = logbook.load()
    key = intent.paper_key(row)
    if logbook.finished(saved, key):
        return None
    base = _base(row, key, moment)
    try:
        return _place(alert_log, row, config, moment, venue, saved, key, base)
    except Exception as failure:
        return note_failure(row, failure, moment, saved=saved, key=key, base=base)


def _place(alert_log, row, config, moment, venue, saved, key, base) -> dict | None:
    """The order path. An exception here is logged by handle and can be retried."""
    if _from_retracted_goal(alert_log, row):
        entry = {**base, "kind": "skip", "reason": "goal retracted", "status": "void"}
        logbook.add(saved, entry)
        logbook.mark(saved, key)
        logbook.save(saved)
        return entry
    try:
        built = intent.build(alert_log or {}, row, config["stake"])
    except ValueError as error:
        entry = {**base, "kind": "skip", "reason": str(error), "status": "skipped"}
        logbook.add(saved, entry)
        logbook.mark(saved, key)
        logbook.save(saved)
        return entry
    if not any(
        entry.get("paper_id") == key and entry.get("kind") == "intent"
        for entry in saved.get("entries") or []
    ):
        logbook.add(saved, {
            **base,
            "kind": "intent",
            "venue": built["venue"],
            "market_id": built["market_id"],
            "side": built["side"],
            "limit_price": built["limit_price"],
            "paper_price": built["paper_price"],
            "size": built["size"],
            "stake": built["stake"],
            "style": built["style"],
            "status": "seen",
        })
    live = gate.live_on(config, moment)
    reason = risk.reject(built, saved, config, moment, allowlist=live)
    if reason:
        entry = {**base, "kind": "skip", "reason": reason, "status": "skipped", **_prices(built)}
        logbook.add(saved, entry)
        logbook.mark(saved, key)
        logbook.save(saved)
        return entry
    if gate.kill_file():
        entry = {
            **base,
            "kind": "stopped",
            "reason": "kill switch is on",
            "status": "stopped",
            **_prices(built),
        }
        logbook.add(saved, entry)
        logbook.mark(saved, key)
        logbook.save(saved)
        return entry
    book = _book(built)
    blocked = shadow.skip_reason(built, book)
    if blocked:
        shown = dict(book)
        shown["likely_fill"] = False
        entry = {
            **base,
            "kind": "skip",
            "reason": blocked,
            "status": "skip",
            "order": built["order"],
            "book": shown,
            **_prices(built),
        }
        logbook.add(saved, entry)
        logbook.mark(saved, key)
        logbook.save(saved)
        return entry
    if not live:
        entry = {
            **base,
            "kind": "dry-run",
            "reason": "dry-run",
            "status": "open" if _listed(config, built) else "shadow",
            "shadow": True,
            "order": built["order"],
            "book": book,
            **_prices(built),
        }
        logbook.add(saved, entry)
        logbook.mark(saved, key)
        logbook.save(saved)
        return entry
    return _send(saved, base, built, key, venue, config, moment)


def _from_retracted_goal(alert_log, row) -> bool:
    """True when this paper row is void, or its NHL goal was taken off the sheet.

    Live and dry-run both stop here. No new order is opened.
    """
    if not isinstance(row, dict):
        return False
    if row.get("status") == "void":
        return True
    game_id = row.get("game_id")
    event_id = row.get("event_id")
    text = str(row.get("id") or row.get("paper_id") or "")
    parts = [part for part in text.split(":") if part != ""]
    if len(parts) in (2, 3) and parts[0].isdigit() and parts[-1].isdigit():
        game_id = game_id if game_id is not None else parts[0]
        event_id = event_id if event_id is not None else parts[-1]
    if event_id is None:
        return False
    for goal in (alert_log or {}).get("goals") or []:
        if str(goal.get("game_id")) != str(game_id):
            continue
        if str(goal.get("event_id")) != str(event_id):
            continue
        if goal.get("status") == "retracted":
            return True
    return False


def _listed(config: dict, built: dict) -> bool:
    return built.get("strategy") in (config.get("allowlist") or [])


def _book(built: dict) -> dict:
    """The public book. A miss is recorded and does not stop the dry-run."""
    try:
        found = shadow.quote(built)
    except Exception as failure:
        return {"error": failure.__class__.__name__}
    if not isinstance(found, dict):
        return {"error": "no book"}
    return found


def _prices(built: dict) -> dict:
    return {
        "venue": built["venue"],
        "market_id": built["market_id"],
        "side": built["side"],
        "limit_price": built["limit_price"],
        "paper_price": built["paper_price"],
        "size": built["size"],
        "stake": built["stake"],
        "style": built["style"],
    }


def _skip_reason(failure) -> str:
    """Geoblock and a rejected order keep the reason. Anything else is the type."""
    if isinstance(failure, (books.route.Geoblocked, books.route.OrderRejected)):
        return str(failure)
    return failure.__class__.__name__


def _transient(failure) -> bool:
    return isinstance(failure, (ImportError, ModuleNotFoundError))


def _same_skip(saved: dict, key: str, reason: str):
    for entry in reversed(saved.get("entries") or []):
        if entry.get("paper_id") == key and entry.get("kind") == "skip" and entry.get("reason") == reason:
            return entry
    return None


def _record_skip(saved: dict, base: dict, key: str, failure, keep_open: bool = False) -> dict:
    """Log one skip. A transient failure is not marked, so the next tick can send."""
    reason = failure if isinstance(failure, str) else _skip_reason(failure)
    open_again = keep_open or (not isinstance(failure, str) and _transient(failure))
    if open_again:
        existing = _same_skip(saved, key, reason)
        if existing is not None:
            return existing
    entry = {**base, "kind": "skip", "reason": reason, "status": "skipped"}
    logbook.add(saved, entry)
    if not open_again:
        logbook.mark(saved, key)
    logbook.save(saved)
    return entry


def note_failure(row: dict, failure, now=None, saved=None, key: str | None = None, base: dict | None = None) -> dict:
    """Log a crash without taking the id. The next pass can send the order."""
    moment = _now(now)
    saved = saved if saved is not None else logbook.load()
    key = key or intent.paper_key(row)
    if base is None:
        base = _base(row, key, moment)
    if logbook.finished(saved, key):
        for entry in reversed(saved.get("entries") or []):
            if entry.get("paper_id") == key:
                return entry
        return {**base, "kind": "skip", "reason": _skip_reason(failure), "status": "skipped"}
    return _record_skip(saved, base, key, failure, keep_open=True)


def _note_geoblock(reason: str, game: str) -> None:
    """Tell the webhook. A failure here does not change the skip."""
    try:
        import webhook

        webhook.error("geoblock", reason, game or None)
        webhook.flush(2)
    except Exception:
        print("geoblock webhook failed", flush=True)


def _send(saved: dict, base: dict, built: dict, key: str, venue, config: dict, moment: datetime) -> dict:
    """The only path that calls the venue. A failure is logged by its type.

    The stake, the daily loss, and the open exposure are checked again
    here, after the kill file, and the geoblock check is inside the order.
    """
    if built.get("venue") != "polymarket":
        entry = {
            **base,
            "kind": "skip",
            "reason": "kalshi is not live",
            "status": "skipped",
            **_prices(built),
        }
        logbook.add(saved, entry)
        logbook.mark(saved, key)
        logbook.save(saved)
        return entry
    if gate.kill_file():
        entry = {
            **base,
            "kind": "stopped",
            "reason": "kill switch is on",
            "status": "stopped",
            **_prices(built),
        }
        logbook.add(saved, entry)
        logbook.mark(saved, key)
        logbook.save(saved)
        return entry
    blocked = risk.reject(built, saved, config, moment, allowlist=True)
    if blocked:
        entry = {**base, "kind": "skip", "reason": blocked, "status": "skipped", **_prices(built)}
        logbook.add(saved, entry)
        logbook.mark(saved, key)
        logbook.save(saved)
        return entry
    book = venue if venue is not None else books.open_book(built["venue"])
    try:
        cash = book.balance()
    except Exception as failure:
        return _record_skip(saved, base, key, failure)
    if cash + 1e-6 < float(built["cost"]):
        entry = {**base, "kind": "skip", "reason": "balance is below this bet", "status": "skipped"}
        logbook.add(saved, entry)
        logbook.mark(saved, key)
        logbook.save(saved)
        return entry
    try:
        result = book.place_order(built["order"])
    except Exception as failure:
        if isinstance(failure, books.route.Geoblocked):
            _note_geoblock(_skip_reason(failure), base.get("game") or "")
        return _record_skip(saved, base, key, failure)
    entry = {
        **base,
        "kind": "live",
        "reason": "sent",
        "status": "open",
        "order": built["order"],
        "result": _public_result(result),
        **_prices(built),
    }
    logbook.add(saved, entry)
    logbook.mark(saved, key)
    logbook.save(saved)
    return entry


def _public_result(payload) -> dict:
    """Keep the order id and status. Drop anything else the venue sent back."""
    if not isinstance(payload, dict):
        return {"status": "sent"}
    kept = {}
    for name in ("order_id", "orderID", "id", "status", "success", "fill_count", "remaining_count"):
        if name in payload:
            kept[name] = payload[name]
    order = payload.get("order")
    if isinstance(order, dict):
        for name in ("order_id", "orderID", "id", "status"):
            if name in order and name not in kept:
                kept[name] = order[name]
    return kept or {"status": "sent"}
