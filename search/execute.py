"""Could the goal-price edge have been traded? No real bets.

These rules were written before this file read a trade. They are not
moved after the ROI comes back.

The model, the 8 cents, and the 5 to 95 cent band are the ones already
frozen in live.py. This file only changes how the bet would have been
filled.

- Polymarket is the book we judge. Kalshi is the same fill, not a second bet.
- A regulation goal is skipped when another regulation goal lands within
  2 minutes, the same window as the original bet.
- We cannot act until the delay after the goal. The delays are 0, 15,
  30, 60, and 120 seconds. 60 seconds is the one that is judged. The
  others only say when the edge dies.
- The fill is the first taker buy of the token we want, in the 30
  seconds after we can act. A last print is not a fill. A sale is not
  a price we can buy.
- Buy the home token when the model is more than 8 cents above that
  ask. Buy the away token when the model's away chance is more than 8
  cents above that ask. If both clear, take the wider gap.
- The historical Polymarket moneyline fee is charged. On these markets
  that fee is zero. A 5 cent fee, the later schedule, is shown beside
  it and is not the verdict.
- Kalshi charges its published taker fee.
- Size is dollars of taker buys at or below our ask, from the moment
  we can act through the next 60 seconds. The $50 row and the $500 row
  keep a bet only when that sum covers the stake.
- One bet per game: the earliest goal whose fill covers the stake. That is the judged row.
- The edge is concentrated when the profit of every game except the
  best 10 is not positive. Concentrated money is maybe, not real.
- Real needs at least 100 games, a 90% ROI range above zero, and a
  profit that is not those 10 games. Fewer than 100 games is noise.
  A positive ROI whose range includes zero is maybe.
- If the free trade list never reaches the game for half the games
  that have a price, the verdict is maybe. Missing trades are not a loss.
- The edge dies at the first of 15, 30, 60, and 120 seconds where the
  judged row no longer clears. The 0 second row is the reference.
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
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import cache
import download
import evaluate
import fetch
import kalshi
import lines
import live
import polymarket
import strategies

# Frozen before the trades were read. Do not retune these.
DELAYS = (0, 15, 30, 60, 120)
JUDGED_DELAY = 60
FILL_WAIT = 30
SIZE_WINDOW = 60
STAKE_SMALL = 50.0
STAKE_LARGE = 500.0
MIN_GAMES = 100
BEST_GAMES = 10
PAGE_CAP = 40
HYPOTHETICAL_FEE = 0.05
SEED = 6400

OUT_PATH = cache.REPO_ROOT / "web" / "execute.json"

RULES_PLAIN = (
    "The 8-cent goal bet, filled as a taker. The price is the first buy of that token "
    "in the 30 seconds after a delay, not the last print. One bet per game, the earliest goal that covers the stake. "
    "A bet counts for $50 or $500 only when that many dollars traded at or below the ask "
    "in the next minute. The judged delay is 60 seconds. "
    "These cuts were set before the trades were read."
)


def first_buy(trades: list[dict], token: str, start: int, wait: int):
    """First taker buy of `token` strictly after `start`, within `wait` seconds."""
    found = None
    deadline = start + wait
    for trade in trades:
        if trade["token"] != token or trade["side"] != "BUY":
            continue
        stamp = trade["t"]
        if stamp < start or stamp > deadline:
            continue
        if found is None or stamp < found["t"]:
            found = trade
    return found


def notional_at_or_better(trades: list[dict], token: str, start: int, window: int, limit: float) -> float:
    """Dollars of taker buys at or below `limit` in the window after `start`."""
    total = 0.0
    deadline = start + window
    for trade in trades:
        if trade["token"] != token or trade["side"] != "BUY":
            continue
        stamp = trade["t"]
        if stamp < start or stamp > deadline:
            continue
        if trade["p"] <= limit + 1e-9:
            total += trade["s"] * trade["p"]
    return total


def choose_side(model: float, home_ask, away_ask):
    """Home or away when that ask is more than 8 cents under the model."""
    best = None
    if home_ask is not None and live.PRICE_FLOOR <= home_ask <= 1.0 - live.PRICE_FLOOR:
        gap = model - home_ask
        if gap > live.LIVE_EDGE:
            best = ("home", home_ask, gap)
    if away_ask is not None and live.PRICE_FLOOR <= away_ask <= 1.0 - live.PRICE_FLOOR:
        gap = (1.0 - model) - away_ask
        if gap > live.LIVE_EDGE and (best is None or gap > best[2]):
            best = ("away", away_ask, gap)
    return best


def execution_verdict(cell: dict, concentrated: bool) -> str:
    """real, maybe, or noise. The cell is the judged fill."""
    bets = cell.get("bets") or 0
    roi = cell.get("roi")
    low = cell.get("roi_low")
    if bets < MIN_GAMES or roi is None or roi <= 0:
        return "noise"
    if low is None or low <= 0 or concentrated:
        return "maybe"
    return "real"


def dies_at(cells: dict):
    """The first judged delay whose range is not above zero. None if none of them die."""
    for delay in DELAYS:
        if delay == 0:
            continue
        cell = cells.get(delay) or {}
        bets = cell.get("bets") or 0
        roi = cell.get("roi")
        low = cell.get("roi_low")
        if bets < MIN_GAMES or roi is None or roi <= 0 or low is None or low <= 0:
            return delay
    return None


def _money(profits: list[float], seed: int) -> dict:
    return strategies._money(profits, None, seed)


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
        moment = datetime.fromisoformat(row["created_time"].replace("Z", "+00:00"))
    except (TypeError, ValueError, KeyError):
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
        "s": count,
        "side": "BUY",
        "token": token,
    }


def _pages(url: str, source: str, window_start: int, window_end: int, strip):
    """Walk a newest-first trade list and keep the game window.

    Wallet fields are never copied. Returns (trades, complete).
    """
    kept = []
    cursor = None
    newest_first = None
    complete = False
    for _page in range(PAGE_CAP):
        page_url = url
        if cursor:
            joiner = "&" if "?" in url else "?"
            page_url = f"{url}{joiner}cursor={urllib.parse.quote(cursor, safe='')}"
        if source == "Polymarket":
            payload = fetch.fetch_json(page_url, source)
            rows = payload.get("data") or []
            page = payload.get("pagination") or {}
            cursor = page.get("next_cursor") or ""
            has_more = bool(page.get("has_more")) and bool(cursor)
        else:
            payload = kalshi._get(page_url) or {}
            rows = payload.get("trades") or []
            cursor = payload.get("cursor") or ""
            has_more = bool(cursor) and bool(rows)
        stamps = []
        for row in rows:
            item = strip(row)
            if item is None:
                continue
            stamps.append(item["t"])
            if window_start <= item["t"] <= window_end:
                kept.append(item)
        if newest_first is None and len(stamps) >= 2:
            newest_first = stamps[0] >= stamps[-1]
        if not rows or not has_more:
            complete = True
            break
        if newest_first and stamps and min(stamps) < window_start:
            complete = True
            break
        if newest_first is False and stamps and max(stamps) > window_end:
            complete = True
            break
    else:
        complete = False
    kept.sort(key=lambda item: item["t"])
    return kept, complete


def _download_poly(job: dict) -> str | None:
    relative = f"execute/poly/{job['condition']}.json"
    cached = cache.load_json(relative)
    if cached is not None and cached.get("complete") and cached.get("start") == job["start"]:
        return None
    try:
        trades, complete = _pages(
            f"https://data-api.polymarket.com/v2/trades?condition={job['condition']}&limit=1000",
            "Polymarket",
            job["start"],
            job["end"],
            lambda row: _strip_poly(row, job["token"], job["away_token"]),
        )
    except RuntimeError as error:
        return str(error)[:180]
    cache.save_json(
        relative,
        {"complete": complete, "start": job["start"], "trades": trades},
        pretty=False,
    )
    return None


def _download_kalshi(job: dict) -> str | None:
    relative = f"execute/kalshi/{job['ticker']}.json"
    cached = cache.load_json(relative)
    if cached is not None and cached.get("complete") and cached.get("start") == job["start"]:
        return None
    try:
        trades, complete = _pages(
            f"{kalshi.BASE}/historical/trades?ticker={job['ticker']}&limit=1000",
            "Kalshi",
            job["start"],
            job["end"],
            _strip_kalshi,
        )
        if not trades and not complete:
            live_trades, live_complete = _pages(
                f"{kalshi.BASE}/markets/trades?ticker={job['ticker']}&limit=1000",
                "Kalshi",
                job["start"],
                job["end"],
                _strip_kalshi,
            )
            trades, complete = live_trades, live_complete
    except RuntimeError as error:
        return str(error)[:180]
    cache.save_json(
        relative,
        {"complete": complete, "start": job["start"], "trades": trades},
        pretty=False,
    )
    return None


def _goal_rows(job: dict) -> list[dict]:
    """One row per regulation goal, with the frozen model and no price."""
    summary = cache.load_json(f"espn/summary/{job['espn_id']}.json")
    pbp = cache.load_json(f"nhl/pbp/{job['game_id']}.json")
    prices = cache.load_json(f"polymarket/inplay/{job['token']}.json")
    if not summary or not prices:
        return []
    plays = summary.get("plays") or []
    if not plays:
        return []
    points = live._points(prices.get("history"))
    header = ((summary.get("header") or {}).get("competitions") or [{}])[0]
    home_id = None
    home_score = away_score = 0
    for competitor in header.get("competitors") or []:
        if competitor.get("homeAway") == "home":
            home_id = str((competitor.get("team") or {}).get("id"))
            home_score = int(competitor.get("score") or 0)
        elif competitor.get("homeAway") == "away":
            away_score = int(competitor.get("score") or 0)
    if home_id is None:
        return []
    home_won = 1 if home_score > away_score else 0
    game_end = live._unix(plays[-1]["wallclock"])
    for play in plays:
        if (play.get("type") or {}).get("text") == "End of Game":
            game_end = live._unix(play["wallclock"])
            break
    usable = [
        (stamp, price)
        for stamp, price in points
        if stamp <= game_end and live.PRICE_FLOOR <= price <= 1.0 - live.PRICE_FLOOR
    ]
    faceoff = None
    for play in plays:
        if (play.get("type") or {}).get("text") == "Period Start" and (play.get("period") or {}).get("number") == 1:
            faceoff = live._unix(play["wallclock"])
            break
    if faceoff is None:
        return []
    opening = live.last_trade(usable, faceoff - 1)
    if opening is None:
        return []
    strength = live.strength_for(opening[1])
    timeline = live._timeline((pbp or {}).get("plays"))
    goal_times = []
    for play in plays:
        if play.get("scoringPlay") and (play.get("period") or {}).get("number", 9) <= 3:
            goal_times.append(live._unix(play["wallclock"]))
    rows = []
    for play in plays:
        if not play.get("scoringPlay"):
            continue
        period = (play.get("period") or {}).get("number") or 0
        if period < 1 or period > 3:
            continue
        elapsed = live.elapsed_seconds((play.get("clock") or {}).get("displayValue") or "")
        stamp = live._unix(play["wallclock"])
        if elapsed is None or stamp > game_end:
            continue
        later = any(stamp < other <= stamp + live.BET_WINDOW for other in goal_times if other != stamp)
        if later:
            continue
        code, _side = live._at_clock(timeline.get(period) or [], elapsed)
        minutes = live.minutes_left(period, elapsed, "REG")
        if minutes is None:
            continue
        model = live._state_probability(
            strength,
            int(play.get("homeScore") or 0),
            int(play.get("awayScore") or 0),
            minutes,
            code,
            "reg",
        )
        rows.append({
            "t": stamp,
            "model": model,
            "home_won": home_won,
            "game_id": job["game_id"],
        })
    rows.sort(key=lambda item: item["t"])
    return rows


def _fill(goal: dict, trades: list[dict], delay: int, fee_rate: float, kalshi_multiplier: float | None):
    """One goal at one delay. None when there is no ask we can lift."""
    action = goal["t"] + delay
    home_ask = first_buy(trades, "home", action, FILL_WAIT)
    away_ask = first_buy(trades, "away", action, FILL_WAIT)
    choice = choose_side(
        goal["model"],
        None if home_ask is None else home_ask["p"],
        None if away_ask is None else away_ask["p"],
    )
    if choice is None:
        return None
    side, price, _gap = choice
    won = goal["home_won"] == 1 if side == "home" else goal["home_won"] == 0
    if kalshi_multiplier is not None:
        fee = kalshi.taker_fee_on_stake(price, kalshi_multiplier)
    else:
        fee = strategies._poly_fee(price, fee_rate)
    dollars = notional_at_or_better(trades, side, action, SIZE_WINDOW, price)
    return {
        "game_id": goal["game_id"],
        "profit": evaluate._bet_profit(price, won) - fee,
        "hypothetical": evaluate._bet_profit(price, won) - strategies._poly_fee(price, HYPOTHETICAL_FEE),
        "dollars": dollars,
        "won": won,
    }


def _cell(fills: list[dict], seed: int, stake: float | None) -> dict:
    picked = []
    seen = set()
    for fill in fills:
        if fill["game_id"] in seen:
            continue
        if stake is not None and fill["dollars"] + 1e-9 < stake:
            continue
        seen.add(fill["game_id"])
        picked.append(fill)
    money = _money([fill["profit"] for fill in picked], seed)
    money["dollars"] = None if not picked else round(sum(fill["dollars"] for fill in picked) / len(picked), 2)
    return money


def _concentrated(fills: list[dict], stake: float) -> bool:
    by_game = {}
    for fill in fills:
        if fill["dollars"] + 1e-9 < stake:
            continue
        by_game.setdefault(fill["game_id"], fill["profit"])
    profits = sorted(by_game.values(), reverse=True)
    if len(profits) <= BEST_GAMES:
        return True
    return sum(profits[BEST_GAMES:]) <= 0


def _jobs() -> list[dict]:
    raw_games = live._load_schedule_games()
    prepared = []
    for game in raw_games:
        prepared.append({
            "id": game["id"],
            "season": game["season"],
            "date": game["gameDate"],
            "start": game.get("startTimeUTC") or "",
            "away_abbrev": game["awayTeam"]["abbrev"],
            "home_abbrev": game["homeTeam"]["abbrev"],
            "away_name": game["awayTeam"]["commonName"]["default"],
            "home_name": game["homeTeam"]["commonName"]["default"],
        })
    matched = download.match_events(prepared, lines._load_events())
    dates = sorted({game["date"] for game in prepared if game["id"] in matched})
    by_teams = {}
    for day in dates:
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
                by_teams[(away, home)] = str(event["id"])
    jobs = []
    for game in prepared:
        info = matched.get(game["id"])
        if not info:
            continue
        espn_id = by_teams.get((game["away_abbrev"], game["home_abbrev"]))
        if not espn_id:
            continue
        market = info["market"]
        token = download.home_token(market, game["home_name"], game["away_name"])
        tokens = [str(item) for item in polymarket.parse_json_list(market.get("clobTokenIds"))]
        away_token = next((item for item in tokens if item != token), None)
        condition = market.get("conditionId") or market.get("condition_id") or ""
        if not token or not away_token or not condition:
            continue
        try:
            puck = download._puck_ts(game, info)
        except (ValueError, TypeError):
            continue
        jobs.append({
            "game_id": game["id"],
            "espn_id": espn_id,
            "token": token,
            "away_token": away_token,
            "condition": condition,
            "ticker": kalshi.ticker(game["date"], game["away_abbrev"], game["home_abbrev"], game["home_abbrev"]),
            "start": puck - 15 * 60,
            "end": puck + 5 * 3600,
            "fee_rate": lines._fee_rate(market),
        })
    return jobs


def _reference(jobs: list[dict]) -> dict:
    """The original last-trade rule, recomputed so this run can be compared with it."""
    profits = []
    for job in jobs:
        try:
            row = live._score_one(job)
        except (KeyError, TypeError, ValueError):
            row = None
        if not row:
            continue
        for bet in row.get("bets") or []:
            if bet.get("profit") is not None:
                profits.append(bet["profit"])
    return _money(profits, SEED)


def study() -> dict:
    print("Execution check")
    jobs = _jobs()
    print(f"  {len(jobs)} games")
    try:
        spread_fee = lines._series_fee("KXNHLGAME")
        kalshi_multiplier = spread_fee["fee_multiplier"] if (spread_fee.get("fee_type") or "").startswith("quadratic") else 1.0
    except RuntimeError as error:
        print(f"  Kalshi fee schedule unavailable: {error}")
        kalshi_multiplier = 1.0

    failures = []
    done = 0
    with ThreadPoolExecutor(8) as pool:
        futures = [pool.submit(_download_poly, job) for job in jobs]
        futures += [pool.submit(_download_kalshi, job) for job in jobs]
        for future in as_completed(futures):
            failure = future.result()
            if failure:
                failures.append(failure)
            done += 1
            if done % 400 == 0 or done == len(futures):
                print(f"  downloaded {done}/{len(futures)}")

    poly_complete = 0
    kalshi_complete = 0
    grouped = {
        "polymarket": {delay: [] for delay in DELAYS},
        "kalshi": {delay: [] for delay in DELAYS},
    }
    for job in jobs:
        goals = _goal_rows(job)
        poly = cache.load_json(f"execute/poly/{job['condition']}.json") or {}
        kay = cache.load_json(f"execute/kalshi/{job['ticker']}.json") or {}
        if poly.get("complete"):
            poly_complete += 1
        if kay.get("complete"):
            kalshi_complete += 1
        books = []
        if poly.get("complete"):
            books.append(("polymarket", poly.get("trades") or [], job["fee_rate"], None))
        if kay.get("complete"):
            books.append(("kalshi", kay.get("trades") or [], 0.0, kalshi_multiplier))
        for book, trades, fee_rate, kay_fee in books:
            for delay in DELAYS:
                for goal in goals:
                    fill = _fill(goal, trades, delay, fee_rate, kay_fee)
                    if fill is not None:
                        grouped[book][delay].append(fill)

    rows = []
    judged_cells = {}
    for book, by_delay in grouped.items():
        for index, delay in enumerate(DELAYS):
            fills = by_delay[delay]
            small = _cell(fills, SEED + index, STAKE_SMALL)
            large = _cell(fills, SEED + 20 + index, STAKE_LARGE)
            small_name = "one game, $50"
            rows.append({
                "book": book,
                "delay": delay,
                "filter": small_name,
                "bets": small["bets"],
                "roi": small["roi"],
                "roi_low": small["roi_low"],
                "roi_high": small["roi_high"],
                "mean_dollars": small["dollars"],
            })
            rows.append({
                "book": book,
                "delay": delay,
                "filter": "one game, $500",
                "bets": large["bets"],
                "roi": large["roi"],
                "roi_low": large["roi_low"],
                "roi_high": large["roi_high"],
                "mean_dollars": large["dollars"],
            })
            if book == "polymarket":
                judged_cells[delay] = small
    judged_fills = grouped["polymarket"][JUDGED_DELAY]
    judged = judged_cells.get(JUDGED_DELAY) or {}
    concentrated = _concentrated(judged_fills, STAKE_SMALL)
    picked = []
    seen = set()
    for fill in judged_fills:
        if fill["game_id"] in seen or fill["dollars"] + 1e-9 < STAKE_SMALL:
            continue
        seen.add(fill["game_id"])
        picked.append(fill["hypothetical"])
    hyp = _money(picked, SEED + 80)
    if poly_complete < 0.5 * max(len(jobs), 1):
        word = "maybe"
        coverage_note = " The free trade list did not reach the game for half the games, so this is not called noise."
    else:
        word = execution_verdict(judged, concentrated)
        coverage_note = ""
    death = dies_at(judged_cells)
    if death is None:
        death_text = "It was still alive at 120 seconds."
    else:
        death_text = f"It dies at {death} seconds."
    reference = _reference(jobs)
    roi = "no bets" if judged.get("roi") is None else f"{judged['roi'] * 100:+.1f}%"
    low = judged.get("roi_low")
    high = judged.get("roi_high")
    band = "no range" if low is None else f"{low * 100:+.1f}% to {high * 100:+.1f}%"

    def _bit(delay: int) -> str:
        cell = judged_cells.get(delay) or {}
        cell_roi = "no bets" if cell.get("roi") is None else f"{cell['roi'] * 100:+.1f}%"
        return f"{delay} seconds had {cell.get('bets') or 0} bets, ROI {cell_roi}"

    count_note = ""
    if (judged.get("bets") or 0) < MIN_GAMES and low is not None and low > 0:
        count_note = (
            f"That is under {MIN_GAMES} games, so it is noise even though the range is above zero. "
        )
    why = (
        f"At 60 seconds, one bet per game, paying the ask, with enough size for $50: "
        f"{judged.get('bets') or 0} bets, ROI {roi}, range {band}. "
        f"{count_note}"
        f"{_bit(15)}, and {_bit(30)}. "
        f"{_bit(120)}. "
        f"{'The profit is not spread across the season; the best 10 games carry it. ' if concentrated else ''}"
        f"{death_text}{coverage_note} The verdict is {word}."
    )
    report = {
        "verdict": word,
        "dies_at_seconds": death,
        "why": why,
        "rules": RULES_PLAIN,
        "concentrated": concentrated,
        "hypothetical_fee": {
            "rate": HYPOTHETICAL_FEE,
            "bets": hyp["bets"],
            "roi": hyp["roi"],
            "roi_low": hyp["roi_low"],
            "roi_high": hyp["roi_high"],
        },
        "reference": {
            "bets": reference["bets"],
            "roi": reference["roi"],
            "roi_low": reference["roi_low"],
            "roi_high": reference["roi_high"],
        },
        "rows": rows,
        "coverage": {
            "games": len(jobs),
            "poly_complete": poly_complete,
            "kalshi_complete": kalshi_complete,
            "download_failures": len(failures),
            "kalshi_fee_multiplier": kalshi_multiplier,
        },
    }
    OUT_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"  {word.upper()}: {why}")
    print(f"  reference last-trade bets {reference['bets']} ROI {reference['roi']}")
    return report


if __name__ == "__main__":
    study()
