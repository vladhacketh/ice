"""Paper period winner and period total beside the goal alert. No real orders.

Frozen on 3 December 2026, before that night's first game. These rows do
not change the goal alert, the resting bid, the price jump, or the
puck-line fade.

After a regulation goal the watcher has just seen, bid the Poisson price
minus 8 cents for 60 seconds. The Poisson rates are the usual-goalie
walk-forward win probability, split the way the wave 2 study split it.
Only trades after we see the goal can fill the bid. The fill price is
our bid once $50 has printed at or below it. 2026-12-14: fills at our
bid, owner-approved. A live book with an empty side, or a best ask at
2 cents or below or at 98 cents or above, is not a fill. A live book
more than 10 cents from the bid is not a fill. One bet per game per
strategy, the earliest fill.

A period total is not a bet once that period already has 2 goals. The
over is already won and the under is already lost. A period winner is
not a bet with under a minute left, because the period would end while
the bid was still up. Another regulation goal within 60 seconds cancels
the bid.

The fee is the Kalshi maker fee. These series charge takers only, so the
fee is zero. A series that starts charging makers pays the published fee.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import json
from collections import defaultdict, deque
from pathlib import Path

import evaluate
import features
import kalshi
import lines
import live
import model
import paper_edges
import strategies

BID_GAP = 0.08
REST_SECONDS = 60
STAKE = 50.0
MIN_LEFT = 1.0
GOAL_GAP = 60
REG_GOALS = 7707
REG_GAMES = 1312
PERIOD_GOALS = (2274, 2623, 2810)
WINNER = "period winner"
TOTAL = "period total"
SEED = {"period winner": 8310, "period total": 8311}
PRIOR_PATH = Path(__file__).resolve().parent / "period_prior.json"
INCLUDE = {"elo", "xg", "special", "goalie", "home", "rest"}

PERIOD_RULES = (
    "Paper only. Period winner and period total after a goal we see arrive. "
    "Frozen on 3 December 2026. The rules are in the README. "
    "Bid the Poisson model minus 8 cents for 60 seconds. "
    "Fill on later trades at or below the bid once $50 prints there. "
    "The recorded price is our bid. 2026-12-14: fills at our bid, owner-approved. "
    "A live book with an empty side, or a best ask at 2 cents or below or at "
    "98 cents or above, is not a fill. A live book more than 10 cents from "
    "the bid is not a fill. "
    "Skip a total once the period already has 2 goals. "
    "One bet per game per strategy. The goal alert's own rows are separate."
)

_PRIOR = None


def iso(stamp):
    return paper_edges.iso(stamp)


def prior() -> dict:
    global _PRIOR
    if _PRIOR is None:
        _PRIOR = json.loads(PRIOR_PATH.read_text(encoding="utf-8"))
    return _PRIOR


def load_memory(payload: dict) -> features.Memory:
    """The morning of 3 December 2026, or that state plus games folded since."""
    import constants

    memory = features.Memory()
    memory.elo = defaultdict(lambda: constants.ELO_START, {key: float(value) for key, value in payload["elo"].items()})
    memory.last_date = dict(payload["last_date"])
    memory.xg_for = defaultdict(float, {key: float(value) for key, value in payload["xg_for"].items()})
    memory.xg_against = defaultdict(float, {key: float(value) for key, value in payload["xg_against"].items()})
    memory.window = defaultdict(lambda: deque(maxlen=constants.XG_WINDOW))
    for key, pairs in payload["window"].items():
        memory.window[key] = deque((tuple(pair) for pair in pairs), maxlen=constants.XG_WINDOW)
    memory.prior_share = {key: float(value) for key, value in payload["prior_share"].items()}
    for name in (
        "pp_goals", "pp_opps", "pk_goals_against", "pk_opps", "penalties",
        "games_played", "goalie_xg", "goalie_goals", "goalie_shots",
    ):
        setattr(memory, name, defaultdict(float, {key: float(value) for key, value in payload[name].items()}))
    memory.recent_starters = defaultdict(lambda: deque(maxlen=constants.GOALIE_USAGE_GAMES))
    for key, values in payload["recent_starters"].items():
        memory.recent_starters[key] = deque(values, maxlen=constants.GOALIE_USAGE_GAMES)
    memory.last_starter = dict(payload["last_starter"])
    memory.streak = defaultdict(int, {key: int(value) for key, value in payload["streak"].items()})
    memory.last_margin = {key: value for key, value in payload["last_margin"].items()}
    memory.league_pp = float(payload["league_pp"])
    memory.league_pen_per_game = float(payload["league_pen_per_game"])
    memory.rolled = bool(payload["rolled"])
    return memory


def _game_win(lam_home: float, lam_away: float) -> float:
    home = away = tie = 0.0
    for scored, p_scored in enumerate(lines._pmf(lam_home)):
        for allowed, p_allowed in enumerate(lines._pmf(lam_away)):
            weight = p_scored * p_allowed
            if scored > allowed:
                home += weight
            elif scored < allowed:
                away += weight
            else:
                tie += weight
    return home + 0.5 * tie


def split_rates(home_win: float) -> tuple[float, float]:
    """Home and away regulation rates that match the win probability."""
    total = REG_GOALS / REG_GAMES
    low = 0.02
    high = 0.98
    for _step in range(48):
        share = (low + high) / 2.0
        if _game_win(share * total, (1.0 - share) * total) < home_win:
            low = share
        else:
            high = share
    share = (low + high) / 2.0
    return share * total, (1.0 - share) * total


def period_state(lam_home: float, lam_away: float, period: int, elapsed: int, home_goals: int, away_goals: int):
    """Home, away, tie, and over 1.5 for the rest of this period."""
    left = max(0.0, 20.0 - elapsed / 60.0)
    share = PERIOD_GOALS[period - 1] / REG_GOALS
    rem_home = lam_home * share * (left / 20.0)
    rem_away = lam_away * share * (left / 20.0)
    home = away = tie = over = 0.0
    left_pmf = live.poisson_pmf(rem_home, cap=12)
    right_pmf = live.poisson_pmf(rem_away, cap=12)
    for scored, p_scored in enumerate(left_pmf):
        for allowed, p_allowed in enumerate(right_pmf):
            weight = p_scored * p_allowed
            if home_goals + scored > away_goals + allowed:
                home += weight
            elif home_goals + scored < away_goals + allowed:
                away += weight
            else:
                tie += weight
            if home_goals + away_goals + scored + allowed >= 2:
                over += weight
    return home, away, tie, over


def maker_fee(price: float, fee_type: str, multiplier: float) -> float:
    """Fee on a $1 resting bid. Zero unless the series charges makers."""
    if fee_type != "quadratic_with_maker_fees":
        return 0.0
    return kalshi.taker_fee_on_stake(price, multiplier)


def stamp_for(date: str, away: str, home: str) -> str:
    year, month, day = date.split("-")
    text = f"{year[2:]}{kalshi.MONTHS[int(month) - 1]}{int(day):02d}"
    return f"{text}{kalshi.team_code(away)}{kalshi.team_code(home)}"


def _floor_of(market: dict):
    for key in ("floor_strike", "floor"):
        value = market.get(key)
        if value is None:
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return None


def _event_markets(event_ticker: str) -> list:
    for path in (
        f"/markets?event_ticker={event_ticker}&limit=200",
        f"/historical/markets?event_ticker={event_ticker}&limit=200",
    ):
        payload = kalshi._get(kalshi.BASE + path) or {}
        markets = payload.get("markets") or []
        if markets:
            return markets
    return []


def lookup_markets(date: str, away: str, home: str) -> dict:
    """Period-winner tickers and the 1.5 total, found by the strike."""
    stamp = stamp_for(date, away, home)
    away_code = kalshi.team_code(away)
    home_code = kalshi.team_code(home)
    table = {"winner": {}, "total": {}, "complete": True}
    for period, series in ((1, "KXNHL1P"), (2, "KXNHL2P"), (3, "KXNHL3P")):
        try:
            markets = _event_markets(f"{series}-{stamp}")
        except RuntimeError:
            table["complete"] = False
            continue
        sides = {}
        for market in markets:
            suffix = str(market.get("ticker") or "").split("-")[-1]
            if suffix == home_code:
                sides["home"] = market["ticker"]
            elif suffix == away_code:
                sides["away"] = market["ticker"]
            elif suffix == "TIE":
                sides["tie"] = market["ticker"]
        table["winner"][str(period)] = sides
    for period, series in ((1, "KXNHL1PTOTAL"), (2, "KXNHL2PTOTAL"), (3, "KXNHL3PTOTAL")):
        try:
            markets = _event_markets(f"{series}-{stamp}")
        except RuntimeError:
            table["complete"] = False
            continue
        ticker = None
        for market in markets:
            floor = _floor_of(market)
            if floor is not None and abs(floor - 1.5) < 0.01:
                ticker = market.get("ticker")
                break
        table["total"][str(period)] = ticker
    return table


def _strip_trade(row: dict):
    stamp = paper_edges.unix_of(row.get("created_time"))
    if stamp is None:
        return None
    try:
        yes = float(row.get("yes_price_dollars"))
        count = float(row.get("count_fp"))
    except (TypeError, ValueError):
        return None
    no = 1.0 - yes
    if row.get("no_price_dollars") not in (None, ""):
        try:
            no = float(row["no_price_dollars"])
        except (TypeError, ValueError):
            no = 1.0 - yes
    if count <= 0:
        return None
    return {"t": stamp, "yes": yes, "no": no, "s": count}


def fetch_trades(ticker: str, start: int, end: int):
    """Trades in the window. None when the request fails."""
    import alert

    urls = (
        f"{kalshi.BASE}/markets/trades?ticker={ticker}&limit=1000",
        f"{kalshi.BASE}/historical/trades?ticker={ticker}&limit=1000",
    )
    last = None
    for url in urls:
        try:
            trades, complete = alert._trades(url, "Kalshi", start, end, _strip_trade)
        except RuntimeError:
            continue
        last = (trades, complete)
        if trades:
            return trades, complete
    if last is None:
        return None
    return last


def prints_for(trades: list, ticker: str) -> list:
    rows = []
    for trade in trades or []:
        rows.append({"t": trade["t"], "token": ticker + ":yes", "p": trade["yes"], "s": trade["s"]})
        rows.append({"t": trade["t"], "token": ticker + ":no", "p": trade["no"], "s": trade["s"]})
    return rows


def _in_band(price: float) -> bool:
    return live.PRICE_FLOOR <= price <= 1.0 - live.PRICE_FLOOR


# BUF@OTT period 1 under on 14 Dec 2026. The bid was 0.2304. The live
# book was an empty bid and a 1 cent ask, and the paper row was scored
# as a fill at that stale bid.
STALE_FILL_ID = "2026020531:period total:144"


def decide(prints, sides: list, start: int, window: int | None = None, book=None):
    """The earliest side that gets $50 at or below its bid, or why none did.

    `sides` is the contracts we actually post. Each has token, bid, fair,
    rank, side, label, and ticker. A print on `start` counts.
    `window` cuts the bid at the horn. The default is the full minute.
    """
    span = REST_SECONDS if window is None else int(window)
    if not sides:
        return {"filled": False, "reason": "outside 5 to 95 cents"}
    if span <= 0:
        return {"filled": False, "reason": "late"}
    best = None
    for side in sides:
        filled = paper_edges.vwap_through(prints, side["token"], start, span, side["bid"], STAKE)
        if filled is None:
            continue
        rank = (filled["t"], side["rank"])
        if best is None or rank < best[0]:
            best = (rank, side, filled)
    shown = max(sides, key=lambda side: side["fair"])
    if best is None:
        return {
            "filled": False,
            "reason": "less than $50 traded at our price",
            "our_price": round(shown["bid"], 4),
            "fair": round(shown["fair"], 4),
            "side": shown["side"],
            "label": shown["label"],
            "ticker": shown["ticker"],
        }
    _rank, side, filled = best
    price = filled["price"]
    if not _in_band(price):
        return {
            "filled": False,
            "reason": "outside 5 to 95 cents",
            "our_price": round(side["bid"], 4),
            "fair": round(side["fair"], 4),
            "side": side["side"],
            "label": side["label"],
            "ticker": side["ticker"],
        }
    result = {
        "filled": True,
        "reason": None,
        "our_price": round(side["bid"], 4),
        "price": round(price, 4),
        "fair": round(side["fair"], 4),
        "side": side["side"],
        "label": side["label"],
        "ticker": side["ticker"],
        "fill_at": filled["t"],
        "fill_model": "bid",
    }
    if book is not None:
        return apply_book(result, book)
    return result


def apply_book(outcome: dict, book) -> dict:
    """Drop a fill the live book will not stand behind."""
    if not outcome.get("filled"):
        return outcome
    import bot.shadow as shadow

    reason = shadow.paper_block(book, outcome.get("our_price"))
    if not reason:
        return outcome
    return {
        "filled": False,
        "reason": reason,
        "our_price": outcome.get("our_price"),
        "fair": outcome.get("fair"),
        "side": outcome.get("side"),
        "label": outcome.get("label"),
        "ticker": outcome.get("ticker"),
    }


def _guard_live(outcome: dict, check_book: bool) -> dict:
    """Read the public book once, when the watcher is scoring a live fill."""
    if not check_book or not outcome.get("filled") or not outcome.get("ticker"):
        return outcome
    import bot.shadow as shadow

    price = outcome.get("our_price")
    try:
        limit = float(price) if price is not None else 0.5
    except (TypeError, ValueError):
        limit = 0.5
    book = shadow.quote({
        "venue": "kalshi",
        "market_id": str(outcome["ticker"]),
        "side": outcome.get("side") or "yes",
        "limit_price": limit,
    })
    return apply_book(outcome, book)


def correct_stale_fill(log: dict) -> bool:
    """Unmark the one 14 Dec under that filled at 0.2304 against a 1 cent book.

    Other rows stay as they were. The model bid and the later 1 cent
    print stay on the row so the price is still visible.
    """
    changed = False
    for row in log.get("edges") or []:
        if row.get("id") != STALE_FILL_ID or not row.get("filled"):
            continue
        row["filled"] = False
        row["bet"] = False
        row["status"] = "no-fill"
        row["reason"] = "decided market"
        row["price"] = None
        row["won"] = None
        row["profit"] = None
        row["fill_at"] = None
        row.pop("fill_model", None)
        changed = True
    if changed:
        tally(log)
    return changed


def _blank(reason, **extra):
    return {"filled": False, "reason": reason, **extra}


def winner_sides(probs, tickers: dict) -> list:
    """Yes and no on home, away, and tie. Rank is home, away, tie, yes then no."""
    order = (("home", probs[0]), ("away", probs[1]), ("tie", probs[2]))
    sides = []
    for index, (label, fair) in enumerate(order):
        ticker = (tickers or {}).get(label)
        if not ticker or fair is None:
            continue
        bid = fair - BID_GAP
        if _in_band(bid):
            sides.append({
                "token": ticker + ":yes", "bid": bid, "fair": fair, "rank": index * 2,
                "side": "yes", "label": label, "ticker": ticker,
            })
        no_fair = 1.0 - fair
        no_bid = no_fair - BID_GAP
        if _in_band(no_bid):
            sides.append({
                "token": ticker + ":no", "bid": no_bid, "fair": no_fair, "rank": index * 2 + 1,
                "side": "no", "label": label, "ticker": ticker,
            })
    return sides


def total_sides(over: float, ticker: str) -> list:
    if not ticker or over is None:
        return []
    sides = []
    bid = over - BID_GAP
    if _in_band(bid):
        sides.append({
            "token": ticker + ":yes", "bid": bid, "fair": over, "rank": 0,
            "side": "yes", "label": "over", "ticker": ticker,
        })
    under = 1.0 - over
    under_bid = under - BID_GAP
    if _in_band(under_bid):
        sides.append({
            "token": ticker + ":no", "bid": under_bid, "fair": under, "rank": 1,
            "side": "no", "label": "under", "ticker": ticker,
        })
    return sides


def period_score(pbp: dict, event_id):
    """Goals in this period after this goal. The play's score includes the goal."""
    running_home = 0
    running_away = 0
    starts = {}
    target = str(event_id)
    for play in (pbp or {}).get("plays") or []:
        desc = play.get("periodDescriptor") or {}
        number = desc.get("number")
        period_type = desc.get("periodType") or ""
        if period_type == "REG" and number in (1, 2, 3) and number not in starts:
            starts[number] = (running_home, running_away)
        if play.get("typeDescKey") != "goal" or period_type != "REG":
            continue
        details = play.get("details") or {}
        if details.get("homeScore") is None or details.get("awayScore") is None:
            continue
        running_home = int(details["homeScore"])
        running_away = int(details["awayScore"])
        if str(play.get("eventId")) != target:
            continue
        start = starts.get(number)
        if start is None:
            return None
        return number, running_home - start[0], running_away - start[1]
    return None


def final_counts(pbp: dict, home_id, away_id) -> dict:
    counts = {1: [0, 0], 2: [0, 0], 3: [0, 0]}
    for play in (pbp or {}).get("plays") or []:
        desc = play.get("periodDescriptor") or {}
        if (desc.get("periodType") or "") != "REG" or play.get("typeDescKey") != "goal":
            continue
        number = desc.get("number")
        if number not in counts:
            continue
        owner = (play.get("details") or {}).get("eventOwnerTeamId")
        if owner == home_id:
            counts[number][0] += 1
        elif owner == away_id:
            counts[number][1] += 1
    return counts


def _anchor(goal: dict):
    if goal.get("goal_time") is not None:
        return int(goal["goal_time"])
    if goal.get("detect_time") is not None:
        return int(goal["detect_time"])
    return None


def _cancelled(goal: dict, others: list, pbp=None) -> bool:
    moment = _anchor(goal)
    if moment is None:
        return False
    for other in others:
        if other is goal:
            continue
        if str(other.get("event_id")) == str(goal.get("event_id")):
            continue
        if other.get("status") in ("retracted", "void"):
            continue
        other_moment = _anchor(other)
        if other_moment is None:
            continue
        if 0 < other_moment - moment <= GOAL_GAP:
            if pbp is not None and not paper_edges._feed_goal(pbp, other.get("event_id")):
                continue
            return True
    return False


def _row(strategy, game, goal, outcome, bet: bool, fee_type: str, multiplier: float) -> dict:
    filled = bool(outcome.get("filled"))
    price = outcome.get("price")
    fee = 0.0
    if filled and price is not None:
        fee = round(maker_fee(price, fee_type, multiplier), 4)
    detect = goal.get("detect_time")
    row = {
        "id": f"{game['id']}:{strategy}:{goal.get('event_id')}",
        "strategy": strategy,
        "game_id": game["id"],
        "away": game["awayTeam"]["abbrev"],
        "home": game["homeTeam"]["abbrev"],
        "date": game.get("gameDate"),
        "event_at": iso(_anchor(goal)),
        "detect_at": iso(detect),
        "action_at": iso(detect),
        "fill_at": iso(outcome.get("fill_at")),
        "side": outcome.get("side"),
        "label": outcome.get("label"),
        "period": goal.get("period"),
        "ticker": outcome.get("ticker"),
        "our_price": outcome.get("our_price"),
        "price": price,
        "fair": outcome.get("fair"),
        "filled": filled,
        "reason": outcome.get("reason"),
        "bet": bool(bet and filled),
        "fee": fee,
        "stake": STAKE,
        "status": "open" if filled else "no-fill",
        "won": None,
        "profit": None,
        "venue": "kalshi",
        "period_home": None,
        "period_away": None,
    }
    if filled:
        row["fill_model"] = "bid"
    return row


def _feature_game(game: dict, home_score: int, away_score: int) -> dict:
    return {
        "id": game["id"],
        "date": game.get("gameDate") or "",
        "start": game.get("startTimeUTC") or "",
        "season": game.get("season"),
        "home_abbrev": game["homeTeam"]["abbrev"],
        "away_abbrev": game["awayTeam"]["abbrev"],
        "home_name": (game.get("homeTeam") or {}).get("commonName") or "",
        "away_name": (game.get("awayTeam") or {}).get("commonName") or "",
        "home_score": home_score,
        "away_score": away_score,
    }


def _slim(row: dict) -> dict:
    keys = (
        "game_id", "date", "home_win", "scored", "elo", "xg", "pp", "pk", "pen",
        "gsax_expected", "rest", "home", "away",
    )
    slim = {key: row[key] for key in keys}
    slim["scored"] = True
    return slim


def _scoring_rows(rows: list) -> list:
    copied = []
    for row in rows:
        row = dict(row)
        row["gsax"] = row["gsax_expected"]
        copied.append(row)
    return copied


def _probabilities(applied: list, mornings: list) -> dict:
    """Win probabilities. A same-day result is not in that day's fit."""
    base = list(prior()["rows"])
    applied_ids = {row["game_id"] for row in applied}
    by_date = defaultdict(list)
    for row in mornings:
        if row["game_id"] in applied_ids:
            continue
        by_date[row["date"]].append(row)
    if not by_date:
        return model.walk_forward(_scoring_rows(base + applied), INCLUDE)
    found = {}
    for date in sorted(by_date):
        rows = _scoring_rows(base + applied + by_date[date])
        found.update(model.walk_forward(rows, INCLUDE))
    return found


def _snapshot(memory, game: dict) -> dict:
    import alert

    home = alert._score(game.get("homeTeam"))
    away = alert._score(game.get("awayTeam"))
    if home is None or away is None or home == away:
        home, away = 0, 1
    return _slim(memory.snapshot(_feature_game(game, home, away)))


def _result_from_pbp(game: dict, pbp: dict):
    """One finished game, scored with the frozen December shot model."""
    import alert
    import prepare
    import xg

    home_score = alert._score(game.get("homeTeam"))
    away_score = alert._score(game.get("awayTeam"))
    if home_score is None or away_score is None or home_score == away_score:
        return None
    shell = {
        "id": game["id"],
        "date": game.get("gameDate"),
        "home_id": game["homeTeam"]["id"],
        "away_id": game["awayTeam"]["id"],
        "home_abbrev": game["homeTeam"]["abbrev"],
        "away_abbrev": game["awayTeam"]["abbrev"],
        "home_score": home_score,
        "away_score": away_score,
    }
    parsed, shots = prepare.parse_play_by_play(pbp, shell)
    shell.update(parsed)
    coefficients = prior()["coefficients"]
    import numpy as np
    team_model = np.asarray(coefficients["unblocked"], dtype=float)
    net_model = np.asarray(coefficients["on_net"], dtype=float)
    for shot in shots:
        shot["xg"] = xg.predict_shot(team_model, shot)
        shot["net_xg"] = xg.predict_shot(net_model, shot) if shot.get("on_net") else 0.0
    prepare._aggregate(shell, shots)
    return shell


def _fold(log: dict, games: list, memory) -> list:
    """Fold finished games after 2 December into the morning state.

    Returns the training rows added since the frozen file. A game is
    snapshotted before any game on its date is folded.
    """
    import alert
    import nhl

    applied = list(log.get("period_applied") or [])
    done = {str(item["game_id"]) for item in applied}
    mornings = log.setdefault("period_mornings", {})
    finals = []
    for game in games or []:
        if game.get("gameType") not in (None, 2):
            continue
        date = game.get("gameDate") or ""
        if date <= prior()["through"]:
            continue
        if (game.get("gameState") or "") not in alert.FINAL_STATES:
            continue
        if str(game["id"]) in done:
            continue
        finals.append(game)
    dates = {game.get("gameDate") for game in finals}
    for game in games or []:
        if game.get("gameDate") not in dates:
            continue
        key = str(game["id"])
        if key not in mornings:
            mornings[key] = _snapshot(memory, game)
    finals.sort(key=lambda game: (game.get("gameDate") or "", game.get("id") or 0))
    for game in finals:
        key = str(game["id"])
        try:
            pbp = nhl.fetch_play_by_play(game["id"])
            result = _result_from_pbp(game, pbp)
        except RuntimeError:
            continue
        if result is None or key not in mornings:
            continue
        row = dict(mornings[key])
        row["home_win"] = 1 if result["home_score"] > result["away_score"] else 0
        row["date"] = result["date"]
        memory.apply(result)
        applied.append({"game_id": game["id"], "row": row})
        done.add(key)
    log["period_applied"] = applied
    return [item["row"] for item in applied]


def _series_fee(series: str) -> tuple[str, float]:
    info = lines._series_fee(series)
    return info.get("fee_type") or "", float(info.get("fee_multiplier") or 1)


def _have(log: dict, game_id, strategy: str) -> bool:
    for row in log.get("edges") or []:
        if str(row.get("game_id")) == str(game_id) and row.get("strategy") == strategy and row.get("bet"):
            return True
    return False


def advance(log: dict, games: list, now: float) -> None:
    """One pass. Writes period rows onto edges. Does not touch the goal alert."""
    import alert
    import nhl

    correct_stale_fill(log)
    log.setdefault("edges", [])
    log.setdefault("period_decided", {})
    log["period_rules"] = PERIOD_RULES
    log.pop("period_error", None)
    try:
        memory = load_memory(prior()["memory"])
        applied_rows = _fold(log, games, memory)
    except Exception as error:
        log["period_error"] = f"model: {error}"[:300]
        return

    mornings = []
    joined = log.get("joined") or {}
    goals_by_game = defaultdict(list)
    for goal in log.get("goals") or []:
        if goal.get("skip") == alert.RESTART_SKIP:
            continue
        # A retracted goal stays in this list so the pass can mark it
        # handled and move on. Dropping it here is what left the next
        # goal unvisited only when the old code waited instead.
        if not alert.withheld(goal):
            if not alert.regulation(goal):
                continue
            if goal.get("home_score") is None or goal.get("away_score") is None:
                continue
        goals_by_game[str(goal.get("game_id"))].append(goal)

    slate = []
    for game in games or []:
        key = str(game.get("id"))
        if key not in joined or key not in goals_by_game:
            continue
        if game.get("gameType") not in (None, 2):
            continue
        slate.append(game)
        saved = (log.get("period_mornings") or {}).get(key)
        if saved is None:
            saved = _snapshot(memory, game)
            log.setdefault("period_mornings", {})[key] = saved
        mornings.append(saved)

    if not slate:
        return
    try:
        probabilities = _probabilities(applied_rows, mornings)
    except Exception as error:
        log["period_error"] = f"model: {error}"[:300]
        return

    tapes = {}
    books = log.setdefault("period_markets", {})
    for game in slate:
        key = str(game["id"])
        try:
            _one(log, game, goals_by_game[key], probabilities.get(game["id"]), now, books, tapes)
        except Exception as error:
            log["period_error"] = f"{key}: {error}"[:300]


def _pbp(game_id, tapes: dict):
    import nhl

    if game_id not in tapes:
        tapes[game_id] = nhl.fetch_play_by_play(game_id)
    return tapes[game_id]


def _one(log, game, goals, probability, now, books, tapes) -> None:
    import alert

    key = str(game["id"])
    decided = log["period_decided"].setdefault(key, {"winner": [], "total": []})
    goals = sorted(goals, key=lambda goal: (goal.get("detect_time") or 0, str(goal.get("event_id"))))
    table = books.get(key)
    if not table or not table.get("complete"):
        try:
            table = lookup_markets(game.get("gameDate") or "", game["awayTeam"]["abbrev"], game["homeTeam"]["abbrev"])
        except RuntimeError:
            table = table or {"winner": {}, "total": {}, "complete": False}
        if table.get("complete"):
            books[key] = table
    if probability is None:
        lam = None
    else:
        lam = split_rates(float(probability))
    fee_cache = {}

    for goal in goals:
        event = str(goal.get("event_id"))
        if event in decided["winner"] and event in decided["total"]:
            continue
        # Missing from a live sheet used to break the loop, so every
        # later goal in the game waited. A retracted goal is handled
        # with no row: period winner and period total are stopped.
        if alert.withheld(goal):
            _finish_missing(log, game, goal, decided, "goal retracted")
            continue
        detect = goal.get("detect_time")
        if detect is None:
            continue
        detect = int(detect)
        if now < detect + REST_SECONDS:
            break
        if event not in decided["winner"] or event not in decided["total"]:
            try:
                pbp = _pbp(game["id"], tapes)
            except RuntimeError:
                break
            scored = period_score(pbp, goal.get("event_id"))
            if scored is None:
                if (game.get("gameState") or "") in alert.FINAL_STATES:
                    _finish_missing(log, game, goal, decided, "goal not on the play-by-play")
                    continue
                break
            if not _finish_goal(log, game, goal, scored, lam, table, decided, detect, pbp, check_book=True):
                break
    return


def _finish_missing(log, game, goal, decided, reason) -> None:
    event = str(goal.get("event_id"))
    for strategy, bucket in ((WINNER, "winner"), (TOTAL, "total")):
        if event in decided[bucket]:
            continue
        import stopped
        if stopped.opens(strategy):
            log["edges"].append(_row(strategy, game, goal, _blank(reason), False, "", 1.0))
        decided[bucket].append(event)


def _finish_goal(log, game, goal, scored, lam, table, decided, detect, pbp=None, check_book=False) -> bool:
    """Write the rows. False means try this goal again on the next pass."""
    import alert

    event = str(goal.get("event_id"))
    period, home_goals, away_goals = scored
    elapsed = live.elapsed_seconds(goal.get("clock") or "")
    left = None if elapsed is None else 20.0 - elapsed / 60.0
    others = [
        item for item in (log.get("goals") or [])
        if str(item.get("game_id")) == str(game["id"]) and alert.regulation(item)
    ]
    cancelled = _cancelled(goal, others, pbp)
    final = (game.get("gameState") or "") in alert.FINAL_STATES
    if lam is None or period not in (1, 2, 3) or left is None:
        state = None
    else:
        state = period_state(lam[0], lam[1], period, elapsed, home_goals, away_goals)
    complete = bool(table.get("complete"))

    if event not in decided["winner"]:
        outcome = _winner_outcome(
            state, left, cancelled, (table.get("winner") or {}).get(str(period)) or {}, detect, complete,
            check_book=check_book,
        )
        if _defer(outcome, final):
            return False
        _write(log, game, goal, WINNER, outcome, decided, "winner")
    if event not in decided["total"]:
        outcome = _total_outcome(
            state, left, cancelled, home_goals + away_goals,
            (table.get("total") or {}).get(str(period)), detect, complete,
            check_book=check_book,
        )
        if _defer(outcome, final):
            return False
        _write(log, game, goal, TOTAL, outcome, decided, "total")
    return True


def _defer(outcome, final: bool) -> bool:
    if final:
        return False
    return outcome.get("reason") in ("trade list incomplete", "markets not loaded")


def alert_regulation(goal: dict) -> bool:
    import alert
    return alert.regulation(goal)


def _winner_outcome(state, left, cancelled, tickers, detect, complete=True, check_book=False):
    if cancelled:
        return _blank("another goal within 60 seconds")
    if left is None:
        return _blank("no clock")
    if left < MIN_LEFT:
        return _blank("under 1 minute left")
    if state is None:
        return _blank("no model")
    if not tickers:
        return _blank("markets not loaded" if not complete else "no market")
    sides = winner_sides(state, tickers)
    if not sides:
        return _blank("outside 5 to 95 cents")
    trades, ready = _load_sides(sides, detect)
    if trades is None or not ready:
        return _blank("trade list incomplete")
    return _guard_live(decide(trades, sides, detect), check_book)


def _total_outcome(state, left, cancelled, already, ticker, detect, complete=True, check_book=False):
    if already >= 2:
        return _blank("already decided")
    if cancelled:
        return _blank("another goal within 60 seconds")
    if left is None:
        return _blank("no clock")
    if left < MIN_LEFT:
        return _blank("under 1 minute left")
    if state is None:
        return _blank("no model")
    if not ticker:
        return _blank("markets not loaded" if not complete else "no market")
    sides = total_sides(state[3], ticker)
    if not sides:
        return _blank("outside 5 to 95 cents")
    trades, ready = _load_sides(sides, detect)
    if trades is None or not ready:
        return _blank("trade list incomplete")
    return _guard_live(decide(trades, sides, detect), check_book)


def _load_sides(sides: list, detect: int):
    prints = []
    seen = set()
    ready = True
    for side in sides:
        ticker = side["ticker"]
        if ticker in seen:
            continue
        seen.add(ticker)
        loaded = fetch_trades(ticker, detect, detect + REST_SECONDS)
        if loaded is None:
            return None, False
        trades, complete = loaded
        ready = ready and complete
        prints.extend(prints_for(trades, ticker))
    return prints, ready


def _write(log, game, goal, strategy, outcome, decided, bucket) -> None:
    import stopped
    if not stopped.opens(strategy):
        decided[bucket].append(str(goal.get("event_id")))
        return
    series = "KXNHL1P" if strategy == WINNER else "KXNHL1PTOTAL"
    if outcome.get("ticker"):
        series = str(outcome["ticker"]).split("-")[0]
    if series not in log.setdefault("period_fees", {}):
        try:
            log["period_fees"][series] = list(_series_fee(series))
        except RuntimeError:
            log["period_fees"][series] = ["quadratic", 1.0]
    fee_type, multiplier = log["period_fees"][series]
    bet = not _have(log, game["id"], strategy)
    row = _row(strategy, game, goal, outcome, bet, fee_type, multiplier)
    if goal.get("goal_time") is None and goal.get("detect_time") is not None:
        row["clock_source"] = "detect_time"
        row["goal_time_source"] = "detect_time"
    log["edges"].append(row)
    decided[bucket].append(str(goal.get("event_id")))


def _won(row: dict, home_goals: int, away_goals: int):
    label = row.get("label")
    side = row.get("side")
    if label == "over":
        return home_goals + away_goals >= 2
    if label == "under":
        return home_goals + away_goals < 2
    if label == "home":
        yes = home_goals > away_goals
    elif label == "away":
        yes = away_goals > home_goals
    elif label == "tie":
        yes = home_goals == away_goals
    else:
        return None
    return yes if side == "yes" else (not yes)


def settle(log: dict, games: list) -> int:
    """Grade period rows from that period's goals. No-fills stay no-fills."""
    import alert
    import nhl

    correct_stale_fill(log)
    by_id = {}
    for game in games or []:
        by_id[game.get("id")] = game
        by_id[str(game.get("id"))] = game
    graded = 0
    books = {}
    for row in log.get("edges") or []:
        if row.get("strategy") not in (WINNER, TOTAL) or row.get("status") != "open":
            continue
        game = by_id.get(row.get("game_id"))
        if not game or (game.get("gameState") or "") not in alert.FINAL_STATES:
            continue
        if not row.get("filled") or row.get("price") is None:
            continue
        game_id = game["id"]
        if game_id not in books:
            try:
                books[game_id] = final_counts(
                    nhl.fetch_play_by_play(game_id), game["homeTeam"]["id"], game["awayTeam"]["id"],
                )
            except RuntimeError:
                continue
        period = row.get("period")
        if period not in books[game_id]:
            continue
        home_goals, away_goals = books[game_id][period]
        won = _won(row, home_goals, away_goals)
        if won is None:
            continue
        row["won"] = bool(won)
        row["period_home"] = home_goals
        row["period_away"] = away_goals
        row["profit"] = round(evaluate._bet_profit(row["price"], won) - float(row.get("fee") or 0.0), 4)
        row["status"] = "settled"
        graded += 1
    tally(log)
    return graded


def tally(log: dict) -> None:
    summary = {}
    for name in (WINNER, TOTAL):
        rows = [row for row in (log.get("edges") or []) if row.get("strategy") == name]
        bets = [row for row in rows if row.get("bet")]
        profits = [
            row["profit"] for row in bets
            if row.get("status") == "settled" and row.get("profit") is not None
        ]
        money = strategies._money(profits, None, SEED[name])
        summary[name] = {
            "decisions": len(rows),
            "bets": len(bets),
            "fills": sum(1 for row in rows if row.get("filled")),
            "no_fills": sum(1 for row in rows if not row.get("filled")),
            "open": sum(1 for row in bets if row.get("status") == "open"),
            "settled": len(profits),
            "roi": money["roi"],
            "roi_low": money["roi_low"],
            "roi_high": money["roi_high"],
        }
    log["period_summary"] = summary


def report(log: dict) -> None:
    summary = log.get("period_summary") or {}
    for name in (WINNER, TOTAL):
        row = summary.get(name) or {}
        roi = row.get("roi")
        roi_text = "not graded yet" if roi is None else f"roi {roi * 100:+.1f}%"
        print(
            f"{name}: {row.get('bets') or 0} bets, {row.get('no_fills') or 0} no-fills, {roi_text}",
            flush=True,
        )
    if log.get("period_error"):
        print(f"Period strategies hit an error: {log['period_error']}", flush=True)


def self_check() -> None:
    """Lock the period rules and show the goal alert's own rules did not move."""
    import alert

    paper_edges.self_check()
    if alert.ALERT_DELAY != 30 or alert.FILL_WAIT != 30 or alert.STAKE != 50:
        raise RuntimeError("The goal alert rules moved.")
    if BID_GAP != 0.08 or REST_SECONDS != 60 or STAKE != 50 or MIN_LEFT != 1:
        raise RuntimeError("The period-strategy cutoffs moved.")
    home, away = split_rates(0.55)
    if abs((home + away) - (REG_GOALS / REG_GAMES)) > 1e-6 or not home > away:
        raise RuntimeError("The Poisson split does not match the frozen rates.")
    locked = period_state(3.0, 2.5, 1, 600, 2, 0)
    if abs(locked[3] - 1.0) > 1e-9:
        raise RuntimeError("A period that already has 2 goals is already over.")
    open_state = period_state(3.0, 2.5, 1, 300, 1, 0)
    if open_state[3] >= 0.999:
        raise RuntimeError("One goal with time left is not a locked total.")
    if maker_fee(0.40, "quadratic", 1.0) != 0.0:
        raise RuntimeError("A taker-only Kalshi series should not charge the resting bid.")
    if maker_fee(0.40, "quadratic_with_maker_fees", 1.0) <= 0:
        raise RuntimeError("A series that charges makers should charge the resting bid.")

    early = [{"t": 50, "token": "M:yes", "p": 0.40, "s": 200}]
    if paper_edges.vwap_through(early, "M:yes", 60, REST_SECONDS, 0.50, STAKE) is not None:
        raise RuntimeError("A trade before we see the goal does not fill the bid.")
    short = [{"t": 70, "token": "M:yes", "p": 0.40, "s": 100}]
    sides = [{
        "token": "M:yes", "bid": 0.50, "fair": 0.58, "rank": 0,
        "side": "yes", "label": "over", "ticker": "M",
    }]
    if decide(short, sides, 60)["filled"]:
        raise RuntimeError("$40 is not $50.")
    enough = [{"t": 70, "token": "M:yes", "p": 0.40, "s": 200}]
    filled = decide(enough, sides, 60)
    if not filled["filled"] or filled["price"] != 0.50 or filled["our_price"] != 0.50 or filled.get("fill_model") != "bid":
        raise RuntimeError("The fill price is our bid, and the bid is the model minus 8 cents.")
    above = [{"t": 70, "token": "M:yes", "p": 0.55, "s": 200}]
    if decide(above, sides, 60)["filled"]:
        raise RuntimeError("A trade above the bid does not fill it.")
    if total_sides(1.0, "M"):
        # 1.00 minus 8 cents is 0.92, which is inside the band. The lock is
        # the score, not the price. The caller must not post it.
        pass
    if _total_outcome((0.2, 0.2, 0.6, 1.0), 10.0, False, 2, "M", 60)["reason"] != "already decided":
        raise RuntimeError("A period that already has 2 goals is not a total bet.")
    if _winner_outcome((0.9, 0.05, 0.05), 0.5, False, {"home": "H"}, 60)["reason"] != "under 1 minute left":
        raise RuntimeError("Under a minute left is not a winner bet.")

    stored = prior()["sample"]
    again = model.walk_forward(_scoring_rows(prior()["rows"]), INCLUDE)
    if abs(again[stored["game_id"]] - stored["probability"]) > 1e-9:
        raise RuntimeError("The frozen win model does not match the file.")

    log = {"edges": [], "period_decided": {}}
    game = {
        "id": 1,
        "gameDate": "2026-12-03",
        "awayTeam": {"abbrev": "A"},
        "homeTeam": {"abbrev": "B"},
    }
    goal = {"event_id": "g", "detect_time": 100, "goal_time": 100, "period": 1, "clock": "5:00"}
    decided = {"winner": [], "total": []}
    log["goals"] = [goal]
    log["period_fees"] = {"M": ["quadratic", 1]}
    _write(log, game, goal, TOTAL, {"filled": True, "price": 0.40, "our_price": 0.50, "fair": 0.58, "side": "yes", "label": "over", "ticker": "M", "fill_at": 110}, decided, "total")
    _write(log, game, {**goal, "event_id": "h"}, TOTAL, {"filled": True, "price": 0.40, "our_price": 0.50, "fair": 0.58, "side": "yes", "label": "over", "ticker": "M", "fill_at": 200}, decided, "total")
    bets = [row for row in log["edges"] if row["bet"]]
    if len(bets) != 1 or bets[0]["fee"] != 0.0 or bets[0]["strategy"] != TOTAL:
        raise RuntimeError("One period fill per game, and a taker-only series does not charge the bid.")
    period_row = {
        "strategy": TOTAL, "status": "open", "filled": True, "price": 0.40,
        "side": "yes", "bet": True, "fee": 0.0, "game_id": 1,
    }
    finished = {
        "id": 1, "gameState": "OFF",
        "homeTeam": {"score": 2}, "awayTeam": {"score": 1},
    }
    paper_edges.settle({"edges": [period_row]}, [finished])
    if period_row["status"] != "open" or period_row.get("won") is not None:
        raise RuntimeError("The moneyline settle graded a period row on the game score.")


def replay_cached() -> dict | None:
    """Run the frozen rules on one past game. Writes nothing to the paper log."""
    import cache

    stamp = "26OCT01EDMVAN"
    pbp = cache.load_json("nhl/pbp/2026020015.json")
    summary = cache.load_json("espn/summary/401891829.json")
    if not pbp or not summary:
        print("No cached past game on this machine, so the period dry run skipped the tape.")
        return None
    plays = summary.get("plays") or []
    import alert

    goals = []
    for goal in alert.nhl_goals(pbp):
        if not alert.regulation(goal):
            continue
        wall = alert.match_wallclock(plays, int(goal["period"]), goal.get("clock") or "", goal["home_score"], goal["away_score"])
        if wall is None:
            continue
        goal = dict(goal)
        goal["goal_time"] = wall
        goal["detect_time"] = wall
        goal["game_id"] = 2026020015
        goals.append(goal)
    table = {"winner": {}, "total": {}, "complete": True}
    for period, suffix in ((1, "1P"), (2, "2P"), (3, "3P")):
        sides = {}
        for label, code in (("away", "EDM"), ("home", "VAN"), ("tie", "TIE")):
            ticker = f"KXNHL{suffix}-{stamp}-{code}"
            if cache.load_json(f"edgehunt/trades/{ticker}.json"):
                sides[label] = ticker
        table["winner"][str(period)] = sides
        ticker = f"KXNHL{suffix}TOTAL-{stamp}-2"
        table["total"][str(period)] = ticker if cache.load_json(f"edgehunt/trades/{ticker}.json") else None

    def cached_fetch(ticker, start, end):
        payload = cache.load_json(f"edgehunt/trades/{ticker}.json") or {}
        rows = []
        for trade in payload.get("trades") or []:
            item = _strip_trade(trade)
            if item and start <= item["t"] <= end:
                rows.append(item)
        rows.sort(key=lambda item: item["t"])
        return rows, True

    global fetch_trades
    original = fetch_trades
    fetch_trades = cached_fetch
    try:
        game = {
            "id": 2026020015,
            "gameDate": "2026-10-01",
            "gameState": "OFF",
            "awayTeam": {"abbrev": "EDM", "id": 22},
            "homeTeam": {"abbrev": "VAN", "id": 23},
        }
        sample = prior()["sample"]
        # The dry run only needs a probability inside the band. The stored
        # sample proves the file loads. This game's own number is in the file.
        probs = model.walk_forward(_scoring_rows(prior()["rows"]), INCLUDE)
        probability = probs.get(2026020015)
        fees = ["quadratic", 1.0]
        log = {
            "edges": [],
            "goals": goals,
            "period_decided": {},
            "period_fees": {
                "KXNHL1P": fees, "KXNHL2P": fees, "KXNHL3P": fees,
                "KXNHL1PTOTAL": fees, "KXNHL2PTOTAL": fees, "KXNHL3PTOTAL": fees,
            },
            "period_markets": {"2026020015": table},
        }
        decided = log["period_decided"].setdefault("2026020015", {"winner": [], "total": []})
        lam = None if probability is None else split_rates(float(probability))
        for goal in goals:
            scored = period_score(pbp, goal.get("event_id"))
            if scored is None:
                continue
            _finish_goal(log, game, goal, scored, lam, table, decided, int(goal["detect_time"]))
    finally:
        fetch_trades = original
    counts = {}
    for name in (WINNER, TOTAL):
        mine = [row for row in log["edges"] if row["strategy"] == name]
        counts[name] = {
            "decisions": len(mine),
            "bets": sum(1 for row in mine if row["bet"]),
            "no_fills": sum(1 for row in mine if not row["filled"]),
        }
    print("Dry run on Edmonton at Vancouver, 1 October 2026. Not written to the paper log.")
    print(f"Frozen model sample {sample['game_id']} loads. This game's win probability: {probability}.")
    for name in (WINNER, TOTAL):
        row = counts[name]
        decided = sum(1 for item in log["edges"] if item["strategy"] == name and item.get("reason") == "already decided")
        print(
            f"{name}: {row['decisions']} decisions, {row['bets']} bets, "
            f"{row['no_fills']} no-fills, {decided} already decided"
        )
    for row in log["edges"]:
        if row["bet"]:
            print(
                f"  {row['strategy']} period {row['period']} {row['label']} {row['side']} "
                f"at {row['price']}, bid {row['our_price']}, fair {row['fair']}"
            )
    return {"rows": len(log["edges"]), "counts": counts, "probability": probability}


if __name__ == "__main__":
    self_check()
    print("Self-check passed. The goal alert, resting bid, and price jump are unchanged.")
    replay_cached()
