"""Download the raw NHL and Polymarket files the backtest needs.

Files land in data/raw/, which git does not track. Running this again
skips anything already saved.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import re
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import cache
import constants
import fetch
import nhl
import polymarket

WORKERS = 8
SLUG_RE = re.compile(r"^nhl-([a-z]+)-([a-z]+)-(\d{4}-\d{2}-\d{2})$")
# The price API rejects a window much longer than 14 days.
LISTING_WINDOW_DAYS = 13
# A first trade this far after the window opened is the real listing.
LISTING_GAP_SECONDS = 6 * 3600


def _cached(relative_path: str, url: str, loader):
    if cache.exists(relative_path):
        return cache.load_json(relative_path)
    payload = loader()
    cache.save_json(relative_path, payload, pretty=False)
    return payload


def download_schedules() -> list[dict]:
    """Every finished regular-season game in the prior season and the test season."""
    games = []
    seen = set()
    jobs = []
    for season in (constants.PRIOR_SEASON, constants.TEST_SEASON):
        for team in constants.TEAMS:
            jobs.append((season, team))

    def one(job):
        season, team = job
        relative = f"nhl/schedule/{season}/{team}.json"
        url = f"{nhl.NHL_WEB}/v1/club-schedule-season/{team}/{season}"
        return season, _cached(relative, url, lambda: nhl.fetch_json(url))

    print(f"Schedules: {len(jobs)} team-seasons")
    with ThreadPoolExecutor(WORKERS) as pool:
        for season, payload in pool.map(one, jobs):
            for game in payload.get("games") or []:
                if not nhl.is_final_regular_season(game, season):
                    continue
                if game["id"] in seen:
                    continue
                seen.add(game["id"])
                games.append(_slim_game(game))
    games.sort(key=lambda game: (game["date"], game["id"]))
    prior = sum(1 for game in games if game["season"] == constants.PRIOR_SEASON)
    test = sum(1 for game in games if game["season"] == constants.TEST_SEASON)
    print(f"  {prior} games in 2024/25, {test} games in 2025/26")
    return games


def _slim_game(game: dict) -> dict:
    away = game["awayTeam"]
    home = game["homeTeam"]
    return {
        "id": game["id"],
        "season": game["season"],
        "date": game["gameDate"],
        "start": game.get("startTimeUTC") or "",
        "away_id": away["id"],
        "home_id": home["id"],
        "away_abbrev": away["abbrev"],
        "home_abbrev": home["abbrev"],
        "away_name": away["commonName"]["default"],
        "home_name": home["commonName"]["default"],
        "away_score": away.get("score"),
        "home_score": home.get("score"),
    }


def download_play_by_play(games: list[dict]) -> int:
    """Save each game's play-by-play. Returns how many files were missing."""
    missing = []
    for game in games:
        relative = f"nhl/pbp/{game['id']}.json"
        if not cache.exists(relative):
            missing.append(game["id"])
    print(f"Play-by-play: {len(games) - len(missing)} cached, {len(missing)} to fetch")
    if not missing:
        return 0

    done = 0

    def one(game_id: int):
        relative = f"nhl/pbp/{game_id}.json"
        url = f"{nhl.NHL_WEB}/v1/gamecenter/{game_id}/play-by-play"
        _cached(relative, url, lambda: nhl.fetch_json(url))
        return game_id

    with ThreadPoolExecutor(WORKERS) as pool:
        futures = [pool.submit(one, game_id) for game_id in missing]
        for future in as_completed(futures):
            future.result()
            done += 1
            if done % 100 == 0 or done == len(missing):
                print(f"  fetched {done}/{len(missing)}")
    return len(missing)


def download_events() -> list[dict]:
    """NHL events from Polymarket, paged, cached one page at a time."""
    events = []
    offset = 0
    while offset <= 3000:
        relative = f"polymarket/events/series-{polymarket.NHL_SERIES_ID}-{offset}.json"
        page = _cached(
            relative,
            "",
            lambda offset=offset: polymarket.fetch_events_page(offset),
        )
        if not page:
            break
        events.extend(page)
        print(f"  Polymarket events page offset {offset}: {len(page)}")
        if len(page) < 50:
            break
        offset += 50
    print(f"  {len(events)} Polymarket events in the NHL series")
    return events


def _abbrev(code: str) -> str:
    code = code.lower()
    if code in constants.POLYMARKET_ABBREV:
        return constants.POLYMARKET_ABBREV[code]
    upper = code.upper()
    if upper in constants.TEAMS:
        return upper
    return upper


def _name_hit(label: str, team_name: str) -> bool:
    label = label.casefold().replace(".", "")
    name = team_name.casefold().replace(".", "")
    if not label or not name:
        return False
    return name in label or label in name


def match_events(games: list[dict], events: list[dict]) -> dict:
    """Map a 2025/26 game id to its Polymarket moneyline.

    The slug date is often the UTC day, which can be the day after the
    NHL's local gameDate. eventDate on Gamma matches the local date.
    """
    by_teams_date = {}
    for game in games:
        if game["season"] != constants.TEST_SEASON:
            continue
        utc_day = game["start"][:10]
        for day in {game["date"], utc_day}:
            by_teams_date[(game["away_abbrev"], game["home_abbrev"], day)] = game["id"]

    matched = {}
    for event in events:
        slug = event.get("slug") or ""
        found = SLUG_RE.match(slug)
        if not found:
            continue
        away = _abbrev(found.group(1))
        home = _abbrev(found.group(2))
        slug_day = found.group(3)
        market = polymarket.moneyline(event)
        if market is None:
            continue
        game_id = by_teams_date.get((away, home, slug_day))
        event_day = event.get("eventDate") or ""
        if game_id is None and event_day:
            game_id = by_teams_date.get((away, home, event_day))
        if game_id is None:
            continue
        # Prefer the event whose title names both clubs, when two slugs collide.
        title = event.get("title") or ""
        game = next(game for game in games if game["id"] == game_id)
        title_ok = _name_hit(title, game["away_name"]) and _name_hit(title, game["home_name"])
        previous = matched.get(game_id)
        if previous and previous["title_ok"] and not title_ok:
            continue
        matched[game_id] = {
            "slug": slug,
            "title": title,
            "title_ok": title_ok,
            "market": market,
            "game_start": market.get("gameStartTime") or event.get("startTime") or game["start"],
        }
    test_games = [game for game in games if game["season"] == constants.TEST_SEASON]
    print(f"  matched {len(matched)} of {len(test_games)} regular-season games to a moneyline")
    return matched


def home_token(market: dict, home_name: str, away_name: str) -> str | None:
    """The CLOB token for the home team winning."""
    outcomes = polymarket.parse_json_list(market.get("outcomes"))
    tokens = polymarket.parse_json_list(market.get("clobTokenIds"))
    if len(outcomes) != len(tokens) or not tokens:
        return None
    for outcome, token in zip(outcomes, tokens):
        if _name_hit(str(outcome), home_name) and not _name_hit(str(outcome), away_name):
            return str(token)
    # Game moneylines list the away team first and the home team second.
    if len(tokens) >= 2:
        return str(tokens[1])
    return str(tokens[0])


def _puck_ts(game: dict, info: dict) -> int:
    text = (info.get("game_start") or game["start"] or "").replace(" ", "T")
    if text.endswith("+00"):
        text = text[:-3] + "+00:00"
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        moment = datetime.fromisoformat(game["start"].replace("Z", "+00:00"))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return int(moment.timestamp())


def download_prices(games: list[dict], matched: dict) -> int:
    """Price history for the home-team token. Returns how many were fetched."""
    jobs = []
    for game in games:
        if game["season"] != constants.TEST_SEASON:
            continue
        info = matched.get(game["id"])
        if not info:
            continue
        token = home_token(info["market"], game["home_name"], game["away_name"])
        if not token:
            continue
        relative = f"polymarket/prices/{token}.json"
        if cache.exists(relative):
            continue
        puck = _puck_ts(game, info)
        jobs.append((relative, token, puck - 4 * 24 * 3600, puck))

    print(f"Price histories: {len(jobs)} to fetch")
    if not jobs:
        return 0

    done = 0

    def one(job):
        relative, token, start_ts, end_ts = job
        history = polymarket.fetch_price_history(token, start_ts, end_ts)
        cache.save_json(relative, {"history": history}, pretty=False)
        return relative

    with ThreadPoolExecutor(WORKERS) as pool:
        futures = [pool.submit(one, job) for job in jobs]
        for future in as_completed(futures):
            future.result()
            done += 1
            if done % 100 == 0 or done == len(jobs):
                print(f"  fetched {done}/{len(jobs)}")
    return len(jobs)


def _listing_is_complete(history: list, start_ts: int) -> bool:
    """True when this window contains the first trade, or has no trades."""
    if not history:
        return True
    first = min(item["t"] for item in history if item.get("t") is not None)
    return first - start_ts >= LISTING_GAP_SECONDS


def download_listing(games: list[dict], matched: dict) -> int:
    """One more 13-day piece of coarse history, walking back toward the listing.

    The two-minute file covers the last four days. These markets open
    about four weeks earlier, and one request cannot span that. Call this
    again until it returns 0. Each pass fetches the next missing piece.
    """
    jobs = []
    for game in games:
        if game["season"] != constants.TEST_SEASON:
            continue
        info = matched.get(game["id"])
        if not info:
            continue
        token = home_token(info["market"], game["home_name"], game["away_name"])
        if not token:
            continue
        puck = _puck_ts(game, info)
        end = puck - 4 * 24 * 3600
        for step in range(4):
            start = end - LISTING_WINDOW_DAYS * 24 * 3600
            relative = f"polymarket/listing/{token}-{step}.json"
            if not cache.exists(relative):
                jobs.append((relative, token, start, end))
                break
            saved = cache.load_json(relative) or {}
            if _listing_is_complete(saved.get("history") or [], start):
                break
            end = start

    print(f"Listing history: {len(jobs)} windows to fetch")
    if not jobs:
        return 0

    done = 0

    def one(job):
        relative, token, start, end = job
        history = polymarket.fetch_price_history(token, start, end, fidelity=60)
        cache.save_json(relative, {"history": history, "start": start, "end": end}, pretty=False)

    with ThreadPoolExecutor(WORKERS) as pool:
        futures = [pool.submit(one, job) for job in jobs]
        for future in as_completed(futures):
            future.result()
            done += 1
            if done % 200 == 0 or done == len(jobs):
                print(f"  fetched {done}/{len(jobs)}")
    return len(jobs)


def listing_history(token: str) -> list:
    """Saved points from before the two-minute file, oldest window last in the walk."""
    points = []
    for step in range(4):
        payload = cache.load_json(f"polymarket/listing/{token}-{step}.json")
        if not payload:
            break
        points.extend(payload.get("history") or [])
    return points


# Last trade at or before each of these moments. "open" is filled in
# from the earliest trade we can see, which may sit outside `history`.
SNAPSHOTS = (
    ("open", None),
    ("h24", 24 * 3600),
    ("h12", 12 * 3600),
    ("h6", 6 * 3600),
    ("h3", 3 * 3600),
    ("h1", 3600),
    ("m15", 15 * 60),
    ("close", 0),
)


def _points_before(history: list, puck_ts: int) -> list[tuple[int, float]]:
    points = []
    for item in history or []:
        stamp = item.get("t")
        price = item.get("p")
        if stamp is None or price is None or stamp >= puck_ts:
            continue
        points.append((int(stamp), float(price)))
    points.sort()
    return points


def snapshots(history: list, puck_ts: int, earlier: list | None = None) -> dict | None:
    """Prices at fixed times before puck drop.

    The closing line is the last trade before the game, not a trade
    after the puck drops. A snapshot at 15 minutes uses the last trade
    at or before that minute, never a later one. If the market had no
    trade yet, that snapshot is missing.

    `earlier` is coarser history from before the two-minute file. It is
    how we find the real first trade. The two-minute file itself starts
    four days out, and these markets are listed before that.
    """
    fine = _points_before(history, puck_ts)
    if not fine:
        return None
    opening_points = _points_before(earlier, puck_ts) + fine
    close_stamp, close_price = fine[-1]
    prices = {}
    age_minutes = {}
    for name, seconds in SNAPSHOTS:
        if name == "open":
            stamp, price = opening_points[0]
            prices[name] = price
            age_minutes[name] = 0.0
            continue
        cutoff = puck_ts - seconds
        chosen = None
        for stamp, price in fine:
            if stamp <= cutoff:
                chosen = (stamp, price)
            else:
                break
        if chosen is None:
            prices[name] = None
            age_minutes[name] = None
            continue
        stamp, price = chosen
        prices[name] = price
        age_minutes[name] = (cutoff - stamp) / 60.0

    cutoff = puck_ts - 24 * 3600
    early_points = [price for stamp, price in fine if stamp <= cutoff]
    if early_points:
        early = early_points[-1]
        kind = "24h"
    else:
        early = fine[0][1]
        kind = "opening"
    listed_in_fine_file = opening_points[0][0] == fine[0][0]
    return {
        "close": close_price,
        "early": early,
        "kind": kind,
        "close_age_hours": (puck_ts - close_stamp) / 3600.0,
        "prices": prices,
        "age_minutes": age_minutes,
        "open_is_listing": not listed_in_fine_file,
        "open_hours_before_puck": (puck_ts - opening_points[0][0]) / 3600.0,
    }


def attach_prices(rows: list[dict], games: list[dict], matched: dict) -> int:
    """Copy pre-game prices onto feature rows. Returns how many games got a price."""
    by_id = {game["id"]: game for game in games}
    found = 0
    for row in rows:
        row["price_close"] = None
        row["price_early"] = None
        row["early_kind"] = None
        row["close_age_hours"] = None
        info = matched.get(row["game_id"])
        if not info:
            continue
        game = by_id[row["game_id"]]
        token = home_token(info["market"], game["home_name"], game["away_name"])
        if not token:
            continue
        payload = cache.load_json(f"polymarket/prices/{token}.json")
        if not payload:
            continue
        snap = snapshots(
            payload.get("history") or [],
            _puck_ts(game, info),
            listing_history(token),
        )
        if snap is None:
            continue
        row.update({
            "price_close": snap["close"],
            "price_early": snap["early"],
            "early_kind": snap["kind"],
            "close_age_hours": round(snap["close_age_hours"], 2),
            "prices": snap["prices"],
            "price_age_minutes": snap["age_minutes"],
            "open_is_listing": snap["open_is_listing"],
            "open_hours_before_puck": round(snap["open_hours_before_puck"], 1),
        })
        found += 1
    return found


def pregame_dollars(trades: list, puck_ts: int, early_ts: int) -> tuple[float, float]:
    """Dollars traded before puck drop, and the part traded before `early_ts`.

    A trade at or after puck drop is the game itself. It does not count.
    """
    total = 0.0
    early = 0.0
    for trade in trades:
        stamp = int(trade["timestamp"])
        if stamp >= puck_ts:
            continue
        dollars = float(trade["size"]) * float(trade["price"])
        total += dollars
        if stamp < early_ts:
            early += dollars
    return total, early


def download_pregame_volume(games: list[dict], matched: dict) -> int:
    """Sum pre-game dollars from the public trade list.

    The volume number on the market page includes trading after the
    puck drops, which would leak into a "thin market" split. The trade
    list also carries wallet addresses, so we keep the total only.
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    jobs = []
    for game in games:
        if game["season"] != constants.TEST_SEASON:
            continue
        info = matched.get(game["id"])
        if not info:
            continue
        condition = (info["market"].get("conditionId") or info["market"].get("condition_id") or "")
        if not condition:
            continue
        relative = f"polymarket/pregame-volume/{condition}.json"
        if cache.exists(relative):
            continue
        jobs.append((relative, condition, _puck_ts(game, info)))

    print(f"Pre-game volume: {len(jobs)} markets to fetch")
    if not jobs:
        return 0

    def one(job):
        relative, condition, puck = job
        cursor = None
        pages = 0
        trades = []
        complete = False
        while pages < 40:
            url = f"https://data-api.polymarket.com/v2/trades?condition={condition}&limit=1000"
            if cursor:
                url += "&cursor=" + urllib.parse.quote(cursor, safe="")
            payload = fetch.fetch_json(url, "Polymarket")
            rows = payload.get("data") or []
            pages += 1
            trades.extend(rows)
            page = payload.get("pagination") or {}
            cursor = page.get("next_cursor") or payload.get("next_cursor")
            has_more = page.get("has_more", bool(cursor))
            if not rows or not cursor or not has_more:
                complete = True
                break
        else:
            complete = False
        total, early = pregame_dollars(trades, puck, puck - 12 * 3600)
        cache.save_json(
            relative,
            {
                "complete": complete,
                "pregame_usdc": round(total, 2),
                "volume_before_12h": round(early, 2),
                "trades_seen": len(trades),
                "puck": puck,
            },
            pretty=False,
        )
        return complete

    done = 0
    with ThreadPoolExecutor(4) as pool:
        futures = [pool.submit(one, job) for job in jobs]
        for future in as_completed(futures):
            future.result()
            done += 1
            if done % 200 == 0 or done == len(jobs):
                print(f"  fetched {done}/{len(jobs)}")
    return len(jobs)


def attach_strategy_inputs(rows: list[dict], games: list[dict], matched: dict) -> None:
    """Copy Kalshi prices, the Polymarket fee, and pre-game volume onto each row."""
    import kalshi

    by_id = {game["id"]: game for game in games}
    for row in rows:
        row["poly_fee_rate"] = 0.0
        row["pregame_volume"] = None
        row["volume_before_12h"] = None
        row["kalshi_home"] = None
        row["kalshi_away"] = None
        row["kalshi_home_ask"] = None
        row["kalshi_away_ask"] = None
        game = by_id.get(row["game_id"])
        if not game:
            continue
        info = matched.get(row["game_id"])
        if info:
            market = info["market"]
            if market.get("feesEnabled"):
                schedule = market.get("feeSchedule") or {}
                try:
                    row["poly_fee_rate"] = float(schedule.get("rate") or 0.0)
                except (TypeError, ValueError):
                    row["poly_fee_rate"] = 0.0
            condition = market.get("conditionId") or market.get("condition_id")
            if condition:
                volume = cache.load_json(f"polymarket/pregame-volume/{condition}.json")
                if volume and volume.get("complete"):
                    row["pregame_volume"] = volume.get("pregame_usdc")
                    row["volume_before_12h"] = volume.get("volume_before_12h")
        home = kalshi.load_side(game, game["home_abbrev"])
        away = kalshi.load_side(game, game["away_abbrev"])
        if home:
            row["kalshi_home"] = home["prices"]
            row["kalshi_home_ask"] = home["asks"]
        if away:
            row["kalshi_away"] = away["prices"]
            row["kalshi_away_ask"] = away["asks"]


def download_all() -> dict:
    """Schedules, play-by-play, Polymarket events, and price histories."""
    import kalshi

    games = download_schedules()
    download_play_by_play(games)
    print("Polymarket event list")
    events = download_events()
    matched = match_events(games, events)
    download_prices(games, matched)
    # A few passes: each one walks 13 days further back, then stops.
    while download_listing(games, matched):
        pass
    kalshi.download_markets(games, matched)
    download_pregame_volume(games, matched)
    return {"games": games, "matched": matched}


if __name__ == "__main__":
    download_all()
