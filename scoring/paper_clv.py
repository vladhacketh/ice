"""Later prices for a live paper bet. This does not decide or reprice a fill.

Every live bet records the same contract's price five minutes after the
fill, and again at the end of that period (or the end of regulation, for
a game market). Closing-line value is the later price minus the fill.
A row that was already on the log before this stamp existed is marked
clv_backfill. Replay rows are left alone.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

FIVE_SECONDS = 300
# The 5-minute price is only a backfill when that mark was already past
# before this process could have been watching it.
BACKFILL_GRACE = 60

PERIOD_STRATEGIES = {
    "period winner",
    "period total",
    "Period 1 total at the start",
    "Third-period winner after a goal",
}


def _unix(text):
    if not text:
        return None
    import paper

    try:
        return int(paper._unix(str(text)))
    except (TypeError, ValueError):
        return None


def _is_bet(row: dict) -> bool:
    if row.get("replay"):
        return False
    if row.get("bet"):
        return True
    # A goal alert is the paper bet. A skip on the goal is not.
    return (
        row.get("delivery") == "log"
        and row.get("price") is not None
        and row.get("status") in ("open", "settled")
    )


def _contract(log: dict, row: dict):
    """('kalshi', ticker, 'yes'|'no') or ('poly', token, condition)."""
    ticker = row.get("ticker")
    side = row.get("side") or ""
    if ticker and side in ("yes", "no"):
        return ("kalshi", str(ticker), side)
    if row.get("strategy") == "kalshi moneyline" and side in ("home", "away"):
        import kalshi

        team = row.get("home") if side == "home" else row.get("away")
        date = row.get("date") or ""
        if not (date and row.get("away") and row.get("home") and team):
            return None
        return ("kalshi", kalshi.ticker(date, row["away"], row["home"], team), "yes")
    info = (log.get("games") or {}).get(str(row.get("game_id"))) or {}
    if side == "home" and info.get("token") and info.get("condition"):
        return ("poly", str(info["token"]), str(info["condition"]))
    if side == "away" and info.get("away_token") and info.get("condition"):
        return ("poly", str(info["away_token"]), str(info["condition"]))
    token = row.get("token")
    condition = row.get("condition") or info.get("condition")
    if token and condition:
        return ("poly", str(token), str(condition))
    return None


def _period_of(row: dict):
    """The period whose horn closes this contract. None means end of regulation."""
    ticker = str(row.get("ticker") or "")
    strategy = str(row.get("strategy") or "")
    period = row.get("period")
    period_market = strategy in PERIOD_STRATEGIES or "period" in strategy.lower()
    period_market = period_market or "PTOTAL" in ticker or _period_series(ticker)
    if not period_market:
        return None
    try:
        return int(period)
    except (TypeError, ValueError):
        return None


def _period_series(ticker: str) -> bool:
    # KXNHL1P-... is a period winner. KXNHL1PTOTAL is caught above.
    # KXNHLGAME is the game market and must not match.
    if not ticker.startswith("KXNHL") or ticker.startswith("KXNHLGAME"):
        return False
    rest = ticker[len("KXNHL"):]
    return len(rest) > 1 and rest[0] in "123" and rest[1] == "P"


def _last(trades, after: int, until: int):
    """Last print strictly after the fill and at or before `until`."""
    picked = None
    for trade in trades or []:
        stamp = trade.get("t")
        price = trade.get("p")
        if stamp is None or price is None:
            continue
        if stamp <= after or stamp > until:
            continue
        if picked is None or stamp >= picked[0]:
            picked = (stamp, float(price))
    if picked is None:
        return None
    return round(picked[1], 4)


def _fetch_quotes(contract, start: int, end: int):
    """Trades in (start, end], or None when the book does not answer."""
    kind, key, side = contract
    if end < start:
        end = start
    try:
        if kind == "kalshi":
            import paper_periods

            loaded = paper_periods.fetch_trades(key, start, end + 1)
            if loaded is None:
                return None
            trades, _complete = loaded
            which = "yes" if side == "yes" else "no"
            return [{"t": trade["t"], "p": trade[which]} for trade in trades or []]
        import alert

        token, condition = key, side
        trades, _complete = alert._trades(
            f"https://data-api.polymarket.com/v2/trades?condition={condition}&limit=1000",
            "Polymarket",
            start,
            end + 1,
            lambda row: alert._strip_poly(row, token, ""),
        )
        return [{"t": trade["t"], "p": trade["p"]} for trade in trades or []]
    except RuntimeError:
        return None


def _plays(log: dict, game_id: str, cache: dict):
    if game_id in cache:
        return cache[game_id]
    info = (log.get("games") or {}).get(game_id) or {}
    espn = info.get("espn_id")
    if not espn:
        cache[game_id] = None
        return None
    import paper_wave8

    try:
        plays = paper_wave8._plays(game_id, espn, {})
    except RuntimeError:
        plays = None
    cache[game_id] = plays
    return plays


def _horn(log: dict, row: dict, cache: dict):
    game_id = str(row.get("game_id"))
    plays = _plays(log, game_id, cache)
    if not plays:
        return None
    import paper_wave8

    _starts, ends = paper_wave8.period_marks(plays)
    period = _period_of(row)
    if period:
        return ends.get(period)
    return ends.get(3)


def _apply(row: dict, price, later):
    if later is None:
        return None
    return round(later - float(price), 4)


def _stamp_row(log, row: dict, now: int, quotes, horn_of, cache: dict) -> None:
    price = row.get("price")
    fill = _unix(row.get("fill_at"))
    if price is None or fill is None:
        return
    if "clv_backfill" not in row:
        row["clv_backfill"] = now >= fill + FIVE_SECONDS + BACKFILL_GRACE
    contract = _contract(log, row)
    if contract is None:
        row["price_5m_checked"] = True
        row["price_close_checked"] = True
        return
    if not row.get("price_5m_checked") and now >= fill + FIVE_SECONDS:
        trades = quotes(contract, fill, fill + FIVE_SECONDS)
        if trades is not None:
            later = _last(trades, fill, fill + FIVE_SECONDS)
            row["price_5m"] = later
            row["clv_5m"] = _apply(row, price, later)
            row["price_5m_checked"] = True
    if row.get("price_close_checked"):
        return
    horn = horn_of(log, row, cache)
    if horn is None or now < horn:
        return
    trades = quotes(contract, fill, horn)
    if trades is None:
        return
    later = _last(trades, fill, horn)
    row["price_close"] = later
    row["clv"] = _apply(row, price, later)
    row["price_close_checked"] = True


def stamp(log: dict, now: float, quotes=None, horn_of=None) -> None:
    """Fill closing prices on live bets. Leaves the fill price where it was."""
    now = int(now)
    quotes = quotes or _fetch_quotes
    horn_of = horn_of or _horn
    cache = {}
    rows = list(log.get("edges") or []) + list(log.get("alerts") or [])
    for row in rows:
        if not _is_bet(row):
            continue
        _stamp_row(log, row, now, quotes, horn_of, cache)
        book = row.get("kalshi")
        if isinstance(book, dict) and book.get("filled") and book.get("price") is not None:
            side = {
                "game_id": row.get("game_id"),
                "date": row.get("date"),
                "away": row.get("away"),
                "home": row.get("home"),
                "side": book.get("side") or row.get("side"),
                "strategy": "kalshi moneyline",
                "ticker": book.get("ticker"),
                "price": book.get("price"),
                "fill_at": book.get("fill_at") or row.get("fill_at"),
                "period": None,
            }
            for key in (
                "clv_backfill", "price_5m", "clv_5m", "price_5m_checked",
                "price_close", "clv", "price_close_checked",
            ):
                if key in book:
                    side[key] = book[key]
            _stamp_row(log, side, now, quotes, horn_of, cache)
            for key in (
                "clv_backfill", "price_5m", "clv_5m", "price_5m_checked",
                "price_close", "clv", "price_close_checked",
            ):
                if key in side:
                    book[key] = side[key]


def report(log: dict) -> None:
    rows = [
        row for row in (log.get("edges") or [])
        if row.get("bet") and not row.get("replay")
    ]
    closed = [row for row in rows if row.get("clv") is not None]
    backed = [row for row in closed if row.get("clv_backfill")]
    print(
        f"Closing line: {len(closed)} of {len(rows)} live bets have a close "
        f"({len(backed)} backfilled)."
    )
