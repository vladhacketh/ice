"""Find the Polymarket NHL market for one game. No key.

Gamma is the market list. Price history is the data API. A resolved
game's order book is gone, so the backtest reads that history instead.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import json
import urllib.parse

import fetch

GAMMA = "https://gamma-api.polymarket.com"
DATA = "https://data-api.polymarket.com"

# The NHL game series on Gamma. This is the id the /sports list published
# for sport "nhl" when this backtest was written.
NHL_SERIES_ID = "10346"


def fetch_json(url: str):
    """GET a URL and parse the JSON body."""
    return fetch.fetch_json(url, source="Polymarket")


def fetch_events_page(offset: int, limit: int = 50) -> list:
    """One page of NHL events, oldest games first in practice."""
    url = (
        f"{GAMMA}/events?series_id={NHL_SERIES_ID}"
        f"&limit={limit}&offset={offset}"
    )
    page = fetch_json(url)
    if not isinstance(page, list):
        return []
    return page


def fetch_price_history(token_id: str, start_ts: int, end_ts: int, fidelity: int = 2) -> list:
    """Price points for one outcome token between two unix times.

    fidelity is the step in minutes. The data API takes seconds, so the
    bucket is fidelity times 60 and never finer than one minute.
    `end_ts` is exclusive. A window longer than 15 days is rejected, so
    a longer look back has to be fetched in pieces. fidelity=2 is a
    point about every two minutes, which is enough to read a price
    15 minutes before puck drop.

    Returns the list callers already read: {"t": unix, "p": price}.
    A resolved market adds a 0 or 1 settlement tick at the end of the
    window. That tick is not a trade, so it is left out.
    """
    bucket = max(60, int(fidelity) * 60)
    rows = []
    cursor = None
    seen = set()
    while True:
        query = {
            "token_id": token_id,
            "start": int(start_ts),
            "end": int(end_ts),
            "bucket_seconds": bucket,
        }
        if cursor:
            query["cursor"] = cursor
        url = f"{DATA}/v2/prices-history?{urllib.parse.urlencode(query)}"
        payload = fetch_json(url)
        if not isinstance(payload, dict) or payload.get("error"):
            detail = payload.get("error") if isinstance(payload, dict) else "price history was not a page"
            raise RuntimeError(f"Polymarket price history failed for {token_id}: {detail}")
        page_rows = payload.get("data") or []
        if not isinstance(page_rows, list):
            raise RuntimeError(f"Polymarket price history was not a list for {token_id}")
        rows.extend(row for row in page_rows if isinstance(row, dict))
        page = payload.get("pagination") or {}
        if not page.get("has_more"):
            return _points(rows)
        nxt = page.get("next_cursor")
        if not nxt or nxt in seen:
            raise RuntimeError(f"Polymarket price history did not advance for {token_id}")
        seen.add(nxt)
        cursor = nxt


def _points(rows: list) -> list:
    """Map one history walk to {"t", "p"}, without a trailing settlement tick."""
    if len(rows) >= 2 and _settlement(rows[-1], rows[-2]):
        rows = rows[:-1]
    points = []
    for row in rows:
        stamp = row.get("timestamp")
        price = row.get("price")
        if stamp is None or price is None:
            continue
        points.append({"t": int(stamp), "p": float(price)})
    return points


def _settlement(last: dict, previous: dict) -> bool:
    """True when `last` is the payout tacked on after the real final tick.

    Both ticks report resolution_seconds 0. The payout is 0 or 1 and
    it is not the same price as the trade in front of it.
    """
    if last.get("resolution_seconds") != 0 or previous.get("resolution_seconds") != 0:
        return False
    try:
        price = float(last.get("price"))
        prior = float(previous.get("price"))
    except (TypeError, ValueError):
        return False
    if price not in (0.0, 1.0) or price == prior:
        return False
    return True


def parse_json_list(value):
    """Gamma sometimes returns a list, sometimes a JSON string of a list."""
    if isinstance(value, str):
        return json.loads(value)
    return value or []


def fetch_event_by_slug(slug: str) -> dict | None:
    """One event, or None if that slug does not exist."""
    events = fetch_json(f"{GAMMA}/events?slug={urllib.parse.quote(slug)}")
    if not events:
        return None
    return events[0]


def candidate_slugs(game: dict) -> list[str]:
    """Possible Polymarket slugs for an NHL game.

    The slug is nhl-{away}-{home}-{date}. The date is the UTC calendar
    day of puck drop, which can be the day after the NHL's local gameDate.
    Example: gameDate 2025-12-13, start 2025-12-14T00:00:00Z,
    slug nhl-edm-tor-2025-12-14.
    """
    away = game["awayTeam"]["abbrev"].lower()
    home = game["homeTeam"]["abbrev"].lower()
    dates = []
    utc_start = game.get("startTimeUTC") or ""
    if len(utc_start) >= 10:
        dates.append(utc_start[:10])
    local_date = game["gameDate"]
    if local_date not in dates:
        dates.append(local_date)
    return [f"nhl-{away}-{home}-{day}" for day in dates]


def title_has_both_teams(game: dict, event: dict) -> bool:
    title = (event.get("title") or "").casefold()
    away = game["awayTeam"]["commonName"]["default"].casefold()
    home = game["homeTeam"]["commonName"]["default"].casefold()
    return away in title and home in title


def same_game(game: dict, event: dict) -> bool:
    """True when the Polymarket event is this NHL game."""
    if not (event.get("slug") or "").startswith("nhl-"):
        return False
    if event.get("eventDate") != game["gameDate"]:
        return False
    return title_has_both_teams(game, event)


def find_event(game: dict) -> tuple[dict, str]:
    """Return the Gamma event and the slug that found it.

    Tries the direct slug first. If both date forms miss, searches by
    team name and refetches the matching slug.
    """
    for slug in candidate_slugs(game):
        event = fetch_event_by_slug(slug)
        if event and same_game(game, event):
            return event, slug

    away = game["awayTeam"]["commonName"]["default"]
    home = game["homeTeam"]["commonName"]["default"]
    query = urllib.parse.quote(f"{away} {home}")
    search = fetch_json(f"{GAMMA}/public-search?q={query}")
    for hit in search.get("events") or []:
        slug = hit.get("slug") or ""
        if not slug.startswith("nhl-"):
            continue
        if hit.get("eventDate") != game["gameDate"]:
            continue
        if not title_has_both_teams(game, hit):
            continue
        event = fetch_event_by_slug(slug)
        if event and same_game(game, event):
            return event, slug

    raise RuntimeError(
        "Polymarket has no NHL event that matches this game "
        f"({game['id']}, {game['gameDate']})."
    )


def moneyline(event: dict) -> dict | None:
    """The win/lose market, not the spread or the total."""
    for market in event.get("markets") or []:
        if market.get("sportsMarketType") == "moneyline":
            return market
    return None
