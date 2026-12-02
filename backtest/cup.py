"""Stanley Cup chances from the stats that held up, and the futures prices.

Home ice in a series goes to the team with more regular-season points.
The bracket is the one the league publishes: division 2 plays 3, and the
better division winner plays the worse wild card. Later rounds stay in
the division, then the conference, then the final.

One standard deviation of rating is 0.35 log-odds. That scale was set
before any Cup result was scored. It is not fit to who won.

10,000 simulated brackets. Three finished Cups are not enough to prove
a model. The 2026/27 table is a preview, not a bet.
"""

import math
import random
from datetime import datetime, timezone

import cache
import constants
import fetch
import kalshi
import moneyball
import polymarket

SIMS = 10000
SEED = 5100
# One standard deviation better is 0.35 log-odds, about 9 points near a coin flip.
RATING_SCALE = 0.35
HOME = constants.HOME_LOG_ODDS

# Day before the trade deadline, then the last day of the regular season.
# The last day is the price we compare. March is context, not a second try.
SNAPSHOTS = {
    20232024: ("2024-03-07", "2024-04-18"),
    20242025: ("2025-03-06", "2025-04-17"),
    20252026: ("2026-03-05", "2026-04-16"),
}
STANDINGS_DAY = {
    20232024: "2024-04-18",
    20242025: "2025-04-17",
    20252026: "2026-04-16",
}
POLY_SLUGS = {
    20232024: "nhl-champion-2024",
    20242025: "stanley-cup-winner",
    20252026: "2026-nhl-stanley-cup-champion",
    20262027: "nhl-2027-champion-20260612185656162",
}
KALSHI_EVENT = {
    20232024: "KXNHL-24",
    20242025: "KXNHL-25",
    20252026: "KXNHL-26",
    20262027: "KXNHL-27",
}

# Names the futures markets use that are not the short club name.
ALIASES = {
    "utah hockey club": "UTA",
    "mammoth": "UTA",
    "coyotes": "ARI",
    "golden knights": "VGK",
    "blue jackets": "CBJ",
    "maple leafs": "TOR",
    "red wings": "DET",
    "blues": "STL",
}


def _sigmoid(value: float) -> float:
    value = max(-20.0, min(20.0, value))
    return 1.0 / (1.0 + math.exp(-value))


def game_probability(rating_for: float, rating_against: float, at_home: bool) -> float:
    logit = RATING_SCALE * (rating_for - rating_against)
    logit += HOME if at_home else -HOME
    return _sigmoid(logit)


def series_win_probability(p_home: float, p_away: float) -> float:
    """Chance the home-ice team wins a best of 7.

    Home, home, away, away, home, away, home. Stops when someone reaches 4.
    """
    pattern = (True, True, False, False, True, False, True)

    def walk(won: int, lost: int, index: int) -> float:
        if won == 4:
            return 1.0
        if lost == 4:
            return 0.0
        chance = p_home if pattern[index] else p_away
        return chance * walk(won + 1, lost, index + 1) + (1.0 - chance) * walk(won, lost + 1, index + 1)

    return walk(0, 0, 0)


def _better(left: dict, right: dict) -> bool:
    """True when `left` should have home ice, or the better wild-card spot."""
    if left["points"] != right["points"]:
        return left["points"] > right["points"]
    return left.get("league_rank", 99) < right.get("league_rank", 99)


def round_one(teams: list[dict]) -> list[tuple[dict, dict]]:
    """Eight first-round series. Each item is (home ice, visitor).

    East first, then West. Inside a conference the better division's
    series come first, and that division's two winners meet in round 2.
    The result of any series is not an input.
    """
    series = []
    for conference, divisions in (("E", ("A", "M")), ("W", ("C", "P"))):
        by_division = {}
        wild = []
        for team in teams:
            if team["conference"] != conference:
                continue
            if team["division"] in divisions and team["division_rank"] <= 3:
                by_division.setdefault(team["division"], []).append(team)
            elif team["wildcard"] > 0:
                wild.append(team)
        wild.sort(key=lambda team: team["wildcard"])
        if len(wild) < 2 or any(len(by_division.get(division, [])) < 3 for division in divisions):
            continue
        better_wild, worse_wild = wild[0], wild[1]
        winners = []
        for division in divisions:
            ranked = sorted(by_division[division], key=lambda team: team["division_rank"])
            winners.append(ranked[0])
        if _better(winners[1], winners[0]):
            winners = [winners[1], winners[0]]
        # Better division winner draws the worse wild card. Then that division's 2-vs-3.
        for winner, wild_card in ((winners[0], worse_wild), (winners[1], better_wild)):
            ranked = sorted(by_division[winner["division"]], key=lambda team: team["division_rank"])
            series.append(_ordered(winner, wild_card))
            series.append(_ordered(ranked[1], ranked[2]))
    return series


def _ordered(left: dict, right: dict) -> tuple[dict, dict]:
    if _better(left, right):
        return left, right
    return right, left


def _standings_rows(payload: dict) -> list[dict]:
    rows = []
    for row in payload.get("standings") or []:
        abbrev = row.get("teamAbbrev")
        if isinstance(abbrev, dict):
            abbrev = abbrev.get("default")
        rows.append({
            "abbrev": abbrev,
            "conference": row.get("conferenceAbbrev"),
            "division": row.get("divisionAbbrev"),
            "division_rank": row.get("divisionSequence") or 99,
            "wildcard": row.get("wildcardSequence") or 0,
            "points": row.get("points") or 0,
            "point_pct": row.get("pointPctg") or 0,
            "league_rank": row.get("leagueSequence") or 99,
        })
    return rows


def simulate(matchups: list[tuple[dict, dict]], ratings: dict, n: int = SIMS, seed: int = SEED) -> dict:
    """Share of simulations each team wins the Cup. Teams outside the bracket get nothing.

    `matchups` is eight series in order: two Atlantic, two Metro, two Central, two Pacific.
    Within a conference the division-winner series is first, then 2-vs-3, for each division.
    That pairing is what `round_one` returns. Winners of series 0 and 1 meet, 2 and 3, and so on.
    """
    if len(matchups) != 8:
        return {}
    rng = random.Random(seed)
    wins = {team["abbrev"]: 0 for pair in matchups for team in pair}

    def play(left: dict, right: dict) -> dict:
        host, visitor = (left, right) if _better(left, right) else (right, left)
        p_home = game_probability(ratings.get(host["abbrev"], 0.0), ratings.get(visitor["abbrev"], 0.0), True)
        p_away = game_probability(ratings.get(host["abbrev"], 0.0), ratings.get(visitor["abbrev"], 0.0), False)
        if rng.random() < series_win_probability(p_home, p_away):
            return host
        return visitor

    for _sim in range(n):
        first = [play(left, right) for left, right in matchups]
        second = [play(first[index], first[index + 1]) for index in (0, 2, 4, 6)]
        east = play(second[0], second[1])
        west = play(second[2], second[3])
        champ = play(east, west)
        wins[champ["abbrev"]] += 1
    return {team: count / n for team, count in wins.items()}


def _z(values: dict) -> dict:
    if len(values) < 2:
        return {team: 0.0 for team in values}
    mean = sum(values.values()) / len(values)
    spread = (sum((value - mean) ** 2 for value in values.values()) / len(values)) ** 0.5
    if spread == 0:
        return {team: 0.0 for team in values}
    return {team: (value - mean) / spread for team, value in values.items()}


def ratings_from(rates: dict, held: list[str], points: dict) -> dict:
    """Average z-score of the stats that held up. Points percentage if none did."""
    if not held:
        return _z(points)
    scores = {team: [] for team in rates}
    for key in held:
        raw = {team: row[key] for team, row in rates.items() if row.get(key) is not None}
        for team, value in _z(raw).items():
            scores[team].append(value)
    return {team: (sum(values) / len(values) if values else 0.0) for team, values in scores.items()}


def rounds_won(season: int) -> dict:
    """How many series each team won. Missing the playoffs is zero. The Cup is 4."""
    payload = _carousel(season)
    if not payload:
        return {}
    names = {}
    wins = {}
    for rnd in payload.get("rounds") or []:
        for series in rnd.get("series") or []:
            for side in ("topSeed", "bottomSeed"):
                seed = series.get(side) or {}
                if seed.get("abbrev") and seed.get("id") is not None:
                    names[seed["id"]] = seed["abbrev"]
            winner = series.get("winningTeamId")
            abbrev = names.get(winner)
            if abbrev:
                wins[abbrev] = wins.get(abbrev, 0) + 1
    return wins


def _carousel(season: int) -> dict | None:
    relative = f"nhl/playoffs/{season}.json"
    cached = cache.load_json(relative)
    if cached:
        return cached
    payload = fetch.fetch_json(
        f"https://api-web.nhle.com/v1/playoff-series/carousel/{season}",
        source="NHL",
    )
    cache.save_json(relative, payload, pretty=False)
    return payload


def _standings(season: int) -> list[dict]:
    if season == 20262027:
        relative = "nhl/standings/now.json"
        try:
            payload = fetch.fetch_json("https://api-web.nhle.com/v1/standings/now", source="NHL")
            cache.save_json(relative, payload, pretty=False)
        except RuntimeError:
            payload = cache.load_json(relative) or {}
        return _standings_rows(payload)
    day = STANDINGS_DAY[season]
    payload = cache.load_json(f"nhl/standings/{day}.json")
    if not payload:
        payload = fetch.fetch_json(f"https://api-web.nhle.com/v1/standings/{day}", source="NHL")
        cache.save_json(f"nhl/standings/{day}.json", payload, pretty=False)
    return _standings_rows(payload)


def _team_from_text(text: str, names: dict) -> str | None:
    folded = (text or "").casefold()
    for alias, abbrev in ALIASES.items():
        if alias in folded:
            return abbrev
    best = None
    for abbrev, name in names.items():
        if name and name.casefold() in folded:
            if best is None or len(name) > len(best[1]):
                best = (abbrev, name)
    if best:
        return best[0]
    return None


def _names(records: list[dict]) -> dict:
    names = {}
    for record in records:
        names[record["home"]] = record["home_name"]
        names[record["away"]] = record["away_name"]
    return names


def _poly_event(season: int) -> dict | None:
    slug = POLY_SLUGS[season]
    relative = f"polymarket/cups/{slug}.json"
    if season != 20262027:
        cached = cache.load_json(relative)
        if cached:
            return cached
    try:
        event = polymarket.fetch_event_by_slug(slug)
    except RuntimeError:
        event = None
    if event:
        cache.save_json(relative, event, pretty=False)
    return event or cache.load_json(relative)


def _price_on(token: str, day: str) -> float | None:
    """Last trade on that UTC date. A later day cannot leak in."""
    start = int(datetime.fromisoformat(day + "T00:00:00+00:00").timestamp()) - 2 * 86400
    end = int(datetime.fromisoformat(day + "T23:59:59+00:00").timestamp())
    relative = f"polymarket/cups/prices/{token}-{day}.json"
    cached = cache.load_json(relative)
    if cached is None:
        try:
            history = polymarket.fetch_price_history(token, start, end, fidelity=60)
        except RuntimeError:
            history = []
        cached = {"history": history}
        cache.save_json(relative, cached, pretty=False)
    last = None
    for point in cached.get("history") or []:
        stamp = point.get("t")
        price = point.get("p")
        if stamp is None or price is None or stamp > end:
            continue
        last = float(price)
    return last


def _poly_prices(event: dict, names: dict, day: str | None) -> dict:
    """Team -> price. `day` None means the price printed on the market right now."""
    prices = {}
    if not event:
        return prices
    for market in event.get("markets") or []:
        text = " ".join([
            market.get("groupItemTitle") or "",
            market.get("question") or "",
            " ".join(str(item) for item in polymarket.parse_json_list(market.get("outcomes"))),
        ])
        abbrev = _team_from_text(text, names)
        if not abbrev:
            continue
        if day is None:
            raw = polymarket.parse_json_list(market.get("outcomePrices"))
            try:
                prices[abbrev] = float(raw[0])
            except (TypeError, ValueError, IndexError):
                continue
            continue
        tokens = polymarket.parse_json_list(market.get("clobTokenIds"))
        if not tokens:
            continue
        price = _price_on(str(tokens[0]), day)
        if price is not None:
            prices[abbrev] = price
    return prices


def _kalshi_markets(season: int) -> list[dict]:
    """Settled Cups are on the historical market list. The current one is on the live event."""
    event_ticker = KALSHI_EVENT[season]
    relative = f"kalshi/cups/{event_ticker}.json"
    if season != 20262027:
        cached = cache.load_json(relative)
        if cached and cached.get("markets"):
            return cached["markets"]
    markets = []
    if season == 20262027:
        payload = kalshi._get(f"{kalshi.BASE}/events/{event_ticker}") or {}
        markets = payload.get("markets") or []
    if not markets:
        payload = kalshi._get(f"{kalshi.BASE}/historical/markets?event_ticker={event_ticker}&limit=100") or {}
        markets = payload.get("markets") or []
    if markets:
        cache.save_json(relative, {"markets": markets}, pretty=False)
    return markets


def _kalshi_prices(season: int, day: str | None) -> dict:
    markets = _kalshi_markets(season)
    prices = {}
    for market in markets:
        ticker = market.get("ticker") or ""
        code = ticker.split("-")[-1]
        abbrev = {value: key for key, value in kalshi.TEAM_CODE.items()}.get(code, code)
        if day is None:
            raw = market.get("last_price_dollars") or market.get("yes_bid_dollars") or market.get("last_price")
            try:
                prices[abbrev] = float(raw)
            except (TypeError, ValueError):
                continue
            continue
        start = int(datetime.fromisoformat(day + "T00:00:00+00:00").timestamp())
        end = start + 86400
        candle_path = f"kalshi/cups/{ticker}-{day}.json"
        candles = cache.load_json(candle_path)
        if candles is None:
            payload = kalshi._get(
                f"{kalshi.BASE}/historical/markets/{ticker}/candlesticks"
                f"?start_ts={start}&end_ts={end}&period_interval=1440"
            )
            if payload is None:
                payload = kalshi._get(
                    f"{kalshi.BASE}/markets/{ticker}/candlesticks"
                    f"?start_ts={start}&end_ts={end}&period_interval=1440"
                )
            candles = payload or {"candlesticks": []}
            cache.save_json(candle_path, candles, pretty=False)
        last, _ask = kalshi.price_at(candles.get("candlesticks") or [], end)
        if last is not None:
            prices[abbrev] = last
    return prices


def _winner(season: int) -> str | None:
    wins = rounds_won(season)
    if not wins:
        return None
    best = max(wins.values())
    champs = [team for team, count in wins.items() if count == best]
    if len(champs) == 1 and best >= 4:
        return champs[0]
    return None


def _rank(chances: dict, team: str) -> int | None:
    if team not in chances:
        return None
    ordered = sorted(chances, key=lambda name: (-chances[name], name))
    return ordered.index(team) + 1


def _backtest_row(season: int, records, held, names) -> dict:
    standings = _standings(season)
    rates = moneyball.season_rates(records, season)
    points = {row["abbrev"]: row["point_pct"] for row in standings}
    rating = ratings_from(rates, held, points)
    matchups = round_one(standings)
    chances = simulate(matchups, rating)
    winner = _winner(season)
    end_day = SNAPSHOTS[season][1]
    march_day = SNAPSHOTS[season][0]
    poly_end = _poly_prices(_poly_event(season), names, end_day)
    poly_march = _poly_prices(_poly_event(season), names, march_day)
    kalshi_end = _kalshi_prices(season, end_day)
    return {
        "season": f"{str(season)[:4]}/{str(season)[6:]}",
        "winner": winner,
        "model": None if winner is None else round(chances.get(winner, 0.0), 4),
        "model_rank": _rank(chances, winner) if winner else None,
        "polymarket": None if winner is None or winner not in poly_end else round(poly_end[winner], 4),
        "polymarket_rank": _rank(poly_end, winner) if winner else None,
        "polymarket_march": None if winner is None or winner not in poly_march else round(poly_march[winner], 4),
        "kalshi": None if winner is None or winner not in kalshi_end else round(kalshi_end[winner], 4),
        "kalshi_rank": _rank(kalshi_end, winner) if winner else None,
        "field": len(chances),
        "rating": "points" if not held else "stats",
    }


def _preview(records, held, names) -> dict:
    season = 20262027
    standings = _standings(season)
    rates = moneyball.season_rates(records, season)
    points = {row["abbrev"]: row["point_pct"] for row in standings}
    rating = ratings_from(rates, held, points)
    matchups = round_one(standings)
    chances = simulate(matchups, rating)
    poly = _poly_prices(_poly_event(season), names, None)
    kalshi_now = _kalshi_prices(season, None)
    rows = []
    teams = set(chances) | set(poly) | set(kalshi_now)
    for team in teams:
        rows.append({
            "team": team,
            "model": round(chances.get(team, 0.0), 4),
            "polymarket": None if team not in poly else round(poly[team], 4),
            "kalshi": None if team not in kalshi_now else round(kalshi_now[team], 4),
        })
    rows.sort(key=lambda row: (-row["model"], row["team"]))
    return {
        "label": "Not a bet. If the 2026/27 season ended on 2 December 2026. Prices are the ones on the page that day.",
        "rating": "points" if not held else "stats",
        "held": held,
        "rows": rows[:16],
    }


def all_rounds(records: list[dict]) -> dict:
    """(season, team) -> series won, for the first-half study's playoff column."""
    found = {}
    for season in SNAPSHOTS:
        for team, count in rounds_won(season).items():
            found[(season, team)] = count
    return found


def study(records: list[dict], held: list[str]) -> dict:
    print("Stanley Cup")
    names = _names(records)
    rows = [_backtest_row(season, records, held, names) for season in (20232024, 20242025, 20252026)]
    preview = _preview(records, held, names)
    bits = []
    for row in rows:
        price = row["polymarket"]
        price_text = "no Polymarket price" if price is None else f"Polymarket {price:.1%}"
        model = row["model"]
        model_text = "no model" if model is None else f"our number {model:.1%}"
        bits.append(f"{row['season']} {row['winner'] or 'unknown winner'}: {model_text}, {price_text}.")
    used = "point percentage" if not held else "the stats that held up (" + ", ".join(held) + ")"
    finding = (
        f"The rating is {used}. Three Cups is not a test that can prove anything. "
        + " ".join(bits)
        + " The 2026/27 table is a preview, not a bet."
    )
    return {"finding": finding, "rows": rows, "preview": preview, "held": held}
