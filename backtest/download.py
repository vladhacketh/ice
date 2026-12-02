"""Download the raw NHL and Polymarket files the backtest needs.

Files land in data/raw/, which git does not track. Running this again
skips anything already saved.
"""

import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import cache
import constants
import nhl
import polymarket

WORKERS = 8
SLUG_RE = re.compile(r"^nhl-([a-z]+)-([a-z]+)-(\d{4}-\d{2}-\d{2})$")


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


def snapshots(history: list, puck_ts: int) -> dict | None:
    """Last price before puck drop, and a price about 24 hours earlier.

    The closing line here is the last trade before the game, not a trade
    after the puck drops. If the market opened inside the last day, the
    early price is the first trade instead.
    """
    points = []
    for item in history:
        stamp = item.get("t")
        price = item.get("p")
        if stamp is None or price is None or stamp >= puck_ts:
            continue
        points.append((stamp, float(price)))
    if not points:
        return None
    points.sort()
    close_stamp, close_price = points[-1]
    cutoff = puck_ts - 24 * 3600
    early_points = [price for stamp, price in points if stamp <= cutoff]
    if early_points:
        early = early_points[-1]
        kind = "24h"
    else:
        early = points[0][1]
        kind = "opening"
    return {
        "close": close_price,
        "early": early,
        "kind": kind,
        "close_age_hours": (puck_ts - close_stamp) / 3600.0,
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
        snap = snapshots(payload.get("history") or [], _puck_ts(game, info))
        if snap is None:
            continue
        row.update({
            "price_close": snap["close"],
            "price_early": snap["early"],
            "early_kind": snap["kind"],
            "close_age_hours": round(snap["close_age_hours"], 2),
        })
        found += 1
    return found


def download_all() -> dict:
    """Schedules, play-by-play, Polymarket events, and price histories."""
    games = download_schedules()
    download_play_by_play(games)
    print("Polymarket event list")
    events = download_events()
    matched = match_events(games, events)
    download_prices(games, matched)
    return {"games": games, "matched": matched}


if __name__ == "__main__":
    download_all()
