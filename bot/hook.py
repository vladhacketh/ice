"""Called by the watcher when a paper bet is ready. Failures stay in here."""

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import bot.books as books
import bot.intent as intent
import bot.logbook as logbook
import bot.risk as risk
import bot.run as run

# Resting bids are the orders a short window can still cancel.
RESTING = ("resting bid", "resting bid 6c")

# Rows with no id, and the pregame file, are not in the watcher's bet event.
# Anything older than this was already on the log before the bot started.
REST_WINDOW = 6 * 3600

# The same rejected order was logged on every tick. One line, then quiet.
_STATUS_SEEN = {}
STATUS_QUIET = 15 * 60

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
    try:
        return run.handle(alert_log, row, config=config, now=now, venue=venue)
    except Exception as failure:
        print(f"bot hook failed: {failure.__class__.__name__}", flush=True)
        return run.note_failure(row, failure, now)


def settle_open(alert_log, now=None, venue=None) -> None:
    """Grade open orders.

    A dry-run copies the paper profit onto the stake the bot reserved.
    A live order uses the matched size and the fill price from the venue.
    An unfilled live order is worth nothing, and it does not count as a loss.
    """
    moment = _moment(now)
    day = moment.strftime("%Y-%m-%d")
    stamp = moment.strftime("%Y-%m-%dT%H:%M:%SZ")
    saved = logbook.load()
    rows = _paper_rows(alert_log)
    changed = False
    pending = []
    for entry in list(saved.get("entries") or []):
        if entry.get("status") != "open" or entry.get("kind") not in ("dry-run", "live"):
            continue
        row = rows.get(entry.get("paper_id"))
        if entry.get("kind") == "live":
            if row and row.get("status") == "settled" and isinstance(row.get("won"), bool):
                pending.append(entry)
            continue
        if not row or row.get("status") != "settled" or row.get("profit") is None:
            continue
        profit = round(float(row["profit"]) * float(entry.get("stake") or 0), 2)
        risk.note_fill(saved, entry["paper_id"], profit, day, stamp)
        changed = True
    book = venue
    if pending and book is None:
        try:
            book = books.open_book("polymarket")
        except Exception as failure:
            print(f"live settle failed: {failure.__class__.__name__}", flush=True)
            book = None
    for entry in pending:
        if book is None:
            break
        try:
            if _settle_live(saved, entry, rows.get(entry.get("paper_id")), book, day, stamp):
                changed = True
        except Exception as failure:
            print(f"live settle failed: {failure.__class__.__name__}", flush=True)
    if changed:
        logbook.save(saved)


def live_profit(size, price, won: bool, fee=None, total_cost=None) -> float:
    """Dollars from matched shares. A win pays $1 a share. A loss pays nothing.

    When the venue reports the all-in cost, that is the wallet change.
    16 shares bought at 0.30 with a 0.168 fee cost 4.968, so a loss is -4.968.
    """
    shares = float(size)
    payout = shares if won else 0.0
    if total_cost is not None:
        return round(payout - float(total_cost), 4)
    cost = shares * float(price)
    if fee is not None:
        cost += float(fee)
    return round(payout - cost, 4)


def _settle_live(saved, entry, row, book, day, stamp) -> bool:
    """Grade one open live order from the venue. False leaves it open."""
    won = row.get("won") if isinstance(row, dict) else None
    if not isinstance(won, bool):
        return False
    match = _match(book, entry)
    if match is None:
        return False
    matched = float(match["size_matched"])
    if matched <= 1e-9:
        order_id = books.order_id_of(entry)
        if _still_open(match["status"]):
            _cancel_quiet(book, order_id)
            _mark_flat(entry, "cancelled", "unfilled")
        else:
            _mark_flat(entry, "unfilled", "unfilled")
        return True
    priced = _priced(match, entry)
    if priced is None:
        return False
    price, fee, total = priced
    profit = live_profit(matched, 0 if price is None else price, won, fee=fee, total_cost=total)
    risk.note_fill(saved, entry["paper_id"], profit, day, stamp, _fill_details(matched, price, fee, total))
    return True


def _mark_flat(entry, status, reason) -> None:
    """An order that did not trade. Profit stays zero so it is not a loss."""
    entry["status"] = status
    entry["profit"] = 0
    entry["size_matched"] = 0
    entry["reason"] = reason


def _note_status(failure, order_id: str) -> None:
    """One line per order and error, then quiet. The message is not a secret.

    The key is the exception type, not the whole text. A venue that puts a
    new request id in every message still logs once.
    """
    text = books.public_error(failure)
    status = getattr(failure, "status", None)
    if status is None:
        status = getattr(failure, "status_code", None)
    key = (str(order_id), type(failure).__name__, status)
    now = time.time()
    last = _STATUS_SEEN.get(key)
    if last is not None and now - last < STATUS_QUIET:
        return
    _STATUS_SEEN[key] = now
    print(f"order status failed: {order_id} {text}", flush=True)


def _read_order(book, order_id, entry):
    """order_status(order_id, entry=...). A test double may take only the id."""
    try:
        return book.order_status(order_id, entry=entry)
    except TypeError as failure:
        if "entry" not in str(failure):
            raise
        return book.order_status(order_id)


def _match(book, entry):
    """The venue's matched size. None when the read failed."""
    order_id = books.order_id_of(entry)
    if not order_id or book is None:
        return None
    try:
        found = _read_order(book, order_id, entry)
    except Exception as failure:
        _note_status(failure, order_id)
        return None
    try:
        return books.normalize_match(found)
    except Exception as failure:
        _note_status(failure, order_id)
        return None


def _priced(match, entry):
    """Fill price, fee, and all-in cost. None when the price and the cost are both missing."""
    fee = match.get("fee")
    total = match.get("total_cost")
    price = match.get("fill_price")
    if price is None:
        price = entry.get("fill_price")
    if price is None:
        price = entry.get("limit_price")
    if price is None and total is None:
        return None
    return price, fee, total


def _fill_details(matched, price, fee, total) -> dict:
    details = {"size_matched": matched}
    if price is not None:
        details["fill_price"] = float(price)
    if fee is not None:
        details["fee"] = float(fee)
    if total is not None:
        details["total_cost"] = float(total)
    return details


def _paper_rows(alert_log) -> dict:
    rows = {}
    for row in (alert_log or {}).get("edges") or []:
        rows[intent.paper_key(row)] = row
    for row in (alert_log or {}).get("alerts") or []:
        copied = dict(row)
        copied.setdefault("strategy", "goal alert")
        rows[intent.paper_key(copied)] = copied
    for row in _pregame():
        rows[intent.paper_key(row)] = row
    return rows


def _moment(now) -> datetime:
    if isinstance(now, datetime):
        moment = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    elif isinstance(now, (int, float)):
        moment = datetime.fromtimestamp(float(now), timezone.utc)
    else:
        moment = datetime.now(timezone.utc)
    return moment.astimezone(timezone.utc)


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


def _still_open(status: str) -> bool:
    """True when the venue may still be working this order."""
    text = (status or "").upper()
    if "CANCEL" in text:
        return False
    if text in ("MATCHED", "FILLED", "ORDER_STATUS_MATCHED"):
        return False
    return True


def _cancel_quiet(book, order_id: str) -> bool:
    """Cancel one order. A network error is reported and does not raise."""
    if not order_id or book is None:
        return False
    try:
        book.cancel(order_id)
    except Exception as failure:
        print(f"order cancel failed: {failure.__class__.__name__}", flush=True)
        return False
    return True


def _same_goal(entry, goal) -> bool:
    """True when this bot row was opened for this NHL goal."""
    if str(entry.get("game_id")) != str(goal.get("game_id")):
        return False
    event = entry.get("event_id")
    if event is None:
        parts = [part for part in str(entry.get("paper_id") or "").split(":") if part != ""]
        if len(parts) in (2, 3) and parts[0].isdigit() and parts[-1].isdigit():
            event = parts[-1]
    return event is not None and str(event) == str(goal.get("event_id"))


def cancel_open(entry, when: str, venue=None, reason: str = "goal retracted") -> bool:
    """Cancel one open live order.

    An unfilled order is marked cancelled with profit 0. A fill that is
    already matched keeps its size and stays open so settlement can grade it.
    False means the order is still open and should be tried again.
    """
    if entry.get("kind") != "live" or entry.get("status") != "open":
        return False
    order_id = books.order_id_of(entry)
    book = venue
    if book is None and order_id:
        try:
            book = books.open_book("polymarket")
        except Exception as failure:
            print(f"order cancel failed: {failure.__class__.__name__}", flush=True)
            return False
    matched = 0.0
    price = None
    still = True
    if book is not None and order_id:
        match = _match(book, entry)
        if match is not None:
            matched = float(match["size_matched"])
            price = match["fill_price"]
            still = _still_open(match["status"])
        if still and not _cancel_quiet(book, order_id) and matched <= 1e-9:
            return False
    elif order_id:
        return False
    if matched > 1e-9:
        entry["size_matched"] = matched
        if price is None:
            price = entry.get("limit_price")
        if price is not None:
            entry["fill_price"] = float(price)
            entry["stake"] = round(matched * float(price), 2)
        entry["reason"] = reason
        return True
    _mark_flat(entry, "cancelled", reason)
    entry["cancelled_at"] = when
    return True


def cancel_open_for_goal(saved, goal, when: str, venue=None) -> bool:
    """Cancel open live orders for one goal. The caller saves the log."""
    changed = False
    for entry in saved.get("entries") or []:
        if not _same_goal(entry, goal):
            continue
        try:
            if cancel_open(entry, when, venue=venue):
                changed = True
        except Exception as failure:
            print(f"order cancel failed: {failure.__class__.__name__}", flush=True)
    return changed


def cancel_for_goal(goal, when: str, venue=None) -> None:
    """Load the bot log, cancel this goal's open live orders, and save."""
    try:
        saved = logbook.load()
        if cancel_open_for_goal(saved, goal, when, venue=venue):
            logbook.save(saved)
    except Exception as failure:
        print(f"order cancel failed: {failure.__class__.__name__}", flush=True)


def _final_game(game) -> bool:
    return bool(game) and (game.get("gameState") or "") in ("OFF", "FINAL")


def _window_done(entry, game, now) -> bool:
    """A resting bid is done when its fill window ends or the game is over.

    Any open live order is checked once the game is final, so a fill that
    the paper log never grades still leaves the exposure cap.
    """
    if _final_game(game):
        return True
    if entry.get("strategy") not in RESTING:
        return False
    end = entry.get("window_end")
    if end is None:
        return False
    try:
        return int(now) >= int(end)
    except (TypeError, ValueError):
        return False


def _board_score(team):
    if not isinstance(team, dict):
        return None
    try:
        return int(team.get("score"))
    except (TypeError, ValueError):
        return None


def _won_score(game, side):
    """True when this side won a final game. None when the score is missing or tied."""
    if not _final_game(game):
        return None
    home = _board_score((game or {}).get("homeTeam"))
    away = _board_score((game or {}).get("awayTeam"))
    if home is None or away is None or home == away:
        return None
    if side == "home":
        return home > away
    if side == "away":
        return away > home
    return None


def _grade_final(saved, entry, game, now) -> bool:
    """Settle a recorded fill from the final score. False when it is not ready."""
    if entry.get("status") != "open" or not _final_game(game):
        return False
    try:
        matched = float(entry.get("size_matched") or 0)
    except (TypeError, ValueError):
        return False
    if matched <= 1e-9:
        return False
    price = entry.get("fill_price")
    won = _won_score(game, entry.get("side"))
    fee = entry.get("fee")
    total = entry.get("total_cost")
    if (price is None and total is None) or won is None:
        return False
    moment = _moment(now)
    risk.note_fill(
        saved,
        entry["paper_id"],
        live_profit(matched, 0 if price is None else price, won, fee=fee, total_cost=total),
        moment.strftime("%Y-%m-%d"),
        moment.strftime("%Y-%m-%dT%H:%M:%SZ"),
        _fill_details(matched, price, fee, total),
    )
    return True


def _find_game(games, game_id):
    for game in games or []:
        if str(game.get("id")) == str(game_id):
            return game
    return None


def _resolve_resting(entry, book, now) -> bool:
    """Cancel an unfilled resting order, or record a fill. False on a failed read."""
    match = _match(book, entry)
    if match is None:
        return False
    matched = float(match["size_matched"])
    order_id = books.order_id_of(entry)
    if matched <= 1e-9:
        if _still_open(match["status"]):
            if not _cancel_quiet(book, order_id):
                return False
        _mark_flat(entry, "cancelled", "unfilled")
        entry["cancelled_at"] = _moment(now).strftime("%Y-%m-%dT%H:%M:%SZ")
        return True
    price = match["fill_price"]
    if price is None:
        price = entry.get("limit_price")
    entry["size_matched"] = matched
    if price is not None:
        entry["fill_price"] = float(price)
        entry["stake"] = round(matched * float(price), 2)
    if match.get("fee") is not None:
        entry["fee"] = float(match["fee"])
    if match.get("total_cost") is not None:
        entry["total_cost"] = float(match["total_cost"])
    if _still_open(match["status"]):
        _cancel_quiet(book, order_id)
    return True


def sync_orders(log, games=None, now=None, venue=None) -> None:
    """Cancel resting bids whose window is over, and retry a retracted goal."""
    moment = time.time() if now is None else now
    stamp = _moment(moment).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        saved = logbook.load()
    except Exception as failure:
        print(f"live sync failed: {failure.__class__.__name__}", flush=True)
        return
    changed = False
    for goal in (log or {}).get("goals") or []:
        if goal.get("status") != "retracted":
            continue
        try:
            if cancel_open_for_goal(saved, goal, stamp, venue=venue):
                changed = True
        except Exception as failure:
            print(f"order cancel failed: {failure.__class__.__name__}", flush=True)
    due = []
    for entry in saved.get("entries") or []:
        if entry.get("kind") != "live" or entry.get("status") != "open":
            continue
        if _window_done(entry, _find_game(games, entry.get("game_id")), moment):
            due.append(entry)
    book = venue
    if due and book is None:
        try:
            book = books.open_book("polymarket")
        except Exception as failure:
            print(f"live sync failed: {failure.__class__.__name__}", flush=True)
            book = None
    for entry in due:
        if book is None:
            break
        try:
            if _resolve_resting(entry, book, moment):
                changed = True
            if _grade_final(saved, entry, _find_game(games, entry.get("game_id")), moment):
                changed = True
        except Exception as failure:
            print(f"live sync failed: {failure.__class__.__name__}", flush=True)
    if changed:
        try:
            logbook.save(saved)
        except Exception as failure:
            print(f"live sync failed: {failure.__class__.__name__}", flush=True)


def maintain(log, games=None, now=None, config=None, venue=None, trades_for=None) -> None:
    """Post action-time orders, then cancel the ones whose window has ended."""
    moment = time.time() if now is None else now
    try:
        import bot.early as early

        early.emit(log, games, moment, config=config, venue=venue, trades_for=trades_for)
    except Exception as failure:
        print(f"live entry failed: {failure.__class__.__name__}", flush=True)
    try:
        sync_orders(log, games, moment, venue=venue)
    except Exception as failure:
        print(f"live sync failed: {failure.__class__.__name__}", flush=True)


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
