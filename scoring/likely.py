"""A fill that the tape can actually support.

A maker buy fills only when a later trade prints strictly below our bid,
or when the size printed at our bid, after we posted, covers our size
plus the contracts already queued at that price. The queued size is the
logged bid size when the book snapshot has one. Without that number, a
print that only touches our bid is not a fill.

A taker buy fills only at the ask, and only when the logged size at that
price covers our size. A decided book (ask at 2 cents or below, or at
98 cents or above) is not a fill. A price more than 10 cents from the
live bid and ask is not a fill.

The price on a maker fill is our bid. The price on a taker fill is the
ask. Fees stay on those prices, using the same fee the caller already uses.
"""

DECIDED_LOW = 0.02
DECIDED_HIGH = 0.98
STALE_GAP = 0.10


def cents(price) -> int:
    return int(round(float(price) * 100))


def decided_price(price) -> bool:
    if price is None:
        return False
    value = float(price)
    return value <= DECIDED_LOW + 1e-9 or value >= DECIDED_HIGH - 1e-9


def book_gap(price, bid, ask):
    """Distance from our price to the nearer of the live bid and ask."""
    if price is None:
        return None
    quotes = []
    for value in (bid, ask):
        if value is None:
            continue
        quotes.append(abs(float(value) - float(price)))
    if not quotes:
        return None
    return min(quotes)


def stale_price(price, bid, ask) -> bool:
    gap = book_gap(price, bid, ask)
    return gap is not None and gap > STALE_GAP + 1e-9


def _size(trade) -> float | None:
    raw = trade.get("s")
    if raw is None:
        raw = trade.get("size")
    if raw is None:
        return None
    try:
        size = float(raw)
    except (TypeError, ValueError):
        return None
    if size <= 0:
        return None
    return size


def _token_ok(trade, token) -> bool:
    if token is None:
        return True
    return trade.get("token") == token


def maker_fill(trades, token, start: int, window: int, limit: float, stake: float, queue_ahead=None):
    """Fill at our bid, or return None.

    `queue_ahead` is the logged size at our bid, in contracts. None means
    the book did not say, and a touch of our price does not fill.
    """
    if window <= 0 or stake <= 0 or limit is None or float(limit) <= 0:
        return None
    deadline = int(start) + int(window)
    posted = int(start)
    our = float(stake) / float(limit)
    level = cents(limit)
    touched = 0.0
    touched_at = None
    for trade in trades or []:
        if not _token_ok(trade, token):
            continue
        try:
            stamp = int(trade["t"])
            price = float(trade["p"])
        except (KeyError, TypeError, ValueError):
            continue
        if stamp <= posted or stamp > deadline or price <= 0:
            continue
        trade_cents = cents(price)
        if trade_cents < level:
            return {"price": float(limit), "t": stamp, "fill_model": "bid", "how": "through"}
        size = _size(trade)
        if size is None:
            continue
        if trade_cents == level:
            touched += size
            touched_at = stamp
            if queue_ahead is not None and touched + 1e-9 >= our + float(queue_ahead):
                return {"price": float(limit), "t": touched_at, "fill_model": "bid", "how": "queue"}
    return None


def taker_fill(trades, action: int, deadline: int, limit: float, stake: float, side: str, bid=None, ask=None):
    """Buy `side` at the ask when later prints at that price cover `stake` dollars."""
    if deadline <= action or stake <= 0 or limit is None or float(limit) <= 0:
        return None
    price = float(limit)
    if decided_price(price) or stale_price(price, bid, ask):
        return None
    need = float(stake) / price
    level = cents(price)
    got = 0.0
    last_t = None
    for trade in sorted(trades or [], key=lambda item: item.get("t") or 0):
        if trade.get("side") != side:
            continue
        try:
            stamp = int(trade["t"])
            trade_price = float(trade["p"])
        except (KeyError, TypeError, ValueError):
            continue
        if stamp <= int(action) or stamp > int(deadline):
            continue
        if cents(trade_price) != level:
            continue
        size = _size(trade)
        if size is None:
            continue
        got += size
        last_t = stamp
        if got + 1e-9 >= need:
            break
    if last_t is None or got + 1e-9 < need:
        return None
    return {"price": price, "t": last_t, "dollars": float(stake), "how": "ask"}


def dollars_at(trades, token, start: int, window: int, limit: float) -> float:
    """Dollars printed at `limit` strictly after `start`, inside the window."""
    if window <= 0 or limit is None:
        return 0.0
    deadline = int(start) + int(window)
    level = cents(limit)
    total = 0.0
    for trade in trades or []:
        if not _token_ok(trade, token):
            continue
        try:
            stamp = int(trade["t"])
            price = float(trade["p"])
        except (KeyError, TypeError, ValueError):
            continue
        if stamp <= int(start) or stamp > deadline:
            continue
        if cents(price) != level:
            continue
        book_side = trade.get("side")
        if book_side in ("BUY", "SELL") and book_side != "BUY":
            continue
        size = _size(trade)
        if size is None:
            continue
        total += size * price
    return total


def bootstrap(values: list[float], seed: int, draws: int = 1000):
    """90% interval for the mean. The lower end is draw 50 of 1000, matching the studies."""
    count = len(values)
    if count < 20:
        return None
    import random

    rng = random.Random(seed)
    means = []
    for _draw in range(draws):
        total = 0.0
        for _pick in range(count):
            total += values[rng.randrange(count)]
        means.append(total / count)
    means.sort()
    low_at = max(0, int(draws * 0.05) - 1)
    high_at = min(draws - 1, int(draws * 0.95) - 1)
    return {"low": means[low_at], "high": means[high_at]}


def p_value(values: list[float], seed: int, draws: int = 4000) -> float:
    """One-sided p that the mean is no greater than zero. Empty samples do not pass."""
    count = len(values)
    if count < 2:
        return 1.0
    import random

    mean = sum(values) / count
    if mean <= 0:
        return 1.0
    centered = [value - mean for value in values]
    rng = random.Random(seed)
    extreme = 0
    for _draw in range(draws):
        total = 0.0
        for _pick in range(count):
            total += centered[rng.randrange(count)]
        if total / count >= mean - 1e-15:
            extreme += 1
    return (extreme + 1) / (draws + 1)


def benjamini_hochberg(p_values: list[float], fdr: float = 0.10) -> list[bool]:
    """True where the one-sided test is rejected at `fdr`. The list order is kept."""
    count = len(p_values)
    if count == 0:
        return []
    order = sorted(range(count), key=lambda index: p_values[index])
    passed = [False] * count
    cutoff = -1
    for rank, index in enumerate(order, start=1):
        if p_values[index] <= (rank / count) * fdr + 1e-15:
            cutoff = rank
    if cutoff < 0:
        return passed
    for rank, index in enumerate(order, start=1):
        if rank <= cutoff:
            passed[index] = True
    return passed
