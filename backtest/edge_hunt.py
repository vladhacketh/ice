"""Six in-game moments, scored only after the rules were frozen.

The cutoffs live in studies/edge-hunt-live-rules.md. They were written
before this file counted a bet. A later edit may fix a bad read of a
file. It may not move a cutoff, a fee, or the verdict rule.

Polymarket is the book in the verdict. Kalshi is the same moment,
except the two-book idea, which needs both. No order is sent.
"""

import bisect
import json
import math
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import cache
import download
import evaluate
import execute
import fetch
import kalshi
import lines
import live
import nhl
import paper
import polymarket
import strategies
import timing

# Frozen in studies/edge-hunt-live-rules.md. Do not retune these.
ACT_DELAY = 45
FILL_WINDOW = 60
STAKE = 50.0
EDGE = 0.08
BOOK_SUM = 0.92
SHOCK_MOVE = 0.10
SHOCK_MIN_AGE = 30
SHOCK_MAX_AGE = 90
SHOCK_GOAL_PAD = 120
GOAL_GAP = 120
STALE_SECONDS = 180
CLV_AFTER = 300
EMPTY_ELAPSED = 15 * 60
BOOK_EVERY = 60
BOOK_STALE = 60
MIN_BETS = 20
PAGE_CAP = 40
SEED = 7100
WORKERS = 8

SEASONS = (20252026, 20262027)
IDEA_ORDER = ("power", "empty", "review", "shock", "books", "rest")

# NHL name "Mammoth", Polymarket name "Utah". A label, not a cutoff.
HOME_ALIASES = {"UTA": ("Utah", "Mammoth", "Hockey Club")}

RULES_PATH = cache.REPO_ROOT / "studies" / "edge-hunt-live-rules.md"
OUT_MD = cache.REPO_ROOT / "studies" / "edge-hunt-live.md"
OUT_JSON = cache.REPO_ROOT / "studies" / "edge-hunt-live.json"

IDEA_TEXT = {
    "power": "Buying the 8-cent gap 45 seconds after a power play started or ended",
    "empty": "Buying the 8-cent gap 45 seconds after a goalie was pulled or came back in the last five minutes",
    "review": "Buying the 8-cent gap 45 seconds after a coach's challenge or a video review",
    "shock": "Buying the 8-cent gap 45 seconds after the home price jumped at least 10 cents with no goal nearby",
    "books": "Buying the cheap Polymarket and Kalshi pair when the two asks summed to 92 cents or less",
    "rest": "Resting a post-goal bid at the model minus 8 cents, and counting a fill only when later trades crossed it",
}


def self_check() -> None:
    """The orientation and the fill rules, on made-up numbers."""
    home_short, away_pp = multipliers("1541")
    if home_short != live.PK_RATE or away_pp != live.PP_RATE:
        raise RuntimeError("1541 should be a home penalty kill, the way the 13 December 2025 sample reads.")
    home_empty, away_shot = multipliers("1560")
    if home_empty != live.EMPTY_FOR or away_shot != live.EMPTY_AGAINST:
        raise RuntimeError("1560 should be the home goalie pulled.")
    away_empty, home_shot = multipliers("0651")
    if (away_empty, home_shot) != (live.EMPTY_AGAINST, live.EMPTY_FOR):
        raise RuntimeError("0651 should be the away goalie pulled.")
    if multipliers("1551") != (1.0, 1.0):
        raise RuntimeError("1551 should be even strength.")
    if not blocked_by_goal(100, [100], ACT_DELAY, FILL_WINDOW):
        raise RuntimeError("A goal on the same second as the whistle has to be skipped.")
    if blocked_by_goal(100, [100 + ACT_DELAY + FILL_WINDOW + 1], ACT_DELAY, FILL_WINDOW):
        raise RuntimeError("A goal after the fill window is not a reason to skip.")

    trades = [
        {"t": 10, "p": 0.40, "s": 100, "side": "BUY", "token": "home"},
        {"t": 50, "p": 0.55, "s": 200, "side": "BUY", "token": "home"},
        {"t": 70, "p": 0.50, "s": 40, "side": "SELL", "token": "home"},
        {"t": 80, "p": 0.52, "s": 100, "side": "BUY", "token": "home"},
    ]
    early = execute.first_buy(trades, "home", 60, FILL_WINDOW)
    if early is None or early["t"] != 80:
        raise RuntimeError("A buy before we can act is not a fill.")
    thin = vwap_through(trades, "home", 60, FILL_WINDOW, 0.51, STAKE)
    if thin is not None:
        raise RuntimeError("Trades above the resting bid do not fill it, and $40 is not $50.")
    filled = vwap_through(trades, "home", 60, FILL_WINDOW, 0.52, STAKE)
    if filled is None or not 0.50 <= filled["price"] <= 0.52:
        raise RuntimeError("The resting bid should fill at the prints that crossed 0.52.")
    if verdict_word({"bets": 19, "roi_low": 0.2}) != "not enough data":
        raise RuntimeError("Under 20 bets is not enough data, even when the range is high.")
    if verdict_word({"bets": 40, "roi_low": 0.01}) != "real":
        raise RuntimeError("A range above zero is a real edge.")
    if verdict_word({"bets": 40, "roi_low": 0.0}) != "noise":
        raise RuntimeError("A range that touches zero is noise.")
    if verdict_word({"bets": 40, "roi_low": -0.02}) != "noise":
        raise RuntimeError("A range below zero is noise.")
    if maker_fee(0.40, 0.05, True) != 0.0:
        raise RuntimeError("A taker-only schedule should not charge a resting bid.")
    if abs(maker_fee(0.40, 0.05, False) - strategies._poly_fee(0.40, 0.05)) > 1e-9:
        raise RuntimeError("A schedule that charges everyone charges the resting bid too.")
    if execute.PAGE_CAP != PAGE_CAP:
        raise RuntimeError("The trade pager cap drifted from the frozen 40 pages.")


def multipliers(code: str | None) -> tuple[float, float]:
    """Home and away rate multipliers.

    The code is away goalie, away skaters, home skaters, home goalie.
    """
    if not code or len(code) != 4 or not code.isdigit():
        return 1.0, 1.0
    away_goalie = int(code[0])
    away_skaters = int(code[1])
    home_skaters = int(code[2])
    home_goalie = int(code[3])
    if home_goalie == 0 and away_goalie == 1 and home_skaters >= 5:
        return live.EMPTY_FOR, live.EMPTY_AGAINST
    if away_goalie == 0 and home_goalie == 1 and away_skaters >= 5:
        return live.EMPTY_AGAINST, live.EMPTY_FOR
    if home_goalie == 1 and away_goalie == 1 and home_skaters > away_skaters:
        return live.PP_RATE, live.PK_RATE
    if home_goalie == 1 and away_goalie == 1 and away_skaters > home_skaters:
        return live.PK_RATE, live.PP_RATE
    return 1.0, 1.0


def state_name(code: str | None) -> str:
    home_mult, away_mult = multipliers(code)
    if home_mult in (live.EMPTY_FOR, live.EMPTY_AGAINST):
        return "empty"
    if home_mult == live.PP_RATE or away_mult == live.PP_RATE:
        return "pp"
    return "even"


def model_at(strength: float, home_score: int, away_score: int, minutes: float, code: str | None) -> float:
    home_rate = live.BASE_PER_MINUTE * math.exp(strength)
    away_rate = live.BASE_PER_MINUTE * math.exp(-strength)
    home_mult, away_mult = multipliers(code)
    return live.win_probability(
        home_score, away_score, home_rate, away_rate, minutes, home_mult, away_mult, "reg",
    )


def blocked_by_goal(event: int, goals: list[int], delay: int, window: int) -> bool:
    """True when a regulation goal lands on the event or before the fill ends."""
    end = event + delay + window
    return any(event <= goal <= end for goal in goals)


def maker_fee(price: float, rate: float, taker_only: bool) -> float:
    """Fee on a $1 resting bid. Zero when only takers pay, or when the rate is zero."""
    if not rate or taker_only:
        return 0.0
    return strategies._poly_fee(price, rate)


def verdict_word(cell: dict) -> str:
    """Real only when the 90% range sits above zero. Under 20 bets has no range."""
    bets = cell.get("bets") or 0
    low = cell.get("roi_low")
    if bets < MIN_BETS or low is None:
        return "not enough data"
    if low > 0:
        return "real"
    return "noise"


def vwap_through(trades: list[dict], token: str, start: int, window: int, limit: float, stake: float):
    """Average price of the first `stake` dollars that printed at or below `limit`."""
    if window <= 0:
        return None
    deadline = start + window
    cost = 0.0
    shares = 0.0
    done_at = None
    for trade in trades:
        if trade.get("token") != token:
            continue
        stamp = trade["t"]
        if stamp < start or stamp > deadline:
            continue
        price = trade["p"]
        size = trade["s"]
        if price > limit + 1e-9 or price <= 0 or size <= 0:
            continue
        notional = size * price
        room = stake - cost
        if notional <= room + 1e-9:
            cost += notional
            shares += size
        else:
            cost += room
            shares += size * (room / notional)
        done_at = stamp
        if cost + 1e-9 >= stake:
            break
    if cost + 1e-9 < stake or shares <= 0 or done_at is None:
        return None
    return {"price": cost / shares, "t": done_at}


def last_price(trades: list[dict], cutoff: int, earliest: int, token: str | None = None, key: str = "p"):
    """Last print at or before `cutoff` and strictly after `earliest`. Trades are sorted by time."""
    hi = bisect.bisect_right(trades, cutoff, key=lambda trade: trade["t"])
    for index in range(hi - 1, -1, -1):
        trade = trades[index]
        if trade["t"] <= earliest:
            return None
        if token is not None and trade.get("token") != token:
            continue
        value = trade.get(key)
        if value is None:
            continue
        return float(value)
    return None


def season_name(season: int) -> str:
    text = str(season)
    return f"{text[:4]}/{text[6:]}"


def _window(act: int, game_end: int) -> int:
    if act >= game_end:
        return 0
    return min(FILL_WINDOW, game_end - act)


def _clv(trades: list[dict], token: str, fill_t: int, fill_price: float, game_end: int, key: str = "p"):
    later_cutoff = min(fill_t + CLV_AFTER, game_end)
    later = last_price(trades, later_cutoff, fill_t, token, key)
    if later is None:
        return None
    return later - fill_price


def _fee_fields(market: dict) -> tuple[float, bool]:
    if not market or not market.get("feesEnabled"):
        return 0.0, False
    schedule = market.get("feeSchedule") or {}
    if isinstance(schedule, str):
        try:
            schedule = json.loads(schedule)
        except ValueError:
            return 0.0, False
    try:
        rate = float(schedule.get("rate") or 0.0)
    except (TypeError, ValueError):
        rate = 0.0
    return rate, bool(schedule.get("takerOnly"))


def _home_token(market: dict, game: dict) -> str | None:
    names = [game["home_name"]]
    names.extend(HOME_ALIASES.get(game["home_abbrev"], ()))
    outcomes = polymarket.parse_json_list(market.get("outcomes"))
    tokens = polymarket.parse_json_list(market.get("clobTokenIds"))
    if len(outcomes) != len(tokens) or not tokens:
        return None
    away = game["away_name"]
    for outcome, token in zip(outcomes, tokens):
        label = str(outcome)
        if download._name_hit(label, away):
            continue
        if any(download._name_hit(label, name) for name in names):
            return str(token)
    if len(tokens) >= 2:
        return str(tokens[1])
    return str(tokens[0])


def _strip_poly(row: dict, home_token: str, away_token: str):
    token = str(row.get("token_id") or "")
    if token == home_token:
        which = "home"
    elif token == away_token:
        which = "away"
    else:
        return None
    side = row.get("side") or ""
    if side not in ("BUY", "SELL"):
        return None
    try:
        return {
            "t": int(row["timestamp"]),
            "p": float(row["price"]),
            "s": float(row["size"]),
            "side": side,
            "token": which,
        }
    except (TypeError, ValueError, KeyError):
        return None


def _strip_kalshi(row: dict):
    side = (row.get("taker_side") or "").lower()
    if side not in ("yes", "no"):
        return None
    raw_count = row.get("count_fp")
    if raw_count is None:
        raw_count = row.get("count")
    try:
        count = float(raw_count)
        yes = float(row["yes_price_dollars"])
        no = float(row["no_price_dollars"])
    except (TypeError, ValueError, KeyError):
        return None
    text = row.get("created_time") or ""
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    if side == "yes":
        token, price = "home", yes
    else:
        token, price = "away", no
    return {
        "t": int(moment.timestamp()),
        "p": price,
        "yes": yes,
        "no": no,
        "s": count,
        "side": "BUY",
        "token": token,
    }


def _cached_pages(relative: str, url: str, source: str, start: int, end: int, strip, force: bool = False):
    cached = cache.load_json(relative)
    if (
        not force
        and cached is not None
        and cached.get("complete")
        and cached.get("start") == start
        and cached.get("end") == end
    ):
        return None
    trades, complete = execute._pages(url, source, start, end, strip)
    cache.save_json(relative, {"complete": complete, "start": start, "end": end, "trades": trades}, pretty=False)
    return None


def _download_schedules() -> list[dict]:
    games = []
    seen = set()
    jobs = [(season, team) for season in SEASONS for team in live_teams()]

    def one(job):
        season, team = job
        relative = f"nhl/schedule/{season}/{team}.json"
        if cache.load_json(relative) is None:
            payload = nhl.fetch_schedule(team, season)
            cache.save_json(relative, payload, pretty=False)
        return season

    print(f"Schedules: {len(jobs)} team-seasons")
    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(one, jobs))
    for season, team in jobs:
        payload = cache.load_json(f"nhl/schedule/{season}/{team}.json") or {}
        for game in payload.get("games") or []:
            if not nhl.is_final_regular_season(game, season):
                continue
            if game["id"] in seen:
                continue
            if game.get("homeTeam", {}).get("score") is None:
                continue
            seen.add(game["id"])
            games.append(download._slim_game(game))
    games.sort(key=lambda game: (game["date"], game["id"]))
    counts = {season: sum(1 for game in games if game["season"] == season) for season in SEASONS}
    print(f"  {counts[20252026]} finished games in 2025/26, {counts[20262027]} in 2026/27")
    return games


def live_teams() -> list[str]:
    return list(__import__("constants").TEAMS)


def _scoreboards(games: list[dict]) -> dict:
    days = set()
    for game in games:
        days.add(game["date"])
        utc = (game.get("start") or "")[:10]
        if utc:
            days.add(utc)
    missing = [day for day in sorted(days) if cache.load_json(f"espn/scoreboard/{day}.json") is None]
    print(f"ESPN scoreboards: {len(days) - len(missing)} cached, {len(missing)} to fetch")

    def one(day):
        payload = fetch.fetch_json(
            "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard?dates=" + day.replace("-", ""),
            "ESPN",
        )
        cache.save_json(f"espn/scoreboard/{day}.json", payload, pretty=False)

    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(one, missing))
    by_teams = {}
    for day in days:
        board = cache.load_json(f"espn/scoreboard/{day}.json") or {}
        for event in board.get("events") or []:
            competition = (event.get("competitions") or [{}])[0]
            away = home = None
            for competitor in competition.get("competitors") or []:
                abbrev = live._canon((competitor.get("team") or {}).get("abbreviation") or "")
                if competitor.get("homeAway") == "home":
                    home = abbrev
                else:
                    away = abbrev
            if away and home:
                by_teams[(away, home, day)] = str(event["id"])
    return by_teams


def _event_slugs(game: dict) -> list[str]:
    away = paper.slug_code(game["away_abbrev"])
    home = paper.slug_code(game["home_abbrev"])
    days = []
    for day in (game["date"], (game.get("start") or "")[:10]):
        if day and day not in days:
            days.append(day)
    return [f"nhl-{away}-{home}-{day}" for day in days]


def _load_event(game: dict) -> dict | None:
    for slug in _event_slugs(game):
        relative = f"edgehunt/event/{slug}.json"
        cached = cache.load_json(relative)
        if cached is None:
            try:
                event = polymarket.fetch_event_by_slug(slug)
            except RuntimeError:
                # A rate limit or a dropped connection is not a missing page.
                # Leave it uncached so the next pass can ask again.
                continue
            market = polymarket.moneyline(event) if event else None
            if not market:
                cache.save_json(relative, {"miss": True}, pretty=False)
                continue
            token = _home_token(market, game)
            tokens = [str(item) for item in polymarket.parse_json_list(market.get("clobTokenIds"))]
            away = next((item for item in tokens if item != token), None) if token else None
            rate, taker_only = _fee_fields(market)
            cached = {
                "miss": False,
                "slug": slug,
                "condition": market.get("conditionId") or market.get("condition_id") or "",
                "token": token,
                "away_token": away,
                "fee_rate": rate,
                "taker_only": taker_only,
                "game_start": market.get("gameStartTime") or (event or {}).get("startTime") or game.get("start") or "",
            }
            cache.save_json(relative, cached, pretty=False)
        if cached.get("miss") or not cached.get("condition") or not cached.get("token") or not cached.get("away_token"):
            continue
        return cached
    return None


def _match_jobs(games: list[dict], boards: dict) -> tuple[list[dict], dict]:
    print(f"Polymarket pages: {len(games)} games")
    found = []
    missed_espn = 0
    missed_poly = 0
    done = 0
    # Slug lookups are the slow part of matching. Do them together.
    events = {}

    def one(game):
        return game["id"], _load_event(game)

    with ThreadPoolExecutor(WORKERS) as pool:
        futures = [pool.submit(one, game) for game in games]
        for future in as_completed(futures):
            game_id, event = future.result()
            events[game_id] = event
            done += 1
            if done % 200 == 0 or done == len(futures):
                print(f"  matched pages {done}/{len(futures)}")
    for game in games:
        day_keys = [game["date"]]
        utc = (game.get("start") or "")[:10]
        if utc and utc not in day_keys:
            day_keys.append(utc)
        espn_id = None
        for day in day_keys:
            espn_id = boards.get((game["away_abbrev"], game["home_abbrev"], day))
            if espn_id:
                break
        if not espn_id:
            missed_espn += 1
            continue
        event = events.get(game["id"])
        if not event:
            missed_poly += 1
            continue
        try:
            puck = download._puck_ts(game, {"game_start": event.get("game_start") or game.get("start")})
        except (ValueError, TypeError):
            missed_poly += 1
            continue
        found.append({
            "game_id": game["id"],
            "season": game["season"],
            "date": game["date"],
            "away": game["away_abbrev"],
            "home": game["home_abbrev"],
            "home_score": game["home_score"],
            "away_score": game["away_score"],
            "espn_id": espn_id,
            "token": event["token"],
            "away_token": event["away_token"],
            "condition": event["condition"],
            "fee_rate": event["fee_rate"],
            "taker_only": event["taker_only"],
            "ticker": kalshi.ticker(game["date"], game["away_abbrev"], game["home_abbrev"], game["home_abbrev"]),
            "start": puck - 6 * 3600,
            "end": puck + 6 * 3600,
        })
    print(f"  {len(found)} games have a page and an ESPN id, {missed_espn} missed ESPN, {missed_poly} missed Polymarket")
    return found, {"missed_espn": missed_espn, "missed_poly": missed_poly, "games": len(games)}


def _download_job(job: dict, kalshi_mode: str) -> str | None:
    try:
        summary_path = f"espn/summary/{job['espn_id']}.json"
        if cache.load_json(summary_path) is None:
            payload = fetch.fetch_json(
                f"https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/summary?event={job['espn_id']}",
                "ESPN",
            )
            cache.save_json(summary_path, payload, pretty=False)
        pbp_path = f"nhl/pbp/{job['game_id']}.json"
        if cache.load_json(pbp_path) is None:
            cache.save_json(pbp_path, nhl.fetch_play_by_play(job["game_id"]), pretty=False)
        _cached_pages(
            f"edgehunt/poly/{job['condition']}.json",
            f"https://data-api.polymarket.com/v2/trades?condition={job['condition']}&limit=1000",
            "Polymarket",
            job["start"],
            job["end"],
            lambda row: _strip_poly(row, job["token"], job["away_token"]),
        )
        if kalshi_mode == "historical":
            url = f"{kalshi.BASE}/historical/trades?ticker={job['ticker']}&limit=1000"
        else:
            url = f"{kalshi.BASE}/markets/trades?ticker={job['ticker']}&limit=1000"
        _cached_pages(
            f"edgehunt/kalshi/{job['ticker']}.json",
            url,
            "Kalshi",
            job["start"],
            job["end"],
            _strip_kalshi,
        )
    except RuntimeError as error:
        return str(error)[:180]
    return None


def _fill_empty_kalshi(job: dict) -> str | None:
    """Try the live trade list when the historical list never reached the game."""
    relative = f"edgehunt/kalshi/{job['ticker']}.json"
    cached = cache.load_json(relative) or {}
    trades = cached.get("trades") or []
    if trades and cached.get("complete"):
        return None
    if trades and min(trade["t"] for trade in trades) <= job["start"]:
        return None
    try:
        _cached_pages(
            relative,
            f"{kalshi.BASE}/markets/trades?ticker={job['ticker']}&limit=1000",
            "Kalshi",
            job["start"],
            job["end"],
            _strip_kalshi,
            force=True,
        )
    except RuntimeError as error:
        return str(error)[:180]
    return None


def _taker(trades, model, act, game_end, home_won, fee_of):
    """One taker fill. Returns (bet or None, 'fill'/'gap'/'thin'/'none')."""
    window = _window(act, game_end)
    if window <= 0 or model is None:
        return None, "none"
    home_ask = execute.first_buy(trades, "home", act, window)
    away_ask = execute.first_buy(trades, "away", act, window)
    choice = execute.choose_side(
        model,
        None if home_ask is None else home_ask["p"],
        None if away_ask is None else away_ask["p"],
    )
    if choice is None:
        return None, "no_edge" if (home_ask or away_ask) else "none"
    side, price, _gap = choice
    dollars = execute.notional_at_or_better(trades, side, act, window, price)
    if dollars + 1e-9 < STAKE:
        return None, "thin"
    won = home_won == 1 if side == "home" else home_won == 0
    stamp = home_ask["t"] if side == "home" else away_ask["t"]
    bet = {
        "profit": evaluate._bet_profit(price, won) - fee_of(price),
        "clv": _clv(trades, side, stamp, price, game_end),
        "t": stamp,
    }
    return bet, "fill"


def _rest(trades, model, act, game_end, home_won, fee_of):
    window = _window(act, game_end)
    if window <= 0 or model is None:
        return None, "none"
    last_home = last_price(trades, act - 1, act - 1 - STALE_SECONDS, "home")
    last_away = last_price(trades, act - 1, act - 1 - STALE_SECONDS, "away")
    best = None
    if last_home is not None and live.PRICE_FLOOR <= model - EDGE <= 1.0 - live.PRICE_FLOOR:
        gap = model - last_home
        if gap > EDGE:
            best = ("home", model - EDGE, gap)
    away_fair = 1.0 - model
    if last_away is not None and live.PRICE_FLOOR <= away_fair - EDGE <= 1.0 - live.PRICE_FLOOR:
        gap = away_fair - last_away
        if gap > EDGE and (best is None or gap > best[2]):
            best = ("away", away_fair - EDGE, gap)
    if best is None:
        return None, "no_edge" if (last_home is not None or last_away is not None) else "none"
    side, limit, _gap = best
    filled = vwap_through(trades, side, act, window, limit, STAKE)
    if filled is None:
        return None, "thin"
    price = filled["price"]
    if not live.PRICE_FLOOR <= price <= 1.0 - live.PRICE_FLOOR:
        return None, "thin"
    won = home_won == 1 if side == "home" else home_won == 0
    return {
        "profit": evaluate._bet_profit(price, won) - fee_of(price),
        "clv": _clv(trades, side, filled["t"], price, game_end),
        "t": filled["t"],
    }, "fill"


def _pair(poly, kalshi_trades, act, game_end, which: str, rate: float, kalshi_multiplier: float):
    """Both legs of one locked pair. which is 'poly_home' or 'kalshi_home'."""
    window = _window(act, game_end)
    if window <= 0:
        return None, "thin"
    if which == "poly_home":
        poly_token, kalshi_token = "home", "away"
    else:
        poly_token, kalshi_token = "away", "home"
    poly_buy = execute.first_buy(poly, poly_token, act, window)
    kalshi_buy = execute.first_buy(kalshi_trades, kalshi_token, act, window)
    if poly_buy is None or kalshi_buy is None:
        return None, "thin"
    if not live.PRICE_FLOOR <= poly_buy["p"] <= 1.0 - live.PRICE_FLOOR:
        return None, "thin"
    if not live.PRICE_FLOOR <= kalshi_buy["p"] <= 1.0 - live.PRICE_FLOOR:
        return None, "thin"
    poly_dollars = execute.notional_at_or_better(poly, poly_token, act, window, poly_buy["p"])
    kalshi_dollars = execute.notional_at_or_better(kalshi_trades, kalshi_token, act, window, kalshi_buy["p"])
    if poly_dollars + 1e-9 < STAKE or kalshi_dollars + 1e-9 < STAKE:
        return None, "thin"
    cost = poly_buy["p"] + kalshi_buy["p"]
    if cost <= 0:
        return None, "none"
    poly_share = poly_buy["p"] / cost
    kalshi_share = kalshi_buy["p"] / cost
    fee = poly_share * strategies._poly_fee(poly_buy["p"], rate)
    fee += kalshi_share * kalshi.taker_fee_on_stake(kalshi_buy["p"], kalshi_multiplier)
    profit = (1.0 / cost) - 1.0 - fee
    fill_t = max(poly_buy["t"], kalshi_buy["t"])
    later_cutoff = min(fill_t + CLV_AFTER, game_end)
    later_poly = last_price(poly, later_cutoff, fill_t, poly_token)
    later_kalshi = last_price(kalshi_trades, later_cutoff, fill_t, kalshi_token)
    clv = None
    if later_poly is not None and later_kalshi is not None:
        clv = (later_poly + later_kalshi) - cost
    return {"profit": profit, "clv": clv, "t": fill_t}, "fill"


def _prepare_game(job: dict):
    summary = cache.load_json(f"espn/summary/{job['espn_id']}.json")
    pbp = cache.load_json(f"nhl/pbp/{job['game_id']}.json")
    poly = cache.load_json(f"edgehunt/poly/{job['condition']}.json") or {}
    kay = cache.load_json(f"edgehunt/kalshi/{job['ticker']}.json") or {}
    if not summary or not pbp or not poly.get("complete"):
        return None
    plays = [play for play in (summary.get("plays") or []) if play.get("wallclock")]
    if not plays or not summary.get("wallclockAvailable", True):
        return None
    poly_trades = sorted(poly.get("trades") or [], key=lambda item: item["t"])
    kalshi_trades = sorted(kay.get("trades") or [], key=lambda item: item["t"]) if kay.get("complete") else []
    faceoff = None
    reg_end = None
    game_end = live._unix(plays[-1]["wallclock"])
    for play in plays:
        kind = (play.get("type") or {}).get("text")
        period = (play.get("period") or {}).get("number") or 0
        if kind == "End of Game":
            game_end = live._unix(play["wallclock"])
        if kind == "Period Start" and period == 1 and faceoff is None:
            faceoff = live._unix(play["wallclock"])
        if kind == "Period End" and period == 3:
            reg_end = live._unix(play["wallclock"])
    if faceoff is None:
        return None
    if reg_end is None:
        reg_end = game_end
    opening = last_price(poly_trades, faceoff - 1, faceoff - 1 - 6 * 3600, "home")
    strength = None if opening is None else live.strength_for(opening)
    timeline = live._timeline((pbp or {}).get("plays"))
    goals = []
    for play in plays:
        period = (play.get("period") or {}).get("number") or 0
        if play.get("scoringPlay") and 1 <= period <= 3:
            goals.append(live._unix(play["wallclock"]))
    goals.sort()
    home_won = 1 if int(job["home_score"]) > int(job["away_score"]) else 0
    return {
        "plays": plays,
        "pbp": pbp,
        "poly": poly_trades,
        "kalshi": kalshi_trades,
        "faceoff": faceoff,
        "reg_end": reg_end,
        "game_end": game_end,
        "opening": opening,
        "strength": strength,
        "timeline": timeline,
        "goals": goals,
        "home_won": home_won,
        "season": season_name(job["season"]),
        "fee_rate": float(job["fee_rate"] or 0.0),
        "taker_only": bool(job["taker_only"]),
    }


def _play_state(play, timeline):
    period = (play.get("period") or {}).get("number") or 0
    elapsed = live.elapsed_seconds((play.get("clock") or {}).get("displayValue") or "")
    if period < 1 or period > 3 or elapsed is None:
        return None
    if "homeScore" not in play or "awayScore" not in play:
        return None
    minutes = live.minutes_left(period, elapsed, "REG")
    if minutes is None:
        return None
    code, _side = live._at_clock(timeline.get(period) or [], elapsed)
    return {
        "period": period,
        "elapsed": elapsed,
        "minutes": minutes,
        "code": code,
        "home": int(play.get("homeScore") or 0),
        "away": int(play.get("awayScore") or 0),
        "t": live._unix(play["wallclock"]),
        "goal": bool(play.get("scoringPlay")),
        "kind": (play.get("type") or {}).get("text") or "",
    }


def _model_from_state(strength, state):
    if strength is None or state is None:
        return None
    return model_at(strength, state["home"], state["away"], state["minutes"], state["code"])


def _blank_counts():
    return {name: {"moments": 0, "gaps": 0} for name in IDEA_ORDER}


def _take_first(book, idea, bet, counts, status):
    """Keep the earliest fill. Count every moment we actually looked at."""
    counts[idea]["moments"] += 1
    if status in ("thin", "fill"):
        counts[idea]["gaps"] += 1
    if bet is None or book[idea] is not None:
        return
    book[idea] = bet


def _score_prepared(game: dict, kalshi_multiplier: float) -> dict:
    counts = {"polymarket": _blank_counts(), "kalshi": _blank_counts()}
    books = {"polymarket": {name: None for name in IDEA_ORDER}, "kalshi": {name: None for name in IDEA_ORDER}}
    strength = game["strength"]
    goals = game["goals"]
    game_end = game["game_end"]
    poly_fee = lambda price, rate=game["fee_rate"]: strategies._poly_fee(price, rate)
    rest_fee = lambda price, rate=game["fee_rate"], taker_only=game["taker_only"]: maker_fee(price, rate, taker_only)
    kay_fee = lambda price, mult=kalshi_multiplier: kalshi.taker_fee_on_stake(price, mult)

    previous = "even"
    states = []
    for play in game["plays"]:
        state = _play_state(play, game["timeline"])
        if state is None:
            continue
        states.append(state)
        current = state_name(state["code"])
        late = state["period"] == 3 and state["elapsed"] >= EMPTY_ELAPSED
        events = []
        if current == "pp" and previous != "pp":
            events.append("power")
        elif current != "pp" and previous == "pp":
            events.append("power")
        if late and current == "empty" and previous != "empty":
            events.append("empty")
        elif late and current != "empty" and previous == "empty":
            events.append("empty")
        previous = current
        if not events:
            continue
        if state["goal"]:
            continue
        if blocked_by_goal(state["t"], goals, ACT_DELAY, FILL_WINDOW):
            continue
        model = _model_from_state(strength, state)
        act = state["t"] + ACT_DELAY
        for idea in events:
            for book_name, trades, fee in (
                ("polymarket", game["poly"], poly_fee),
                ("kalshi", game["kalshi"], kay_fee),
            ):
                if book_name == "kalshi" and not trades:
                    continue
                bet, status = _taker(trades, model, act, game_end, game["home_won"], fee)
                _take_first(books[book_name], idea, bet, counts[book_name], status)

    _reviews(game, books, counts, poly_fee, kay_fee)
    _shocks(game, states, books, counts, poly_fee, kay_fee)
    _resting(game, books, counts, rest_fee, kay_fee)
    _cross(game, books, counts, kalshi_multiplier)
    return {
        "season": game["season"],
        "opening": game["opening"],
        "home_won": game["home_won"],
        "books": books,
        "counts": counts,
        "fee_rate": game["fee_rate"],
    }


def _reviews(game, books, counts, poly_fee, kay_fee):
    indexed = {}
    for play in game["plays"]:
        state = _play_state(play, game["timeline"])
        if state is None:
            continue
        indexed.setdefault((state["period"], state["elapsed"]), []).append(state)
    for play in (game["pbp"].get("plays") or []):
        if play.get("typeDescKey") != "stoppage":
            continue
        period = (play.get("periodDescriptor") or {}).get("number") or 0
        if period < 1 or period > 3:
            continue
        details = play.get("details") or {}
        reason = f"{details.get('reason') or ''} {details.get('secondaryReason') or ''}".lower()
        if "chlg" not in reason and "video-review" not in reason:
            continue
        elapsed = live.elapsed_seconds(play.get("timeInPeriod") or "")
        if elapsed is None:
            continue
        states = indexed.get((period, elapsed))
        if not states:
            later = [
                state for (per, stamp), rows in indexed.items()
                if per == period and stamp >= elapsed
                for state in rows
            ]
            if not later:
                continue
            later.sort(key=lambda state: (state["elapsed"], state["t"]))
            states = [later[0]]
        state = states[0]
        if state["goal"] or blocked_by_goal(state["t"], game["goals"], ACT_DELAY, FILL_WINDOW):
            continue
        model = _model_from_state(game["strength"], state)
        act = state["t"] + ACT_DELAY
        for book_name, trades, fee in (
            ("polymarket", game["poly"], poly_fee),
            ("kalshi", game["kalshi"], kay_fee),
        ):
            if book_name == "kalshi" and not trades:
                continue
            bet, status = _taker(trades, model, act, game["game_end"], game["home_won"], fee)
            _take_first(books[book_name], "review", bet, counts[book_name], status)


def _shocks(game, states, books, counts, poly_fee, kay_fee):
    if game["strength"] is None:
        return
    home = [trade for trade in game["poly"] if trade["token"] == "home"]
    goals = game["goals"]
    jumps = []
    for index, trade in enumerate(home):
        if trade["t"] < game["faceoff"] or trade["t"] > game["reg_end"]:
            continue
        prior = None
        for older in range(index - 1, -1, -1):
            age = trade["t"] - home[older]["t"]
            if age < SHOCK_MIN_AGE:
                continue
            if age > SHOCK_MAX_AGE:
                break
            prior = home[older]
            break
        if prior is None or abs(trade["p"] - prior["p"]) + 1e-9 < SHOCK_MOVE:
            continue
        if any(abs(trade["t"] - goal) <= SHOCK_GOAL_PAD for goal in goals):
            continue
        jumps.append(trade["t"])
    for stamp in jumps:
        usable = [state for state in states if state["t"] <= stamp and stamp - state["t"] <= STALE_SECONDS]
        if not usable:
            continue
        state = usable[-1]
        model = _model_from_state(game["strength"], state)
        act = stamp + ACT_DELAY
        for book_name, trades, fee in (
            ("polymarket", game["poly"], poly_fee),
            ("kalshi", game["kalshi"], kay_fee),
        ):
            if book_name == "kalshi" and not trades:
                continue
            bet, status = _taker(trades, model, act, game["game_end"], game["home_won"], fee)
            _take_first(books[book_name], "shock", bet, counts[book_name], status)


def _resting(game, books, counts, rest_fee, kay_fee):
    if game["strength"] is None:
        return
    goal_plays = []
    for play in game["plays"]:
        period = (play.get("period") or {}).get("number") or 0
        if not play.get("scoringPlay") or period < 1 or period > 3:
            continue
        state = _play_state(play, game["timeline"])
        if state is None:
            continue
        goal_plays.append(state)
    for state in goal_plays:
        if any(0 < other - state["t"] <= GOAL_GAP for other in game["goals"]):
            continue
        model = _model_from_state(game["strength"], state)
        act = state["t"] + ACT_DELAY
        for book_name, trades, fee in (
            ("polymarket", game["poly"], rest_fee),
            ("kalshi", game["kalshi"], kay_fee),
        ):
            if book_name == "kalshi" and not trades:
                continue
            bet, status = _rest(trades, model, act, game["game_end"], game["home_won"], fee)
            _take_first(books[book_name], "rest", bet, counts[book_name], status)


def _cross(game, books, counts, kalshi_multiplier: float):
    if not game["kalshi"]:
        return
    sample = game["faceoff"] + BOOK_EVERY
    while sample <= game["reg_end"]:
        poly_home = last_price(game["poly"], sample, sample - BOOK_STALE, "home")
        poly_away = last_price(game["poly"], sample, sample - BOOK_STALE, "away")
        kay_yes = last_price(game["kalshi"], sample, sample - BOOK_STALE, None, "yes")
        kay_no = last_price(game["kalshi"], sample, sample - BOOK_STALE, None, "no")
        pairs = []
        if None not in (poly_home, kay_no) and poly_home + kay_no <= BOOK_SUM + 1e-9:
            pairs.append(("poly_home", poly_home + kay_no))
        if None not in (kay_yes, poly_away) and kay_yes + poly_away <= BOOK_SUM + 1e-9:
            pairs.append(("kalshi_home", kay_yes + poly_away))
        if pairs:
            pairs.sort(key=lambda item: item[1])
            which = pairs[0][0]
            bet, status = _pair(
                game["poly"], game["kalshi"], sample + ACT_DELAY, game["game_end"],
                which, game["fee_rate"], kalshi_multiplier,
            )
            _take_first(books["polymarket"], "books", bet, counts["polymarket"], status)
        sample += BOOK_EVERY


def _cell(bets: list[dict], seed: int) -> dict:
    profits = [bet["profit"] for bet in bets]
    clvs = [bet["clv"] for bet in bets if bet.get("clv") is not None]
    paired = clvs if clvs and len(clvs) == len(profits) else None
    money = strategies._money(profits, paired, seed)
    if clvs and paired is None:
        band = timing._bootstrap(clvs, seed + 1) if len(clvs) >= MIN_BETS else None
        money["mean_clv"] = round(sum(clvs) / len(clvs), 4)
        money["clv_low"] = None if band is None else band["low"]
        money["clv_high"] = None if band is None else band["high"]
    money["clv_bets"] = len(clvs)
    return money


def _by_season(bets: list[dict], season: str) -> list[dict]:
    return [bet for bet in bets if bet["season"] == season]


def _format_pct(value) -> str:
    if value is None:
        return "n/a"
    return f"{value * 100:+.1f}%"


def _format_range(cell: dict) -> str:
    if cell.get("roi_low") is None:
        return "n/a"
    return f"{cell['roi_low'] * 100:+.1f}% to {cell['roi_high'] * 100:+.1f}%"


def _format_clv(cell: dict) -> str:
    if cell.get("mean_clv") is None:
        return "n/a"
    return f"{cell['mean_clv'] * 100:+.1f}c"


def _sentence(idea: str, cell: dict, seasons: dict, counts: dict, kalshi_cell: dict | None) -> str:
    """One sentence: what we bet, how many filled, and the verdict."""
    text = IDEA_TEXT[idea]
    first = seasons["2025/26"]["bets"]
    second = seasons["2026/27"]["bets"]
    gaps = counts["gaps"]
    fills = cell["bets"]
    head = (
        f"{text} produced {fills} bets ({first} in 2025/26 and {second} in 2026/27) "
        f"out of {gaps} moments that reached the price test"
    )
    if cell["bets"] < MIN_BETS or cell.get("roi") is None:
        if cell.get("roi") is None:
            result = "which is not enough data"
        else:
            result = f"which is not enough data, and the return on those bets was {_format_pct(cell.get('roi'))}"
    else:
        result = (
            f"for a return of {_format_pct(cell.get('roi'))} (90% range {_format_range(cell)}) "
            f"and a closing line of {_format_clv(cell)}, so this is {verdict_word(cell)}"
        )
    both = seasons["2025/26"].get("roi_low") is not None and seasons["2026/27"].get("roi_low") is not None
    if both and (seasons["2025/26"]["roi_low"] > 0) != (seasons["2026/27"]["roi_low"] > 0):
        result += ", though the two seasons do not agree and the verdict stays on the pooled bets"
    if idea != "books" and kalshi_cell and kalshi_cell.get("bets"):
        result += (
            f", while Kalshi at the same moments (not the verdict) had {kalshi_cell['bets']} bets "
            f"and returned {_format_pct(kalshi_cell.get('roi'))}"
        )
    return " ".join(f"{head}, {result}.".split())


def _write(report: dict) -> None:
    lines_out = []
    lines_out.append("# In-game edges")
    lines_out.append("")
    lines_out.append(report["intro"])
    lines_out.append("")
    lines_out.append("| Idea | 2025/26 bets | 2026/27 bets | ROI | 90% range | CLV | Verdict |")
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | --- |")
    for row in report["rows"]:
        lines_out.append(
            f"| {row['name']} | {row['bets_2025']} | {row['bets_2026']} | {row['roi']} | {row['range']} | {row['clv']} | {row['verdict']} |"
        )
    lines_out.append("")
    lines_out.append("## What each row means")
    lines_out.append("")
    for row in report["rows"]:
        lines_out.append(row["sentence"])
        lines_out.append("")
    lines_out.append("## Paper test")
    lines_out.append("")
    lines_out.append(report["paper"])
    lines_out.append("")
    OUT_MD.parent.mkdir(parents=True, exist_ok=True)
    OUT_MD.write_text("\n".join(lines_out), encoding="utf-8")
    OUT_JSON.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


def study() -> dict:
    self_check()
    if not RULES_PATH.exists():
        raise RuntimeError("The rules file is missing. Score nothing until it is committed.")
    print("In-game edge hunt")
    games = _download_schedules()
    boards = _scoreboards(games)
    jobs, coverage = _match_jobs(games, boards)
    try:
        spread_fee = lines._series_fee("KXNHLGAME")
        kalshi_multiplier = spread_fee["fee_multiplier"] if (spread_fee.get("fee_type") or "").startswith("quadratic") else 1.0
    except RuntimeError as error:
        print(f"  Kalshi fee schedule unavailable: {error}")
        kalshi_multiplier = 1.0

    print(f"Tapes: {len(jobs)} games")
    failures = []
    done = 0
    with ThreadPoolExecutor(WORKERS) as pool:
        futures = [pool.submit(_download_job, job, "historical") for job in jobs]
        for future in as_completed(futures):
            failure = future.result()
            if failure:
                failures.append(failure)
            done += 1
            if done % 100 == 0 or done == len(futures):
                print(f"  downloaded {done}/{len(futures)}")
    retry = [job for job in jobs if not (cache.load_json(f"edgehunt/kalshi/{job['ticker']}.json") or {}).get("trades")]
    if retry:
        print(f"  Kalshi live list for {len(retry)} tickers the historical list did not fill")
        with ThreadPoolExecutor(WORKERS) as pool:
            list(pool.map(_fill_empty_kalshi, retry))

    scored = []
    errors = []
    for job in jobs:
        try:
            prepared = _prepare_game(job)
            if prepared is None:
                continue
            scored.append(_score_prepared(prepared, kalshi_multiplier))
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as error:
            errors.append(f"{type(error).__name__}: {error}")
    print(f"  scored {len(scored)} games, {len(errors)} failed, {len(failures)} downloads failed")
    if errors:
        print(f"  first score error: {errors[0]}")
    if len(scored) < 50:
        raise RuntimeError(f"Only {len(scored)} games could be scored.")

    openings = [(row["opening"], row["home_won"]) for row in scored if row["opening"] is not None]
    won = [price for price, home in openings if home]
    lost = [price for price, home in openings if not home]
    if won and lost and sum(won) / len(won) <= sum(lost) / len(lost):
        raise RuntimeError(
            "The home price was not higher in games the home team won. The home token looks flipped, so no bet is scored."
        )

    rows = []
    json_rows = []
    for index, idea in enumerate(IDEA_ORDER):
        poly_bets = []
        kay_bets = []
        gaps = 0
        for game in scored:
            bet = game["books"]["polymarket"][idea]
            if bet is not None:
                poly_bets.append({**bet, "season": game["season"]})
            kay = game["books"]["kalshi"][idea]
            if kay is not None:
                kay_bets.append({**kay, "season": game["season"]})
            gaps += game["counts"]["polymarket"][idea]["gaps"]
        cell = _cell(poly_bets, SEED + index)
        seasons = {}
        for offset, label in enumerate(("2025/26", "2026/27")):
            seasons[label] = _cell(_by_season(poly_bets, label), SEED + 50 + index * 2 + offset)
        kay_cell = None if idea == "books" else _cell(kay_bets, SEED + 80 + index)
        word = verdict_word(cell)
        record = {
            "id": idea,
            "name": {
                "power": "Power play starts or ends",
                "empty": "Pulled goalie, last five minutes",
                "review": "Goal under review",
                "shock": "Price jump, no goal",
                "books": "Polymarket versus Kalshi",
                "rest": "Resting bid after a goal",
            }[idea],
            "bets_2025": seasons["2025/26"]["bets"],
            "bets_2026": seasons["2026/27"]["bets"],
            "roi": _format_pct(cell.get("roi")),
            "range": _format_range(cell),
            "clv": _format_clv(cell),
            "verdict": word,
            "sentence": _sentence(idea, cell, seasons, {"gaps": gaps}, kay_cell),
        }
        rows.append(record)
        json_rows.append({
            **record,
            "cell": cell,
            "seasons": seasons,
            "kalshi": kay_cell,
            "gaps": gaps,
        })

    rates = {}
    for game in scored:
        rates[game["fee_rate"]] = rates.get(game["fee_rate"], 0) + 1
    rate_bits = ", ".join(f"{count} games at rate {rate:g}" for rate, count in sorted(rates.items()))
    rates = {str(rate): count for rate, count in rates.items()}
    intro = (
        "Six in-game moments on the 2025/26 season and the finished 2026/27 games, "
        "scored only after the rules in `studies/edge-hunt-live-rules.md` were written down. "
        "We act 45 seconds after the event. A bet needs $50 traded at or below our price within 60 seconds, "
        f"and it pays the fee on that market's own file ({rate_bits}). "
        "The range is 1,000 redraws of the bets. Real means that 90% range is above zero. "
        "The goal alert and the puck-line log were not touched."
    )
    real = [row for row in rows if row["verdict"] == "real"]
    if not real:
        paper_text = (
            "None of these six is worth adding to the nightly paper test. "
            "A real edge, under the rule written beforehand, needs a 90% range above zero, and none cleared that. "
            "The goal alert and the puck-line fade stay as they are."
        )
    else:
        best = max(real, key=lambda row: row["bets_2025"] + row["bets_2026"])
        others = [row["name"] for row in real if row is not best]
        extra = ""
        if others:
            extra = " Also above zero: " + ", ".join(others) + "."
        paper_text = (
            f"The one worth adding to the nightly paper test is {best['name']}. "
            f"It is the real result with the most bets.{extra} "
            "The goal alert's rules were not changed by this study."
        )
    report = {
        "intro": intro,
        "rows": rows,
        "paper": paper_text,
        "coverage": {
            **coverage,
            "jobs": len(jobs),
            "scored": len(scored),
            "score_errors": len(errors),
            "download_failures": len(failures),
            "fee_rates": rates,
            "kalshi_fee_multiplier": kalshi_multiplier,
            "openings": len(openings),
            "home_win_mean_price": None if not won else round(sum(won) / len(won), 4),
            "home_loss_mean_price": None if not lost else round(sum(lost) / len(lost), 4),
        },
        "detail": json_rows,
    }
    _write(report)
    print(paper_text)
    for row in rows:
        print(f"  {row['verdict'].upper()}: {row['name']} | {row['bets_2025']}+{row['bets_2026']} | {row['roi']} | {row['range']}")
    return report


if __name__ == "__main__":
    study()
