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

# One line per order per fifteen minutes. A resolved book used to print
# the same rejection on every tick for the rest of the night.
STATUS_GAP = 15 * 60
_status_notes = {}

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
    """Dollars from matched shares. A win pays $1 a share.

    A fee comes off when the venue reported one. `total_cost` is what the
    wallet actually paid, fee included, so it is the loss when the bet loses.
    """
    shares = float(size)
    payout = shares if won else 0.0
    if total_cost not in (None, ""):
        return round(payout - float(total_cost), 4)
    cost = shares * float(price)
    if fee not in (None, ""):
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
    price = match["fill_price"]
    if price is None:
        price = entry.get("fill_price")
    if price is None:
        price = entry.get("limit_price")
    if price is None:
        return False
    price = float(price)
    extra = _fill_extra(match, matched, price)
    profit = live_profit(
        matched, price, won, fee=extra.get("fee"), total_cost=extra.get("total_cost"),
    )
    risk.note_fill(saved, entry["paper_id"], profit, day, stamp, extra)
    return True


def _fill_extra(match, matched, price) -> dict:
    """Size, price, and the fee fields the data API actually returned."""
    extra = {"size_matched": matched, "fill_price": price}
    if isinstance(match, dict) and match.get("fee") not in (None, ""):
        extra["fee"] = float(match["fee"])
    if isinstance(match, dict) and match.get("total_cost") not in (None, ""):
        extra["total_cost"] = float(match["total_cost"])
    return extra


def _remember_cost(entry, match) -> None:
    """Keep the fee on the open row so a later grade uses the wallet cost."""
    if not isinstance(match, dict):
        return
    if match.get("fee") not in (None, ""):
        entry["fee"] = float(match["fee"])
    if match.get("total_cost") not in (None, ""):
        entry["total_cost"] = float(match["total_cost"])


def _mark_flat(entry, status, reason) -> None:
    """An order that did not trade. Profit stays zero so it is not a loss."""
    entry["status"] = status
    entry["profit"] = 0
    entry["size_matched"] = 0
    entry["reason"] = reason


def _note_status_failure(order_id, failure, now=None) -> None:
    """Print the failure once per order until the gap passes."""
    message = books.public_failure(failure)
    moment = time.time() if now is None else float(now)
    key = str(order_id or "")
    previous = _status_notes.get(key)
    if previous is not None and previous[0] == message and moment - previous[1] < STATUS_GAP:
        return
    _status_notes[key] = (message, moment)
    print(f"order status failed: {message}", flush=True)


def _match(book, entry):
    """The venue's matched size. None when the read failed.

    A book that already asks the data API does not get a second read here.
    Any other book gets one fallback from the stored order.
    """
    order_id = books.order_id_of(entry)
    if not order_id or book is None:
        return None
    try:
        return books.normalize_match(book.order_status(order_id))
    except Exception as failure:
        found = None
        if not getattr(book, "recovers_fills", False):
            try:
                found = books.lookup_fill(entry)
            except Exception as again:
                failure = again
        if found is not None:
            try:
                return books.normalize_match(found)
            except ValueError as error:
                failure = error
        _note_status_failure(order_id, failure)
        return None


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
    if text in ("MATCHED", "FILLED", "ORDER_STATUS_MATCHED", "REDEEMABLE", "RESOLVED", "CLOSED"):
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
        if match is not None:
            _remember_cost(entry, match)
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
    if price is None or won is None:
        return False
    moment = _moment(now)
    risk.note_fill(
        saved,
        entry["paper_id"],
        live_profit(
            matched, price, won, fee=entry.get("fee"), total_cost=entry.get("total_cost"),
        ),
        moment.strftime("%Y-%m-%d"),
        moment.strftime("%Y-%m-%dT%H:%M:%SZ"),
        _fill_extra(
            {"fee": entry.get("fee"), "total_cost": entry.get("total_cost")},
            matched,
            float(price),
        ),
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
    _remember_cost(entry, match)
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
