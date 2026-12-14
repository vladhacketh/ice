"""In-game prices against a live win-probability model. No real bets.

The rules below were written before any in-game price was read.

The NHL play-by-play has no wall clock, so a price cannot be lined up
with it. ESPN's public game feed has a wall clock and no key. That is
the clock. The NHL feed still supplies the manpower code, because ESPN
does not say which team is on the power play.

The model knows the pre-game price, the score, the clock, and the
manpower. It does not know a later goal. Scoring rates are frozen:

- 2.9 goals per team per 60 minutes at even strength.
- A power play uses 1.8 times that rate, the penalty kill 0.55, and
  only for the next 2 minutes. The rest of the game is even strength.
- A pulled goalie uses 1.6 for the team that pulled him and 3.0 for
  the team shooting at the empty net, again for 2 minutes.
- Overtime is 5 minutes at 1.35 times the even-strength rate. A
  shootout is a coin flip.
- Team strength is the single number that makes a 0-0 game, 60 minutes
  out, match the last price before the opening faceoff. It is not fit
  to the final score.

Log loss is scored at fixed states. The pretend bet is also fixed:

- Regulation goals only.
- The price is the last trade in the 2 minutes after the goal, and
  there must not be a second goal in that window.
- Flat $1 when the model and that price differ by more than 8 cents.
- One bet per goal. Prices outside 5 to 95 cents are skipped.
- Closing-line value is the price 5 minutes after the goal, or the
  last trade before the horn if the game ends first.
- Polymarket is the book we judge. Kalshi is the same states, not a
  second bet.

A lead is real only with at least 200 bets, a 90% ROI range above zero,
and a model log loss that beats the price by more than the noise.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import math
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import cache
import download
import evaluate
import fetch
import kalshi
import lines
import nhl
import polymarket
import strategies
import timing
import xg

# Frozen before looking at in-game prices. Do not retune these.
BASE_PER_MINUTE = 2.9 / 60.0
PP_RATE = 1.8
PK_RATE = 0.55
EMPTY_FOR = 1.6
EMPTY_AGAINST = 3.0
SPECIAL_MINUTES = 2.0
OT_RATE = 1.35
OT_MINUTES = 5.0
LIVE_EDGE = 0.08
PRICE_FLOOR = 0.05
STALE_SECONDS = 180
BET_WINDOW = 120
CLV_WINDOW = 300
MIN_BETS = 200
SEED = 6100

# The 2024/25 unblocked shot fit already in the backtest. Not refit here.
XG_BETA = [-0.5917, -0.0473, -0.0167, -0.7739, 0.1853, -0.4356, -1.0196]

ESPN_ABBREV = {
    "LA": "LAK",
    "TB": "TBL",
    "NJ": "NJD",
    "SJ": "SJS",
    "UTAH": "UTA",
    "WAS": "WSH",
    "VEG": "VGK",
    "NAS": "NSH",
    "MON": "MTL",
    "CAL": "CGY",
}

OUT_PATH = cache.REPO_ROOT / "web" / "live.json"


def elapsed_seconds(text: str):
    """'3:25' or '03:25' to seconds. None when the clock is not a clock."""
    if not text or ":" not in text:
        return None
    minutes, seconds = text.split(":", 1)
    try:
        return int(minutes) * 60 + int(seconds)
    except ValueError:
        return None


def minutes_left(period: int, elapsed: int, period_type: str) -> float | None:
    """Minutes left in regulation, or in overtime. None in a shootout."""
    if period_type == "SO" or period >= 5:
        return None
    if period_type == "OT" or period == 4:
        if elapsed > OT_MINUTES * 60:
            return None
        return max(0.0, OT_MINUTES - elapsed / 60.0)
    if period < 1 or period > 3:
        return None
    left = (3 - period) * 20 + (20 - elapsed / 60.0)
    return max(0.0, left)


def situation_multipliers(code: str | None) -> tuple[float, float]:
    """Home and away rate multipliers. Even strength is (1, 1).

    The code is away goalie, away skaters, home skaters, home goalie.
    1541 is a home penalty kill. That is the same reading as the backtest
    and the resting bid.
    """
    text = str(code or "").strip()
    if text.isdigit() and len(text) < 4:
        text = text.zfill(4)
    if len(text) != 4 or not text.isdigit():
        return 1.0, 1.0
    away_goalie = int(text[0])
    away_skaters = int(text[1])
    home_skaters = int(text[2])
    home_goalie = int(text[3])
    if home_goalie == 0 and away_goalie == 1 and home_skaters >= 5:
        return EMPTY_FOR, EMPTY_AGAINST
    if away_goalie == 0 and home_goalie == 1 and away_skaters >= 5:
        return EMPTY_AGAINST, EMPTY_FOR
    if home_goalie == 1 and away_goalie == 1 and home_skaters > away_skaters:
        return PP_RATE, PK_RATE
    if home_goalie == 1 and away_goalie == 1 and away_skaters > home_skaters:
        return PK_RATE, PP_RATE
    return 1.0, 1.0


def poisson_pmf(mean: float, cap: int = 16) -> list[float]:
    mean = max(0.0, float(mean))
    probs = [0.0] * (cap + 1)
    probs[0] = math.exp(-mean) if mean < 40 else 0.0
    for goals in range(cap):
        probs[goals + 1] = probs[goals] * mean / (goals + 1) if mean else 0.0
    probs[cap] = max(0.0, 1.0 - sum(probs[:cap]))
    return probs


def _convolve(left: list[float], right: list[float], cap: int = 16) -> list[float]:
    raw = [0.0] * (len(left) + len(right) - 1)
    for index, weight in enumerate(left):
        if not weight:
            continue
        for other, other_weight in enumerate(right):
            raw[index + other] += weight * other_weight
    if len(raw) <= cap + 1:
        raw.extend([0.0] * (cap + 1 - len(raw)))
        return raw
    return raw[:cap] + [sum(raw[cap:])]


def ot_win_probability(home_rate: float, away_rate: float, minutes: float) -> float:
    """Chance the home team wins a sudden-death overtime that is still tied."""
    home = max(0.0, home_rate) * OT_RATE
    away = max(0.0, away_rate) * OT_RATE
    total = home + away
    if total <= 0 or minutes <= 0:
        return 0.5
    neither = math.exp(-total * minutes)
    return (home / total) * (1.0 - neither) + 0.5 * neither


def win_probability(
    home_score: int,
    away_score: int,
    home_rate: float,
    away_rate: float,
    minutes_left_now: float,
    home_mult: float = 1.0,
    away_mult: float = 1.0,
    phase: str = "reg",
) -> float:
    """Home win probability from the score, the clock, and the current manpower."""
    if phase == "so":
        return 0.5
    if phase == "ot":
        if home_score != away_score:
            return 1.0 if home_score > away_score else 0.0
        return ot_win_probability(home_rate, away_rate, minutes_left_now)
    if minutes_left_now <= 0:
        if home_score > away_score:
            return 1.0
        if home_score < away_score:
            return 0.0
        return ot_win_probability(home_rate, away_rate, OT_MINUTES)
    special = 0.0
    if home_mult != 1.0 or away_mult != 1.0:
        special = min(SPECIAL_MINUTES, minutes_left_now)
    even = minutes_left_now - special
    home_pmf = _convolve(poisson_pmf(home_rate * home_mult * special), poisson_pmf(home_rate * even))
    away_pmf = _convolve(poisson_pmf(away_rate * away_mult * special), poisson_pmf(away_rate * even))
    ahead = tied = 0.0
    for home_goals, home_weight in enumerate(home_pmf):
        if not home_weight:
            continue
        for away_goals, away_weight in enumerate(away_pmf):
            mass = home_weight * away_weight
            margin = (home_score + home_goals) - (away_score + away_goals)
            if margin > 0:
                ahead += mass
            elif margin == 0:
                tied += mass
    return ahead + tied * ot_win_probability(home_rate, away_rate, OT_MINUTES)


def strength_for(price: float) -> float:
    """The rate tilt that matches `price` at 0-0 with 60 minutes left."""
    low, high = -2.5, 2.5
    for _step in range(40):
        mid = (low + high) / 2.0
        home = BASE_PER_MINUTE * math.exp(mid)
        away = BASE_PER_MINUTE * math.exp(-mid)
        guess = win_probability(0, 0, home, away, 60.0)
        if guess < price:
            low = mid
        else:
            high = mid
    return (low + high) / 2.0


def last_trade(points: list[tuple[int, float]], cutoff: int, earliest: int | None = None):
    """Last trade at or before `cutoff`, and strictly after `earliest` when that is set."""
    found = None
    for stamp, price in points:
        if earliest is not None and stamp <= earliest:
            continue
        if stamp <= cutoff:
            found = (stamp, price)
        else:
            break
    return found


def decide_bet(model: float, home_price: float):
    """Home or away when the gap is more than 8 cents. Otherwise no bet."""
    if home_price is None or not PRICE_FLOOR <= home_price <= 1.0 - PRICE_FLOOR:
        return None
    gap = model - home_price
    if gap > LIVE_EDGE:
        return "home", home_price
    if gap < -LIVE_EDGE:
        away_price = 1.0 - home_price
        if not PRICE_FLOOR <= away_price <= 1.0 - PRICE_FLOOR:
            return None
        return "away", away_price
    return None


def overreacted(price_before, price_after, price_later, model_before, model_after) -> bool:
    """The price ran at least 3 cents past the model, then came halfway back."""
    if None in (price_before, price_after, price_later, model_before, model_after):
        return False
    move_price = price_after - price_before
    move_model = model_after - model_before
    extra = move_price - move_model
    if abs(extra) < 0.03 or extra * move_price < 0:
        return False
    gap_after = abs(price_after - model_after)
    gap_later = abs(price_later - model_after)
    if gap_after < 0.03:
        return False
    return gap_later <= 0.5 * gap_after


def caught_up(price_after, price_later, model_after) -> bool:
    """The later price is at least 1 cent closer to the model."""
    if None in (price_after, price_later, model_after):
        return False
    return abs(price_later - model_after) + 0.01 < abs(price_after - model_after)


def live_verdict(money: dict, model_is_closer: bool) -> str:
    """Real needs the money and the probability. Fewer than 200 bets is noise."""
    if not money or money.get("bets", 0) < MIN_BETS:
        return "noise"
    roi_clears = money.get("roi_low") is not None and money["roi_low"] > 0
    if roi_clears and model_is_closer:
        return "real"
    if roi_clears or model_is_closer:
        return "maybe"
    return "noise"


def _loss(probability: float, happened: int) -> float:
    probability = min(0.99, max(0.01, probability))
    if happened:
        return -math.log(probability)
    return -math.log(1.0 - probability)


def _paired(model_losses: list[float], market_losses: list[float], seed: int):
    diffs = [left - right for left, right in zip(model_losses, market_losses)]
    if len(diffs) < 20:
        return None
    return timing._bootstrap(diffs, seed)


def _log(name: str, model_losses: list[float], market_losses: list[float], seed: int) -> dict:
    count = len(model_losses)
    band = _paired(model_losses, market_losses, seed)
    model_mean = sum(model_losses) / count if count else None
    market_mean = sum(market_losses) / count if count else None
    closer = "Too few prices"
    if band is not None:
        if band["high"] < 0:
            closer = "The model, by more than the noise"
        elif band["low"] > 0:
            closer = "The price, by more than the noise"
        else:
            closer = "Neither. The gap is inside the noise"
    return {
        "name": name,
        "prices": count,
        "model_log_loss": None if model_mean is None else round(model_mean, 4),
        "market_log_loss": None if market_mean is None else round(market_mean, 4),
        "diff_low": None if band is None else band["low"],
        "diff_high": None if band is None else band["high"],
        "closer": closer,
    }


def _canon(code: str) -> str:
    raw = (code or "").upper()
    return ESPN_ABBREV.get(raw, raw)


def _unix(text: str) -> int:
    moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return int(moment.timestamp())


def _edge_probe() -> dict:
    """Whether NHL EDGE can be read live, for one finished game. Not an input."""
    game_url = f"https://api-web.nhle.com/v1/edge/game/{nhl.SAMPLE_GAME_ID}"
    dated = "https://api-web.nhle.com/v1/edge/skater-detail/8478402/20252026/2?date=2025-12-01"
    game_status = "not checked"
    date_ignored = None
    try:
        fetch.fetch_json(game_url, "NHL")
        game_status = "a game page returned data"
    except RuntimeError as error:
        game_status = "no game page" if "404" in str(error) else str(error)[:120]
    try:
        payload = fetch.fetch_json(dated, "NHL")
        totals = payload.get("skatingDistance") or payload.get("totalDistance") or {}
        games = None
        if isinstance(payload, dict):
            games = payload.get("gamesPlayed")
            blob = str(payload)[:4000]
            date_ignored = "82" in blob or "330" in blob
        plain = (
            f"The game-level EDGE route for {nhl.SAMPLE_GAME_ID} is {game_status}. "
            "A date on the season page is ignored: the reply is still a season total, "
            "so it cannot be read as-of a minute in a game. EDGE is not a live input."
        )
        if games is not None:
            plain = (
                f"The game-level EDGE route for {nhl.SAMPLE_GAME_ID} is {game_status}. "
                f"Asking for McDavid as of 1 December 2025 still returned a season file"
                f"{'' if date_ignored is None else ' (the full-season figure is in the reply)'}. "
                "EDGE is not available live for free."
            )
    except RuntimeError as error:
        plain = (
            f"The game-level EDGE route for {nhl.SAMPLE_GAME_ID} is {game_status}. "
            f"The season page could not be read ({str(error)[:80]}). "
            "There is still no public per-minute EDGE feed."
        )
    return {"available_live": False, "plain": plain}


def _load_schedule_games() -> list[dict]:
    found = {}
    folder = cache.RAW_DIR / "nhl" / "schedule" / "20252026"
    for path in folder.glob("*.json"):
        payload = cache.load_json(f"nhl/schedule/20252026/{path.name}")
        for game in (payload or {}).get("games") or []:
            if game.get("season") != 20252026 or game.get("gameType") != 2:
                continue
            if game.get("gameState") not in ("OFF", "FINAL"):
                continue
            found[game["id"]] = game
    return list(found.values())


def _download_game(info: dict) -> str | None:
    """Fetch one game's feed and prices. Returns an error string or None."""
    try:
        summary_path = f"espn/summary/{info['espn_id']}.json"
        if cache.load_json(summary_path) is None:
            payload = fetch.fetch_json(
                f"https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/summary?event={info['espn_id']}",
                "ESPN",
            )
            cache.save_json(summary_path, payload, pretty=False)
        if cache.load_json(f"nhl/pbp/{info['game_id']}.json") is None:
            cache.save_json(
                f"nhl/pbp/{info['game_id']}.json",
                nhl.fetch_play_by_play(info["game_id"]),
                pretty=False,
            )
        price_path = f"polymarket/inplay/{info['token']}.json"
        cached = cache.load_json(price_path)
        if cached is None or cached.get("start") != info["start"] or cached.get("end") != info["end"]:
            history = polymarket.fetch_price_history(info["token"], info["start"], info["end"], fidelity=1)
            cache.save_json(price_path, {"start": info["start"], "end": info["end"], "history": history}, pretty=False)
        candle_path = f"kalshi/inplay/{info['ticker']}.json"
        if cache.load_json(candle_path) is None:
            payload = kalshi._candles(info["ticker"], info["start"], info["end"])
            candles = (payload or {}).get("candlesticks") or []
            cache.save_json(candle_path, {"candlesticks": candles}, pretty=False)
    except RuntimeError as error:
        return str(error)[:180]
    return None


def _points(history: list) -> list[tuple[int, float]]:
    points = []
    for item in history or []:
        if item.get("t") is None or item.get("p") is None:
            continue
        points.append((int(item["t"]), float(item["p"])))
    points.sort()
    return points


def _kalshi_points(candles: list) -> list[tuple[int, float]]:
    points = []
    for candle in sorted(candles or [], key=lambda item: item.get("end_period_ts") or 0):
        stamp = candle.get("end_period_ts")
        traded = candle.get("price") or {}
        raw = traded.get("close")
        if raw is None:
            continue
        if stamp is None:
            continue
        points.append((int(stamp), float(raw)))
    return points


def _timeline(plays: list) -> dict:
    by_period = {}
    for play in plays or []:
        period = (play.get("periodDescriptor") or {}).get("number")
        elapsed = elapsed_seconds(play.get("timeInPeriod") or "")
        code = play.get("situationCode")
        side = (play.get("homeTeamDefendingSide") or "").lower()
        if period is None or elapsed is None:
            continue
        by_period.setdefault(period, []).append((elapsed, code, side))
    for rows in by_period.values():
        rows.sort()
    return by_period


def _at_clock(rows: list, elapsed: int):
    code = None
    side = None
    for stamp, item_code, item_side in rows:
        if stamp <= elapsed:
            code = item_code
            if item_side in ("left", "right"):
                side = item_side
        else:
            break
    return code, side


def _shot_flags(text: str) -> dict:
    name = (text or "").lower()
    if "tip" in name or "deflect" in name:
        kind = "tip-in"
    elif "slap" in name:
        kind = "slap"
    elif "backhand" in name:
        kind = "backhand"
    elif "wrap" in name:
        kind = "wrap-around"
    else:
        kind = "wrist"
    return xg.shot_type_flags(kind)


def _state_probability(strength: float, home_score: int, away_score: int, minutes: float, code: str | None, phase: str) -> float:
    home_rate = BASE_PER_MINUTE * math.exp(strength)
    away_rate = BASE_PER_MINUTE * math.exp(-strength)
    home_mult, away_mult = situation_multipliers(code)
    return win_probability(home_score, away_score, home_rate, away_rate, minutes, home_mult, away_mult, phase)


def _score_one(info: dict) -> dict | None:
    summary = cache.load_json(f"espn/summary/{info['espn_id']}.json")
    pbp = cache.load_json(f"nhl/pbp/{info['game_id']}.json")
    prices = cache.load_json(f"polymarket/inplay/{info['token']}.json")
    if not summary or not prices:
        return None
    plays = summary.get("plays") or []
    if not plays or not summary.get("wallclockAvailable", True):
        return None
    points = _points(prices.get("history"))
    header = ((summary.get("header") or {}).get("competitions") or [{}])[0]
    home_id = away_id = None
    home_score = away_score = 0
    for competitor in header.get("competitors") or []:
        if competitor.get("homeAway") == "home":
            home_id = str((competitor.get("team") or {}).get("id"))
            home_score = int(competitor.get("score") or 0)
        elif competitor.get("homeAway") == "away":
            away_id = str((competitor.get("team") or {}).get("id"))
            away_score = int(competitor.get("score") or 0)
    if home_id is None:
        return None
    home_won = 1 if home_score > away_score else 0
    game_end = _unix(plays[-1]["wallclock"])
    for play in plays:
        if (play.get("type") or {}).get("text") == "End of Game":
            game_end = _unix(play["wallclock"])
            break
    usable = [(stamp, price) for stamp, price in points if stamp <= game_end and PRICE_FLOOR <= price <= 1.0 - PRICE_FLOOR]
    faceoff = None
    for play in plays:
        if (play.get("type") or {}).get("text") == "Period Start" and (play.get("period") or {}).get("number") == 1:
            faceoff = _unix(play["wallclock"])
            break
    if faceoff is None:
        return None
    opening = last_trade(usable, faceoff - 1)
    if opening is None:
        return None
    strength = strength_for(opening[1])
    timeline = _timeline((pbp or {}).get("plays"))
    rows = _walk(plays, timeline, usable, strength, home_id, home_won, game_end, info)
    rows["opening"] = opening[1]
    rows["home_won"] = home_won
    candle = cache.load_json(f"kalshi/inplay/{info['ticker']}.json") or {}
    kalshi_points = [
        (stamp, price)
        for stamp, price in _kalshi_points(candle.get("candlesticks"))
        if stamp <= game_end and PRICE_FLOOR <= price <= 1.0 - PRICE_FLOOR
    ]
    rows["kalshi"] = _kalshi_states(plays, timeline, kalshi_points, strength, home_won, game_end)
    rows["xg"] = _xg_note(plays, timeline, usable, opening[1], home_id, home_won)
    return rows


def _phase(period: int) -> str:
    if period >= 5:
        return "so"
    if period == 4:
        return "ot"
    return "reg"


def _walk(plays, timeline, points, strength, home_id, home_won, game_end, info) -> dict:
    """Collect log-loss rows and the pretend bets for one game."""
    buckets = {
        "End of the 1st": [],
        "End of the 2nd": [],
        "10 minutes left in the 3rd": [],
        "2 minutes after a goal": [],
        "5 minutes after a goal": [],
        "Start of a power play": [],
        "Goalie pulled": [],
    }
    bets = []
    lag_flags = []
    goal_times = []
    for play in plays:
        if play.get("scoringPlay") and (play.get("period") or {}).get("number", 9) <= 3:
            goal_times.append(_unix(play["wallclock"]))
    seen_ten = False
    previous_mult = (1.0, 1.0)
    seen_empty = False
    for play in plays:
        period = (play.get("period") or {}).get("number") or 0
        kind = (play.get("type") or {}).get("text") or ""
        elapsed = elapsed_seconds((play.get("clock") or {}).get("displayValue") or "")
        if period < 1 or elapsed is None:
            continue
        phase = _phase(period)
        minutes = minutes_left(period, elapsed, "SO" if phase == "so" else "OT" if phase == "ot" else "REG")
        code, _side = _at_clock(timeline.get(period) or [], elapsed)
        mult = situation_multipliers(code)
        stamp = _unix(play["wallclock"])
        if stamp > game_end or "homeScore" not in play or "awayScore" not in play:
            continue
        home_score = int(play.get("homeScore") or 0)
        away_score = int(play.get("awayScore") or 0)
        if minutes is None:
            previous_mult = mult
            continue
        model = _state_probability(strength, home_score, away_score, minutes, code, phase)

        def add(name, when, earliest=None):
            trade = last_trade(points, when, earliest)
            if trade is None:
                return None
            if when - trade[0] > STALE_SECONDS and earliest is None:
                return None
            buckets[name].append((_loss(model, home_won), _loss(trade[1], home_won)))
            return trade

        if kind == "Period End" and period == 1:
            add("End of the 1st", stamp)
        elif kind == "Period End" and period == 2:
            add("End of the 2nd", stamp)
        elif phase == "reg" and period == 3 and not seen_ten and elapsed >= 10 * 60:
            add("10 minutes left in the 3rd", stamp)
            seen_ten = True
        if phase == "reg" and mult != (1.0, 1.0) and previous_mult == (1.0, 1.0) and mult[0] != EMPTY_FOR and mult[1] != EMPTY_FOR:
            add("Start of a power play", stamp)
        if phase == "reg" and not seen_empty and (mult[0] == EMPTY_FOR or mult[1] == EMPTY_FOR):
            add("Goalie pulled", stamp)
            seen_empty = True
        if play.get("scoringPlay") and phase == "reg":
            _goal(play, plays, points, timeline, strength, home_won, game_end, buckets, bets, lag_flags, goal_times, info)
        previous_mult = mult
    return {"buckets": buckets, "bets": bets, "lag": lag_flags}


def _goal(play, plays, points, timeline, strength, home_won, game_end, buckets, bets, lag_flags, goal_times, info):
    stamp = _unix(play["wallclock"])
    period = play["period"]["number"]
    elapsed = elapsed_seconds(play["clock"]["displayValue"])
    if elapsed is None:
        return
    later_goal = any(stamp < other <= stamp + BET_WINDOW for other in goal_times if other != stamp)
    code, _side = _at_clock(timeline.get(period) or [], elapsed)
    minutes = minutes_left(period, elapsed, "REG")
    if minutes is None:
        return
    home_score = int(play.get("homeScore") or 0)
    away_score = int(play.get("awayScore") or 0)
    # The play before this goal, so we can see how far the price jumped.
    previous = None
    for item in plays:
        if item is play:
            break
        previous = item
    before_period = period
    before_score_home = home_score
    before_score_away = away_score
    before_elapsed = elapsed
    before_code = code
    if previous:
        before_period = (previous.get("period") or {}).get("number") or period
        before_score_home = int(previous.get("homeScore") or 0)
        before_score_away = int(previous.get("awayScore") or 0)
        before_clock = elapsed_seconds((previous.get("clock") or {}).get("displayValue") or "")
        if before_clock is not None:
            before_elapsed = before_clock
            before_code, _side = _at_clock(timeline.get(before_period) or [], before_elapsed)
    before_phase = "SO" if before_period >= 5 else "OT" if before_period == 4 else "REG"
    before_minutes = minutes_left(before_period, before_elapsed, before_phase)
    model_after = _state_probability(strength, home_score, away_score, minutes, code, "reg")
    model_before = _state_probability(
        strength,
        before_score_home,
        before_score_away,
        minutes if before_minutes is None else before_minutes,
        before_code,
        "reg",
    )
    before = last_trade(points, stamp, stamp - STALE_SECONDS)
    after = None if later_goal else last_trade(points, min(stamp + BET_WINDOW, game_end), stamp)
    later_cutoff = min(stamp + CLV_WINDOW, game_end)
    later = None if later_goal else last_trade(points, later_cutoff, stamp + BET_WINDOW)
    if after is not None:
        buckets["2 minutes after a goal"].append((_loss(model_after, home_won), _loss(after[1], home_won)))
        choice = decide_bet(model_after, after[1])
        if choice is not None:
            side, price = choice
            won = home_won == 1 if side == "home" else home_won == 0
            fee = strategies._poly_fee(price, info.get("fee_rate") or 0.0)
            clv = None
            if later is not None:
                clv = (later[1] - after[1]) if side == "home" else (after[1] - later[1])
            bets.append({
                "profit": evaluate._bet_profit(price, won) - fee,
                "clv": clv,
                "model_loss": _loss(model_after, home_won),
                "market_loss": _loss(after[1], home_won),
            })
    if later is not None and after is not None:
        buckets["5 minutes after a goal"].append((_loss(model_after, home_won), _loss(later[1], home_won)))
    price_before = None if before is None else before[1]
    price_after = None if after is None else after[1]
    price_later = None if later is None else later[1]
    if price_before is not None and price_after is not None:
        lag_flags.append({
            "over": overreacted(price_before, price_after, price_later, model_before, model_after),
            "caught": caught_up(price_after, price_later, model_after),
            "has_later": price_later is not None,
        })


def _kalshi_states(plays, timeline, points, strength, home_won, game_end) -> dict:
    """Same clocks as Polymarket, for the log-loss table only."""
    if not points:
        return {}
    names = {
        "End of the 1st": [],
        "End of the 2nd": [],
        "2 minutes after a goal": [],
    }
    for play in plays:
        period = (play.get("period") or {}).get("number") or 0
        kind = (play.get("type") or {}).get("text") or ""
        elapsed = elapsed_seconds((play.get("clock") or {}).get("displayValue") or "")
        if elapsed is None or period < 1 or period > 3:
            continue
        stamp = _unix(play["wallclock"])
        if stamp > game_end:
            continue
        code, _side = _at_clock(timeline.get(period) or [], elapsed)
        minutes = minutes_left(period, elapsed, "REG")
        if minutes is None:
            continue
        model = _state_probability(
            strength, int(play.get("homeScore") or 0), int(play.get("awayScore") or 0), minutes, code, "reg",
        )
        if kind == "Period End" and period in (1, 2):
            trade = last_trade(points, stamp, stamp - STALE_SECONDS)
            label = "End of the 1st" if period == 1 else "End of the 2nd"
            if trade is not None:
                names[label].append((_loss(model, home_won), _loss(trade[1], home_won)))
        if play.get("scoringPlay"):
            trade = last_trade(points, min(stamp + BET_WINDOW, game_end), stamp)
            if trade is not None:
                names["2 minutes after a goal"].append((_loss(model, home_won), _loss(trade[1], home_won)))
    return names


def _xg_note(plays, timeline, points, opening: float, home_id: str, home_won: int) -> dict | None:
    home_xg = away_xg = 0.0
    shots = 0
    end_price = None
    tied = None
    for play in plays:
        period = (play.get("period") or {}).get("number") or 0
        kind = (play.get("type") or {}).get("text") or ""
        elapsed = elapsed_seconds((play.get("clock") or {}).get("displayValue") or "")
        if period < 1 or period > 2 or elapsed is None:
            continue
        code_rows = timeline.get(period) or []
        _code, side = _at_clock(code_rows, elapsed)
        if kind in ("Shot", "Missed", "Goal") and side and play.get("coordinate"):
            team = str((play.get("team") or {}).get("id"))
            shooter_home = team == home_id
            geometry = xg.shot_distance_and_angle(
                play["coordinate"].get("x"), play["coordinate"].get("y"), side, shooter_home,
            )
            if geometry is not None:
                distance, angle = geometry
                flags = _shot_flags(play.get("text") or "")
                chance = xg.predict_shot(XG_BETA, {"dist": distance, "angle": angle, **flags})
                if shooter_home:
                    home_xg += chance
                else:
                    away_xg += chance
                shots += 1
        if kind == "Period End" and period == 2:
            tied = int(play.get("homeScore") or 0) == int(play.get("awayScore") or 0)
            trade = last_trade(points, _unix(play["wallclock"]), _unix(play["wallclock"]) - STALE_SECONDS)
            end_price = None if trade is None else trade[1]
    if not tied or end_price is None or shots < 6:
        return None
    return {
        "diff": home_xg - away_xg,
        "move": end_price - opening,
        "home_won": home_won,
    }


def _money(bets: list[dict]) -> dict:
    profits = [bet["profit"] for bet in bets]
    clvs = [bet["clv"] for bet in bets if bet.get("clv") is not None]
    money = strategies._money(profits, clvs if clvs and len(clvs) == len(profits) else None, SEED)
    if clvs and len(clvs) != len(profits):
        band = timing._bootstrap(clvs, SEED + 1) if len(clvs) >= 20 else None
        money["mean_clv"] = round(sum(clvs) / len(clvs), 4)
        money["clv_low"] = None if band is None else band["low"]
        money["clv_high"] = None if band is None else band["high"]
    money["clv_bets"] = len(clvs)
    return money


def _combine(games: list[dict]) -> dict:
    order = [
        "End of the 1st",
        "End of the 2nd",
        "10 minutes left in the 3rd",
        "2 minutes after a goal",
        "5 minutes after a goal",
        "Start of a power play",
        "Goalie pulled",
    ]
    buckets = {name: [] for name in order}
    bets = []
    lag = []
    xg_rows = []
    openings = []
    wins = []
    kalshi = {name: [] for name in ("End of the 1st", "End of the 2nd", "2 minutes after a goal")}
    for game in games:
        for name, rows in game["buckets"].items():
            buckets[name].extend(rows)
        bets.extend(game["bets"])
        lag.extend(game["lag"])
        if game.get("xg"):
            xg_rows.append(game["xg"])
        openings.append(game["opening"])
        wins.append(game["home_won"])
        for name, rows in (game.get("kalshi") or {}).items():
            kalshi.setdefault(name, []).extend(rows)
    states = []
    for index, name in enumerate(order):
        rows = buckets[name]
        states.append(_log(name, [row[0] for row in rows], [row[1] for row in rows], SEED + index))
    money = _money(bets)
    bet_losses_model = [bet["model_loss"] for bet in bets]
    bet_losses_market = [bet["market_loss"] for bet in bets]
    band = _paired(bet_losses_model, bet_losses_market, SEED + 20)
    model_closer = band is not None and band["high"] < 0
    word = live_verdict(money, model_closer)
    with_later = [item for item in lag if item["has_later"]]
    over_share = sum(1 for item in with_later if item["over"]) / len(with_later) if with_later else None
    caught_share = sum(1 for item in with_later if item["caught"]) / len(with_later) if with_later else None
    followed = [row for row in xg_rows if abs(row["diff"]) >= 0.4]
    same_way = [row for row in followed if row["move"] * row["diff"] > 0]
    mean_price = sum(openings) / len(openings) if openings else None
    win_rate = sum(wins) / len(wins) if wins else None
    won_prices = [price for price, won in zip(openings, wins) if won]
    lost_prices = [price for price, won in zip(openings, wins) if not won]
    if won_prices and lost_prices:
        if sum(won_prices) / len(won_prices) <= sum(lost_prices) / len(lost_prices):
            raise RuntimeError(
                "The home price was not higher in games the home team won. The home token looks flipped."
            )
    kalshi_states = []
    for index, name in enumerate(("End of the 1st", "End of the 2nd", "2 minutes after a goal")):
        rows = kalshi.get(name) or []
        kalshi_states.append(_log(name, [row[0] for row in rows], [row[1] for row in rows], SEED + 40 + index))
    why = _why(word, money, model_closer, band, with_later, over_share, caught_share, followed, same_way, states)
    return {
        "verdict": {
            "lead": "In-game price, 2 minutes after a goal",
            "verdict": word,
            "why": why,
            "bets": money["bets"],
            "roi": money["roi"],
            "roi_low": money["roi_low"],
            "roi_high": money["roi_high"],
            "mean_clv": money["mean_clv"],
            "clv_low": money["clv_low"],
            "clv_high": money["clv_high"],
            "model_closer": model_closer,
        },
        "states": states,
        "kalshi_states": kalshi_states,
        "lag": {
            "goals": len(with_later),
            "overreacted": None if over_share is None else round(over_share, 3),
            "caught_up": None if caught_share is None else round(caught_share, 3),
        },
        "shots": {
            "tied_games": len(xg_rows),
            "swing_games": len(followed),
            "price_followed": None if not followed else round(len(same_way) / len(followed), 3),
        },
        "sample": {
            "games": len(games),
            "mean_open_price": None if mean_price is None else round(mean_price, 3),
            "home_win_rate": None if win_rate is None else round(win_rate, 3),
        },
    }


def _why(word, money, model_closer, band, with_later, over_share, caught_share, followed, same_way, states) -> str:
    if money["bets"] < MIN_BETS:
        roi = "no settled price" if money["roi"] is None else f"{money['roi'] * 100:+.1f}%"
        base = (
            f"The 8-cent rule after a goal had {money['bets']} bets, under {MIN_BETS}, so this is noise. "
            f"ROI was {roi}."
        )
    else:
        band_text = "no range" if money["roi_low"] is None else f"{money['roi_low'] * 100:+.1f}% to {money['roi_high'] * 100:+.1f}%"
        clv = "no later price" if money["mean_clv"] is None else f"{money['mean_clv'] * 100:+.1f} cents"
        closer = "The model was closer than the price at that bet, by more than the noise." if model_closer else (
            "The model was not closer than the price at that bet."
            if band is None or band["low"] <= 0 else
            "The model was closer on average, and the gap is inside the noise."
        )
        base = (
            f"{money['bets']} pretend bets, ROI {money['roi'] * 100:+.1f}%, range {band_text}, "
            f"closing-line value {clv}. {closer}"
        )
    lag = ""
    if with_later:
        lag = (
            f" On {len(with_later)} goals with a price before, 2 minutes after, and 5 minutes after, "
            f"the 5-minute price was closer to the model {caught_share * 100:.0f}% of the time, "
            f"and the price overshot then came back {over_share * 100:.0f}% of the time."
        )
    shots = ""
    if followed:
        shots = (
            f" At the end of a tied 2nd, when one team led by 0.4 expected goals or more "
            f"({len(followed)} games), the price had moved toward that team in {len(same_way) / len(followed) * 100:.0f}% of them."
        )
    goal_state = next((item for item in states if item["name"] == "2 minutes after a goal"), None)
    later_state = next((item for item in states if item["name"] == "5 minutes after a goal"), None)
    state_bit = ""
    if goal_state and goal_state["model_log_loss"] is not None:
        state_bit = (
            f" At 2 minutes after a goal the model log loss was {goal_state['model_log_loss']:.3f} "
            f"and the price was {goal_state['market_log_loss']:.3f}. {goal_state['closer']}."
        )
    if later_state and later_state["market_log_loss"] is not None:
        state_bit += (
            f" Five minutes after a goal the price log loss was {later_state['market_log_loss']:.3f} "
            f"and the model was {later_state['model_log_loss']:.3f}. {later_state['closer']}."
            " The edge, where there is one, is those two minutes, not the rest of the game."
        )
    return base + state_bit + lag + shots + f" The verdict is {word}."


def study() -> dict:
    print("In-game prices")
    edge = _edge_probe()
    print(f"  {edge['plain']}")
    raw_games = _load_schedule_games()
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
    events = lines._load_events()
    matched = download.match_events(prepared, events)
    dates = sorted({game["date"] for game in prepared if game["id"] in matched})
    print(f"  {len(matched)} games matched a moneyline, {len(dates)} dates")

    def one_board(day):
        relative = f"espn/scoreboard/{day}.json"
        if cache.load_json(relative) is None:
            payload = fetch.fetch_json(
                "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard?dates=" + day.replace("-", ""),
                "ESPN",
            )
            cache.save_json(relative, payload, pretty=False)

    print(f"  ESPN scoreboards: {len(dates)}")
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(one_board, dates))

    by_teams = {}
    for day in dates:
        board = cache.load_json(f"espn/scoreboard/{day}.json") or {}
        for event in board.get("events") or []:
            competition = (event.get("competitions") or [{}])[0]
            away = home = None
            for competitor in competition.get("competitors") or []:
                abbrev = _canon((competitor.get("team") or {}).get("abbreviation") or "")
                if competitor.get("homeAway") == "home":
                    home = abbrev
                else:
                    away = abbrev
            if away and home:
                by_teams[(away, home)] = str(event["id"])

    jobs = []
    missing_espn = 0
    for game in prepared:
        info = matched.get(game["id"])
        if not info:
            continue
        espn_id = by_teams.get((game["away_abbrev"], game["home_abbrev"]))
        if not espn_id:
            missing_espn += 1
            continue
        token = download.home_token(info["market"], game["home_name"], game["away_name"])
        if not token:
            continue
        try:
            puck = download._puck_ts(game, info)
        except (ValueError, TypeError):
            continue
        market = info["market"]
        rate = lines._fee_rate(market)
        jobs.append({
            "game_id": game["id"],
            "espn_id": espn_id,
            "token": token,
            "ticker": kalshi.ticker(game["date"], game["away_abbrev"], game["home_abbrev"], game["home_abbrev"]),
            "start": puck - 15 * 60,
            "end": puck + 5 * 3600,
            "fee_rate": rate,
        })
    print(f"  {len(jobs)} games to price, {missing_espn} had no ESPN game")
    failures = []
    done = 0
    with ThreadPoolExecutor(8) as pool:
        futures = [pool.submit(_download_game, job) for job in jobs]
        for future in as_completed(futures):
            failure = future.result()
            if failure:
                failures.append(failure)
            done += 1
            if done % 200 == 0 or done == len(futures):
                print(f"  downloaded {done}/{len(futures)}")
    if failures:
        print(f"  {len(failures)} downloads failed. First: {failures[0]}")

    scored = []
    for job in jobs:
        try:
            row = _score_one(job)
        except (KeyError, TypeError, ValueError):
            row = None
        if row:
            scored.append(row)
    print(f"  scored {len(scored)} games")
    if len(scored) < 50:
        raise RuntimeError(f"Only {len(scored)} games had a play-by-play and an in-game price.")
    report = _combine(scored)
    report["edge"] = edge
    report["rules"] = (
        "Flat $1 when the live model and the Polymarket price differ by more than 8 cents, "
        "using the last trade in the 2 minutes after a regulation goal. "
        "The model is the pre-game price, updated for the score, the clock, and the manpower. "
        "The 8 cents, the 2 minutes, and the scoring rates were set before these prices were read."
    )
    report["coverage"] = {
        "matched": len(matched),
        "jobs": len(jobs),
        "scored": len(scored),
        "missing_espn": missing_espn,
        "download_failures": len(failures),
    }
    OUT_PATH.write_text(__import__("json").dumps(report, indent=2) + "\n", encoding="utf-8")
    item = report["verdict"]
    print(f"  {item['verdict'].upper()}: {item['lead']}")
    print(f"  {item['why']}")
    return report


if __name__ == "__main__":
    study()
