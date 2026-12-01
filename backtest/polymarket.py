"""Find the Polymarket NHL market for one game. No key.

Gamma is the market list. CLOB is the order book and price history.
This file only reads Gamma. A resolved game's book is gone, so the
smoke test does not call CLOB.
"""

import json
import urllib.error
import urllib.parse
import urllib.request

GAMMA = "https://gamma-api.polymarket.com"
USER_AGENT = "Mozilla/5.0 (compatible; ICE/0.1; +https://github.com/vladhacketh/ice)"


def fetch_json(url: str):
    """GET a URL and parse the JSON body."""
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Polymarket returned HTTP {error.code} for {url}") from error
    except urllib.error.URLError as error:
        raise RuntimeError(f"Could not reach Polymarket ({url}): {error.reason}") from error
    return json.loads(raw.decode("utf-8"))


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
