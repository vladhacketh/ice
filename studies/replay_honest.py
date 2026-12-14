"""Honest season replay of the frozen paper rules.

One command, from the repo root:

    python studies/replay_honest.py

It scores every finished 2025/26 and 2026/27 regular-season game, then
writes studies/replay-honest.md and studies/replay-honest.json. A later
run keeps the cached tapes and picks up games that have gone final
since, through the latest finished date. It does not write paper/log.json
and it does not change a live rule.

An in-game order is not allowed to use a print from before the watcher
could act. The action time is the later of the rule's own clock and the
goal's wall clock plus a delay drawn from the live watcher's delays.
The draw is one sample per goal, from a fixed seed, so a re-run does
not reshuffle old games.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import json
import math
import random
import shutil
import subprocess
import sys
import threading
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import alert
import cache
import edge_hunt
import evaluate
import kalshi
import lines
import live
import nhl
import paper
import paper_edges
import paper_fast
import paper_lines
import paper_periods
import paper_wave8
import paper_wave10
import polymarket
import prepare
import strategies
import wave10
import xg

DELAY_SEED = 9100
Z_SUM = 1.959963984540054 + 0.8416212335729143
EDGE_10 = 0.10
OOS_AFTER = "2026-12-06"
OUT_MD = ROOT / "studies" / "replay-honest.md"
OUT_JSON = ROOT / "studies" / "replay-honest.json"
WORKERS = 6
_PERIOD_DONE = 0
_PERIOD_LOCK = threading.Lock()

# Selection sample, written before this replay's results. 2025/26 is
# in-sample when a study on that tape chose the rule or vetoed a variant.
SELECTION = {
    "goal alert": "2025/26 fill study",
    "resting bid": "2025/26 edge study",
    "price jump": "2025/26 edge study",
    "period winner": "not a 2025/26 fill study",
    "period total": "not a 2025/26 fill study",
    "kalshi moneyline": "2025/26 edge study",
    "puck line": "2025/26 edge study",
    "polymarket fade": "2025/26 confirmation study",
    "kalshi fade": "2025/26 confirmation study",
    "fast goal moneyline": "neither season; frozen 8 Dec before a live bet",
    "fast goal period": "neither season; frozen 8 Dec before a live bet",
    "resting bid 6c": "2025/26 veto, and 2026/27 through 6 Dec",
    "Period 1 total at the start": "not a 2025/26 fill study",
    "Third-period winner after a goal": "not a 2025/26 fill study",
    "Period winner after a goal in periods 1-2": "2026/27 through 6 Dec, not 2025/26",
    "price jump 4c": "2025/26 veto, and 2026/27 through 6 Dec",
    "goal alert 6c": "2025/26 veto, and 2026/27 through 6 Dec",
    "fast goal at confirm moneyline": "neither season; frozen 9 Dec before this replay",
    "fast goal at confirm period": "neither season; frozen 9 Dec before this replay",
    "Period winner after a goal P1-2 at detection": "2026/27 study, not 2025/26",
}

ORDER = list(SELECTION)


def self_check() -> None:
    """Fail before any bet if a frozen cutoff has moved."""
    if (paper_edges.ACT_DELAY, paper_edges.EDGE, paper_edges.STAKE, paper_edges.FILL_WINDOW) != (45, 0.08, 50.0, 60):
        raise RuntimeError("The resting-bid constants moved.")
    if (paper_edges.SHOCK_MOVE, paper_edges.SHOCK_MIN_AGE, paper_edges.SHOCK_MAX_AGE, paper_edges.SHOCK_GOAL_PAD) != (0.10, 30, 90, 120):
        raise RuntimeError("The price-jump window moved.")
    if (paper_edges.GOAL_GAP, paper_wave8.PERIOD_GAP, paper_wave8.WINNER_OFFSET, paper_wave8.MIN_LEFT) != (120, 60, 1, 1.0):
        raise RuntimeError("A cancel window or the one-second offset moved.")
    if (alert.ALERT_DELAY, alert.FILL_WAIT, alert.SIZE_WINDOW, alert.STAKE) != (30, 30, 60, 50.0):
        raise RuntimeError("The goal-alert clock moved.")
    if (paper_fast.EDGE, paper_fast.STAKE, paper_fast.FILL_WINDOW, paper_fast.CONFIRM) != (0.08, 50.0, 60, 120):
        raise RuntimeError("The fast-goal constants moved.")
    if paper_fast.CONFIRM_NAME != "fast goal at confirm":
        raise RuntimeError("The confirm name moved.")
    if paper.ENTRY_SECONDS != 24 * 3600:
        raise RuntimeError("The fade is no longer the 24-hour price.")
    if (paper_periods.REG_GOALS, paper_periods.REG_GAMES, paper_periods.PERIOD_GOALS) != (7707, 1312, (2274, 2623, 2810)):
        raise RuntimeError("The Poisson prior moved.")
    if paper_wave10.REST_EDGE != 0.06 or paper_wave10.JUMP_EDGE != 0.04:
        raise RuntimeError("A wave-10 gap moved.")


def bid_clock(rule_start: int, known_at: int, span: int, horn, restart: bool):
    """(act, end) for a bid, or None when the watcher is already too late.

    `restart` is false when the rule's minute is anchored on `rule_start`.
    Prints before `known_at` are not in the window, and the minute does
    not grow to make up for them. `restart` is true when the rule itself
    starts the minute at the moment we can act.
    """
    act = max(int(rule_start), int(known_at))
    end = act + int(span) if restart else int(rule_start) + int(span)
    if horn is not None:
        end = min(end, int(horn))
    if act >= end:
        return None
    return act, end


def drop_second(trades, second: int) -> list:
    """A print on the open second is not a fill."""
    cut = int(second)
    return [row for row in trades or [] if int(row.get("t")) != cut]


def sample_delay(game_id, key, delays: list[int]) -> int:
    """One draw from the live delays. Stable for this goal across re-runs."""
    if not delays:
        raise RuntimeError("The live delay list is empty.")
    rng = random.Random(f"{DELAY_SEED}:{game_id}:{key}")
    return int(rng.choice(delays))


def known_later(goal, goals, gap: int, when: int, twins: bool) -> bool:
    """Another goal inside `gap` that the watcher has already detected.

    Period rules ignore a second stamp within 5 seconds. The two-minute
    moneyline rule does not. A goal we have not detected yet does not cancel.
    """
    for other in goals:
        if other["key"] == goal["key"]:
            continue
        delta = int(other["t"]) - int(goal["t"])
        if twins and delta <= paper_edges.TWIN_SECONDS:
            continue
        if 0 < delta <= gap and int(other["detected"]) <= int(when):
            return True
    return False


def jump_blocked(jump_t: int, goals, when: int) -> bool:
    """A regulation goal within 2 minutes whose detection is already in."""
    for goal in goals:
        if abs(int(goal["t"]) - int(jump_t)) <= paper_edges.SHOCK_GOAL_PAD and int(goal["detected"]) <= int(when):
            return True
    return False


def load_delays() -> list[int]:
    """Regulation delays from the live alert log. Replays are not in that list."""
    try:
        raw = subprocess.check_output(
            ["git", "show", "origin/ice-paper:paper/alerts.json"],
            cwd=ROOT,
            stderr=subprocess.DEVNULL,
        )
    except subprocess.CalledProcessError as error:
        raise RuntimeError("ice-paper has no paper/alerts.json. Fetch that branch and run again.") from error
    payload = json.loads(raw.decode("utf-8"))
    delays = []
    for goal in payload.get("goals") or []:
        if (goal.get("period_type") or "REG") != "REG":
            continue
        if goal.get("replay"):
            continue
        delay = goal.get("delay_seconds")
        if delay is None and goal.get("goal_time") is not None and goal.get("detect_time") is not None:
            delay = int(goal["detect_time"]) - int(goal["goal_time"])
        if delay is None:
            continue
        delay = int(delay)
        if delay < 0:
            continue
        delays.append(delay)
    if len(delays) < 20:
        raise RuntimeError(f"Only {len(delays)} live delays. The replay will not invent a clock.")
    return delays


def delay_summary(delays: list[int]) -> dict:
    ordered = sorted(delays)
    return {
        "n": len(delays),
        "min": ordered[0],
        "median": ordered[len(ordered) // 2],
        "max": ordered[-1],
    }


def needed_bets(profits: list[float]):
    """Bets to detect a 10 point ROI against 0, at the observed variance.

    Two-sided 5% test, 80% power. The standard deviation is the sample
    standard deviation of profit per $1 after fees. Under 2 bets there
    is no variance to use.
    """
    count = len(profits)
    if count < 2:
        return None
    mean = sum(profits) / count
    var = sum((item - mean) ** 2 for item in profits) / (count - 1)
    sigma = math.sqrt(var)
    if sigma < 1e-12:
        return 1
    return int(math.ceil((Z_SUM * sigma / EDGE_10) ** 2))


def moments_for_fills(season_moments: int, season_bets: int, fills: int = 10):
    """Moments the season fill rate needs before an empty slice is a result.

    None when the season never filled, so there is no rate that predicts
    `fills` bets.
    """
    if season_bets <= 0 or season_moments <= 0:
        return None
    return int(math.ceil(fills * season_moments / season_bets))


def judge(moments: int, bets: list, low, high, needed, season_moments: int | None = None, season_bets: int | None = None) -> str:
    """proven, disproven, or not enough data.

    A band is the 90% redraw of the mean. Proven needs that band above 0
    and at least as many bets as the +10% test. Disproven is a band
    entirely below 0, or a band that stays under +10% once the test has
    enough bets. Zero fills are disproven only when this slice has at
    least as many moments as the season needs to expect 10 bets at its
    fill rate. A shorter empty slice is not enough data.
    """
    count = len(bets)
    if moments <= 0 and count == 0:
        return "not enough data"
    if count == 0:
        ref_moments = moments if season_moments is None else season_moments
        ref_bets = 0 if season_bets is None else season_bets
        bar = moments_for_fills(ref_moments, ref_bets)
        if bar is not None and moments >= bar:
            return "disproven"
        return "not enough data"
    enough = needed is not None and count >= needed
    if high is not None and high < 0:
        return "disproven"
    if enough and high is not None and high < EDGE_10:
        return "disproven"
    if enough and low is not None and low > 0:
        return "proven"
    return "not enough data"


class Tally:
    def __init__(self):
        self.bets = []
        self.moments = []

    def see(self, date: str) -> None:
        self.moments.append(date)

    def add(self, row: dict) -> None:
        self.bets.append(row)


def new_books() -> dict:
    return {name: Tally() for name in ORDER}


def _profit(price: float, won: bool, fee: float) -> float:
    return evaluate._bet_profit(price, won) - fee


def _row(name, game, price, won, fee, clv, fill_t) -> dict:
    return {
        "strategy": name,
        "season": game["season"],
        "date": game["date"],
        "game_id": game["game_id"],
        "price": round(float(price), 4),
        "won": bool(won),
        "fee": round(float(fee), 4),
        "profit": _profit(price, won, fee),
        "clv": None if clv is None else round(float(clv), 4),
        "t": int(fill_t),
    }


def _keep(fills: list):
    """Earliest fill. A wider gap breaks a tie on the same second."""
    chosen = None
    for item in fills:
        if not item or not item.get("filled"):
            continue
        rank = (int(item["t"]), -float(item.get("gap") or 0))
        if chosen is None or rank < (int(chosen["t"]), -float(chosen.get("gap") or 0)):
            chosen = item
    return chosen


def _grade_side(side: str, home_score: int, away_score: int) -> bool:
    if side == "home":
        return home_score > away_score
    if side == "away":
        return away_score > home_score
    return False


def _maker_poly(price, game) -> float:
    return paper_edges.maker_fee(price, float(game.get("fee_rate") or 0.0), bool(game.get("taker_only")))


def _taker_poly(price, game) -> float:
    return strategies._poly_fee(price, float(game.get("fee_rate") or 0.0))


def goals_of(game, delays) -> list:
    """Regulation goals from the opening faceoff on, each with its own delay."""
    faceoff = int(game["faceoff"])
    found = []
    for index, state in enumerate(game["states"]):
        if not state.get("goal"):
            continue
        wall = int(state["t"])
        if wall < faceoff:
            continue
        if int(state["period"]) not in (1, 2, 3):
            continue
        key = f"{state['period']}:{wall}:{index}"
        delay = sample_delay(game["game_id"], key, delays)
        found.append({
            "key": key,
            "t": wall,
            "delay": delay,
            "detected": wall + delay,
            "period": int(state["period"]),
            "elapsed": int(state["elapsed"]),
            "minutes": float(state["minutes"]),
            "code": state.get("code"),
            "clock": state.get("clock") or "",
            "home": int(state["home"]),
            "away": int(state["away"]),
            "goal_time": wall,
            "detect_time": wall + delay,
            "home_score": int(state["home"]),
            "away_score": int(state["away"]),
            "event_id": key,
        })
    found.sort(key=lambda goal: (goal["t"], goal["key"]))
    return found


def period_base(goals) -> tuple:
    last = {}
    for goal in goals:
        last[goal["period"]] = (goal["home"], goal["away"])
    running = (0, 0)
    base = {}
    final = {}
    for period in (1, 2, 3):
        base[period] = running
        if period in last:
            running = last[period]
        final[period] = (running[0] - base[period][0], running[1] - base[period][1])
    return base, final


def _model(game, goal):
    if game.get("strength") is None:
        return None
    return paper_edges.model_at(
        game["strength"], goal["home"], goal["away"], goal["minutes"], goal["code"],
    )


def _take_money(name, game, fills, trades, fee_of, books) -> None:
    chosen = _keep(fills)
    if not chosen:
        return
    side = chosen["side"]
    won = _grade_side(side, int(game["home_score"]), int(game["away_score"]))
    fee = fee_of(chosen["price"])
    clv = wave10.closing(trades, side, chosen["t"], chosen["price"], game["game_end"])
    books[name].add(_row(name, game, chosen["price"], won, fee, clv, chosen["t"]))


def score_goal_takers(game, goals, books) -> None:
    """Goal alert and goal alert 6c. The minute starts after detection."""
    if game.get("strength") is None or not game.get("poly"):
        return
    trades = game["poly"]
    specs = (
        ("goal alert", lambda goal: goal["detected"] + alert.ALERT_DELAY, 0.08, alert.STAKE),
        ("goal alert 6c", lambda goal: max(goal["t"] + 80, goal["detected"] + alert.ALERT_DELAY), 0.06, 25.0),
    )
    for name, act_of, edge, stake in specs:
        fills = []
        for goal in goals:
            act = int(act_of(goal))
            if known_later(goal, goals, paper_edges.GOAL_GAP, act, twins=False):
                books[name].see(game["date"])
                continue
            model = _model(game, goal)
            if model is None:
                continue
            books[name].see(game["date"])
            outcome = paper_wave10.decide_buy(
                trades, model, act, game["game_end"], edge, stake, alert.FILL_WAIT, alert.SIZE_WINDOW,
            )
            if outcome and outcome.get("filled"):
                fills.append({
                    "filled": True,
                    "t": outcome["fill_at"],
                    "gap": outcome.get("gap") or 0,
                    "side": outcome["side"],
                    "price": outcome["price"],
                })
        _take_money(name, game, fills, trades, lambda price: _taker_poly(price, game), books)


def score_resting(game, goals, books, trades, name, edge, stake, fee_of, fair_of, grade) -> None:
    """A resting bid whose minute is anchored 45 seconds after the wall clock."""
    if not trades:
        return
    fills = []
    for goal in goals:
        clock = bid_clock(goal["t"] + paper_edges.ACT_DELAY, goal["detected"], paper_edges.FILL_WINDOW, game["game_end"], False)
        known = max(goal["t"] + paper_edges.ACT_DELAY, goal["detected"])
        if known_later(goal, goals, paper_edges.GOAL_GAP, known, twins=False):
            books[name].see(game["date"])
            continue
        fair = fair_of(goal)
        if fair is None or paper_lines.locked(float(fair)):
            continue
        if clock is None:
            books[name].see(game["date"])
            continue
        act, end = clock
        books[name].see(game["date"])
        outcome = paper_wave10.decide_bid(trades, fair, act, end, edge, stake)
        if outcome and outcome.get("filled"):
            fills.append({
                "filled": True,
                "t": outcome["fill_at"],
                "gap": outcome.get("gap") or 0,
                "side": outcome["side"],
                "price": outcome["price"],
                "fair": fair,
            })
    chosen = _keep(fills)
    if not chosen:
        return
    won = grade(chosen)
    clv_horn = game["game_end"]
    clv = wave10.closing(trades, chosen["side"], chosen["t"], chosen["price"], clv_horn)
    books[name].add(_row(name, game, chosen["price"], won, fee_of(chosen["price"]), clv, chosen["t"]))


def score_money_rests(game, goals, books, fees) -> None:
    if game.get("strength") is None:
        return
    fee_type, multiplier = fees.get("KXNHLGAME", ("quadratic", 1.0))

    def fee_kalshi(price):
        return paper_lines.kalshi_maker_fee(price, fee_type, multiplier)

    score_resting(
        game, goals, books, game.get("poly") or [],
        "resting bid", 0.08, 50.0, lambda price: _maker_poly(price, game),
        lambda goal: _model(game, goal),
        lambda fill: _grade_side(fill["side"], int(game["home_score"]), int(game["away_score"])),
    )
    score_resting(
        game, goals, books, game.get("poly") or [],
        "resting bid 6c", 0.06, 25.0, lambda price: _maker_poly(price, game),
        lambda goal: _model(game, goal),
        lambda fill: _grade_side(fill["side"], int(game["home_score"]), int(game["away_score"])),
    )
    if game.get("kalshi"):
        score_resting(
            game, goals, books, game["kalshi"],
            "kalshi moneyline", 0.08, 50.0, fee_kalshi,
            lambda goal: _model(game, goal),
            lambda fill: _grade_side(fill["side"], int(game["home_score"]), int(game["away_score"])),
        )
    puck = game.get("spread")
    if not isinstance(puck, dict) or not puck.get("trades"):
        return
    listed = puck["side"]

    def fair_of(goal):
        quote = paper_lines.prices(game["strength"], {
            "period": goal["period"],
            "clock": goal["clock"],
            "home_score": goal["home"],
            "away_score": goal["away"],
            "situation": goal["code"],
        }, game.get("timeline"))
        if quote is None:
            return None
        return quote["home_cover"] if listed == "home" else quote["away_cover"]

    def grade(fill):
        covered = paper.covered(int(game["home_score"]), int(game["away_score"]), listed)
        return (fill["side"] == "home") == bool(covered)

    def fee_puck(price):
        return paper_edges.maker_fee(price, float(puck.get("rate") or 0.0), bool(puck.get("taker_only")))

    score_resting(game, goals, books, puck["trades"], "puck line", 0.08, 50.0, fee_puck, fair_of, grade)


def score_jumps(game, goals, books) -> None:
    if game.get("strength") is None or not game.get("poly"):
        return
    trades = game["poly"]
    marks = paper_edges.jump_marks(trades, [], game["faceoff"], game["reg_end"], game["faceoff"])
    specs = (
        ("price jump", 0.08, 50.0),
        ("price jump 4c", 0.04, 25.0),
    )
    for name, edge, stake in specs:
        fills = []
        for mark in marks:
            if mark.get("blocked"):
                continue
            stamp = int(mark["t"])
            act_end = bid_clock(stamp + paper_edges.ACT_DELAY, stamp + paper_edges.ACT_DELAY, paper_edges.FILL_WINDOW, game["game_end"], False)
            if act_end is None:
                continue
            act, end = act_end
            if jump_blocked(stamp, goals, act):
                books[name].see(game["date"])
                continue
            state = wave10.state_at(game["states"], stamp)
            if state is None:
                continue
            model = paper_edges.model_at(game["strength"], state["home"], state["away"], state["minutes"], state["code"])
            books[name].see(game["date"])
            outcome = paper_wave10.decide_buy(
                trades, model, act, end, edge, stake, paper_edges.FILL_WINDOW, paper_edges.FILL_WINDOW,
            )
            if outcome and outcome.get("filled"):
                fills.append({
                    "filled": True,
                    "t": outcome["fill_at"],
                    "gap": outcome.get("gap") or 0,
                    "side": outcome["side"],
                    "price": outcome["price"],
                })
        _take_money(name, game, fills, trades, lambda price: _taker_poly(price, game), books)


def _rates(probability):
    if probability is None:
        return None
    try:
        probability = float(probability)
    except (TypeError, ValueError):
        return None
    if not 0.0 < probability < 1.0:
        return None
    return paper_periods.split_rates(probability)


def _winner_final(final_pair, label, side) -> bool:
    home_f, away_f = final_pair
    yes = {"home": home_f > away_f, "away": away_f > home_f, "tie": home_f == away_f}[label]
    return yes if side == "yes" else not yes


def _post_winner(prints, state, markets, act, horn, final_pair, fee_pair):
    """One period-winner fill, or None. Side comes from the model, not the final."""
    specs = (
        ("home", "home", state[0], ),
        ("away", "away", state[1], ),
        ("tie", "tie", state[2], ),
    )
    tickers = {}
    for label, _code, _fair in specs:
        market = markets.get(label) if isinstance(markets, dict) and label in markets and "ticker" in (markets.get(label) or {}) else None
        if market is None and isinstance(markets, dict):
            market = markets.get(label)
        if not isinstance(market, dict) or not market.get("ticker"):
            continue
        yes_won = {"home": final_pair[0] > final_pair[1], "away": final_pair[1] > final_pair[0], "tie": final_pair[0] == final_pair[1]}[label]
        if not wave10.agrees(market, yes_won):
            continue
        tickers[label] = market["ticker"]
    sides = paper_periods.winner_sides(state, tickers)
    if not sides:
        return None
    outcome = paper_wave8.offer(prints, sides, act, horn)
    # offer uses its own 60 second cap from act to horn. The caller passes horn.
    if not outcome or not outcome.get("filled"):
        return None
    won = _winner_final(final_pair, outcome["label"], outcome["side"])
    fee = paper_periods.maker_fee(outcome["price"], fee_pair[0], fee_pair[1])
    token = outcome["ticker"] + ":" + outcome["side"]
    clv = wave10.closing(prints, token, outcome["fill_at"], outcome["price"], horn if horn and horn > act else None)
    return {
        "filled": True,
        "t": outcome["fill_at"],
        "gap": outcome.get("gap") or 0,
        "price": outcome["price"],
        "won": won,
        "fee": fee,
        "clv": clv,
    }


def _market_map(markets) -> dict:
    """Normalize winner markets to label -> {ticker, result}."""
    if not markets:
        return {}
    if isinstance(markets, dict) and any(key in markets for key in ("home", "away", "tie")):
        out = {}
        for label, market in markets.items():
            if isinstance(market, str):
                out[label] = {"ticker": market, "result": None}
            elif isinstance(market, dict) and market.get("ticker"):
                out[label] = market
        return out
    return {}


def score_periods(game, goals, books, fees, tapes) -> None:
    table = game.get("periods") or {}
    if not table:
        return
    starts, ends = wave10.period_clocks(game["plays"])
    base, finals = period_base(goals)
    opening = _rates(game.get("opening"))
    model_rates = _rates(game.get("prior"))

    def prints_for(tickers):
        rows = []
        for ticker in tickers:
            if not ticker:
                continue
            rows.extend(paper_periods.prints_for(wave10.load_rows(ticker, tapes), ticker))
        rows.sort(key=lambda trade: trade["t"])
        return rows

    def fee_for(series):
        return fees.get(series, ("quadratic", 1.0))

    # Period 1 total at the start. No goal, so no detection delay.
    act = starts.get(1)
    horn = ends.get(1)
    market = (table.get("total") or {}).get(1) or (table.get("total") or {}).get("1")
    if act is not None and horn is not None and opening is not None and isinstance(market, dict) and market.get("ticker"):
        name = "Period 1 total at the start"
        over_won = finals[1][0] + finals[1][1] >= 2
        if wave10.agrees(market, over_won):
            state = paper_periods.period_state(opening[0], opening[1], 1, 0, 0, 0)
            sides = paper_periods.total_sides(state[3], market["ticker"])
            books[name].see(game["date"])
            prints = prints_for([market["ticker"]])
            outcome = paper_wave8.offer(prints, sides, int(act), int(horn))
            if outcome and outcome.get("filled"):
                won = over_won if outcome["side"] == "yes" else not over_won
                pair = fee_for("KXNHL1PTOTAL")
                fee = paper_periods.maker_fee(outcome["price"], pair[0], pair[1])
                token = outcome["ticker"] + ":" + outcome["side"]
                clv = wave10.closing(prints, token, outcome["fill_at"], outcome["price"], horn)
                books[name].add(_row(name, game, outcome["price"], won, fee, clv, outcome["fill_at"]))

    def winner_goals(name, periods, rates, act_of, restart, drop):
        if rates is None:
            return
        fills = []
        for goal in goals:
            if goal["period"] not in periods:
                continue
            horn = ends.get(goal["period"])
            if horn is None:
                continue
            markets = _market_map((table.get("winner") or {}).get(goal["period"]) or (table.get("winner") or {}).get(str(goal["period"])))
            total_market = (table.get("total") or {}).get(goal["period"]) or (table.get("total") or {}).get(str(goal["period"]))
            # No listed market means this season has no tape. That is not a
            # decision the watcher could have traded, so it is not a moment.
            if name == "period total":
                if not isinstance(total_market, dict) or not total_market.get("ticker"):
                    continue
            elif not markets:
                continue
            rule = int(act_of(goal))
            # A restarted minute opens at detection. Dropping the open
            # second removes that print; it does not push the minute out.
            known = goal["detected"] if restart else max(rule, goal["detected"])
            clock = bid_clock(rule, known, paper_edges.FILL_WINDOW, horn, restart)
            if known_later(goal, goals, paper_wave8.PERIOD_GAP, known, twins=True):
                books[name].see(game["date"])
                continue
            left = 20.0 - goal["elapsed"] / 60.0
            if left < paper_wave8.MIN_LEFT:
                books[name].see(game["date"])
                continue
            in_home = goal["home"] - base[goal["period"]][0]
            in_away = goal["away"] - base[goal["period"]][1]
            if in_home < 0 or in_away < 0:
                continue
            if name == "period total":
                if in_home + in_away >= 2:
                    books[name].see(game["date"])
                    continue
                market = total_market
                over_won = finals[goal["period"]][0] + finals[goal["period"]][1] >= 2
                if not wave10.agrees(market, over_won):
                    continue
                if clock is None:
                    books[name].see(game["date"])
                    continue
                act, end = clock
                books[name].see(game["date"])
                state = paper_periods.period_state(rates[0], rates[1], goal["period"], goal["elapsed"], in_home, in_away)
                sides = paper_periods.total_sides(state[3], market["ticker"])
                prints = prints_for([market["ticker"]])
                used = drop_second(prints, goal["detected"]) if drop else prints
                outcome = paper_wave8.offer(used, sides, act, end)
                if outcome and outcome.get("filled"):
                    won = over_won if outcome["side"] == "yes" else not over_won
                    series = f"KXNHL{goal['period']}PTOTAL"
                    pair = fee_for(series)
                    fee = paper_periods.maker_fee(outcome["price"], pair[0], pair[1])
                    token = outcome["ticker"] + ":" + outcome["side"]
                    clv = wave10.closing(prints, token, outcome["fill_at"], outcome["price"], ends.get(goal["period"]))
                    fills.append({"filled": True, "t": outcome["fill_at"], "gap": outcome.get("gap") or 0, "price": outcome["price"], "won": won, "fee": fee, "clv": clv})
                continue
            if not markets:
                continue
            if clock is None:
                books[name].see(game["date"])
                continue
            act, end = clock
            books[name].see(game["date"])
            state = paper_periods.period_state(rates[0], rates[1], goal["period"], goal["elapsed"], in_home, in_away)
            tickers = [market.get("ticker") for market in markets.values() if isinstance(market, dict)]
            prints = prints_for(tickers)
            used = drop_second(prints, goal["detected"]) if drop else prints
            posted = _post_winner(used, state, markets, act, end, finals[goal["period"]], fee_for(f"KXNHL{goal['period']}P"))
            if posted:
                fills.append(posted)
        chosen = _keep(fills)
        if chosen:
            books[name].add(_row(name, game, chosen["price"], chosen["won"], chosen["fee"], chosen["clv"], chosen["t"]))

    # Dec 3 period rows use the walk-forward win probability. The minute
    # starts when the goal is detected.
    winner_goals("period winner", (1, 2, 3), model_rates, lambda goal: goal["detected"], True, False)
    winner_goals("period total", (1, 2, 3), model_rates, lambda goal: goal["detected"], True, False)
    # Third period and P1-2 keep the wall-clock minute. Detection only
    # deletes the part of that minute we could not have traded.
    winner_goals(
        "Third-period winner after a goal", (3,), opening,
        lambda goal: goal["t"] + paper_wave8.WINNER_OFFSET, False, False,
    )
    winner_goals(
        "Period winner after a goal in periods 1-2", (1, 2), opening,
        lambda goal: goal["t"] + paper_wave8.WINNER_OFFSET, False, False,
    )
    # Detection variant: a fresh minute at detection, open second excluded.
    winner_goals(
        "Period winner after a goal P1-2 at detection", (1, 2), opening,
        lambda goal: goal["detected"], True, True,
    )


def _fast_series(game) -> list:
    rows = list(game.get("poly") or [])
    if game.get("kalshi"):
        rows.extend(game["kalshi"])
    return paper_fast.series_of(rows)


def score_fast(game, goals, books, fees, tapes) -> None:
    if game.get("strength") is None or not game.get("poly") or game.get("opening") is None:
        return
    series = _fast_series(game)
    triggers = [
        fire for fire in paper_fast.find_triggers(series)
        if game["faceoff"] <= int(fire["t"]) <= game["reg_end"]
    ]
    if not triggers:
        return
    rates = _rates(game.get("opening"))
    base, finals = period_base(goals)
    _starts, ends = wave10.period_clocks(game["plays"])
    table = game.get("periods") or {}
    home_final = int(game["home_score"])
    away_final = int(game["away_score"])

    def money_fill(act, end, goal, drop: bool):
        if end <= act:
            return None
        model = _model(game, goal)
        if model is None or paper_lines.locked(model):
            return None
        trades = drop_second(game["poly"], act) if drop else game["poly"]
        outcome = paper_wave10.decide_bid(trades, model, act, end, paper_fast.EDGE, paper_fast.STAKE)
        if not outcome or not outcome.get("filled"):
            return None
        won = _grade_side(outcome["side"], home_final, away_final)
        fee = _maker_poly(outcome["price"], game)
        clv = wave10.closing(game["poly"], outcome["side"], outcome["fill_at"], outcome["price"], game["game_end"])
        return {"filled": True, "t": outcome["fill_at"], "gap": outcome.get("gap") or 0, "price": outcome["price"], "won": won, "fee": fee, "clv": clv}

    def period_fill(act, end, goal, drop: bool):
        if rates is None or end <= act:
            return None
        horn = ends.get(goal["period"])
        if horn is None:
            return None
        end = min(end, int(horn))
        if end <= act:
            return None
        left = 20.0 - goal["elapsed"] / 60.0
        if left < paper_wave8.MIN_LEFT:
            return None
        in_home = goal["home"] - base[goal["period"]][0]
        in_away = goal["away"] - base[goal["period"]][1]
        if in_home < 0 or in_away < 0:
            return None
        markets = _market_map((table.get("winner") or {}).get(goal["period"]) or (table.get("winner") or {}).get(str(goal["period"])))
        if not markets:
            return None
        state = paper_periods.period_state(rates[0], rates[1], goal["period"], goal["elapsed"], in_home, in_away)
        tickers = [market.get("ticker") for market in markets.values()]
        prints = []
        for ticker in tickers:
            if ticker:
                prints.extend(paper_periods.prints_for(wave10.load_rows(ticker, tapes), ticker))
        prints.sort(key=lambda trade: trade["t"])
        if drop:
            prints = drop_second(prints, act)
        pair = fees.get(f"KXNHL{goal['period']}P", fees.get("KXNHL1P", ("quadratic", 1.0)))
        return _post_winner(prints, state, markets, act, end, finals[goal["period"]], pair)

    frozen_money = []
    frozen_period = []
    confirm_money = []
    confirm_period = []
    for trigger in triggers:
        goal = paper_fast.confirm_goal(trigger, goals)
        if goal is None:
            continue
        jump = int(trigger["t"])
        detected = int(goal["detected"])
        if known_later(goal, goals, paper_edges.GOAL_GAP, max(jump, detected), twins=False):
            books["fast goal moneyline"].see(game["date"])
        else:
            books["fast goal moneyline"].see(game["date"])
            clock = bid_clock(jump, detected, paper_fast.FILL_WINDOW, game["game_end"], False)
            if clock:
                posted = money_fill(clock[0], clock[1], goal, False)
                if posted:
                    frozen_money.append(posted)
        period_markets = _market_map((table.get("winner") or {}).get(goal["period"]) or (table.get("winner") or {}).get(str(goal["period"])))
        if period_markets and known_later(goal, goals, paper_wave8.PERIOD_GAP, max(jump, detected), twins=True):
            books["fast goal period"].see(game["date"])
        elif period_markets:
            books["fast goal period"].see(game["date"])
            clock = bid_clock(jump, detected, paper_fast.FILL_WINDOW, ends.get(goal["period"]), False)
            if clock:
                posted = period_fill(clock[0], clock[1], goal, False)
                if posted:
                    frozen_period.append(posted)
        # Confirm variant: a new 60 second bid at detection. The open second does not count.
        if not known_later(goal, goals, paper_edges.GOAL_GAP, detected, twins=False):
            books["fast goal at confirm moneyline"].see(game["date"])
            posted = money_fill(
                detected, min(game["game_end"], detected + paper_fast.FILL_WINDOW), goal, True,
            )
            if posted:
                confirm_money.append(posted)
        else:
            books["fast goal at confirm moneyline"].see(game["date"])
        if period_markets and known_later(goal, goals, paper_wave8.PERIOD_GAP, detected, twins=True):
            books["fast goal at confirm period"].see(game["date"])
        elif period_markets:
            books["fast goal at confirm period"].see(game["date"])
            posted = period_fill(detected, detected + paper_fast.FILL_WINDOW, goal, True)
            if posted:
                confirm_period.append(posted)

    for name, fills in (
        ("fast goal moneyline", frozen_money),
        ("fast goal period", frozen_period),
        ("fast goal at confirm moneyline", confirm_money),
        ("fast goal at confirm period", confirm_period),
    ):
        chosen = _keep(fills)
        if chosen:
            books[name].add(_row(name, game, chosen["price"], chosen["won"], chosen["fee"], chosen["clv"], chosen["t"]))


def score_fades(game, books, multiplier) -> None:
    """The frozen 24-hour No, Polymarket and Kalshi separately.

    The live job does not backfill a game that has already started. This
    replay still uses that same price on every finished game.
    """
    puck = game.get("puck")
    if not puck:
        return
    shape = {
        "id": game["game_id"],
        "gameDate": game["date"],
        "startTimeUTC": datetime.fromtimestamp(int(puck), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "awayTeam": {
            "abbrev": game["away"],
            "commonName": {"default": game.get("away_name") or game["away"]},
            "placeName": {"default": game.get("away_name") or game["away"]},
        },
        "homeTeam": {
            "abbrev": game["home"],
            "commonName": {"default": game.get("home_name") or game["home"]},
            "placeName": {"default": game.get("home_name") or game["home"]},
        },
    }
    for book, name in (("polymarket", "polymarket fade"), ("kalshi", "kalshi fade")):
        try:
            ticket, _why = paper._consider(
                shape, book, int(puck), game["away"], game["home"], game["date"], multiplier, False,
            )
        except RuntimeError:
            continue
        if not ticket:
            continue
        books[name].see(game["date"])
        paper._settle(ticket, shape, int(game["home_score"]), int(game["away_score"]), int(puck))
        if ticket.get("profit") is None:
            continue
        books[name].add({
            "strategy": name,
            "season": game["season"],
            "date": game["date"],
            "game_id": game["game_id"],
            "price": ticket["entry_no"],
            "won": not bool(ticket["covered"]),
            "fee": ticket["fee"],
            "profit": ticket["profit"],
            "clv": ticket.get("clv"),
            "t": int(puck) - paper.ENTRY_SECONDS,
        })


def score_game(game, books, delays, fees, tapes, multiplier) -> None:
    goals = goals_of(game, delays)
    score_goal_takers(game, goals, books)
    score_money_rests(game, goals, books, fees)
    score_jumps(game, goals, books)
    score_periods(game, goals, books, fees, tapes)
    score_fast(game, goals, books, fees, tapes)
    score_fades(game, books, multiplier)


def cell_of(bets, moments, seed: int, season_moments: int | None = None, season_bets: int | None = None) -> dict:
    profits = [row["profit"] for row in bets]
    clvs = [row["clv"] for row in bets if row.get("clv") is not None]
    aligned = clvs if len(clvs) == len(profits) and clvs else None
    money = dict(strategies._money(profits, aligned, seed))
    if clvs and aligned is None:
        band = None
        if len(clvs) >= 20:
            import timing
            band = timing._bootstrap(clvs, seed + 1)
        money["mean_clv"] = round(sum(clvs) / len(clvs), 4)
        money["clv_low"] = None if band is None else band["low"]
        money["clv_high"] = None if band is None else band["high"]
    wins = sum(1 for row in bets if row["won"])
    needed = needed_bets(profits)
    low = money.get("roi_low")
    high = money.get("roi_high")
    return {
        "bets": len(bets),
        "moments": moments,
        "wins": wins,
        "losses": len(bets) - wins,
        "record": f"{wins}-{len(bets) - wins}" if bets else "0-0",
        "roi": money.get("roi"),
        "roi_low": low,
        "roi_high": high,
        "mean_clv": money.get("mean_clv"),
        "clv_low": money.get("clv_low"),
        "clv_high": money.get("clv_high"),
        "needed": needed,
        "verdict": judge(moments, bets, low, high, needed, season_moments, season_bets),
    }


def slice_cell(tally: Tally, predicate, seed: int) -> dict:
    bets = [row for row in tally.bets if predicate(row)]
    moments = sum(1 for date in tally.moments if predicate({"date": date, "season": _season_of_date(date, tally)}))
    # Moments are dates. Season is recovered from the bets when possible,
    # and from a parallel list when a moment did not fill.
    return cell_of(bets, moments, seed)


def _season_of_date(date, tally: Tally) -> str:
    for row in tally.bets:
        if row["date"] == date:
            return row["season"]
    return "2026/27" if date >= "2026-07-01" else "2025/26"


def moments_for(tally: Tally, season: str | None, after: str | None) -> int:
    count = 0
    seasons = tally.moment_seasons
    for date, moment_season in seasons:
        if season is not None and moment_season != season:
            continue
        if after is not None and not (date > after):
            continue
        count += 1
    return count


def bets_for(tally: Tally, season: str | None, after: str | None) -> list:
    rows = []
    for row in tally.bets:
        if season is not None and row["season"] != season:
            continue
        if after is not None and not (row["date"] > after):
            continue
        rows.append(row)
    return rows


def report_cell(tally: Tally, season, after, seed: int, season_moments: int, season_bets: int) -> dict:
    return cell_of(
        bets_for(tally, season, after),
        moments_for(tally, season, after),
        seed,
        season_moments,
        season_bets,
    )


def attach_seasons(books, game_seasons: dict) -> None:
    """Moments store a date. Pair each with the season of that game date."""
    for tally in books.values():
        paired = []
        for date in tally.moments:
            paired.append((date, game_seasons.get(date, _season_of_date(date, tally))))
        tally.moment_seasons = paired


def build_report(books, meta) -> dict:
    rows = []
    for index, name in enumerate(ORDER):
        tally = books[name]
        seed = 9101 + index
        moments_2025 = moments_for(tally, "2025/26", None)
        bets_2025 = len(bets_for(tally, "2025/26", None))
        moments_2026 = moments_for(tally, "2026/27", None)
        bets_2026 = len(bets_for(tally, "2026/27", None))
        moments_all = moments_for(tally, None, None)
        bets_all = len(bets_for(tally, None, None))
        rows.append({
            "strategy": name,
            "selection": SELECTION[name],
            "season_2025": report_cell(tally, "2025/26", None, seed, moments_2025, bets_2025),
            "season_2026": report_cell(tally, "2026/27", None, seed + 100, moments_2026, bets_2026),
            "combined": report_cell(tally, None, None, seed + 200, moments_all, bets_all),
            "oos": report_cell(tally, "2026/27", OOS_AFTER, seed + 300, moments_2026, bets_2026),
        })
    return {"meta": meta, "rows": rows}


def _pct(value) -> str:
    if value is None:
        return ""
    return f"{value * 100:+.1f}%"


def _cents(value) -> str:
    if value is None:
        return ""
    return f"{value * 100:+.1f}c"


def _band(low, high) -> str:
    if low is None or high is None:
        return ""
    return f"{low * 100:+.1f}% to {high * 100:+.1f}%"


def _num(value) -> str:
    if value is None:
        return ""
    return str(value)


def _table(rows, key: str) -> list[str]:
    lines = [
        "| Rule | Moments | Bets | Record | ROI | 90% band | CLV | Bets for +10% | Verdict |",
        "| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |",
    ]
    for row in rows:
        cell = row[key]
        lines.append(
            "| {strategy} | {moments} | {bets} | {record} | {roi} | {band} | {clv} | {needed} | {verdict} |".format(
                strategy=row["strategy"],
                moments=cell["moments"],
                bets=cell["bets"],
                record=cell["record"],
                roi=_pct(cell["roi"]),
                band=_band(cell["roi_low"], cell["roi_high"]),
                clv=_cents(cell["mean_clv"]),
                needed=_num(cell["needed"]),
                verdict=cell["verdict"],
            )
        )
    return lines


def render(report: dict) -> str:
    meta = report["meta"]
    delay = meta.get("delays") or {}
    lines_out = [
        "# Honest season replay",
        "",
        "Scored by `python studies/replay_honest.py`. "
        "A re-run keeps cached tapes and adds games that have gone final, through the latest finished date. "
        "Run it again on the morning of 19 December 2026 so the 20 December verdict includes games through 18 December.",
        "",
        "The live rules are not edited. `paper/log.json` is not written.",
        "",
        "## Clock",
        "",
        "Each regulation goal from the opening faceoff gets one delay drawn from the live watcher's "
        f"regulation delays on `ice-paper` (`paper/alerts.json`). "
        f"This run used {delay.get('n', 0)} delays, median {delay.get('median', 'n/a')} seconds, "
        f"from {delay.get('min', 'n/a')} to {delay.get('max', 'n/a')}. "
        f"The draw is seeded with {DELAY_SEED} and the goal's own id, so adding a later game does not move an old delay.",
        "",
        "The action time is the later of the rule's clock and the moment that delay says the goal was detected. "
        "A fill printed earlier is ignored. Where the rule's own minute is anchored on the wall clock "
        "(resting bid, Kalshi moneyline, puck line, third-period winner, period winner after a goal in periods 1-2, the frozen fast goal), "
        "that minute does not restart when detection is late. The part before detection is simply gone. "
        "Where the rule starts at detection (goal alert, period winner, period total, fast goal at confirm, the P1-2 detection row), "
        "the minute starts then. Fast goal at confirm and the detection row also drop a print on the open second.",
        "",
        "A later goal cancels only if its wall clock is inside the rule's window and its own detection is already in before we would act. "
        "A goal we have not been shown yet does not cancel. The side is the model at that moment. The final score is used only to grade.",
        "",
        "The Poisson split for period winner and period total is the walk-forward usual-goalie win probability as of that morning. "
        "Rows already in `period_prior.json` stay as stored. Games after the file's through-date are snapshotted before that day's results are folded, "
        "and their shots use the December coefficients, which the file says were fit on shots from before December. "
        "Period 1 total, the third-period winner, the P1-2 rows, and fast-goal period bids split on the last Polymarket home price before the faceoff, which is what those live rules use. "
        "The 2024/25 goal counts (7,707 in 1,312 games, and 2,274, 2,623, 2,810 by period) stay fixed.",
        "",
        "Fades are the frozen 24-hour No on the home -1.5, or the away -1.5 when the home is not listed. "
        "Polymarket and Kalshi are separate. The live job refuses to backfill a started game. This replay still applies that price to every finished game.",
        "",
        "## What the columns mean",
        "",
        "ROI is profit per $1 after the published fee. The 90% band is 1,000 redraws of that mean. "
        "Under 20 bets the band is blank. CLV is the price 5 minutes after the fill, or at the horn, minus the fill. "
        "For a fade it is the 24-hour yes price minus the last yes price before puck drop, the same sign the live log uses. "
        "Bets for +10% is the sample size of a two-sided 5% test with 80% power against a 10 point ROI, using the observed standard deviation of profit.",
        "",
        "Proven: the band is above 0 and the bet count reaches that +10% test. "
        "Disproven: the band is below 0, or the band stays under +10% once the test has enough bets, "
        "or the slice filled nothing and had at least as many moments as the season needs to expect 10 bets at its fill rate. "
        "A shorter empty slice is not enough data. A season with no tape is not enough data, not a failed fill.",
        "",
        "2025/26 is in-sample for any rule whose selection note names that season. "
        "A proven line there does not confirm the rule. Games after 6 December 2026 are the out-of-sample slice for the rules frozen on 6 December.",
        "",
        f"Games with a usable moneyline tape: {meta.get('scored', 0)} of {meta.get('scheduled', 0)} finished regular-season games. "
        f"2025/26 scored {meta.get('scored_2025', 0)}. 2026/27 scored {meta.get('scored_2026', 0)}. "
        f"Latest finished date in the schedule: {meta.get('latest', 'n/a')}.",
        "",
    ]
    if not meta.get("complete", True):
        lines_out.append(
            "This run scored under 80% of a season's finished games. Treat every verdict as incomplete and run the command again."
        )
        lines_out.append("")
    lines_out.append("## 2025/26")
    lines_out.append("")
    lines_out.extend(_table(report["rows"], "season_2025"))
    lines_out.append("")
    lines_out.append("## 2026/27")
    lines_out.append("")
    lines_out.extend(_table(report["rows"], "season_2026"))
    lines_out.append("")
    lines_out.append("## Both seasons")
    lines_out.append("")
    lines_out.extend(_table(report["rows"], "combined"))
    lines_out.append("")
    lines_out.append("## 2026/27 after 6 December")
    lines_out.append("")
    lines_out.append("Out of sample for the rules frozen on 6 December. Earlier games in 2026/27 were already in the wave 10 count.")
    lines_out.append("")
    lines_out.extend(_table(report["rows"], "oos"))
    lines_out.append("")
    lines_out.append("## Which season chose the rule")
    lines_out.append("")
    for row in report["rows"]:
        lines_out.append(f"- **{row['strategy']}.** {row['selection']}.")
    lines_out.append("")
    lines_out.append("## Biases that remain")
    lines_out.append("")
    lines_out.extend([
        "- The delay is the live watcher's distribution, sampled onto old games. It is not that night's actual feed lag. One live delay is several minutes. That draw makes the wall-clock minute expire.",
        "- A second goal detected after we would have sent the order does not void the fill. The goal-alert rule keeps an alert that is already logged. The resting-bid logger waits the full two minutes and would void it. A real working order cannot.",
        "- A price jump is cancelled only by a goal we have already detected. A goal that caused the jump but is still unseen at 45 seconds can leave a fill. The frozen logger waits two minutes and then looks back.",
        "- The frozen fast goal and the wall-clock period winner in periods 1-2 are marked not tradable in docs/paper-rules.md because they act before detection. This replay keeps only the part of their minute that is still open after detection. Fast goal at confirm and the detection row are the versions that open then.",
        "- A resting fill still needs later prints at or below the bid, buys and sells, up to $50. The recorded price is our bid. 2026-12-14: fills at our bid, owner-approved. The returns in this file were scored at the print average, before that change. It is not proof our order would have been the one matched.",
        "- Closing-line value for a fade uses the public price history. Polymarket's history is about one point a minute. Kalshi's is the minute's close.",
        "- A trade list that did not finish downloading is skipped. It is not scored as a miss. Period markets that do not exist, which wave 10 already noted for 2025/26, add no moments.",
        "- The walk-forward features through the prior file's through-date are the stored morning rows. Their shot inputs were fit by month on earlier shots. They are not refit here on later games.",
        "",
    ])
    if meta.get("errors"):
        lines_out.append("## Errors")
        lines_out.append("")
        for item in meta["errors"][:8]:
            lines_out.append(f"- {item}")
        lines_out.append("")
    return "\n".join(lines_out) + "\n"


def write_outputs(report: dict) -> None:
    OUT_MD.parent.mkdir(parents=True, exist_ok=True)
    OUT_MD.write_text(render(report), encoding="utf-8")
    slim = {
        "meta": report["meta"],
        "rows": report["rows"],
    }
    OUT_JSON.write_text(json.dumps(slim, indent=2) + "\n", encoding="utf-8")


# --- season load ----------------------------------------------------------

def _finished_ids(folder: Path) -> int:
    seen = set()
    count = 0
    if not folder.exists():
        return 0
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
    folder.mkdir(parents=True, exist_ok=True)
    for path in backup.glob("*.json"):
        target = folder / path.name
        shutil.copy(path, target)


def refresh_games() -> list:
    """Reload 2026/27 schedules. Keep 2025/26 unless it was never downloaded."""
    folder = cache.RAW_DIR / "nhl" / "schedule" / "20262027"
    folder.mkdir(parents=True, exist_ok=True)
    backup = Path("/tmp/replay-honest-sched")
    had = any(folder.glob("*.json"))
    old = _finished_ids(folder) if had else 0
    if had:
        if backup.exists():
            shutil.rmtree(backup)
        shutil.copytree(folder, backup)
        for path in folder.glob("*.json"):
            path.unlink()
    try:
        games = edge_hunt._download_schedules()
    except Exception:
        print("Schedule refresh failed. Restoring the previous 2026/27 files.")
        if had:
            _restore(backup, folder)
        raise
    new = sum(1 for game in games if game["season"] == 20262027)
    if had and new < old:
        print(f"Refresh returned {new} finished 2026/27 games against {old} cached. Restoring.")
        _restore(backup, folder)
        games = edge_hunt._download_schedules()
    return games


def _tape_missing(job) -> bool:
    if cache.load_json(f"espn/summary/{job['espn_id']}.json") is None:
        return True
    if cache.load_json(f"nhl/pbp/{job['game_id']}.json") is None:
        return True
    poly = cache.load_json(f"edgehunt/poly/{job['condition']}.json") or {}
    if not poly.get("complete"):
        return True
    kay = cache.load_json(f"edgehunt/kalshi/{job['ticker']}.json") or {}
    return not kay.get("complete")


def download_tapes(jobs) -> list:
    from concurrent.futures import ThreadPoolExecutor, as_completed

    def one(job):
        try:
            failure = edge_hunt._download_job(job, "historical")
            if failure:
                return failure
            return edge_hunt._fill_empty_kalshi(job)
        except Exception as error:
            return str(error)[:180]

    failures = []
    for attempt in range(4):
        missing = [job for job in jobs if _tape_missing(job)]
        print(f"Tapes to fetch: {len(missing)} of {len(jobs)} (pass {attempt + 1})", flush=True)
        if not missing:
            return []
        if attempt:
            time.sleep(15 * attempt)
        failures = []
        with ThreadPoolExecutor(WORKERS) as pool:
            futures = [pool.submit(one, job) for job in missing]
            done = 0
            for future in as_completed(futures):
                failure = future.result()
                if failure:
                    failures.append(failure)
                done += 1
                if done % 100 == 0 or done == len(missing):
                    print(f"  tapes {done}/{len(missing)}", flush=True)
    return failures


def period_books(game) -> dict:
    """Winner and 1.5 total tickers for one game. Cached. Missing markets stay empty."""
    relative = f"replay/periods/{game['id']}.json"
    cached = cache.load_json(relative)
    if cached is not None and cached.get("complete", True):
        return cached
    stamp = paper_periods.stamp_for(game["date"], game["away_abbrev"], game["home_abbrev"])
    away = kalshi.team_code(game["away_abbrev"])
    home = kalshi.team_code(game["home_abbrev"])
    table = {"winner": {}, "total": {}, "complete": True}

    def markets_of(event):
        try:
            return paper_periods._event_markets(event)
        except RuntimeError:
            table["complete"] = False
            return []

    for period, series in ((1, "KXNHL1P"), (2, "KXNHL2P"), (3, "KXNHL3P")):
        found = {}
        for market in markets_of(f"{series}-{stamp}"):
            suffix = str(market.get("ticker") or "").split("-")[-1]
            label = {"TIE": "tie"}.get(suffix)
            if suffix == home:
                label = "home"
            elif suffix == away:
                label = "away"
            if not label:
                continue
            result = (market.get("result") or "").lower()
            found[label] = {
                "ticker": market.get("ticker"),
                "result": result if result in ("yes", "no") else None,
            }
        table["winner"][str(period)] = found
    for period, series in ((1, "KXNHL1PTOTAL"), (2, "KXNHL2PTOTAL"), (3, "KXNHL3PTOTAL")):
        chosen = None
        for market in markets_of(f"{series}-{stamp}"):
            floor = paper_periods._floor_of(market)
            if floor is None or abs(floor - 1.5) >= 0.01:
                continue
            result = (market.get("result") or "").lower()
            chosen = {
                "ticker": market.get("ticker"),
                "result": result if result in ("yes", "no") else None,
            }
            break
        table["total"][str(period)] = chosen
    # An incomplete lookup is a rate-limit or a dropped call. Do not keep it.
    if table["complete"]:
        cache.save_json(relative, table, pretty=False)
    global _PERIOD_DONE
    with _PERIOD_LOCK:
        _PERIOD_DONE += 1
        done = _PERIOD_DONE
    if done % 100 == 0:
        print(f"  period books {done}", flush=True)
    return table


def ensure_trades(tickers: list) -> None:
    from concurrent.futures import ThreadPoolExecutor, as_completed

    def one(ticker):
        try:
            wave10.save_trades(ticker)
            return None
        except Exception as error:
            return str(error)[:180]

    for attempt in range(3):
        needed = [ticker for ticker in tickers if ticker and not cache.exists(f"edgehunt/trades/{ticker}.json")]
        print(f"Period trades to fetch: {len(needed)} (pass {attempt + 1})", flush=True)
        if not needed:
            return
        if attempt:
            time.sleep(10 * attempt)
        with ThreadPoolExecutor(WORKERS) as pool:
            futures = [pool.submit(one, ticker) for ticker in needed]
            done = 0
            failed = 0
            for future in as_completed(futures):
                if future.result():
                    failed += 1
                done += 1
                if done % 200 == 0 or done == len(needed):
                    print(f"  period trades {done}/{len(needed)}, failed {failed}", flush=True)


def fee_table() -> dict:
    found = {}
    for series in (
        "KXNHL1P", "KXNHL2P", "KXNHL3P", "KXNHL1PTOTAL", "KXNHL2PTOTAL", "KXNHL3PTOTAL", "KXNHLGAME", "KXNHLSPREAD",
    ):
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


def prepare_game(job, periods) -> dict | None:
    base = edge_hunt._prepare_game(job)
    if base is None:
        return None
    base["states"] = wave10.states_of(base["plays"], base["timeline"])
    base["game_id"] = job["game_id"]
    base["date"] = job["date"]
    base["away"] = job["away"]
    base["home"] = job["home"]
    base["away_name"] = job.get("away_name") or job["away"]
    base["home_name"] = job.get("home_name") or job["home"]
    base["home_score"] = int(job["home_score"])
    base["away_score"] = int(job["away_score"])
    base["puck"] = int(job["start"]) + 6 * 3600
    base["periods"] = _normalize_periods(periods)
    spread = cache.load_json(f"replay/spread/{job['game_id']}.json") or {}
    base["puck_book"] = None
    if spread.get("condition") and not spread.get("miss"):
        tape = cache.load_json(f"replay/spread-trades/{spread['condition']}.json") or {}
        if tape.get("complete"):
            trades = []
            for trade in tape.get("trades") or []:
                token = trade.get("token")
                if token not in ("home", "away"):
                    continue
                trades.append(trade)
            trades.sort(key=lambda trade: trade["t"])
            base["puck_book"] = {
                "trades": trades,
                "side": spread.get("side"),
                "rate": float(spread.get("fee_rate") or 0.0),
                "taker_only": bool(spread.get("taker_only")),
            }
    # The in-game puck line reads puck_book. The fade reads the scheduled puck above.
    base["puck_line"] = base.pop("puck_book")
    return base


def _normalize_periods(table: dict) -> dict:
    """Store periods as ints so the scorer can index either way."""
    winner = {}
    total = {}
    for key, value in (table.get("winner") or {}).items():
        try:
            winner[int(key)] = value
        except (TypeError, ValueError):
            continue
    for key, value in (table.get("total") or {}).items():
        try:
            total[int(key)] = value
        except (TypeError, ValueError):
            continue
    return {"winner": winner, "total": total, "complete": bool(table.get("complete", True))}


def download_spreads(games, jobs_by_id) -> None:
    from concurrent.futures import ThreadPoolExecutor, as_completed

    def one(game):
        relative = f"replay/spread/{game['id']}.json"
        cached = cache.load_json(relative)
        if cached is not None:
            return cached
        chosen = {"miss": True}
        saw_event = False
        for slug in edge_hunt._event_slugs(game):
            try:
                event = polymarket.fetch_event_by_slug(slug)
            except RuntimeError:
                continue
            if not event:
                continue
            saw_event = True
            side, market = lines.choose_puck_line(
                event.get("markets") or [], game["home_name"], game["away_name"],
            )
            if not side or not market:
                chosen = {"miss": True, "seen": True}
                continue
            tokens = [str(item) for item in polymarket.parse_json_list(market.get("clobTokenIds"))]
            condition = market.get("conditionId") or market.get("condition_id") or ""
            if len(tokens) < 2 or not condition:
                chosen = {"miss": True, "seen": True}
                continue
            schedule = market.get("feeSchedule") or {}
            if isinstance(schedule, str):
                try:
                    schedule = json.loads(schedule)
                except ValueError:
                    schedule = {}
            chosen = {
                "miss": False,
                "side": side,
                "condition": condition,
                "yes_token": tokens[0],
                "no_token": tokens[1],
                "fee_rate": lines._fee_rate(market),
                "taker_only": bool(schedule.get("takerOnly")) if market.get("feesEnabled") else False,
            }
            break
        # A night when every slug 404s is not cached. A real page with no
        # -1.5 is cached, so the next run does not ask again.
        if saw_event:
            cache.save_json(relative, chosen, pretty=False)
        return chosen

    for attempt in range(3):
        pending = [game for game in games if cache.load_json(f"replay/spread/{game['id']}.json") is None]
        print(f"Puck-line markets to fetch: {len(pending)} (pass {attempt + 1})", flush=True)
        if not pending:
            break
        if attempt:
            time.sleep(10 * attempt)
        with ThreadPoolExecutor(WORKERS) as pool:
            list(pool.map(one, pending))
    def fetch(pair):
        meta, job = pair
        try:
            edge_hunt._cached_pages(
                f"replay/spread-trades/{meta['condition']}.json",
                f"https://data-api.polymarket.com/v2/trades?condition={meta['condition']}&limit=1000",
                "Polymarket",
                job["start"],
                job["end"],
                lambda row: edge_hunt._strip_poly(row, meta["yes_token"], meta["no_token"]),
            )
        except Exception as error:
            return str(error)[:160]
        return None

    for attempt in range(3):
        trade_jobs = []
        for game in games:
            meta = cache.load_json(f"replay/spread/{game['id']}.json") or {}
            job = jobs_by_id.get(game["id"])
            if not meta or meta.get("miss") or not job:
                continue
            relative = f"replay/spread-trades/{meta['condition']}.json"
            cached = cache.load_json(relative) or {}
            if cached.get("complete") and cached.get("start") == job["start"] and cached.get("end") == job["end"]:
                continue
            trade_jobs.append((meta, job))
        print(f"Puck-line tapes to fetch: {len(trade_jobs)} (pass {attempt + 1})", flush=True)
        if not trade_jobs:
            return
        if attempt:
            time.sleep(10 * attempt)
        with ThreadPoolExecutor(WORKERS) as pool:
            futures = [pool.submit(fetch, pair) for pair in trade_jobs]
            done = 0
            for future in as_completed(futures):
                done += 1
                if done % 100 == 0 or done == len(trade_jobs):
                    print(f"  puck tapes {done}/{len(trade_jobs)}", flush=True)


def fold_probabilities(games) -> dict:
    """Win probabilities as of each morning. A game is not in its own fit."""
    import numpy as np

    payload = paper_periods.prior()
    rows = []
    for row in payload["rows"]:
        copied = dict(row)
        copied["gsax"] = copied.get("gsax_expected", copied.get("gsax", 0.0))
        rows.append(copied)
    have = {int(row["game_id"]) for row in rows}
    memory = paper_periods.load_memory(payload["memory"])
    team_model = np.asarray(payload["coefficients"]["unblocked"], dtype=float)
    net_model = np.asarray(payload["coefficients"]["on_net"], dtype=float)
    later = [
        game for game in games
        if game["date"] > payload["through"] and int(game["id"]) not in have
    ]
    later.sort(key=lambda game: (game["date"], game["id"]))
    index = 0
    while index < len(later):
        date = later[index]["date"]
        day = []
        while index < len(later) and later[index]["date"] == date:
            day.append(later[index])
            index += 1
        snapped = []
        for game in day:
            feature = {
                "id": game["id"],
                "date": game["date"],
                "start": game.get("start") or "",
                "season": game["season"],
                "home_abbrev": game["home_abbrev"],
                "away_abbrev": game["away_abbrev"],
                "home_name": game["home_name"],
                "away_name": game["away_name"],
                "home_score": int(game["home_score"]),
                "away_score": int(game["away_score"]),
            }
            if feature["home_score"] == feature["away_score"]:
                snapped.append(None)
                continue
            snapped.append(paper_periods._slim(memory.snapshot(feature)))
        for game, row in zip(day, snapped):
            if row is None:
                continue
            pbp = cache.load_json(f"nhl/pbp/{game['id']}.json")
            if not pbp:
                continue
            shell = {
                "id": game["id"],
                "date": game["date"],
                "home_id": game["home_id"],
                "away_id": game["away_id"],
                "home_abbrev": game["home_abbrev"],
                "away_abbrev": game["away_abbrev"],
                "home_score": int(game["home_score"]),
                "away_score": int(game["away_score"]),
            }
            parsed, shots = prepare.parse_play_by_play(pbp, shell)
            for shot in shots:
                shot["xg"] = xg.predict_shot(team_model, shot)
                shot["net_xg"] = xg.predict_shot(net_model, shot) if shot.get("on_net") else 0.0
            shell.update(parsed)
            prepare._aggregate(shell, shots)
            memory.apply(shell)
            row = dict(row)
            row["home_win"] = 1 if shell["home_score"] > shell["away_score"] else 0
            row["gsax"] = row.get("gsax_expected", 0.0)
            rows.append(row)
    rows.sort(key=lambda row: (row["date"], row["game_id"]))
    scoring = []
    for row in rows:
        copied = dict(row)
        copied["gsax"] = copied.get("gsax", copied.get("gsax_expected", 0.0))
        copied["scored"] = True
        scoring.append(copied)
    found = {}
    for key, value in __import__("model").walk_forward(scoring, paper_periods.INCLUDE).items():
        found[int(key)] = float(value)
    return found


def study() -> dict:
    self_check()
    import fetch

    fetch.MIN_GAP = 0.15
    print("Honest replay", flush=True)
    delays = load_delays()
    summary = delay_summary(delays)
    print(f"Delays {summary['n']}, median {summary['median']}s", flush=True)
    games = refresh_games()
    by_game = {game["id"]: game for game in games}
    latest = max((game["date"] for game in games), default=None)
    boards = edge_hunt._scoreboards(games)
    jobs, coverage = edge_hunt._match_jobs(games, boards)
    for _pass in range(2):
        if len(jobs) >= 0.9 * max(len(games), 1):
            break
        print(f"Rematching. Have {len(jobs)} of {len(games)}.", flush=True)
        time.sleep(20)
        jobs, coverage = edge_hunt._match_jobs(games, boards)
    for job in jobs:
        game = by_game.get(job["game_id"])
        if not game:
            continue
        job["away_name"] = game["away_name"]
        job["home_name"] = game["home_name"]
    print(f"Matched {len(jobs)} games. Latest finished date {latest}.", flush=True)
    failures = download_tapes(jobs)
    if failures:
        print(f"  tape failures {len(failures)}", flush=True)
    print("Period markets", flush=True)
    from concurrent.futures import ThreadPoolExecutor
    periods = {}
    pending_games = list(games)
    for attempt in range(3):
        if attempt:
            pending_games = [game for game in games if not periods.get(game["id"], {}).get("complete", False)]
            print(f"Period markets still open: {len(pending_games)} (pass {attempt + 1})", flush=True)
            if not pending_games:
                break
            time.sleep(10 * attempt)
        def one_period(game):
            try:
                return game["id"], period_books(game)
            except Exception as error:
                print(f"  period book {game['id']} failed: {error}", flush=True)
                return game["id"], {"winner": {}, "total": {}, "complete": False}

        with ThreadPoolExecutor(WORKERS) as pool:
            found = list(pool.map(one_period, pending_games))
        for game_id, table in found:
            periods[game_id] = table
    tickers = []
    for table in periods.values():
        for sides in (table.get("winner") or {}).values():
            for market in (sides or {}).values():
                if isinstance(market, dict) and market.get("ticker"):
                    tickers.append(market["ticker"])
        for market in (table.get("total") or {}).values():
            if isinstance(market, dict) and market.get("ticker"):
                tickers.append(market["ticker"])
    ensure_trades(tickers)
    download_spreads(games, {job["game_id"]: job for job in jobs})
    fees = fee_table()
    try:
        spread_fee = fees.get("KXNHLSPREAD", ("quadratic", 1.0))
        multiplier = spread_fee[1] if str(spread_fee[0] or "").startswith("quadratic") else 0.0
    except Exception:
        multiplier = 1.0
    print("Walk-forward priors", flush=True)
    probabilities = fold_probabilities(games)
    books = new_books()
    tapes = {}
    errors = []
    scored = []
    game_seasons = {}
    for index, job in enumerate(jobs):
        game_seasons[job["date"]] = edge_hunt.season_name(job["season"])
        try:
            prepared = prepare_game(job, periods.get(job["game_id"]) or {})
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as error:
            errors.append(f"{job['game_id']} {type(error).__name__}: {error}")
            continue
        if prepared is None:
            continue
        prepared["spread"] = prepared.get("puck_line")
        prepared["puck"] = int(job["start"]) + 6 * 3600
        prepared["prior"] = probabilities.get(int(job["game_id"]))
        prepared["periods"] = prepared.get("periods") or {}
        try:
            score_game(prepared, books, delays, fees, tapes, multiplier)
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as error:
            errors.append(f"{job['game_id']} {type(error).__name__}: {error}")
            continue
        scored.append(prepared["season"])
        if (index + 1) % 100 == 0 or index + 1 == len(jobs):
            print(f"  scored {index + 1}/{len(jobs)}", flush=True)
    attach_seasons(books, game_seasons)
    scored_2025 = sum(1 for season in scored if season == "2025/26")
    scored_2026 = sum(1 for season in scored if season == "2026/27")
    scheduled_2025 = sum(1 for game in games if game["season"] == 20252026)
    scheduled_2026 = sum(1 for game in games if game["season"] == 20262027)
    complete = True
    if scheduled_2025 and scored_2025 < 0.8 * scheduled_2025:
        complete = False
    if scheduled_2026 and scored_2026 < 0.8 * scheduled_2026:
        complete = False
    meta = {
        "delays": summary,
        "scheduled": len(games),
        "matched": len(jobs),
        "scored": len(scored),
        "scored_2025": scored_2025,
        "scored_2026": scored_2026,
        "latest": latest,
        "coverage": coverage,
        "complete": complete,
        "errors": errors[:8],
        "tape_failures": len(failures),
        "seed": DELAY_SEED,
    }
    report = build_report(books, meta)
    if not complete:
        for row in report["rows"]:
            for key in ("season_2025", "season_2026", "combined", "oos"):
                row[key]["verdict"] = "incomplete run"
    write_outputs(report)
    print(f"Wrote {OUT_MD}", flush=True)
    print(f"Games scored {len(scored)} of {len(games)}. Complete={complete}.", flush=True)
    return report


if __name__ == "__main__":
    study()
