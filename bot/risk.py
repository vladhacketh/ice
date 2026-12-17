"""Stake, loss cap, open exposure, and one order per game per strategy."""

from datetime import datetime, timezone


def _day(now: datetime) -> str:
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc).strftime("%Y-%m-%d")


def day_profit(book: dict, day: str) -> float:
    """Settled profit for one UTC day. Losses are negative."""
    total = 0.0
    for entry in book.get("entries") or []:
        if entry.get("kind") != "fill" or entry.get("day") != day:
            continue
        if entry.get("profit") is None:
            continue
        total += float(entry["profit"])
    return total


def open_exposure(book: dict) -> float:
    """Dollars reserved by orders that are still open."""
    total = 0.0
    for entry in book.get("entries") or []:
        if entry.get("kind") not in ("dry-run", "live"):
            continue
        if entry.get("status") != "open":
            continue
        total += float(entry.get("stake") or 0)
    return total


def already_ordered(book: dict, game_id, strategy: str, market: str) -> bool:
    """One order per game per strategy. Fast goal's two markets are separate."""
    for entry in book.get("entries") or []:
        if entry.get("kind") not in ("dry-run", "live"):
            continue
        if entry.get("status") == "cancelled":
            continue
        if str(entry.get("game_id")) != str(game_id):
            continue
        if entry.get("strategy") != strategy:
            continue
        if (entry.get("market") or "") != (market or ""):
            continue
        return True
    return False


def reject(intent: dict, book: dict, config: dict, now: datetime, allowlist: bool = True) -> str | None:
    """A short reason to skip this bet, or None when it may be ordered.

    Dry-run passes allowlist=False. The list still gates a live order.
    """
    allowed = config.get("allowlist") or []
    if allowlist and intent.get("strategy") not in allowed:
        return "not on the allowlist"
    if float(intent["limit_price"]) > float(intent["paper_price"]) + 1e-9:
        return "price is worse than the paper bet"
    cap = float(config.get("daily_loss_cap") if config.get("daily_loss_cap") is not None else 20)
    if day_profit(book, _day(now)) <= -cap:
        return "daily loss cap"
    stake = float(intent["stake"])
    room = float(config.get("max_open_exposure") if config.get("max_open_exposure") is not None else 50)
    if open_exposure(book) + stake > room + 1e-9:
        return "open exposure cap"
    if already_ordered(book, intent.get("game_id"), intent.get("strategy") or "", intent.get("market") or ""):
        return "already ordered this game"
    cap_stake = float(config.get("stake") if config.get("stake") is not None else 5)
    if stake > cap_stake + 1e-9:
        return "stake cap"
    cost = intent.get("cost")
    if cost is not None and float(cost) > cap_stake + 1e-9:
        return "stake cap"
    return None


def note_fill(book: dict, paper_id: str, profit: float, day: str, at: str, extra=None) -> None:
    """Record a settled fill and free the stake it was holding.

    `extra` is copied onto the order and the fill. Live settlement puts
    the matched size and the fill price there.
    """
    profit = round(float(profit), 4)
    details = dict(extra or {})
    for entry in book.get("entries") or []:
        if entry.get("paper_id") == paper_id and entry.get("status") == "open":
            entry["status"] = "settled"
            entry["profit"] = profit
            entry.update(details)
    add_fill = {
        "at": at,
        "kind": "fill",
        "paper_id": paper_id,
        "profit": profit,
        "day": day,
        "status": "settled",
    }
    add_fill.update(details)
    book.setdefault("entries", []).append(add_fill)
