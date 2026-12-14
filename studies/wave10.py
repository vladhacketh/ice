"""Easier fills and three more period windows.

The cutoffs are frozen in studies/wave10.md. This file counts bets.
It does not move a cutoff, and it does not edit a live runner.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import json
import shutil
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import cache
import edge_hunt
import evaluate
import kalshi
import live
import nhl
import paper_edges
import paper_lines
import paper_periods
import paper_wave8
import strategies
import timing

GAPS = (0.06, 0.04)
STAKES = (25.0, 10.0)
# Widest gap, then largest size. The first one that clears is the one we take.
ORDER = ((0.06, 25.0), (0.06, 10.0), (0.04, 25.0), (0.04, 10.0))
LATE = 80
EARLY = 30
BUY_WAIT = 30
SIZE_WINDOW = 60
CLV_AFTER = 300
NIGHT = 12
PERIOD_EDGE = 0.08
PERIOD_STAKE = 50.0
OUT_JSON = Path(__file__).resolve().parents[1] / "studies" / "wave10.json"
RULES = Path(__file__).resolve().parents[1] / "studies" / "wave10.md"

MONEY = ("goal alert", "resting bid", "price jump", "puck line")
PERIODS = (
    ("p2_winner", "Period 2 winner at the start", 8851),
    ("p2_total", "Period 2 total at the start", 8852),
    ("p12_winner", "Period winner after a goal in periods 1-2", 8853),
)


def self_check() -> None:
    """Fail before any bet is counted if a frozen cutoff has moved."""
    if not RULES.exists() or "8801" not in RULES.read_text(encoding="utf-8"):
        raise RuntimeError("The wave 10 rules are missing. Score nothing.")
    if (paper_edges.EDGE, paper_edges.STAKE, paper_edges.ACT_DELAY) != (0.08, 50.0, 45):
        raise RuntimeError("The resting-bid constants moved.")
    if (paper_edges.FILL_WINDOW, paper_edges.GOAL_GAP, paper_edges.SHOCK_MOVE) != (60, 120, 0.10):
        raise RuntimeError("The jump or the two-minute filter moved.")
    if (paper_edges.SHOCK_MIN_AGE, paper_edges.SHOCK_MAX_AGE, paper_edges.SHOCK_GOAL_PAD) != (30, 90, 120):
        raise RuntimeError("The price-jump window moved.")
    if (paper_wave8.EDGE, paper_wave8.STAKE, paper_wave8.WINNER_OFFSET) != (0.08, 50.0, 1):
        raise RuntimeError("The period constants moved.")
    if (paper_periods.BID_GAP, paper_periods.REG_GOALS) != (0.08, 7707):
        raise RuntimeError("The period model moved.")
    import alert
    if (alert.ALERT_DELAY, alert.FILL_WAIT, alert.SIZE_WINDOW, alert.STAKE) != (30, 30, 60, 50.0):
        raise RuntimeError("The goal-alert constants moved.")
    _check_fills()


def _check_fills() -> None:
    """A made-up tape, so a broken fill rule fails before the real games."""
    trades = [
        {"t": 90, "p": 0.40, "s": 100, "side": "BUY", "token": "home"},
        {"t": 110, "p": 0.40, "s": 100, "side": "BUY", "token": "home"},
    ]
    filled = rest_fill(trades, 0.50, 100, 400, 0.06, 25.0)
    if not filled or not filled.get("filled") or abs(filled["price"] - 0.44) > 1e-9:
        raise RuntimeError("The resting fill did not fill at our bid.")
    missed = rest_fill(trades, 0.50, 100, 400, 0.06, 5000.0)
    if missed and missed.get("filled"):
        raise RuntimeError("A thin tape counted as a fill.")
    taken = taker_fill(trades, 0.50, 100, 400, 0.06, 25.0, 30, 60)
    if not taken or not taken.get("filled"):
        raise RuntimeError("The taker fill missed a buy at our price.")
    late = taker_fill(
        [{"t": 140, "p": 0.40, "s": 100, "side": "BUY", "token": "home"}],
        0.50, 100, 400, 0.06, 10.0, 30, 60,
    )
    if late and late.get("filled"):
        raise RuntimeError("A buy after the 30 second wait counted as the goal alert.")


def _span(act: int, horn, window: int) -> int:
    if horn is None:
        return window
    if act >= horn:
        return 0
    return min(window, int(horn) - act)


def choose(model: float, home_ask, away_ask, edge: float):
    best = None
    if home_ask is not None and live.PRICE_FLOOR <= home_ask <= 1.0 - live.PRICE_FLOOR:
        gap = model - home_ask
        if gap > edge:
            best = ("home", home_ask, gap)
    if away_ask is not None and live.PRICE_FLOOR <= away_ask <= 1.0 - live.PRICE_FLOOR:
        gap = (1.0 - model) - away_ask
        if gap > edge and (best is None or gap > best[2]):
            best = ("away", away_ask, gap)
    return best


def rest_fill(trades, model, act, horn, edge, stake):
    """Maker bid for the gap-and-size grid. The price is our bid.

    2026-12-14: fills at our bid, owner-approved.
    """
    span = _span(act, horn, paper_edges.FILL_WINDOW)
    if model is None or span <= 0:
        return None
    last_home = paper_edges.last_price(trades, act - 1, act - 1 - paper_edges.STALE_SECONDS, "home")
    last_away = paper_edges.last_price(trades, act - 1, act - 1 - paper_edges.STALE_SECONDS, "away")
    best = None
    if last_home is not None:
        limit = model - edge
        gap = model - last_home
        if gap > edge and live.PRICE_FLOOR <= limit <= 1.0 - live.PRICE_FLOOR:
            best = ("home", limit, gap)
    away_fair = 1.0 - model
    if last_away is not None:
        limit = away_fair - edge
        gap = away_fair - last_away
        if gap > edge and live.PRICE_FLOOR <= limit <= 1.0 - live.PRICE_FLOOR and (best is None or gap > best[2]):
            best = ("away", limit, gap)
    if best is None:
        return None
    side, limit, gap = best
    filled = paper_edges.vwap_through(trades, side, act, span, limit, stake)
    if filled is None:
        return {"cheap": True, "filled": False}
    price = filled["price"]
    if not live.PRICE_FLOOR <= price <= 1.0 - live.PRICE_FLOOR:
        return {"cheap": True, "filled": False}
    return {
        "cheap": True,
        "filled": True,
        "side": side,
        "price": price,
        "t": filled["t"],
        "gap": gap,
        "token": side,
    }


def taker_fill(trades, model, act, horn, edge, stake, wait, size_window):
    buy_span = _span(act, horn, wait)
    size_span = _span(act, horn, size_window)
    if model is None or buy_span <= 0 or size_span <= 0:
        return None
    home = paper_edges.first_buy(trades, "home", act, buy_span)
    away = paper_edges.first_buy(trades, "away", act, buy_span)
    picked = choose(
        model,
        None if home is None else home["p"],
        None if away is None else away["p"],
        edge,
    )
    if picked is None:
        return None
    side, price, gap = picked
    dollars = paper_edges.notional_at_or_better(trades, side, act, size_span, price)
    if dollars + 1e-9 < stake:
        return {"cheap": True, "filled": False}
    stamp = home["t"] if side == "home" else away["t"]
    return {
        "cheap": True,
        "filled": True,
        "side": side,
        "price": price,
        "t": stamp,
        "gap": gap,
        "token": side,
    }


def later_goal(stamp: int, goals: list, gap: int) -> bool:
    return any(0 < other - stamp <= gap for other in goals)


def keep(current, bet):
    if not bet or not bet.get("filled"):
        return current
    rank = (bet["t"], -bet["gap"])
    if current is None or rank < (current["t"], -current["gap"]):
        return bet
    return current


def closing(trades, token, fill_t, price, horn):
    cutoff = fill_t + CLV_AFTER if horn is None else min(fill_t + CLV_AFTER, int(horn))
    later = paper_edges.last_price(trades, cutoff, fill_t, token)
    if later is None:
        return None
    return later - price


def states_of(plays, timeline) -> list:
    rows = []
    for play in plays:
        period = (play.get("period") or {}).get("number") or 0
        clock = (play.get("clock") or {}).get("displayValue") or ""
        elapsed = live.elapsed_seconds(clock)
        if period < 1 or period > 3 or elapsed is None:
            continue
        if "homeScore" not in play or "awayScore" not in play:
            continue
        minutes = live.minutes_left(period, elapsed, "REG")
        if minutes is None:
            continue
        code, _side = live._at_clock((timeline or {}).get(period) or [], elapsed)
        stamp = live._unix(play.get("wallclock"))
        if stamp is None:
            continue
        rows.append({
            "t": int(stamp),
            "period": int(period),
            "elapsed": elapsed,
            "minutes": minutes,
            "code": code,
            "clock": clock,
            "home": int(play.get("homeScore") or 0),
            "away": int(play.get("awayScore") or 0),
            "goal": bool(play.get("scoringPlay")),
        })
    rows.sort(key=lambda row: row["t"])
    return rows


def state_at(states, stamp: int):
    usable = [row for row in states if row["t"] <= stamp and stamp - row["t"] <= paper_edges.STALE_SECONDS]
    if not usable:
        return None
    return usable[-1]


def jump_times(trades, faceoff: int, reg_end: int, goals: list) -> list:
    home = [trade for trade in trades if trade.get("token") == "home"]
    found = []
    for index, trade in enumerate(home):
        if trade["t"] < faceoff or trade["t"] > reg_end:
            continue
        prior = None
        for older in range(index - 1, -1, -1):
            age = trade["t"] - home[older]["t"]
            if age < paper_edges.SHOCK_MIN_AGE:
                continue
            if age > paper_edges.SHOCK_MAX_AGE:
                break
            prior = home[older]
            break
        if prior is None or abs(trade["p"] - prior["p"]) + 1e-9 < paper_edges.SHOCK_MOVE:
            continue
        if any(abs(trade["t"] - goal) <= paper_edges.SHOCK_GOAL_PAD for goal in goals):
            continue
        found.append(trade["t"])
    return found


def as_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() == "true"


def puck_tape(game_id):
    book = cache.load_json(f"wave2/books/{game_id}.json") or {}
    spread = book.get("poly_spread") or {}
    condition = spread.get("condition")
    if not condition or spread.get("side") not in ("home", "away"):
        return None
    tape = cache.load_json(f"wave2/poly/{condition}.json") or {}
    if not tape.get("complete"):
        return None
    trades = []
    for trade in tape.get("trades") or []:
        token = "home" if trade.get("token") == "yes" else "away" if trade.get("token") == "no" else None
        if token is None:
            continue
        trades.append({"t": trade["t"], "p": trade["p"], "s": trade["s"], "token": token, "side": trade.get("side")})
    trades.sort(key=lambda trade: trade["t"])
    try:
        rate = float(spread.get("fee_rate") or 0.0)
    except (TypeError, ValueError):
        rate = 0.0
    return {
        "trades": trades,
        "side": spread["side"],
        "rate": rate,
        "taker_only": as_bool(spread.get("taker_only")),
    }


def bet_row(fill, won: bool, fee: float, trades, horn, season: str):
    return {
        "season": season,
        "profit": evaluate._bet_profit(fill["price"], won) - fee,
        "clv": closing(trades, fill["token"], fill["t"], fill["price"], horn),
        "t": fill["t"],
        "gap": fill["gap"],
    }



def cell_of(rows, seed: int) -> dict:
    profits = [row["profit"] for row in rows]
    known = [row["clv"] for row in rows if row["clv"] is not None]
    aligned = known if len(known) == len(profits) and known else None
    money = strategies._money(profits, aligned, seed)
    money = dict(money)
    money["clv_n"] = len(known)
    if known and len(known) != len(profits):
        band = timing._bootstrap(known, seed + 1)
        money["mean_clv"] = round(sum(known) / len(known), 4)
        money["clv_low"] = None if band is None else band["low"]
        money["clv_high"] = None if band is None else band["high"]
    return money


def clears(cell: dict) -> bool:
    if cell["bets"] < 20:
        return False
    roi_ok = cell.get("roi_low") is not None and cell["roi_low"] > 0
    clv_ok = cell.get("clv_low") is not None and cell["clv_low"] > 0
    return roi_ok or clv_ok


def train_blocks(cell: dict) -> bool:
    if cell["bets"] < 20:
        return False
    roi_bad = cell.get("roi_low") is None or cell["roi_low"] <= 0
    clv_bad = cell.get("clv_low") is None or cell["clv_low"] <= 0
    return roi_bad and clv_bad


def per_night(bets: int, games: int):
    if games <= 0:
        return None
    return round(NIGHT * bets / games, 2)


def label_pair(edge: float, stake: float) -> str:
    return f"{int(round(edge * 100))}c ${int(stake)}"


# --- period markets -------------------------------------------------------

def refresh_inventory(series: str) -> None:
    for kind in ("historical", "settled"):
        page = 0
        cursor = ""
        while page < 400:
            blob = cache.load_json(f"edgehunt/inventory/{series}-{kind}-{page}.json")
            if blob is None:
                break
            cursor = blob.get("cursor") or ""
            if not cursor:
                cursor = ""
                break
            page += 1
        if not cursor:
            continue
        while page < 400:
            if kind == "historical":
                url = f"{kalshi.BASE}/historical/markets?series_ticker={series}&limit=1000"
            else:
                url = f"{kalshi.BASE}/markets?series_ticker={series}&limit=1000&status=settled"
            url += "&cursor=" + urllib.parse.quote(cursor)
            payload = kalshi._get(url) or {}
            raw = payload.get("markets") or []
            cursor = payload.get("cursor") or ""
            batch = [slim_market(market) for market in raw]
            cache.save_json(
                f"edgehunt/inventory/{series}-{kind}-{page}.json",
                {"markets": batch, "cursor": cursor},
                pretty=False,
            )
            print(f"  {series} {kind} page {page}: {len(batch)}", flush=True)
            page += 1
            if not batch or not cursor:
                break


def slim_market(market: dict) -> dict:
    result = (market.get("result") or "").lower()
    ticker = market.get("ticker") or ""
    event = market.get("event_ticker") or ""
    if not event and ticker:
        event = ticker.rsplit("-", 1)[0]
    return {
        "ticker": ticker,
        "event": event,
        "floor": market.get("floor_strike"),
        "result": result if result in ("yes", "no") else None,
    }


def series_markets(series: str) -> dict:
    found = {}
    for kind in ("historical", "settled"):
        for page in range(400):
            blob = cache.load_json(f"edgehunt/inventory/{series}-{kind}-{page}.json")
            if not blob:
                break
            for market in blob.get("markets") or []:
                ticker = market.get("ticker") or ""
                if ticker:
                    found[ticker] = market
    by_event = {}
    for market in found.values():
        by_event.setdefault(market.get("event") or "", []).append(market)
    return by_event


def save_trades(ticker: str) -> None:
    relative = f"edgehunt/trades/{ticker}.json"
    trades = []
    cursor = ""
    live_book = False
    for _page in range(40):
        base = f"{kalshi.BASE}/markets/trades" if live_book else f"{kalshi.BASE}/historical/trades"
        url = f"{base}?ticker={ticker}&limit=1000"
        if cursor:
            url += "&cursor=" + urllib.parse.quote(cursor)
        payload = kalshi._get(url)
        if payload is None and not live_book:
            live_book = True
            cursor = ""
            continue
        if not payload:
            break
        batch = payload.get("trades") or []
        for trade in batch:
            trades.append({
                "created_time": trade.get("created_time"),
                "yes_price_dollars": trade.get("yes_price_dollars"),
                "count_fp": trade.get("count_fp"),
            })
        cursor = payload.get("cursor") or ""
        if cursor and batch:
            continue
        if not live_book and not trades:
            live_book = True
            cursor = ""
            continue
        break
    cache.save_json(relative, {"trades": trades}, pretty=False)


def load_rows(ticker: str, tapes: dict) -> list:
    if ticker in tapes:
        return tapes[ticker]
    payload = cache.load_json(f"edgehunt/trades/{ticker}.json") or {}
    rows = []
    for trade in payload.get("trades") or []:
        text = (trade.get("created_time") or "").replace("Z", "+00:00")
        try:
            when = int(datetime.fromisoformat(text).timestamp())
            price = float(trade.get("yes_price_dollars"))
            count = float(trade.get("count_fp") or 0)
        except (TypeError, ValueError):
            continue
        if count <= 0 or not 0 < price < 1:
            continue
        rows.append({"t": when, "yes": price, "no": round(1.0 - price, 6), "s": count})
    rows.sort(key=lambda trade: trade["t"])
    tapes[ticker] = rows
    return rows


def side_market(markets, code):
    hits = [market for market in markets if (market.get("ticker") or "").split("-")[-1] == code]
    if len(hits) != 1:
        return None
    return hits[0]


def total_market(markets):
    hits = []
    for market in markets or []:
        try:
            floor = float(market.get("floor"))
        except (TypeError, ValueError):
            continue
        if abs(floor - 1.5) < 0.01:
            hits.append(market)
    if len(hits) == 1:
        return hits[0]
    return None


def agrees(market, yes_won: bool) -> bool:
    result = (market.get("result") or "").lower()
    if result not in ("yes", "no"):
        return True
    return (result == "yes") == bool(yes_won)


def period_clocks(plays) -> tuple:
    starts = {}
    ends = {}
    for play in plays or []:
        kind = (play.get("type") or {}).get("text")
        period = (play.get("period") or {}).get("number") or 0
        stamp = live._unix(play.get("wallclock"))
        if stamp is None or period not in (1, 2, 3):
            continue
        if kind == "Period Start" and period not in starts:
            starts[period] = int(stamp)
        if kind == "Period End":
            ends[period] = int(stamp)
    return starts, ends


def period_base(goals) -> dict:
    """Game score at the start of each period, and the period's own final."""
    last = {1: None, 2: None, 3: None}
    for goal in goals:
        last[goal["period"]] = (goal["home"], goal["away"])
    running = (0, 0)
    base = {}
    final = {}
    for period in (1, 2, 3):
        base[period] = running
        if last[period] is not None:
            running = last[period]
        final[period] = (running[0] - base[period][0], running[1] - base[period][1])
    return base, final


def take_period(box, game_id, outcome, won, trades, horn, season, fee: float):
    cheap = bool(outcome.get("filled") or outcome.get("reason") == "less than $50 traded at our price")
    if not outcome.get("filled"):
        box["pending"].append({"cheap": cheap, "filled": False})
        return
    price = outcome["price"]
    row = {
        "game": game_id,
        "season": season,
        "profit": evaluate._bet_profit(price, won) - fee,
        "clv": closing(trades, outcome["token"], outcome["fill_at"], price, horn),
        "t": outcome["fill_at"],
        "gap": outcome.get("gap") or 0.0,
    }
    box["pending"].append({"cheap": True, "filled": True, "t": row["t"], "gap": row["gap"], "row": row})


def score_period_game(game, indexes, tapes, fees, boxes) -> None:
    if game["strength"] is None or game["opening"] is None:
        return
    if not str(game["season"]).startswith("2026"):
        return
    starts, ends = period_clocks(game["plays"])
    goals = [row for row in game["states"] if row["goal"]]
    _base, finals = period_base(goals)
    base, _finals = period_base(goals)
    lam_home, lam_away = paper_periods.split_rates(game["opening"])
    stamp = paper_periods.stamp_for(game["date"], game["away"], game["home"])
    season = game["season"]
    fee_winner = fees.get("KXNHL2P", ("quadratic", 1.0))
    fee_total = fees.get("KXNHL2PTOTAL", ("quadratic", 1.0))

    def fee_of(pair, price):
        return paper_periods.maker_fee(price, pair[0], pair[1])

    # Period 2 at the start.
    act = starts.get(2)
    horn = ends.get(2)
    if act is not None and horn is not None and horn > act:
        state = paper_periods.period_state(lam_home, lam_away, 2, 0, 0, 0)
        markets = indexes["winner"][2].get(f"KXNHL2P-{stamp}") or []
        totals = indexes["total"][2].get(f"KXNHL2PTOTAL-{stamp}") or []
        home_f, away_f = finals[2]
        post_winner(boxes["p2_winner"], game, markets, state, (home_f, away_f), act, horn, tapes, season, fee_winner)
        market = total_market(totals)
        if market is not None and agrees(market, home_f + away_f >= 2):
            post_total(boxes["p2_total"], game, market, state[3], home_f + away_f >= 2, act, horn, tapes, season, fee_total)

    # Winner after a goal in period 1 or 2.
    for period in (1, 2):
        horn = ends.get(period)
        if horn is None:
            continue
        these = [goal for goal in goals if goal["period"] == period]
        home_f, away_f = finals[period]
        markets = indexes["winner"][period].get(f"KXNHL{period}P-{stamp}") or []
        pair = fees.get(f"KXNHL{period}P", ("quadratic", 1.0))
        for index, goal in enumerate(these):
            nxt = these[index + 1]["t"] if index + 1 < len(these) else None
            if nxt is not None and nxt - goal["t"] <= paper_wave8.PERIOD_GAP:
                continue
            left = 20.0 - goal["elapsed"] / 60.0
            if left < paper_wave8.MIN_LEFT:
                continue
            in_home = goal["home"] - base[period][0]
            in_away = goal["away"] - base[period][1]
            if in_home < 0 or in_away < 0:
                continue
            state = paper_periods.period_state(lam_home, lam_away, period, goal["elapsed"], in_home, in_away)
            post_winner(
                boxes["p12_winner"], game, markets, state, (home_f, away_f),
                goal["t"] + paper_wave8.WINNER_OFFSET, horn, tapes, season, pair,
            )


def post_winner(box, game, markets, state, final, act, horn, tapes, season, fee_pair) -> None:
    home_f, away_f = final
    specs = (
        ("home", kalshi.team_code(game["home"]), state[0], home_f > away_f),
        ("away", kalshi.team_code(game["away"]), state[1], away_f > home_f),
        ("tie", "TIE", state[2], home_f == away_f),
    )
    tickers = {}
    markets_by_label = {}
    for label, code, _fair, yes_won in specs:
        market = side_market(markets, code)
        if market is None or not agrees(market, yes_won):
            continue
        tickers[label] = market["ticker"]
        markets_by_label[label] = market
    sides = paper_periods.winner_sides(state, tickers)
    if not sides:
        return
    prints = []
    for ticker in {side["ticker"] for side in sides}:
        prints.extend(paper_periods.prints_for(load_rows(ticker, tapes), ticker))
    prints.sort(key=lambda trade: trade["t"])
    outcome = paper_wave8.offer(prints, sides, act, horn)
    if outcome.get("filled"):
        label = outcome.get("label")
        yes_won = {"home": home_f > away_f, "away": away_f > home_f, "tie": home_f == away_f}[label]
        won = yes_won if outcome.get("side") == "yes" else not yes_won
        outcome["token"] = outcome["ticker"] + ":" + outcome["side"]
        take_period(box, game["game_id"], outcome, won, prints, horn, season, fee_pair and paper_periods.maker_fee(outcome["price"], fee_pair[0], fee_pair[1]))
    else:
        take_period(box, game["game_id"], outcome, False, prints, horn, season, 0.0)


def post_total(box, game, market, over, over_won, act, horn, tapes, season, fee_pair) -> None:
    sides = paper_periods.total_sides(over, market["ticker"])
    if not sides:
        return
    prints = paper_periods.prints_for(load_rows(market["ticker"], tapes), market["ticker"])
    outcome = paper_wave8.offer(prints, sides, act, horn)
    if outcome.get("filled"):
        won = over_won if outcome.get("side") == "yes" else not over_won
        outcome["token"] = market["ticker"] + ":" + outcome["side"]
        take_period(
            box, game["game_id"], outcome, won, prints, horn, season,
            paper_periods.maker_fee(outcome["price"], fee_pair[0], fee_pair[1]),
        )
    else:
        take_period(box, game["game_id"], outcome, False, prints, horn, season, 0.0)


def period_fees() -> dict:
    found = {}
    for series in ("KXNHL1P", "KXNHL2P", "KXNHL1PTOTAL", "KXNHL2PTOTAL"):
        try:
            payload = kalshi._get(f"{kalshi.BASE}/series/{series}") or {}
        except Exception as error:
            print(f"  fee file for {series} failed: {error}")
            payload = {}
        row = payload.get("series") or {}
        fee_type = row.get("fee_type") or "quadratic"
        try:
            multiplier = float(row.get("fee_multiplier") or 1.0)
        except (TypeError, ValueError):
            multiplier = 1.0
        found[series] = (fee_type, multiplier)
    return found


# --- load -----------------------------------------------------------------

def refresh_schedules():
    folder = cache.RAW_DIR / "nhl" / "schedule" / "20262027"
    backup = Path("/tmp/wave10-sched-backup")
    if backup.exists():
        shutil.rmtree(backup)
    shutil.copytree(folder, backup)
    old = _finished(backup)
    for path in folder.glob("*.json"):
        path.unlink()
    try:
        games = edge_hunt._download_schedules()
    except Exception:
        print("Schedule refresh failed. Restoring the previous files.")
        _restore(backup, folder)
        raise
    new = sum(1 for game in games if game["season"] == 20262027)
    if new < old:
        print(f"Refresh returned {new} finished games against {old} cached. Restoring.")
        _restore(backup, folder)
        return edge_hunt._download_schedules()
    print(f"  2026/27 finished games {old} -> {new}")
    return games


def _finished(folder: Path) -> int:
    seen = set()
    count = 0
    for path in folder.glob("*.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        for game in payload.get("games") or []:
            if not nhl.is_final_regular_season(game, 20262027):
                continue
            if game.get("id") in seen:
                continue
            seen.add(game["id"])
            count += 1
    return count


def _restore(backup: Path, folder: Path) -> None:
    for path in backup.glob("*.json"):
        target = folder / path.name
        if not target.exists():
            shutil.copy(path, target)


def needs_tape(job) -> bool:
    if cache.load_json(f"espn/summary/{job['espn_id']}.json") is None:
        return True
    if cache.load_json(f"nhl/pbp/{job['game_id']}.json") is None:
        return True
    poly = cache.load_json(f"edgehunt/poly/{job['condition']}.json") or {}
    return not poly.get("complete")


def prepare(job) -> dict | None:
    game = edge_hunt._prepare_game(job)
    if game is None:
        return None
    game["poly"] = sorted(game["poly"], key=lambda trade: trade["t"])
    game["states"] = states_of(game["plays"], game["timeline"])
    game["goal_times"] = [row["t"] for row in game["states"] if row["goal"]]
    game["jumps"] = jump_times(game["poly"], game["faceoff"], game["reg_end"], game["goal_times"])
    game["puck"] = puck_tape(job["game_id"])
    game["game_id"] = job["game_id"]
    game["date"] = job["date"]
    game["away"] = job["away"]
    game["home"] = job["home"]
    game["home_score"] = int(job["home_score"])
    game["away_score"] = int(job["away_score"])
    return game


def new_box():
    return {"rows": [], "pending": [], "marks": []}


def study() -> dict:
    self_check()
    print("Wave 10", flush=True)
    games = refresh_schedules()
    boards = edge_hunt._scoreboards(games)
    jobs, coverage = edge_hunt._match_jobs(games, boards)
    missing = [job for job in jobs if needs_tape(job)]
    print(f"Tapes to fetch: {len(missing)} of {len(jobs)}", flush=True)
    if missing:
        failures = []
        with ThreadPoolExecutor(6) as pool:
            futures = [pool.submit(edge_hunt._download_job, job, "historical") for job in missing]
            for future in as_completed(futures):
                failure = future.result()
                if failure:
                    failures.append(failure)
        print(f"  download failures {len(failures)}", flush=True)
        if failures:
            print(f"  first: {failures[0]}", flush=True)

    print("Period inventory", flush=True)
    try:
        for series in ("KXNHL1P", "KXNHL2P", "KXNHL1PTOTAL", "KXNHL2PTOTAL"):
            refresh_inventory(series)
        fees = period_fees()
    except Exception as error:
        print(f"  period refresh failed: {error}")
        fees = {}
    print(f"  fees {fees}", flush=True)
    indexes = {
        "winner": {1: series_markets("KXNHL1P"), 2: series_markets("KXNHL2P")},
        "total": {2: series_markets("KXNHL2PTOTAL")},
    }
    tickers = []
    for period, table in indexes["winner"].items():
        for rows in table.values():
            tickers.extend(row.get("ticker") or "" for row in rows)
    for rows in indexes["total"][2].values():
        chosen = total_market(rows)
        if chosen:
            tickers.append(chosen.get("ticker") or "")
    needed = [ticker for ticker in tickers if ticker and not cache.exists(f"edgehunt/trades/{ticker}.json")]
    print(f"Period trades to fetch: {len(needed)}", flush=True)
    if needed:
        done = 0
        with ThreadPoolExecutor(6) as pool:
            futures = [pool.submit(save_trades, ticker) for ticker in needed]
            for future in as_completed(futures):
                try:
                    future.result()
                except Exception as error:
                    print(f"  trade fetch failed: {error}")
                done += 1
                if done % 200 == 0 or done == len(needed):
                    print(f"  period trades {done}/{len(needed)}", flush=True)

    boxes = {}
    for name in ("goal alert", "goal alert early", "resting bid", "price jump", "puck line"):
        for edge, stake in ORDER:
            boxes[(name, edge, stake)] = new_box()
    period_boxes = {key: new_box() for key, _title, _seed in PERIODS}
    tapes = {}
    prepared = []
    errors = []
    home_wins = []
    home_losses = []
    for index, job in enumerate(jobs):
        try:
            game = prepare(job)
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as error:
            errors.append(f"{type(error).__name__}: {error}")
            continue
        if game is None:
            continue
        prepared.append(game["season"])
        if game["opening"] is not None:
            (home_wins if game["home_won"] == 1 else home_losses).append(game["opening"])
        for box in boxes.values():
            box["pending"] = []
        try:
            score_into(game, boxes)
            score_period_game(game, indexes, tapes, fees, period_boxes)
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as error:
            errors.append(f"{job['game_id']} {type(error).__name__}: {error}")
        for box in list(boxes.values()) + list(period_boxes.values()):
            _collapse(box, game["game_id"])
        if (index + 1) % 250 == 0 or index + 1 == len(jobs):
            print(f"  scored {index + 1}/{len(jobs)}", flush=True)
    print(f"  prepared {len(prepared)}, errors {len(errors)}", flush=True)
    if errors:
        print(f"  first error: {errors[0]}", flush=True)
    if len(prepared) < 50:
        raise RuntimeError(f"Only {len(prepared)} games could be scored.")
    if home_wins and home_losses and sum(home_wins) / len(home_wins) <= sum(home_losses) / len(home_losses):
        raise RuntimeError("The home price was not higher when the home team won. No bet is scored.")

    hold_games = sum(1 for season in prepared if season == "2026/27")
    train_games = sum(1 for season in prepared if season == "2025/26")
    report = {
        "hold_games": hold_games,
        "train_games": train_games,
        "coverage": coverage,
        "errors": errors[:5],
        "fees": {key: list(value) for key, value in fees.items()},
        "rows": [],
        "chosen": [],
    }
    report["rows"].extend(money_rows(boxes, hold_games))
    report["rows"].extend(period_rows(period_boxes, hold_games))
    report["chosen"] = [row["id"] for row in report["rows"] if row.get("chosen")]
    OUT_JSON.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print_table(report)
    return report


def _collapse(box, game_id) -> None:
    chosen = None
    saw_cheap = False
    looked = False
    for item in box["pending"]:
        looked = True
        if item.get("cheap"):
            saw_cheap = True
        if item.get("filled"):
            chosen = keep(chosen, item)
    box["marks"].append({"game": game_id, "cheap": saw_cheap, "looked": looked})
    if chosen and chosen.get("row"):
        box["rows"].append(chosen["row"])
    box["pending"] = []


def score_into(game, boxes) -> None:
    """Fill each variant's pending list for this one game."""
    if game["strength"] is None:
        return
    trades = game["poly"]
    season = game["season"]
    horn = game["game_end"]
    rate = game["fee_rate"]
    goals = [row for row in game["states"] if row["goal"]]
    goal_times = game["goal_times"]
    for state in goals:
        if later_goal(state["t"], goal_times, paper_edges.GOAL_GAP):
            continue
        model = paper_edges.model_at(game["strength"], state["home"], state["away"], state["minutes"], state["code"])
        for edge, stake in ORDER:
            early = taker_fill(trades, model, state["t"] + EARLY, horn, edge, stake, BUY_WAIT, SIZE_WINDOW)
            late = taker_fill(trades, model, state["t"] + LATE, horn, edge, stake, BUY_WAIT, SIZE_WINDOW)
            _push(boxes[("goal alert early", edge, stake)], game, early, trades, horn, season, rate, maker=False)
            _push(boxes[("goal alert", edge, stake)], game, late, trades, horn, season, rate, maker=False)
            rest = rest_fill(trades, model, state["t"] + paper_edges.ACT_DELAY, horn, edge, stake)
            _push(boxes[("resting bid", edge, stake)], game, rest, trades, horn, season, rate, maker=True)
        if game["puck"]:
            book = game["puck"]
            quote = paper_lines.prices(game["strength"], {
                "period": state["period"],
                "clock": state["clock"],
                "home_score": state["home"],
                "away_score": state["away"],
                "situation": state["code"],
            }, game["timeline"])
            if quote is None:
                continue
            fair = quote["home_cover"] if book["side"] == "home" else quote["away_cover"]
            covered = (game["home_score"] - game["away_score"] >= 2) if book["side"] == "home" else (game["away_score"] - game["home_score"] >= 2)
            for edge, stake in ORDER:
                fill = rest_fill(book["trades"], fair, state["t"] + paper_edges.ACT_DELAY, horn, edge, stake)
                _push_puck(boxes[("puck line", edge, stake)], game, fill, book, horn, season, covered)
    for stamp in game["jumps"]:
        state = state_at(game["states"], stamp)
        if state is None:
            continue
        model = paper_edges.model_at(game["strength"], state["home"], state["away"], state["minutes"], state["code"])
        for edge, stake in ORDER:
            fill = taker_fill(
                trades, model, stamp + paper_edges.ACT_DELAY, horn, edge, stake,
                paper_edges.FILL_WINDOW, paper_edges.FILL_WINDOW,
            )
            _push(boxes[("price jump", edge, stake)], game, fill, trades, horn, season, rate, maker=False)


def _push(box, game, fill, trades, horn, season, rate, maker: bool) -> None:
    item = {"cheap": bool(fill and fill.get("cheap")), "filled": False}
    if fill and fill.get("filled"):
        won = game["home_won"] == 1 if fill["side"] == "home" else game["home_won"] == 0
        fee = paper_edges.maker_fee(fill["price"], rate, game["taker_only"]) if maker else strategies._poly_fee(fill["price"], rate)
        row = bet_row(fill, won, fee, trades, horn, season)
        row["game"] = game["game_id"]
        item = {"cheap": True, "filled": True, "t": fill["t"], "gap": fill["gap"], "row": row}
    box["pending"].append(item)


def _push_puck(box, game, fill, book, horn, season, covered: bool) -> None:
    item = {"cheap": bool(fill and fill.get("cheap")), "filled": False}
    if fill and fill.get("filled"):
        won = (fill["side"] == "home") == bool(covered)
        fee = paper_edges.maker_fee(fill["price"], book["rate"], book["taker_only"])
        row = bet_row(fill, won, fee, book["trades"], horn, season)
        row["game"] = game["game_id"]
        item = {"cheap": True, "filled": True, "t": fill["t"], "gap": fill["gap"], "row": row}
    box["pending"].append(item)


def money_rows(boxes, hold_games: int) -> list:
    rows = []
    chosen_names = set()
    seeds = {
        "goal alert": 8801,
        "goal alert early": 8811,
        "resting bid": 8821,
        "price jump": 8831,
        "puck line": 8841,
    }
    # Decide on the late goal alert, the resting bid, the jump, and the puck line.
    picks = {}
    for name in MONEY:
        for offset, (edge, stake) in enumerate(ORDER):
            box = boxes[(name, edge, stake)]
            train = cell_of([row for row in box["rows"] if row["season"] == "2025/26"], seeds[name] + offset + 100)
            hold = cell_of([row for row in box["rows"] if row["season"] == "2026/27"], seeds[name] + offset)
            ok = clears(hold) and not train_blocks(train)
            if name == "goal alert" and ok and name not in picks:
                picks[name] = (edge, stake)
            if name != "goal alert" and ok and name not in picks:
                picks[name] = (edge, stake)
    for name in ("goal alert", "goal alert early", "resting bid", "price jump", "puck line"):
        for offset, (edge, stake) in enumerate(ORDER):
            box = boxes[(name, edge, stake)]
            train = cell_of([row for row in box["rows"] if row["season"] == "2025/26"], seeds[name] + offset + 100)
            hold = cell_of([row for row in box["rows"] if row["season"] == "2026/27"], seeds[name] + offset)
            clock = "80s" if name == "goal alert" else "30s" if name == "goal alert early" else "45s"
            chosen = name in picks and picks[name] == (edge, stake) and name != "goal alert early"
            if chosen:
                chosen_names.add(name)
            cheap = sum(1 for mark in box["marks"] if mark.get("cheap"))
            rows.append({
                "id": f"{name} {label_pair(edge, stake)} {clock}",
                "strategy": name,
                "edge": edge,
                "stake": stake,
                "clock": clock,
                "train": train,
                "hold": hold,
                "cheap_games": cheap,
                "per_night": per_night(hold["bets"], hold_games),
                "chosen": chosen,
                "decision": name != "goal alert early",
            })
    return rows


def period_rows(boxes, hold_games: int) -> list:
    rows = []
    for key, title, seed in PERIODS:
        box = boxes[key]
        _collapse_leftover(box)
        hold = cell_of(box["rows"], seed)
        chosen = clears(hold)
        cheap = sum(1 for mark in box["marks"] if mark.get("cheap"))
        rows.append({
            "id": title,
            "strategy": title,
            "edge": PERIOD_EDGE,
            "stake": PERIOD_STAKE,
            "clock": "period",
            "train": cell_of([], seed + 100),
            "hold": hold,
            "cheap_games": cheap,
            "per_night": per_night(hold["bets"], hold_games),
            "chosen": chosen,
            "decision": True,
        })
    return rows


def _collapse_leftover(box) -> None:
    """Period rows collapse inside the game loop. This only clears a stray pending list."""
    if box["pending"]:
        raise RuntimeError("A period bet was still open at the end of the games.")


def print_table(report: dict) -> None:
    print(f"Games scored: 2025/26 {report['train_games']}, 2026/27 {report['hold_games']}", flush=True)
    print(f"{'row':<52} {'train':>6} {'hold':>6} {'roi':>8} {'range':>22} {'clv':>8} {'night':>6} pick", flush=True)
    for row in report["rows"]:
        hold = row["hold"]
        band = ""
        if hold.get("roi_low") is not None:
            band = f"{hold['roi_low']*100:+.1f}% to {hold['roi_high']*100:+.1f}%"
        clv = "" if hold.get("mean_clv") is None else f"{hold['mean_clv']*100:+.1f}c"
        roi = "" if hold.get("roi") is None else f"{hold['roi']*100:+.1f}%"
        mark = "YES" if row["chosen"] else ""
        print(
            f"{row['id']:<52} {row['train']['bets']:>6} {hold['bets']:>6} {roi:>8} {band:>22} {clv:>8} {row['per_night']!s:>6} {mark}",
            flush=True,
        )
    print("CHOSEN", ", ".join(report["chosen"]) or "none", flush=True)


if __name__ == "__main__":
    study()
