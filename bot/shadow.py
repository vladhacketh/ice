"""The public book at the moment of a dry-run order.

Read-only. No account and no order. A failure becomes a short error name
on the row, and the dry-run order is still logged.
"""

import json
import urllib.parse
import urllib.request

CLOB = "https://clob.polymarket.com"
KALSHI = "https://external-api.kalshi.com/trade-api/v2"
TIMEOUT = 3


def quote(built: dict) -> dict:
    """Best bid, best ask, and the size offered at our limit or better."""
    try:
        if built.get("venue") == "kalshi":
            return _kalshi(built)
        if built.get("venue") == "polymarket":
            return _polymarket(built)
        return {"error": "unknown venue"}
    except Exception as failure:
        return {"error": failure.__class__.__name__}


def contract_book(yes_levels, no_levels, side: str):
    """Kalshi quotes yes and no bids. This is the book for the side we buy."""
    yes_cents = _cents(yes_levels)
    no_cents = _cents(no_levels)
    if side == "no":
        bids = no_cents
        asks = [(100 - price, size) for price, size in yes_cents]
    else:
        bids = yes_cents
        asks = [(100 - price, size) for price, size in no_cents]
    asks = [(price, size) for price, size in asks if 1 <= price <= 99]
    return (
        [(price / 100, size) for price, size in bids],
        [(price / 100, size) for price, size in asks],
    )


# A one-cent or 99-cent ask is a market that has already resolved.
DECIDED_LOW = 0.02
DECIDED_HIGH = 0.98
# A paper bid this far from the live book is not that market's price.
STALE_GAP = 0.10


def snapshot(bids, asks, limit) -> dict:
    """bids and asks are (price, size) in dollars. Prices are this contract."""
    bid_levels = _cents(bids)
    ask_levels = _cents(asks)
    limit_cents = int(round(float(limit) * 100))
    best_bid, bid_size = _best(bid_levels, high=True)
    best_ask, ask_size = _best(ask_levels, high=False)
    offered = sum(size for price, size in ask_levels if price <= limit_cents)
    return {
        "best_bid": None if best_bid is None else best_bid / 100,
        "best_ask": None if best_ask is None else best_ask / 100,
        "bid_size": round(bid_size, 2),
        "ask_size": round(ask_size, 2),
        "size_at_limit": round(offered, 2),
        "likely_fill": offered > 0,
    }


def decided_book(book: dict) -> bool:
    """An empty side, or an ask at 2 cents or below or 98 cents or above."""
    if not isinstance(book, dict) or book.get("error"):
        return False
    if "best_bid" not in book or "best_ask" not in book:
        return False
    bid = book.get("best_bid")
    ask = book.get("best_ask")
    if bid is None or ask is None:
        return True
    ask = float(ask)
    return ask <= DECIDED_LOW + 1e-9 or ask >= DECIDED_HIGH - 1e-9


def book_gap(book: dict, price) -> float | None:
    """Distance from `price` to the nearer of the best bid and the best ask."""
    if price is None or not isinstance(book, dict):
        return None
    quotes = []
    for name in ("best_bid", "best_ask"):
        value = book.get(name)
        if value is None:
            continue
        quotes.append(abs(float(value) - float(price)))
    if not quotes:
        return None
    return min(quotes)


def paper_block(book: dict, paper_price) -> str | None:
    """Why a paper fill does not stand against this live book."""
    if decided_book(book):
        return "decided market"
    gap = book_gap(book, paper_price)
    if gap is not None and gap > STALE_GAP + 1e-9:
        return "stale price"
    return None


def crosses(limit, book: dict) -> bool:
    """A buy at or above the best ask would trade immediately."""
    if not isinstance(book, dict) or book.get("best_ask") is None or limit is None:
        return False
    return float(limit) + 1e-9 >= float(book["best_ask"])


def skip_reason(built: dict, book: dict) -> str | None:
    """Skip a decided book, or a post-only maker that would cross it.

    Crossing is not a fill. Kalshi rejects a post-only order that would
    match immediately. A taker is allowed to cross.
    """
    if decided_book(book):
        return "decided market"
    order = (built or {}).get("order") or {}
    maker = (built or {}).get("style") == "maker" and bool(order.get("post_only"))
    if maker and crosses((built or {}).get("limit_price"), book):
        return "would cross"
    return None


def _kalshi(built: dict) -> dict:
    ticker = urllib.parse.quote(str(built["market_id"]), safe="")
    payload = _get(f"{KALSHI}/markets/{ticker}/orderbook")
    yes_levels, no_levels = _kalshi_levels(payload)
    bids, asks = contract_book(yes_levels, no_levels, built.get("side") or "yes")
    return snapshot(bids, asks, built["limit_price"])


def _polymarket(built: dict) -> dict:
    token = urllib.parse.quote(str(built["market_id"]), safe="")
    payload = _get(f"{CLOB}/book?token_id={token}")
    return snapshot(_levels(payload.get("bids")), _levels(payload.get("asks")), built["limit_price"])


def _kalshi_levels(payload: dict):
    fixed = payload.get("orderbook_fp") or {}
    if fixed:
        return _levels(fixed.get("yes_dollars")), _levels(fixed.get("no_dollars"))
    book = payload.get("orderbook") or {}
    return _levels(book.get("yes"), dollars=False), _levels(book.get("no"), dollars=False)


def _levels(rows, dollars=True):
    found = []
    for row in rows or []:
        if isinstance(row, dict):
            price, size = row.get("price"), row.get("size")
        elif isinstance(row, (list, tuple)) and len(row) >= 2:
            price, size = row[0], row[1]
        else:
            continue
        try:
            price = float(price)
            size = float(size)
        except (TypeError, ValueError):
            continue
        if not dollars:
            price = price / 100.0
        found.append((price, size))
    return found


def _cents(levels):
    found = []
    for price, size in levels:
        cents = int(round(float(price) * 100))
        if cents < 1 or cents > 99:
            continue
        found.append((cents, float(size)))
    return found


def _best(levels, high: bool):
    if not levels:
        return None, 0.0
    price = max(level[0] for level in levels) if high else min(level[0] for level in levels)
    size = sum(level[1] for level in levels if level[0] == price)
    return price, size


def _get(url: str) -> dict:
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "ice-paper"},
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise RuntimeError("no book")
    return payload
