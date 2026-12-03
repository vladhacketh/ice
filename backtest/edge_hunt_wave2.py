"""Second-wave resting bids. The rules are studies/edge-hunt-live-wave2-rules.md.

That file was committed before this file counted a bet. The numbers
below are those rules. A later edit may fix a bad read of a file. It
may not move a cutoff, a fee, a line, or the verdict rule.
"""

import json
import math
import statistics
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import cache
import edge_hunt
import evaluate
import kalshi
import lines
import live
import polymarket

# Frozen in studies/edge-hunt-live-wave2-rules.md. Do not retune these.
ACT_DELAY = 45
FILL_WINDOW = 60
EDGE = 0.08
GOAL_GAP = 120
STALE_SECONDS = 180
STAKE = 50.0
TOTAL_LINE = 6.5
TEAM_LINE = 3.5
SPREAD_LINE = 1.5
MAKER_COEF = 0.0175
LOCKED = 1e-8
WORKERS = 8

SEEDS = {
    "kalshi_ml": 8401,
    "poly_total": 8402,
    "kalshi_total": 8403,
    "poly_spread": 8404,
    "kalshi_spread": 8405,
    "kalshi_team": 8406,
    "sens_frozen": 8411,
    "sens_gap6": 8412,
    "sens_gap10": 8413,
    "sens_win30": 8414,
    "sens_win120": 8415,
}

RULES_PATH = cache.REPO_ROOT / "studies" / "edge-hunt-live-wave2-rules.md"
OUT_MD = cache.REPO_ROOT / "studies" / "edge-hunt-live-wave2.md"
OUT_JSON = cache.REPO_ROOT / "studies" / "edge-hunt-live-wave2.json"

ROWS = (
    ("kalshi_ml", "Kalshi full-game moneyline"),
    ("poly_total", "Polymarket full-game total 6.5"),
    ("kalshi_total", "Kalshi full-game total 6.5"),
    ("poly_spread", "Polymarket puck line -1.5"),
    ("kalshi_spread", "Kalshi puck line -1.5"),
    ("kalshi_team", "Kalshi team total 3.5"),
)

SENSITIVITY = (
    ("sens_frozen", "Polymarket game winner, frozen 8c / 60s", 0.08, 60),
    ("sens_gap6", "Polymarket game winner, gap 6c", 0.06, 60),
    ("sens_gap10", "Polymarket game winner, gap 10c", 0.10, 60),
    ("sens_win30", "Polymarket game winner, window 30s", 0.08, 30),
    ("sens_win120", "Polymarket game winner, window 120s", 0.08, 120),
)


def locked(probability: float) -> bool:
    """True when the fair price is already 0 or 1."""
    return probability <= LOCKED or probability >= 1.0 - LOCKED


def kalshi_maker_fee(price: float, fee_type: str, multiplier: float) -> float:
    """Fee on a $1 resting bid. Quadratic series charge the maker nothing."""
    if fee_type == "quadratic":
        return 0.0
    if fee_type == "quadratic_with_maker_fees":
        return kalshi.ceil_cent(multiplier * MAKER_COEF * (1.0 - price))
    raise RuntimeError(f"Kalshi fee type {fee_type} is not in the rules.")


def distribution(strength: float, state: dict) -> dict:
    """Fair prices at one goal. Remaining goals are the live model's Poisson."""
    home_rate = live.BASE_PER_MINUTE * math.exp(strength)
    away_rate = live.BASE_PER_MINUTE * math.exp(-strength)
    home_mult, away_mult = edge_hunt.multipliers(state["code"])
    minutes = state["minutes"]
    moneyline = edge_hunt.model_at(strength, state["home"], state["away"], minutes, state["code"])
    if minutes <= 0:
        home_pmf = [1.0]
        away_pmf = [1.0]
    else:
        special = 0.0
        if home_mult != 1.0 or away_mult != 1.0:
            special = min(live.SPECIAL_MINUTES, minutes)
        even = max(0.0, minutes - special)
        home_pmf = live._convolve(
            live.poisson_pmf(home_rate * home_mult * special),
            live.poisson_pmf(home_rate * even),
        )
        away_pmf = live._convolve(
            live.poisson_pmf(away_rate * away_mult * special),
            live.poisson_pmf(away_rate * even),
        )
    overtime = live.ot_win_probability(home_rate, away_rate, live.OT_MINUTES)
    over = home_cover = away_cover = home_team = away_team = 0.0
    for home_goals, home_weight in enumerate(home_pmf):
        if not home_weight:
            continue
        for away_goals, away_weight in enumerate(away_pmf):
            mass = home_weight * away_weight
            if not mass:
                continue
            reg_home = state["home"] + home_goals
            reg_away = state["away"] + away_goals
            tied = reg_home == reg_away
            if reg_home + reg_away + (1 if tied else 0) >= 7:
                over += mass
            if not tied and reg_home - reg_away >= 2:
                home_cover += mass
            if not tied and reg_away - reg_home >= 2:
                away_cover += mass
            if tied:
                home_final_yes = 1.0 if reg_home + 1 >= 4 else 0.0
                home_final_no = 1.0 if reg_home >= 4 else 0.0
                away_final_yes = 1.0 if reg_away + 1 >= 4 else 0.0
                away_final_no = 1.0 if reg_away >= 4 else 0.0
                home_team += mass * (home_final_yes * overtime + home_final_no * (1.0 - overtime))
                away_team += mass * (away_final_no * overtime + away_final_yes * (1.0 - overtime))
            else:
                if reg_home >= 4:
                    home_team += mass
                if reg_away >= 4:
                    away_team += mass
    return {
        "moneyline": moneyline,
        "over": over,
        "home_cover": home_cover,
        "away_cover": away_cover,
        "home_team": home_team,
        "away_team": away_team,
    }


def dollars_at(trades: list, token: str, start: int, window: int, limit: float) -> float:
    """Dollars that printed at or below the bid inside the window."""
    deadline = start + window
    total = 0.0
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
        total += size * price
    return total


def choose_rest(trades, quotes, act, game_end, window_seconds, edge, block_decided):
    """The wider eligible side, filled only when later trades cross the bid.

    `quotes` is (token, fair) for one contract. When `block_decided` is set,
    a fair price of 0 or 1 posts nothing.
    """
    if not trades or act >= game_end or window_seconds <= 0:
        return None
    window = min(window_seconds, game_end - act)
    if window <= 0:
        return None
    if block_decided and any(locked(fair) for _token, fair in quotes):
        return None
    best = None
    for token, fair in quotes:
        if fair is None:
            continue
        last = edge_hunt.last_price(trades, act - 1, act - 1 - STALE_SECONDS, token)
        if last is None:
            continue
        bid = fair - edge
        if not live.PRICE_FLOOR <= bid <= 1.0 - live.PRICE_FLOOR:
            continue
        gap = fair - last
        if gap > edge and (best is None or gap > best[2]):
            best = (token, bid, gap, fair)
    if best is None:
        return None
    token, bid, _gap, fair = best
    filled = edge_hunt.vwap_through(trades, token, act, window, bid, STAKE)
    if filled is None:
        return None
    price = filled["price"]
    if not live.PRICE_FLOOR <= price <= 1.0 - live.PRICE_FLOOR:
        return None
    return {
        "token": token,
        "price": price,
        "t": filled["t"],
        "fair": fair,
        "dollars": dollars_at(trades, token, act, window, bid),
        "clv": edge_hunt._clv(trades, token, filled["t"], price, game_end),
    }


def goal_states(game: dict) -> list:
    """Regulation goals that are not followed by another goal within 120 seconds."""
    found = []
    for play in game["plays"]:
        period = (play.get("period") or {}).get("number") or 0
        if not play.get("scoringPlay") or period < 1 or period > 3:
            continue
        state = edge_hunt._play_state(play, game["timeline"])
        if state is None:
            continue
        if any(0 < other - state["t"] <= GOAL_GAP for other in game["goals"]):
            continue
        found.append(state)
    return found


def first_fill(game, states, quote_of, trades, won_of, fee_of, edge, window_seconds, block_decided):
    """Earliest goal that fills. A goal that does not fill does not block the next."""
    if game["strength"] is None or not trades:
        return None
    for index, state in enumerate(states):
        quotes = quote_of(state)
        if not quotes:
            continue
        fill = choose_rest(
            trades, quotes, state["t"] + ACT_DELAY, game["game_end"],
            window_seconds, edge, block_decided,
        )
        if fill is None:
            continue
        won = won_of(fill["token"])
        return {
            "profit": evaluate._bet_profit(fill["price"], won) - fee_of(fill["price"]),
            "clv": fill["clv"],
            "t": fill["t"],
            "dollars": fill["dollars"],
            "price": fill["price"],
            "rank": index,
            "season": game["season"],
        }
    return None


def _state(home, away, minutes, code="1551"):
    return {"home": home, "away": away, "minutes": minutes, "code": code, "period": 1, "elapsed": 0, "t": 0, "goal": True, "kind": ""}


def self_check() -> None:
    """The fill, the lock, and the line picker. No trade tape is read."""
    if edge_hunt.multipliers("1541") != (live.PK_RATE, live.PP_RATE):
        raise RuntimeError("The manpower sample no longer reads the away team on the power play.")
    even = distribution(0.0, _state(3, 3, 10.0))
    if not locked(even["over"]):
        raise RuntimeError(f"A 3-3 game did not lock over 6.5 (fair {even['over']}).")
    if locked(even["home_cover"]) or locked(even["away_cover"]):
        raise RuntimeError("A tied game locked a puck line.")
    open_game = distribution(0.0, _state(0, 0, 60.0))
    if locked(open_game["over"]) or locked(open_game["moneyline"]):
        raise RuntimeError("A 0-0 game looked already decided.")
    lead = distribution(0.0, _state(6, 0, 30.0))
    if locked(lead["over"]):
        raise RuntimeError("Six goals with time left locked the over. The game can still end at 6.")
    done = distribution(0.0, _state(7, 0, 30.0))
    if not locked(done["over"]):
        raise RuntimeError("Seven goals did not lock the over.")
    team = distribution(0.0, _state(4, 1, 20.0))
    if not locked(team["home_team"]):
        raise RuntimeError("A team that already has 4 goals did not lock its over 3.5.")
    if locked(team["away_team"]):
        raise RuntimeError("The trailing team's total looked locked.")
    if kalshi_maker_fee(0.50, "quadratic", 1.0) != 0.0:
        raise RuntimeError("A quadratic series charged a maker fee.")
    maker = kalshi_maker_fee(0.50, "quadratic_with_maker_fees", 1.0)
    if maker != kalshi.ceil_cent(MAKER_COEF * 0.5):
        raise RuntimeError(f"The game-winner maker fee was {maker}, not the published quarter rate.")
    markets = [
        {"ticker": "KXNHLTOTAL-25DEC01ANASTL-7", "floor": 7.5},
        {"ticker": "KXNHLTOTAL-25DEC01ANASTL-6", "floor": 6.5},
        {"ticker": "KXNHLTOTAL-26DEC02WPGUTA-7", "floor": 6.5},
    ]
    picked = [item["ticker"] for item in by_strike(markets, TOTAL_LINE)]
    if picked != ["KXNHLTOTAL-25DEC01ANASTL-6", "KXNHLTOTAL-26DEC02WPGUTA-7"]:
        raise RuntimeError(f"The total picker used the suffix instead of the strike: {picked}.")
    trades = [
        {"t": 100, "p": 0.40, "s": 10, "token": "yes"},
        {"t": 130, "p": 0.30, "s": 200, "token": "yes"},
    ]
    # Last trade before the act is 0.40, fair is 0.50, gap is 10 cents, bid is 0.42.
    fill = choose_rest(trades, [("yes", 0.50), ("no", 0.50)], 121, 400, 60, 0.08, True)
    if fill is None or abs(fill["price"] - 0.30) > 1e-9:
        raise RuntimeError(f"The resting fill did not take the $50 print at 30 cents: {fill}.")
    blocked = choose_rest(trades, [("yes", 1.0), ("no", 0.0)], 121, 400, 60, 0.08, True)
    if blocked is not None:
        raise RuntimeError("An already-decided contract was posted.")
    print("  self-check passed")


def by_strike(markets: list, line: float) -> list:
    """Markets whose published strike is the line. The ticker suffix is ignored."""
    found = []
    for market in markets:
        try:
            strike = float(market.get("floor"))
        except (TypeError, ValueError):
            continue
        if abs(strike - line) < 0.01 and market.get("ticker"):
            found.append(market)
    return found


def event_stamp(date: str, away: str, home: str) -> str:
    """The shared part of a Kalshi event ticker, taken from the game-winner ticker."""
    sample = kalshi.ticker(date, away, home, home)
    body = sample.split("-", 1)[1]
    return body.rsplit("-", 1)[0]


def team_code_of(ticker: str, event_ticker: str) -> str | None:
    prefix = event_ticker + "-"
    if not ticker.startswith(prefix):
        return None
    suffix = ticker[len(prefix):]
    code = suffix.rstrip("0123456789")
    return code or None


def list_event(event_ticker: str, season: int) -> list:
    """Markets on one event. The 2025/26 season is on the historical list."""
    relative = f"wave2/list/{event_ticker}.json"
    cached = cache.load_json(relative)
    if cached is not None:
        return cached.get("markets") or []
    order = ("historical/markets", "markets") if season == 20252026 else ("markets", "historical/markets")
    markets = []
    seen = set()
    for root in order:
        payload = kalshi._get(f"{kalshi.BASE}/{root}?event_ticker={event_ticker}&limit=200")
        if not payload:
            continue
        for market in payload.get("markets") or []:
            ticker = market.get("ticker")
            if not ticker or ticker in seen:
                continue
            seen.add(ticker)
            markets.append({
                "ticker": ticker,
                "floor": market.get("floor_strike"),
                "title": market.get("yes_sub_title") or "",
            })
        if markets:
            break
    cache.save_json(relative, {"markets": markets}, pretty=False)
    return markets


def pick_team_market(markets: list, event_ticker: str, abbrev: str, line: float):
    code = kalshi.team_code(abbrev)
    for market in by_strike(markets, line):
        if team_code_of(market["ticker"], event_ticker) == code:
            return market["ticker"]
    return None


def _tokens(market: dict):
    tokens = [str(item) for item in polymarket.parse_json_list(market.get("clobTokenIds"))]
    if len(tokens) < 2:
        return None, None
    return tokens[0], tokens[1]


def _pack_market(market: dict, side: str | None) -> dict | None:
    yes_token, no_token = _tokens(market)
    if not yes_token or not no_token:
        return None
    condition = market.get("conditionId") or market.get("condition_id") or ""
    if not condition:
        return None
    rate, taker_only = edge_hunt._fee_fields(market)
    return {
        "condition": condition,
        "yes_token": yes_token,
        "no_token": no_token,
        "fee_rate": rate,
        "taker_only": taker_only,
        "side": side,
        "question": market.get("question") or "",
    }


def load_poly_markets(game: dict) -> dict:
    relative = f"wave2/polymarket/{game['id']}.json"
    cached = cache.load_json(relative)
    if cached is not None:
        return cached
    event = None
    shaped = {
        "away_abbrev": game.get("away_abbrev") or game.get("away"),
        "home_abbrev": game.get("home_abbrev") or game.get("home"),
        "date": game["date"],
        "start": game.get("iso_start") or "",
    }
    for slug in edge_hunt._event_slugs(shaped):
        try:
            event = polymarket.fetch_event_by_slug(slug)
        except RuntimeError:
            event = None
        if event and event.get("markets"):
            break
    saved = {"total": None, "spread": None}
    if event:
        markets = event.get("markets") or []
        total = lines.choose_total(markets, TOTAL_LINE)
        if total:
            saved["total"] = _pack_market(total, None)
        side, spread = lines.choose_puck_line(markets, game["home_name"], game["away_name"])
        if spread and side:
            saved["spread"] = _pack_market(spread, side)
    cache.save_json(relative, saved, pretty=False)
    return saved


def _strip_poly(row: dict, yes_token: str, no_token: str):
    token = str(row.get("token_id") or "")
    if token == yes_token:
        which = "yes"
    elif token == no_token:
        which = "no"
    else:
        return None
    side = row.get("side") or ""
    if side not in ("BUY", "SELL"):
        return None
    try:
        return {"t": int(row["timestamp"]), "p": float(row["price"]), "s": float(row["size"]), "token": which}
    except (TypeError, ValueError, KeyError):
        return None


def _strip_yesno(row: dict):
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
    price = yes if side == "yes" else no
    return {"t": int(moment.timestamp()), "p": price, "s": count, "token": side}


def _download_tape(relative: str, url: str, source: str, start: int, end: int, strip, force: bool = False):
    edge_hunt._cached_pages(relative, url, source, start, end, strip, force)


def _poly_strip(yes_token: str, no_token: str):
    def strip(row, yes=yes_token, no=no_token):
        return _strip_poly(row, yes, no)
    return strip


def download_one(spec: dict) -> str | None:
    """One trade tape. An empty historical list is asked again on the live list."""
    try:
        if spec["source"] == "Polymarket":
            _download_tape(
                spec["path"], spec["url"], "Polymarket", spec["start"], spec["end"],
                _poly_strip(spec["yes"], spec["no"]),
            )
            return None
        _download_tape(spec["path"], spec["url"], "Kalshi", spec["start"], spec["end"], _strip_yesno)
        cached = cache.load_json(spec["path"]) or {}
        if cached.get("trades"):
            return None
        _download_tape(
            spec["path"], spec["alt"], "Kalshi", spec["start"], spec["end"], _strip_yesno, force=True,
        )
    except RuntimeError as error:
        return str(error)[:180]
    return None


def load_tape(relative: str, start: int, end: int):
    """Trades when the tape is complete for this window. Incomplete tapes are dropped."""
    payload = cache.load_json(relative) or {}
    if not payload.get("complete") or payload.get("start") != start or payload.get("end") != end:
        return None
    return payload.get("trades") or []


def _fee_schedule(series: str) -> dict:
    info = lines._series_fee(series)
    fee_type = info.get("fee_type")
    if fee_type not in ("quadratic", "quadratic_with_maker_fees"):
        raise RuntimeError(f"{series} fee type {fee_type} is not in the rules.")
    return {"fee_type": fee_type, "fee_multiplier": float(info.get("fee_multiplier") or 1)}


def _attach_markets(games: list, jobs: list) -> list:
    by_id = {game["id"]: game for game in games}
    attached = []
    for job in jobs:
        game = by_id.get(job["game_id"])
        if not game:
            continue
        attached.append({
            **job,
            "id": game["id"],
            "home_name": game["home_name"],
            "away_name": game["away_name"],
            "away_abbrev": game["away_abbrev"],
            "home_abbrev": game["home_abbrev"],
            "iso_start": game.get("start") or "",
        })
    return attached


def resolve_books(job: dict) -> dict:
    """The markets this game will be scored on. Missing is not a loss."""
    relative = f"wave2/books/{job['game_id']}.json"
    cached = cache.load_json(relative)
    if cached is not None:
        return cached
    try:
        return _resolve_books(job, relative)
    except RuntimeError as error:
        return {"poly_total": None, "poly_spread": None, "kalshi": {}, "error": str(error)[:180]}


def _resolve_books(job: dict, relative: str) -> dict:
    poly = load_poly_markets(job)
    stamp = event_stamp(job["date"], job["away"], job["home"])
    books = {"poly_total": poly.get("total"), "poly_spread": poly.get("spread"), "kalshi": {}}
    for series, line, kind in (
        ("KXNHLTOTAL", TOTAL_LINE, "total"),
        ("KXNHLSPREAD", SPREAD_LINE, "spread"),
        ("KXNHLTEAMTOTAL", TEAM_LINE, "team"),
    ):
        event = f"{series}-{stamp}"
        markets = list_event(event, job["season"])
        if kind == "total":
            found = by_strike(markets, line)
            books["kalshi"]["total"] = found[0]["ticker"] if found else None
        elif kind == "spread":
            home = pick_team_market(markets, event, job["home"], line)
            away = pick_team_market(markets, event, job["away"], line)
            books["kalshi"]["spread"] = home or away
            books["kalshi"]["spread_side"] = "home" if home else ("away" if away else None)
        else:
            books["kalshi"]["home_team"] = pick_team_market(markets, event, job["home"], line)
            books["kalshi"]["away_team"] = pick_team_market(markets, event, job["away"], line)
    cache.save_json(relative, books, pretty=False)
    return books


def tape_specs(job: dict, books: dict) -> list:
    specs = []
    start, end = job["start"], job["end"]
    for key in ("poly_total", "poly_spread"):
        market = books.get(key)
        if not market:
            continue
        condition = market["condition"]
        specs.append({
            "source": "Polymarket",
            "path": f"wave2/poly/{condition}.json",
            "url": f"https://data-api.polymarket.com/v2/trades?condition={condition}&limit=1000",
            "start": start,
            "end": end,
            "yes": market["yes_token"],
            "no": market["no_token"],
        })
    historical = f"{kalshi.BASE}/historical/trades?ticker={{ticker}}&limit=1000"
    live_url = f"{kalshi.BASE}/markets/trades?ticker={{ticker}}&limit=1000"
    first, second = (historical, live_url) if job["season"] == 20252026 else (live_url, historical)
    tickers = []
    kalshi_books = books.get("kalshi") or {}
    for name in ("total", "spread", "home_team", "away_team"):
        ticker = kalshi_books.get(name)
        if ticker:
            tickers.append(ticker)
    for ticker in tickers:
        specs.append({
            "source": "Kalshi",
            "path": f"wave2/kalshi/{ticker}.json",
            "url": first.format(ticker=ticker),
            "alt": second.format(ticker=ticker),
            "start": start,
            "end": end,
        })
    return specs


def _maker(rate: float, taker_only: bool):
    def fee(price, rate=rate, taker_only=taker_only):
        return edge_hunt.maker_fee(price, rate, taker_only)
    return fee


def _series_fee(info: dict):
    """The series file wins. Quadratic charges a resting bid nothing."""
    fee_type = info["fee_type"]
    multiplier = info["fee_multiplier"]

    def fee(price, fee_type=fee_type, multiplier=multiplier):
        return kalshi_maker_fee(price, fee_type, multiplier)

    return fee


def score_prepared(game: dict, job: dict, books: dict, fees: dict) -> dict:
    """One game. Each market keeps its own earliest fill."""
    states = goal_states(game)
    dist_cache = {}

    def dist(state):
        key = state["t"]
        if key not in dist_cache:
            dist_cache[key] = distribution(game["strength"], state)
        return dist_cache[key]

    bets = {}
    home_score = int(job["home_score"])
    away_score = int(job["away_score"])
    final_total = home_score + away_score
    over_won = final_total >= 7
    home_cover = home_score - away_score >= 2
    away_cover = away_score - home_score >= 2
    home_team_won = home_score >= 4
    away_team_won = away_score >= 4

    def money_quotes(state):
        if game["strength"] is None:
            return None
        fair = dist(state)["moneyline"]
        return [("home", fair), ("away", 1.0 - fair)]

    kay_fee = fees["KXNHLGAME"]
    bets["kalshi_ml"] = first_fill(
        game, states, money_quotes, game["kalshi"],
        lambda token, won=game["home_won"]: won == 1 if token == "home" else won == 0,
        lambda price: kalshi_maker_fee(price, kay_fee["fee_type"], kay_fee["fee_multiplier"]),
        EDGE, FILL_WINDOW, True,
    )

    poly_total = books.get("poly_total")
    if poly_total:
        trades = load_tape(f"wave2/poly/{poly_total['condition']}.json", job["start"], job["end"])
        bets["poly_total"] = first_fill(
            game, states,
            lambda state: [("yes", dist(state)["over"]), ("no", 1.0 - dist(state)["over"])],
            trades or [],
            lambda token, won=over_won: won if token == "yes" else not won,
            _maker(poly_total["fee_rate"], poly_total["taker_only"]),
            EDGE, FILL_WINDOW, True,
        )
    else:
        bets["poly_total"] = None

    kay_total = (books.get("kalshi") or {}).get("total")
    if kay_total:
        trades = load_tape(f"wave2/kalshi/{kay_total}.json", job["start"], job["end"])
        bets["kalshi_total"] = first_fill(
            game, states,
            lambda state: [("yes", dist(state)["over"]), ("no", 1.0 - dist(state)["over"])],
            trades or [],
            lambda token, won=over_won: won if token == "yes" else not won,
            _series_fee(fees["KXNHLTOTAL"]),
            EDGE, FILL_WINDOW, True,
        )
    else:
        bets["kalshi_total"] = None

    poly_spread = books.get("poly_spread")
    if poly_spread:
        side = poly_spread["side"]
        trades = load_tape(f"wave2/poly/{poly_spread['condition']}.json", job["start"], job["end"])

        def spread_quotes(state, side=side):
            fair = dist(state)["home_cover"] if side == "home" else dist(state)["away_cover"]
            return [("yes", fair), ("no", 1.0 - fair)]

        cover = home_cover if side == "home" else away_cover
        bets["poly_spread"] = first_fill(
            game, states, spread_quotes, trades or [],
            lambda token, won=cover: won if token == "yes" else not won,
            _maker(poly_spread["fee_rate"], poly_spread["taker_only"]),
            EDGE, FILL_WINDOW, True,
        )
    else:
        bets["poly_spread"] = None

    kay_spread = (books.get("kalshi") or {}).get("spread")
    kay_side = (books.get("kalshi") or {}).get("spread_side")
    if kay_spread and kay_side:
        trades = load_tape(f"wave2/kalshi/{kay_spread}.json", job["start"], job["end"])

        def kay_spread_quotes(state, side=kay_side):
            fair = dist(state)["home_cover"] if side == "home" else dist(state)["away_cover"]
            return [("yes", fair), ("no", 1.0 - fair)]

        cover = home_cover if kay_side == "home" else away_cover
        bets["kalshi_spread"] = first_fill(
            game, states, kay_spread_quotes, trades or [],
            lambda token, won=cover: won if token == "yes" else not won,
            _series_fee(fees["KXNHLSPREAD"]),
            EDGE, FILL_WINDOW, True,
        )
    else:
        bets["kalshi_spread"] = None

    bets["kalshi_team"] = _team_fill(game, states, dist, job, books, home_team_won, away_team_won, fees)
    return bets


def _team_fill(game, states, dist, job, books, home_won, away_won, fees):
    """Both teams are posted. The earlier fill is the bet."""
    found = []
    kalshi_books = books.get("kalshi") or {}
    for rank, (name, won) in enumerate((("home_team", home_won), ("away_team", away_won))):
        ticker = kalshi_books.get(name)
        if not ticker:
            continue
        trades = load_tape(f"wave2/kalshi/{ticker}.json", job["start"], job["end"])
        if not trades or game["strength"] is None:
            continue
        key = "home_team" if name == "home_team" else "away_team"
        for state in states:
            fair = dist(state)[key]
            fill = choose_rest(
                trades,
                [("yes", fair), ("no", 1.0 - fair)],
                state["t"] + ACT_DELAY,
                game["game_end"],
                FILL_WINDOW,
                EDGE,
                True,
            )
            if fill is None:
                continue
            side_won = won if fill["token"] == "yes" else not won
            team_fee = _series_fee(fees["KXNHLTEAMTOTAL"])
            found.append({
                "profit": evaluate._bet_profit(fill["price"], side_won) - team_fee(fill["price"]),
                "clv": fill["clv"],
                "t": fill["t"],
                "dollars": fill["dollars"],
                "price": fill["price"],
                "rank": rank,
                "season": game["season"],
            })
            break
    if not found:
        return None
    found.sort(key=lambda item: (item["t"], item["rank"]))
    return found[0]


def sensitivity_bet(game: dict, edge: float, window_seconds: int):
    """The first study's game-winner resting bid, with one number changed."""
    if game["strength"] is None:
        return None
    fee = _maker(game["fee_rate"], game["taker_only"])

    def quotes(state):
        fair = edge_hunt._model_from_state(game["strength"], state)
        if fair is None:
            return None
        return [("home", fair), ("away", 1.0 - fair)]

    return first_fill(
        game, goal_states(game), quotes, game["poly"],
        lambda token, won=game["home_won"]: won == 1 if token == "home" else won == 0,
        fee, edge, window_seconds, False,
    )


def _median(bets: list) -> float | None:
    sizes = [bet["dollars"] for bet in bets if bet.get("dollars") is not None]
    if not sizes:
        return None
    return statistics.median(sizes)


def _summarize(bets: list, seed: int) -> dict:
    cell = edge_hunt._cell(bets, seed)
    seasons = {}
    for offset, label in enumerate(("2025/26", "2026/27")):
        seasons[label] = edge_hunt._cell(edge_hunt._by_season(bets, label), seed + 20 + offset)
    cell["median_dollars"] = None if _median(bets) is None else round(_median(bets), 2)
    cell["verdict"] = edge_hunt.verdict_word(cell)
    cell["seasons"] = seasons
    return cell


def _cents(value) -> str:
    if value is None:
        return "n/a"
    return f"{value * 100:+.1f}c"


def _dollars(value) -> str:
    if value is None:
        return "n/a"
    return f"${value:.0f}"


def _season_note(cell: dict) -> str:
    bits = []
    above = []
    for label in ("2025/26", "2026/27"):
        season = cell["seasons"][label]
        if not season["bets"]:
            bits.append(f"none in {label}")
            continue
        bits.append(
            f"{season['bets']} in {label} at {edge_hunt._format_pct(season.get('roi'))} "
            f"({edge_hunt._format_range(season)})"
        )
        if season.get("roi_low") is not None:
            above.append(season["roi_low"] > 0)
    note = "; ".join(bits)
    if len(above) == 2 and above[0] != above[1]:
        note += ". The two seasons disagree about whether the range is above zero"
    return note


def _paper_ok(cell: dict) -> bool:
    """The gate written in the rules. Sensitivity rows are not passed in."""
    if cell["verdict"] != "real":
        return False
    if cell.get("mean_clv") is None or cell["mean_clv"] <= 0:
        return False
    ranged = []
    for label in ("2025/26", "2026/27"):
        season = cell["seasons"][label]
        if season.get("roi_low") is not None:
            ranged.append(season["roi_low"] > 0)
    if len(ranged) == 2 and not all(ranged):
        return False
    return True


def _write(report: dict) -> None:
    lines_out = [
        "# Resting bids on the markets the first two studies did not cover",
        "",
        report["intro"],
        "",
        "| Market | Bets | ROI | 90% range | CLV | Median size at bid | Verdict |",
        "| --- | ---: | ---: | --- | ---: | ---: | --- |",
    ]
    for row in report["rows"]:
        lines_out.append(
            f"| {row['name']} | {row['bets']} | {row['roi']} | {row['range']} | {row['clv']} | {row['size']} | {row['verdict']} |"
        )
    lines_out.extend(["", "## What each row says", ""])
    for row in report["rows"]:
        lines_out.append(f"- {row['sentence']}")
    lines_out.extend(["", "## Nightly paper test", "", report["paper"], ""])
    lines_out.append(
        "The period-winner and period-total edges from the other study were not re-scored. "
        "Their trade tapes and their walk-forward rates are not in this checkout, and a different model would be a different bet."
    )
    lines_out.append("")
    OUT_MD.write_text("\n".join(lines_out), encoding="utf-8")
    OUT_JSON.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


def study() -> dict:
    self_check()
    if not RULES_PATH.exists():
        raise RuntimeError("The rules file is missing. Score nothing until it is committed.")
    text = RULES_PATH.read_text(encoding="utf-8")
    if "8401" not in text or "already decided" not in text.casefold():
        raise RuntimeError("The rules file is not the one this scorer was written against.")
    fees = {series: _fee_schedule(series) for series in ("KXNHLGAME", "KXNHLTOTAL", "KXNHLSPREAD", "KXNHLTEAMTOTAL")}
    print("Fees", {name: (info["fee_type"], info["fee_multiplier"]) for name, info in fees.items()})

    games = edge_hunt._download_schedules()
    boards = edge_hunt._scoreboards(games)
    jobs, coverage = edge_hunt._match_jobs(games, boards)
    jobs = _attach_markets(games, jobs)
    print(f"Resolving markets for {len(jobs)} games")
    books = {}
    done = 0
    with ThreadPoolExecutor(WORKERS) as pool:
        futures = {pool.submit(resolve_books, job): job["game_id"] for job in jobs}
        for future in as_completed(futures):
            books[futures[future]] = future.result()
            done += 1
            if done % 200 == 0 or done == len(futures):
                print(f"  markets {done}/{len(futures)}")

    specs = []
    seen_paths = set()
    for job in jobs:
        for spec in tape_specs(job, books[job["game_id"]]):
            if spec["path"] in seen_paths:
                continue
            seen_paths.add(spec["path"])
            specs.append(spec)
    print(f"Tapes to check: {len(specs)}")
    failures = []
    done = 0
    with ThreadPoolExecutor(WORKERS) as pool:
        futures = [pool.submit(download_one, spec) for spec in specs]
        for future in as_completed(futures):
            failure = future.result()
            if failure:
                failures.append(failure)
            done += 1
            if done % 200 == 0 or done == len(futures):
                print(f"  tapes {done}/{len(futures)}")
    if failures:
        print(f"  {len(failures)} download failures, first: {failures[0]}")

    collected = {key: [] for key, _name in ROWS}
    sensitive = {key: [] for key, _name, _edge, _window in SENSITIVITY}
    scored = 0
    skipped = 0
    openings_won = []
    openings_lost = []
    for job in jobs:
        prepared = edge_hunt._prepare_game(job)
        if prepared is None:
            skipped += 1
            continue
        scored += 1
        if prepared["opening"] is not None:
            bucket = openings_won if prepared["home_won"] else openings_lost
            bucket.append(prepared["opening"])
        bets = score_prepared(prepared, job, books[job["game_id"]], fees)
        for key, _name in ROWS:
            bet = bets.get(key)
            if bet is not None:
                collected[key].append(bet)
        for key, _name, edge, window in SENSITIVITY:
            bet = sensitivity_bet(prepared, edge, window)
            if bet is not None:
                sensitive[key].append(bet)
        if scored % 200 == 0:
            print(f"  scored {scored}")
    print(f"Scored {scored}, skipped {skipped}")
    if openings_won and openings_lost:
        if sum(openings_won) / len(openings_won) <= sum(openings_lost) / len(openings_lost):
            raise RuntimeError("The home price was not higher when the home team won. No bet is kept.")

    rows = []
    detail = {}
    joiners = []
    for key, name in ROWS:
        cell = _summarize(collected[key], SEEDS[key])
        detail[key] = cell
        record = {
            "name": name,
            "bets": cell["bets"],
            "roi": edge_hunt._format_pct(cell.get("roi")),
            "range": edge_hunt._format_range(cell),
            "clv": _cents(cell.get("mean_clv")),
            "size": _dollars(cell.get("median_dollars")),
            "verdict": cell["verdict"],
            "sentence": (
                f"{name}: {cell['bets']} bets. {_season_note(cell).rstrip('.')}. "
                f"Verdict: {cell['verdict']}."
            ),
        }
        rows.append(record)
        if _paper_ok(cell):
            joiners.append(name)
    for key, name, _edge, _window in SENSITIVITY:
        cell = _summarize(sensitive[key], SEEDS[key])
        detail[key] = cell
        rows.append({
            "name": name + " (not a rule)",
            "bets": cell["bets"],
            "roi": edge_hunt._format_pct(cell.get("roi")),
            "range": edge_hunt._format_range(cell),
            "clv": _cents(cell.get("mean_clv")),
            "size": _dollars(cell.get("median_dollars")),
            "verdict": "report only",
            "sentence": (
                f"{name} is a sensitivity check, not a new rule. "
                f"{cell['bets']} bets. {_season_note(cell).rstrip('.')}. "
                f"The same bar would have said {cell['verdict']}. It does not change the frozen 8 cents and 60 seconds."
            ),
        })

    published_path = cache.REPO_ROOT / "studies" / "edge-hunt-live.json"
    published_rest = None
    if published_path.exists():
        payload = json.loads(published_path.read_text(encoding="utf-8"))
        for item in payload.get("detail") or []:
            if item.get("id") == "rest":
                published_rest = item.get("cell") or {}
    frozen = detail["sens_frozen"]
    if published_rest and published_rest.get("bets") != frozen["bets"]:
        reprint = (
            f" The frozen reprint produced {frozen['bets']} bets against the published {published_rest.get('bets')}. "
            "The sensitivity is still the same entry with one number moved, and it is not used as a new rule."
        )
    else:
        reprint = " The frozen reprint matches the published bet count." if published_rest else ""

    held = [
        name for key, name in ROWS
        if detail[key]["verdict"] == "real" and name not in joiners
    ]
    thin = []
    for key, name in ROWS:
        if name not in joiners:
            continue
        for label in ("2025/26", "2026/27"):
            count = detail[key]["seasons"][label]["bets"]
            if 0 < count < edge_hunt.MIN_BETS:
                thin.append(f"{name} has only {count} bets in {label}, so that season has no range of its own")
    if not joiners:
        paper = (
            "None of these markets should join the nightly paper test. "
            "A new row joins only when the pooled range is above zero, the average closing line is positive, "
            "and both seasons are above zero when both have a range. "
            "The sensitivity rows are not candidates."
        )
    else:
        paper = (
            "Add "
            + " and ".join(joiners)
            + " to the nightly paper test, on the frozen entry: bid the fair price minus 8 cents, "
            "wait 45 seconds, leave the bid up for 60 seconds, fill only when later trades cross it, "
            "and do not post a side the score has already decided."
        )
        if thin:
            paper += " " + ". ".join(thin) + "."
        if held:
            paper += " Left off, because one season's range includes zero: " + ", ".join(held) + "."
        paper += " The sensitivity rows stay off the watcher."
    sens_lows = [detail[key].get("roi_low") for key, _name, _edge, _window in SENSITIVITY]
    if all(low is not None and low > 0 for low in sens_lows):
        paper += (
            " On the game winner that was already real, a 6 cent gap and a 10 cent gap, "
            "and a 30 second window and a 120 second window, each keep the range above zero. "
            "The profit is a hill around the frozen 8 cents and 60 seconds, not a single spike. "
            "Those four rows do not replace the frozen rule."
        )
    present = {key: 0 for key in ("poly_total", "poly_spread", "total", "spread", "team")}
    for job in jobs:
        book = books[job["game_id"]]
        if book.get("poly_total"):
            present["poly_total"] += 1
        if book.get("poly_spread"):
            present["poly_spread"] += 1
        kay = book.get("kalshi") or {}
        if kay.get("total"):
            present["total"] += 1
        if kay.get("spread"):
            present["spread"] += 1
        if kay.get("home_team") or kay.get("away_team"):
            present["team"] += 1
    intro = (
        "The resting bid from the first study, scored on the markets it had not touched. "
        "The rules in `studies/edge-hunt-live-wave2-rules.md` were committed before these numbers. "
        "We act 45 seconds after a regulation goal, bid the fair price minus 8 cents for 60 seconds, "
        "and count a fill only when later trades at or below that bid add up to $50. "
        "A side whose fair price is already 0 or 1 is not posted. "
        f"Kalshi game-winner fee file: {fees['KXNHLGAME']['fee_type']}, multiplier {fees['KXNHLGAME']['fee_multiplier']}. "
        f"Total, spread, and team total: {fees['KXNHLTOTAL']['fee_type']}, {fees['KXNHLSPREAD']['fee_type']}, {fees['KXNHLTEAMTOTAL']['fee_type']}. "
        f"Markets found: Polymarket total {present['poly_total']}, Polymarket puck line {present['poly_spread']}, "
        f"Kalshi total {present['total']}, Kalshi puck line {present['spread']}, Kalshi team total {present['team']}. "
        f"Games scored {scored}, skipped {skipped}, download failures {len(failures)}."
        + reprint
    )
    report = {"intro": intro, "rows": rows, "paper": paper, "detail": detail, "fees": fees, "coverage": {**coverage, "present": present, "scored": scored, "skipped": skipped, "download_failures": len(failures)}}
    _write(report)
    print(paper)
    for row in rows:
        print(f"  {row['verdict']}: {row['name']} | {row['bets']} | {row['roi']} | {row['range']} | {row['clv']} | {row['size']}")
    return report


if __name__ == "__main__":
    study()
