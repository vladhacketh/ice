"""Paper rows frozen on 9 December 2026, before that night's games.

These are not claims that the backtest was proven. They collect live
paper fills. Nothing is sent and no order is placed.

The numbers are the ones in studies/new-strategies.md. Do not move a
cutoff because a later night looks good or bad.

Intermission is decided by the goal watcher, at the second it first
sees the end of period 1 or period 2. That second is the action time.
A horn whose wall clock is still in the future is not a detection, and
a print at or before the detection second does not count.

Travel and the road back-to-back are decided by the pre-game fade job,
at 15 minutes before the scheduled puck drop. A game that has already
started is not backfilled. When both rules fire on one game, both rows
are logged and each row names the other.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import math
import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import cache
import evaluate
import fetch
import kalshi
import live
import strategies

# Frozen with the study on 9 December 2026. Not retuned.
GAP = 0.04
STALE_MOVE = 0.02
ASK_BAND = 0.01
ASK_THROUGH = 0.06
FILL_WAIT = 120
STAKE = 25.0
PRE_FRESH = 15 * 60
LIVE_FRESH = 180
REF_FRESH = 6 * 3600
PRICE_LO = 0.05
PRICE_HI = 0.95
GOAL_SKIP = 90
# A horn first seen after its fill window has already closed was not watched live.
LATE_HORN = FILL_WAIT
LIVE_FROM = "2026-12-09"
INTERMISSION = "intermission"
TRAVEL = "stale travel"
POWER = "power play"
ROAD = "road b2b"
DOG = "home dog"
DOG_LO = 0.20
DOG_HI = 0.40
REST = "rested visitor"
REST_FROM = "2026-12-10"
SUN = "sunday home"
SUN_FROM = "2026-12-10"
WED = "wednesday visitor"
FRI = "friday visitor"
SLATE = "slate visitor"
MEET = "meeting visitor"
EVEN = "even visitor"
MID = "middle visitor"
WED_FROM = "2026-12-10"
FRI_FROM = "2026-12-10"
SLATE_FROM = "2026-12-11"
MEET_FROM = "2026-12-12"
EVEN_FROM = "2026-12-13"
MID_FROM = "2026-12-14"
SEED = {
    INTERMISSION: 9401, TRAVEL: 9402, POWER: 9403, ROAD: 9404, DOG: 9405,
    REST: 9406, SUN: 9407, WED: 9408, FRI: 9409, SLATE: 9410, MEET: 9411,
    EVEN: 9412, MID: 9413,
}

ZONES = {
    "ANA": "America/Los_Angeles", "BOS": "America/New_York", "BUF": "America/New_York",
    "CAR": "America/New_York", "CBJ": "America/New_York", "CGY": "America/Edmonton",
    "CHI": "America/Chicago", "COL": "America/Denver", "DAL": "America/Chicago",
    "DET": "America/Detroit", "EDM": "America/Edmonton", "FLA": "America/New_York",
    "LAK": "America/Los_Angeles", "MIN": "America/Chicago", "MTL": "America/Toronto",
    "NJD": "America/New_York", "NSH": "America/Chicago", "NYI": "America/New_York",
    "NYR": "America/New_York", "OTT": "America/Toronto", "PHI": "America/New_York",
    "PIT": "America/New_York", "SEA": "America/Los_Angeles", "SJS": "America/Los_Angeles",
    "STL": "America/Chicago", "TBL": "America/New_York", "TOR": "America/Toronto",
    "UTA": "America/Denver", "VAN": "America/Vancouver", "VGK": "America/Los_Angeles",
    "WPG": "America/Winnipeg", "WSH": "America/New_York",
}

INTERMISSION_TEXT = (
    "At the end of the first or second period, plus the detection delay, buy the Kalshi "
    "moneyline when the live win model is at least 4 cents above the ask. Skip the horn "
    "when a goal was scored in the last 90 seconds of the period. The action time is the "
    "second this watcher first sees that horn, and it is never earlier than that second. "
    "A print at or before it does not count. The ask has to be between 5 and 95 cents and "
    "no more than 6 cents above the last trade. A quote older than 3 minutes is skipped. "
    "The fill is a later taker buy within a cent of that ask, not above it, with $25 "
    "trading there inside 120 seconds. The fee is the published taker fee. One filled bet "
    "a game, the earliest one."
)

TRAVEL_TEXT = (
    "Buy the home team at the 15-minute Kalshi ask when the visitor's previous rink was "
    "at least two time zones away, that game was one or two days earlier, and the home "
    "price has moved 2 cents or less since the 24-hour trade. The ask has to be between "
    "5 and 95 cents and no more than 6 cents above the last trade. A quote older than "
    "15 minutes is skipped. The fill is a later taker buy within a cent of that ask, not "
    "above it, with $25 trading there inside 120 seconds. The fee is the published taker "
    "fee. A game that has already started is not backfilled. One bet a game."
)

POWER_TEXT = (
    "When a power play starts, plus the detection delay, buy that team's Kalshi moneyline "
    "if the power-play rates add at least 4 cents and the ask is within 2 cents of the "
    "pre-whistle trade. Skip it when a goal was scored in the previous two minutes. The "
    "action time is the second this watcher first sees that whistle, and it is never earlier "
    "than that second. A print at or before it does not count. The ask has to be between "
    "5 and 95 cents and no more than 6 cents above the last trade. A quote older than "
    "3 minutes is skipped. The fill is a later taker buy within a cent of that ask, not "
    "above it, with $25 trading there inside 120 seconds. The fee is the published taker "
    "fee. One filled bet a game, the earliest one."
)

ROAD_TEXT = (
    "When the visitor played yesterday and the home team did not, buy the home team at "
    "the 15-minute Kalshi ask, and only when the home price has moved 2 cents or less "
    "since the 24-hour trade. The ask has to be between 5 and 95 cents and no more than "
    "6 cents above the last trade. A quote older than 15 minutes is skipped. The fill is "
    "a later taker buy within a cent of that ask, not above it, with $25 trading there "
    "inside 120 seconds. The fee is the published taker fee. A game that has already "
    "started is not backfilled. One bet a game. A game that is also a stale travel row "
    "is logged under both names, and each row says so."
)

DOG_TEXT = (
    "Buy the home team at the 15-minute Kalshi ask when that ask is between 20 and 40 cents "
    "and the home price has moved 2 cents or less since the 24-hour trade. The ask has to be "
    "between 5 and 95 cents and no more than 6 cents above the last trade. A quote older than "
    "15 minutes is skipped. The fill is a later taker buy within a cent of that ask, not above "
    "it, with $25 trading there inside 120 seconds. The fee is the published taker fee. A game "
    "that has already started is not backfilled. One bet a game. A game that is also a stale "
    "travel row or a road back-to-back is logged under each name, and each row says so."
)

REST_TEXT = (
    "Buy the visitor at the 15-minute Kalshi ask when the visitor last played at least three "
    "days earlier. The ask has to be between 5 and 95 cents and no more than 6 cents above "
    "the last trade. A quote older than 15 minutes is skipped. The fill is a later taker buy "
    "within a cent of that ask, not above it, with $25 trading there inside 120 seconds. The "
    "fee is the published taker fee. A game that has already started is not backfilled. One "
    "bet a game."
)

SUN_TEXT = (
    "On Sunday, buy the home team at the 15-minute Kalshi ask. The ask has to be between "
    "5 and 95 cents and no more than 6 cents above the last trade. A quote older than "
    "15 minutes is skipped. The fill is a later taker buy within a cent of that ask, not "
    "above it, with $25 trading there inside 120 seconds. The fee is the published taker "
    "fee. A game that has already started is not backfilled. One bet a game. There is no "
    "stale-price gate on this row. A game that is also a stale travel row, a road "
    "back-to-back, or a home dog is logged under each name, and each row says so."
)

WED_TEXT = (
    "On Wednesday, buy the visitor at the 15-minute Kalshi ask. The ask has to be between "
    "5 and 95 cents and no more than 6 cents above the last trade. A quote older than "
    "15 minutes is skipped. The fill is a later taker buy within a cent of that ask, not "
    "above it, with $25 trading there inside 120 seconds. The fee is the published taker "
    "fee. A game that has already started is not backfilled. One bet a game. There is no "
    "stale-price gate on this row. A game that is also a rested visitor is logged under "
    "both names, and each row says so."
)

FRI_TEXT = (
    "On Friday, buy the visitor at the 15-minute Kalshi ask. The ask has to be between "
    "5 and 95 cents and no more than 6 cents above the last trade. A quote older than "
    "15 minutes is skipped. The fill is a later taker buy within a cent of that ask, not "
    "above it, with $25 trading there inside 120 seconds. The fee is the published taker "
    "fee. A game that has already started is not backfilled. One bet a game. There is no "
    "stale-price gate on this row. A game that is also a rested visitor is logged under "
    "both names, and each row says so."
)

SLATE_TEXT = (
    "Buy the visitor at the 15-minute Kalshi ask when the scheduled faceoff is at or after "
    "00:00 UTC and before 02:00 UTC. That is the 7:00 PM Eastern slate. The ask has to be "
    "between 5 and 95 cents and no more than 6 cents above the last trade. A quote older "
    "than 15 minutes is skipped. The fill is a later taker buy within a cent of that ask, "
    "not above it, with $25 trading there inside 120 seconds. The fee is the published "
    "taker fee. A game that has already started is not backfilled. One bet a game. There "
    "is no stale-price gate on this row. A game that is also a rested visitor, a Wednesday "
    "visitor, or a Friday visitor is logged under each name, and each row says so."
)

MEET_TEXT = (
    "Buy the visitor at the 15-minute Kalshi ask when the visitor lost its previous meeting "
    "with this home team this season. The ask has to be between 5 and 95 cents and no more "
    "than 6 cents above the last trade. A quote older than 15 minutes is skipped. The fill "
    "is a later taker buy within a cent of that ask, not above it, with $25 trading there "
    "inside 120 seconds. The fee is the published taker fee. A game that has already started "
    "is not backfilled. One bet a game. There is no stale-price gate on this row. A game "
    "that is also a rested visitor, a Wednesday visitor, a Friday visitor, or a slate visitor "
    "is logged under each name, and each row says so."
)

EVEN_TEXT = (
    "Buy the visitor at the 15-minute Kalshi ask when both clubs have had the same number "
    "of days off since their previous game this season, and that number is at least two. "
    "The ask has to be between 5 and 95 cents and no more than 6 cents above the last trade. "
    "A quote older than 15 minutes is skipped. The fill is a later taker buy within a cent "
    "of that ask, not above it, with $25 trading there inside 120 seconds. The fee is the "
    "published taker fee. A game that has already started is not backfilled. One bet a game. "
    "There is no stale-price gate on this row. A game that is also a rested visitor, a "
    "Wednesday visitor, a Friday visitor, a slate visitor, or a meeting visitor is logged "
    "under each name, and each row says so."
)

MID_TEXT = (
    "Buy the visitor at the 15-minute Kalshi ask when the visitor's previous game this "
    "season had five or six combined goals. The ask has to be between 5 and 95 cents and "
    "no more than 6 cents above the last trade. A quote older than 15 minutes is skipped. "
    "The fill is a later taker buy within a cent of that ask, not above it, with $25 "
    "trading there inside 120 seconds. The fee is the published taker fee. A game that has "
    "already started is not backfilled. One bet a game. There is no stale-price gate on "
    "this row. A game that is also a rested visitor, a Wednesday visitor, a Friday visitor, "
    "a slate visitor, a meeting visitor, or an even visitor is logged under each name, and "
    "each row says so."
)


def action_for_horn(wall, detected):
    """The second we can act. None when we have not seen the horn yet."""
    if wall is None or detected is None:
        return None
    wall = int(wall)
    detected = int(detected)
    if detected < wall:
        return None
    return detected


def _num(value):
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _px(block, name):
    if not isinstance(block, dict):
        return None
    if block.get(name) is not None:
        return _num(block.get(name))
    return _num(block.get(name + "_dollars"))


def _candles(raw):
    rows = []
    for item in raw or []:
        if isinstance(item, dict) and "end" in item:
            rows.append(item)
            continue
        if not isinstance(item, (list, tuple)) or len(item) < 4:
            continue
        rows.append({"end": int(item[0]), "close": item[1], "ask": item[2], "bid": item[3]})
    rows.sort(key=lambda row: row["end"])
    return rows


def quote_at(candles, action, stale):
    chosen = None
    for row in candles:
        if row["end"] <= action:
            chosen = row
        else:
            break
    if not chosen or chosen.get("ask") is None or chosen.get("close") is None:
        return None
    if action - chosen["end"] > stale:
        return None
    ask = float(chosen["ask"])
    trade = float(chosen["close"])
    if ask < PRICE_LO or ask > PRICE_HI:
        return None
    if ask > trade + ASK_THROUGH + 1e-9:
        return None
    return {"ask": ask, "trade": trade, "end": int(chosen["end"])}


def trade_at(candles, cutoff, stale):
    chosen = None
    for row in candles:
        if row.get("close") is None:
            continue
        if row["end"] <= cutoff:
            chosen = row
        else:
            break
    if not chosen or cutoff - chosen["end"] > stale:
        return None
    return float(chosen["close"])


def taker_fill(trades, action, deadline, limit, stake=STAKE):
    """Buy yes at the posted ask. Later prints within a cent of it, and not above it, count."""
    if deadline <= action or stake <= 0:
        return None
    spent = 0.0
    contracts = 0.0
    last_t = None
    floor = limit - ASK_BAND
    for trade in sorted(trades, key=lambda item: item["t"]):
        if trade.get("side") != "yes":
            continue
        stamp = trade["t"]
        if stamp <= action or stamp > deadline:
            continue
        price = float(trade["p"])
        if price < floor - 1e-9 or price > limit + 1e-9:
            continue
        room = stake - spent
        if room <= 1e-9:
            break
        take = min(float(trade["s"]), room / price)
        if take <= 0:
            continue
        spent += take * price
        contracts += take
        last_t = stamp
        if spent >= stake - 1e-6:
            break
    if contracts <= 0 or spent < stake - 1e-6:
        return None
    price = spent / contracts
    if price < PRICE_LO or price > PRICE_HI:
        return None
    return {"price": price, "t": last_t, "dollars": spent}


def fair_home(strength, home, away, minutes):
    home_rate = live.BASE_PER_MINUTE * math.exp(strength)
    away_rate = live.BASE_PER_MINUTE * math.exp(-strength)
    return live.win_probability(home, away, home_rate, away_rate, minutes, 1.0, 1.0, "reg")


def _replay(date) -> bool:
    return str(date or "") < LIVE_FROM


def _iso(stamp):
    if stamp is None:
        return None
    return datetime.fromtimestamp(int(stamp), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _season(date: str) -> int:
    year, month, _day = (int(part) for part in date.split("-"))
    start = year if month >= 8 else year - 1
    return start * 10000 + (start + 1)


def _zone_hours(abbrev: str, date: str):
    zone = ZONES.get(abbrev)
    if not zone:
        return None
    moment = datetime.fromisoformat(date + "T18:00:00").replace(tzinfo=ZoneInfo(zone))
    return moment.utcoffset().total_seconds() / 3600.0


def _days(earlier: str, later: str) -> int:
    start = datetime.strptime(earlier, "%Y-%m-%d").date()
    end = datetime.strptime(later, "%Y-%m-%d").date()
    return (end - start).days


def _candle_rows(payload):
    rows = []
    for candle in (payload or {}).get("candlesticks") or []:
        try:
            end = int(candle["end_period_ts"])
        except (KeyError, TypeError, ValueError):
            continue
        rows.append([
            end,
            _px(candle.get("price") or {}, "close"),
            _px(candle.get("yes_ask") or {}, "close"),
            _px(candle.get("yes_bid") or {}, "close"),
        ])
    rows.sort()
    return rows


def pull_candles(ticker: str, start: int, end: int):
    relative = f"kalshi/collect/{ticker}-{start}-{end}.json"
    cached = cache.load_json(relative)
    if cached and cached.get("rows") is not None:
        return cached["rows"]
    series = ticker.split("-")[0]
    query = f"start_ts={start}&end_ts={end}&period_interval=1"
    paths = (
        f"historical/markets/{ticker}/candlesticks?{query}",
        f"series/{series}/markets/{ticker}/candlesticks?{query}",
    )
    rows = []
    for path in paths:
        try:
            payload = kalshi._get(f"{kalshi.BASE}/{path}")
        except (RuntimeError, TimeoutError, OSError):
            payload = None
        if payload and payload.get("candlesticks"):
            rows = _candle_rows(payload)
            break
    if rows:
        cache.save_json(relative, {"rows": rows}, pretty=False)
    return rows


def pull_trades(ticker: str, start: int, end: int):
    relative = f"kalshi/collect-trades/{ticker}-{start}-{end}.json"
    cached = cache.load_json(relative)
    if cached:
        return cached.get("trades") or []
    import urllib.parse
    trades = []
    cursor = ""
    for _page in range(4):
        query = f"ticker={urllib.parse.quote(ticker)}&min_ts={start}&max_ts={end}&limit=1000"
        if cursor:
            query += "&cursor=" + urllib.parse.quote(cursor, safe="")
        payload = None
        for root in ("historical/trades", "markets/trades"):
            try:
                payload = kalshi._get(f"{kalshi.BASE}/{root}?{query}")
            except (RuntimeError, TimeoutError, OSError):
                payload = None
            if payload and payload.get("trades"):
                break
        payload = payload or {}
        for row in payload.get("trades") or []:
            parsed = _parse_trade(row)
            if parsed and start < parsed["t"] <= end:
                trades.append(parsed)
        cursor = payload.get("cursor") or ""
        if not cursor or not payload.get("trades"):
            break
    trades.sort(key=lambda item: item["t"])
    if trades:
        cache.save_json(relative, {"trades": trades}, pretty=False)
    return trades


def _parse_trade(row):
    side = (row.get("taker_outcome_side") or row.get("taker_side") or "").lower()
    if side not in ("yes", "no"):
        return None
    raw_count = row.get("count_fp")
    if raw_count is None:
        raw_count = row.get("count")
    try:
        count = float(raw_count)
        yes = float(row["yes_price_dollars"])
        no = float(row["no_price_dollars"])
        moment = datetime.fromisoformat(str(row["created_time"]).replace("Z", "+00:00"))
    except (TypeError, ValueError, KeyError):
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    price = yes if side == "yes" else no
    return {"t": int(moment.timestamp()), "p": price, "s": count, "side": side}


def _espn(event_id: str, use_cache: bool):
    """A live game is fetched every pass. A finished game can sit on disk."""
    relative = f"espn/summary/{event_id}.json"
    if use_cache:
        cached = cache.load_json(relative)
        if isinstance(cached, dict) and cached.get("plays"):
            return cached
    payload = fetch.fetch_json(
        "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/summary?event=" + str(event_id),
        "ESPN",
    )
    if use_cache:
        cache.save_json(relative, payload, pretty=False)
    return payload


def horns_of(summary):
    """Period ends and regulation goal wall clocks. The clock is elapsed."""
    ends = []
    goals = []
    for play in (summary or {}).get("plays") or []:
        kind = ((play.get("type") or {}).get("text") or "")
        period = (play.get("period") or {}).get("number")
        wall = play.get("wallclock")
        if not wall or period is None:
            continue
        try:
            stamp = live._unix(wall)
            period = int(period)
        except (TypeError, ValueError):
            continue
        if kind == "Period End" and period in (1, 2):
            ends.append({
                "period": period,
                "wall": stamp,
                "home": int(play.get("homeScore") or 0),
                "away": int(play.get("awayScore") or 0),
            })
        if play.get("scoringPlay") and period <= 3:
            goals.append(stamp)
    return ends, goals


def _near_goal(goals, start, end) -> bool:
    return any(start <= goal <= end for goal in goals)


def _fee(price: float) -> float:
    return kalshi.taker_fee_on_stake(price, 1.0)


def _row(strategy, game, action, extra):
    date = game.get("gameDate") or (game.get("startTimeUTC") or "")[:10]
    body = {
        "strategy": strategy,
        "game_id": game.get("id"),
        "date": date,
        "away": (game.get("awayTeam") or {}).get("abbrev"),
        "home": (game.get("homeTeam") or {}).get("abbrev"),
        "action": int(action),
        "action_at": _iso(action),
        "filled": False,
        "bet": False,
        "replay": _replay(date),
        "status": "open",
        "fee": 0.0,
    }
    body.update(extra)
    body["action_at"] = _iso(body.get("action"))
    if body.get("detected") is not None:
        body["detected_at"] = _iso(body["detected"])
    if body.get("wall") is not None:
        body["wall_at"] = _iso(body["wall"])
    # The goal-alert summary reads edges. A missing side must not look like a fill.
    if "side" not in body:
        body["side"] = None
    body.setdefault("reason", None)
    return body


def advance_intermission(log, games, now: float) -> None:
    """See period horns and write the row once the fill window can be read."""
    import stopped
    if not stopped.opens(INTERMISSION):
        return
    import alert

    now = int(now)
    box = log.setdefault("collect_horns", {})
    edges = log.setdefault("edges", [])
    for game in games or []:
        state = game.get("gameState") or ""
        if state not in alert.LIVE_STATES and state not in alert.FINAL_STATES:
            continue
        info = alert._book(log, game)
        event_id = info.get("espn_id")
        if not event_id:
            continue
        try:
            summary = _espn(event_id, state in alert.FINAL_STATES)
        except (RuntimeError, TimeoutError, OSError):
            continue
        ends, goals = horns_of(summary)
        for end in ends:
            key = f"{game.get('id')}:{end['period']}"
            record = box.get(key)
            if record is None:
                if now < end["wall"]:
                    continue
                record = {"wall": end["wall"], "detected": now, "done": False}
                box[key] = record
            if record.get("done"):
                continue
            detected = int(record["detected"])
            wall = int(record["wall"])
            action = action_for_horn(wall, detected)
            if action is None or action < detected:
                record["done"] = True
                continue
            final = state in alert.FINAL_STATES
            if now < action + FILL_WAIT and not final:
                continue
            record["done"] = True
            extra = {
                "period": end["period"],
                "wall": wall,
                "detected": detected,
                "home_score": end["home"],
                "away_score": end["away"],
            }
            if detected - wall > LATE_HORN:
                extra["reason"] = "horn seen after the fill window"
                edges.append(_row(INTERMISSION, game, action, extra))
                continue
            if _near_goal(goals, wall - GOAL_SKIP, wall):
                extra["reason"] = "goal in the last 90 seconds"
                edges.append(_row(INTERMISSION, game, action, extra))
                continue
            _finish_horn(edges, game, info, end, action, extra)


def _finish_horn(edges, game, info, end, action, extra) -> None:
    date = game.get("gameDate") or (game.get("startTimeUTC") or "")[:10]
    away = (game.get("awayTeam") or {}).get("abbrev")
    home = (game.get("homeTeam") or {}).get("abbrev")
    try:
        puck = int(datetime.fromisoformat(str(game.get("startTimeUTC")).replace("Z", "+00:00")).timestamp())
    except (TypeError, ValueError):
        extra["reason"] = "no puck time"
        edges.append(_row(INTERMISSION, game, action, extra))
        return
    home_ticker = kalshi.ticker(date, away, home, home)
    away_ticker = kalshi.ticker(date, away, home, away)
    try:
        home_rows = pull_candles(home_ticker, puck - 26 * 3600, puck + 4 * 3600)
        away_rows = pull_candles(away_ticker, puck - 26 * 3600, puck + 4 * 3600)
    except (RuntimeError, TimeoutError, OSError):
        extra["reason"] = "Kalshi candles unavailable"
        edges.append(_row(INTERMISSION, game, action, extra))
        return
    home_c = _candles(home_rows)
    close = trade_at(home_c, puck, REF_FRESH)
    if close is None or not PRICE_LO < close < PRICE_HI:
        extra["reason"] = "no pregame Kalshi price"
        edges.append(_row(INTERMISSION, game, action, extra))
        return
    strength = live.strength_for(close)
    minutes = 40.0 if end["period"] == 1 else 20.0
    model = fair_home(strength, end["home"], end["away"], minutes)
    choices = []
    for bet_home, candles, ticker in ((True, home_c, home_ticker), (False, _candles(away_rows), away_ticker)):
        quote = quote_at(candles, action, LIVE_FRESH)
        if quote is None:
            continue
        fair = model if bet_home else 1.0 - model
        if fair - quote["ask"] >= GAP:
            choices.append((fair - quote["ask"], bet_home, quote, ticker, fair))
    if not choices:
        extra["reason"] = "model is not 4 cents above the ask"
        extra["fair"] = round(model, 4)
        edges.append(_row(INTERMISSION, game, action, extra))
        return
    choices.sort(reverse=True)
    _gap, bet_home, quote, ticker, fair = choices[0]
    try:
        trades = pull_trades(ticker, action, action + FILL_WAIT)
    except (RuntimeError, TimeoutError, OSError):
        extra["reason"] = "trade list unavailable"
        edges.append(_row(INTERMISSION, game, action, extra))
        return
    fill = taker_fill(trades, action, action + FILL_WAIT, quote["ask"])
    extra.update({
        "side": "home" if bet_home else "away",
        "ticker": ticker,
        "fair": round(fair, 4),
        "our_price": quote["ask"],
    })
    if fill is None:
        extra["reason"] = "less than $25 traded at the ask"
        edges.append(_row(INTERMISSION, game, action, extra))
        return
    price = fill["price"]
    extra.update({
        "filled": True,
        "price": round(price, 4),
        "fill_t": fill["t"],
        "fee": _fee(price),
        "reason": None,
    })
    row = _row(INTERMISSION, game, action, extra)
    edges.append(row)
    _mark_one_bet(edges, INTERMISSION)


def _mark_one_bet(edges, strategy) -> None:
    """The earliest fill in a game is the bet. A replay is not."""
    grouped = {}
    for row in edges:
        if row.get("strategy") != strategy or not row.get("filled") or row.get("replay"):
            row["bet"] = False if row.get("strategy") == strategy else row.get("bet")
            continue
        grouped.setdefault(str(row.get("game_id")), []).append(row)
    for rows in grouped.values():
        rows.sort(key=lambda item: (item.get("fill_t") or item.get("action") or 0))
        for index, row in enumerate(rows):
            row["bet"] = index == 0


def settle_intermission(log, games) -> int:
    import alert

    by_id = {}
    for game in games or []:
        by_id[game.get("id")] = game
        by_id[str(game.get("id"))] = game
    graded = 0
    for row in log.get("edges") or []:
        if row.get("strategy") != INTERMISSION or row.get("status") != "open":
            continue
        if not row.get("filled") or row.get("price") is None or not row.get("side"):
            if row.get("reason"):
                row["status"] = "closed"
            continue
        game = by_id.get(row.get("game_id"))
        if not game or (game.get("gameState") or "") not in alert.FINAL_STATES:
            continue
        home = alert._score(game.get("homeTeam"))
        away = alert._score(game.get("awayTeam"))
        if home is None or away is None:
            continue
        won = home > away if row["side"] == "home" else away > home
        row["won"] = bool(won)
        row["home_goals"] = home
        row["away_goals"] = away
        row["profit"] = round(evaluate._bet_profit(row["price"], won) - float(row.get("fee") or 0.0), 4)
        row["status"] = "settled"
        graded += 1
    tally_edges(log)
    return graded


def tally_edges(log) -> None:
    rows = [row for row in (log.get("edges") or []) if row.get("strategy") == INTERMISSION and not row.get("replay")]
    bets = [row for row in rows if row.get("bet")]
    profits = [row["profit"] for row in bets if row.get("status") == "settled" and row.get("profit") is not None]
    money = strategies._money(profits, None, SEED[INTERMISSION])
    summary = log.setdefault("collect_summary", {})
    summary[INTERMISSION] = {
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


def _prior_trip(abbrev: str, date: str, game_id):
    """The visitor's previous game: date and the rink they played in."""
    season = _season(date)
    relative = f"nhl/schedule/{season}/{abbrev}.json"
    payload = cache.load_json(relative)
    if not payload:
        try:
            payload = fetch.fetch_json(
                f"https://api-web.nhle.com/v1/club-schedule-season/{abbrev}/{season}",
                "NHL",
            )
        except (RuntimeError, TimeoutError, OSError):
            return None
        cache.save_json(relative, payload, pretty=False)
    previous = None
    for game in payload.get("games") or []:
        if game.get("gameType") != 2:
            continue
        if str(game.get("id")) == str(game_id):
            continue
        day = game.get("gameDate") or ""
        if not day or day >= date:
            continue
        if (game.get("gameState") or "") not in ("OFF", "FINAL"):
            continue
        if previous is None or day > previous["date"]:
            home = ((game.get("homeTeam") or {}).get("abbrev")) or ""
            previous = {"date": day, "venue": home}
    return previous


def _pregame_base(game, now: int, suffix: str, strategy: str):
    """The shared 15-minute window.

    None before that minute, and none once the listed puck drop has passed
    or the game has left pregame. A pass that arrives after the action
    minute still prices that minute. The quote and the fill both use the
    action time, not the time of this pass.
    """
    start = game.get("startTimeUTC") or ""
    if not start:
        return None
    try:
        puck = int(datetime.fromisoformat(start.replace("Z", "+00:00")).timestamp())
    except ValueError:
        return None
    state = game.get("gameState") or ""
    started = state not in ("FUT", "PRE", "")
    action = puck - PRE_FRESH
    if started or now >= puck or now < action:
        return None
    date = game.get("gameDate") or start[:10]
    return {
        "id": f"{game.get('id')}:{suffix}",
        "strategy": strategy,
        "game_id": game.get("id"),
        "date": date,
        "away": (game.get("awayTeam") or {}).get("abbrev"),
        "home": (game.get("homeTeam") or {}).get("abbrev"),
        "puck": puck,
        "action": action,
        "action_at": _iso(action),
        "side": "home",
        "filled": False,
        "bet": False,
        "replay": _replay(date),
        "status": "open",
        "fee": 0.0,
    }


def _fill_home(base, ticker, puck, action):
    """The stale 2 cent home ask, then the $25 taker fill. Same gate for both pregame rows."""
    base["ticker"] = ticker
    try:
        candles = _candles(pull_candles(ticker, puck - 30 * 3600, puck + 3600))
    except (RuntimeError, TimeoutError, OSError):
        base["reason"] = "Kalshi candles unavailable"
        return base
    now_px = trade_at(candles, action, PRE_FRESH)
    day_px = trade_at(candles, puck - 24 * 3600, REF_FRESH)
    if now_px is None or day_px is None:
        base["reason"] = "no 24-hour or 15-minute trade"
        return base
    if abs(now_px - day_px) > STALE_MOVE + 1e-9:
        base["reason"] = "home price moved more than 2 cents"
        base["move"] = round(now_px - day_px, 4)
        return base
    quote = quote_at(candles, action, PRE_FRESH)
    if quote is None:
        base["reason"] = "15-minute ask is not tradable"
        return base
    try:
        trades = pull_trades(ticker, action, action + FILL_WAIT)
    except (RuntimeError, TimeoutError, OSError):
        base["reason"] = "trade list unavailable"
        return base
    fill = taker_fill(trades, action, action + FILL_WAIT, quote["ask"])
    base["our_price"] = quote["ask"]
    if fill is None:
        base["reason"] = "less than $25 traded at the ask"
        return base
    price = fill["price"]
    base.update({
        "filled": True,
        "bet": not base["replay"],
        "price": round(price, 4),
        "fill_t": fill["t"],
        "fee": _fee(price),
        "reason": None,
    })
    return base


def _played_yesterday(abbrev: str, date: str, game_id) -> bool:
    prior = _prior_trip(abbrev, date, game_id)
    if not prior:
        return False
    return _days(prior["date"], date) == 1


def travel_decision(game, now: int):
    """The travel row, or None when it is not 15 minutes before this puck drop yet."""
    base = _pregame_base(game, now, "travel", TRAVEL)
    if base is None:
        return None
    prior = _prior_trip(base["away"], base["date"], game.get("id"))
    if not prior:
        base["reason"] = "no previous game"
        return base
    days = _days(prior["date"], base["date"])
    away_zone = _zone_hours(prior["venue"], base["date"])
    home_zone = _zone_hours(base["home"], base["date"])
    if away_zone is None or home_zone is None:
        base["reason"] = "no rink zone"
        return base
    zones = abs(away_zone - home_zone)
    base["zones"] = round(zones, 2)
    base["days"] = days
    if zones < 2 or days not in (1, 2):
        base["reason"] = "not a two-zone trip"
        return base
    ticker = kalshi.ticker(base["date"], base["away"], base["home"], base["home"])
    return _fill_home(base, ticker, base["puck"], base["action"])


def road_decision(game, now: int):
    """The home side of a road back-to-back, or None outside the 15-minute window."""
    base = _pregame_base(game, now, "road-b2b", ROAD)
    if base is None:
        return None
    if not _played_yesterday(base["away"], base["date"], game.get("id")):
        base["reason"] = "visitor did not play yesterday"
        return base
    if _played_yesterday(base["home"], base["date"], game.get("id")):
        base["reason"] = "home also played yesterday"
        return base
    ticker = kalshi.ticker(base["date"], base["away"], base["home"], base["home"])
    return _fill_home(base, ticker, base["puck"], base["action"])


def _in_dog_band(ask) -> bool:
    return ask is not None and DOG_LO - 1e-9 <= float(ask) <= DOG_HI + 1e-9


def _apply_dog_band(base):
    """Drop a fill whose ask is outside 20 to 40 cents. The 2 cent gate stays as it was."""
    ask = base.get("our_price")
    if ask is None or _in_dog_band(ask):
        return base
    base["filled"] = False
    base["bet"] = False
    base["reason"] = "home ask is outside 20 to 40 cents"
    base.pop("price", None)
    base.pop("fill_t", None)
    base["fee"] = 0.0
    return base


def visitor_rested(days) -> bool:
    """The visitor's previous game was at least three days ago. An opener is not a bet."""
    return days is not None and days >= 3


def _fill_visitor(base, ticker, action):
    """The visitor ask, with no stale-price gate, then the $25 taker fill."""
    base["ticker"] = ticker
    base["side"] = "away"
    try:
        candles = _candles(pull_candles(ticker, action - 26 * 3600, action + FILL_WAIT + 3600))
    except (RuntimeError, TimeoutError, OSError):
        base["reason"] = "Kalshi candles unavailable"
        return base
    quote = quote_at(candles, action, PRE_FRESH)
    if quote is None:
        base["reason"] = "15-minute ask is not tradable"
        return base
    try:
        trades = pull_trades(ticker, action, action + FILL_WAIT)
    except (RuntimeError, TimeoutError, OSError):
        base["reason"] = "trade list unavailable"
        return base
    fill = taker_fill(trades, action, action + FILL_WAIT, quote["ask"])
    base["our_price"] = quote["ask"]
    if fill is None:
        base["reason"] = "less than $25 traded at the ask"
        return base
    price = fill["price"]
    base.update({
        "filled": True,
        "bet": not base["replay"],
        "price": round(price, 4),
        "fill_t": fill["t"],
        "fee": _fee(price),
        "reason": None,
    })
    return base


def is_sunday_slate(date: str) -> bool:
    """The local slate date is a Sunday. Monday through Saturday are not this rule."""
    try:
        return datetime.strptime(str(date), "%Y-%m-%d").weekday() == 6
    except ValueError:
        return False


def _fill_home_open(base, ticker, action):
    """The home ask, with no stale-price gate, then the $25 taker fill."""
    base["ticker"] = ticker
    base["side"] = "home"
    try:
        candles = _candles(pull_candles(ticker, action - 26 * 3600, action + FILL_WAIT + 3600))
    except (RuntimeError, TimeoutError, OSError):
        base["reason"] = "Kalshi candles unavailable"
        return base
    quote = quote_at(candles, action, PRE_FRESH)
    if quote is None:
        base["reason"] = "15-minute ask is not tradable"
        return base
    try:
        trades = pull_trades(ticker, action, action + FILL_WAIT)
    except (RuntimeError, TimeoutError, OSError):
        base["reason"] = "trade list unavailable"
        return base
    fill = taker_fill(trades, action, action + FILL_WAIT, quote["ask"])
    base["our_price"] = quote["ask"]
    if fill is None:
        base["reason"] = "less than $25 traded at the ask"
        return base
    price = fill["price"]
    base.update({
        "filled": True,
        "bet": not base["replay"],
        "price": round(price, 4),
        "fill_t": fill["t"],
        "fee": _fee(price),
        "reason": None,
    })
    return base


def sunday_home_decision(game, now: int):
    """The Sunday home side at 15 minutes, or None outside that window."""
    base = _pregame_base(game, now, "sunday-home", SUN)
    if base is None:
        return None
    base["replay"] = str(base["date"]) < SUN_FROM
    if not is_sunday_slate(base["date"]):
        base["reason"] = "not a Sunday"
        return base
    ticker = kalshi.ticker(base["date"], base["away"], base["home"], base["home"])
    return _fill_home_open(base, ticker, base["action"])


def _slate_weekday(date: str):
    try:
        return datetime.strptime(str(date), "%Y-%m-%d").weekday()
    except ValueError:
        return None


def is_wednesday_slate(date: str) -> bool:
    return _slate_weekday(date) == 2


def is_friday_slate(date: str) -> bool:
    return _slate_weekday(date) == 4


def _visitor_day_decision(game, now: int, suffix: str, strategy: str, from_date: str, on_day, reason: str):
    """Buy the visitor at 15 minutes on one weekday. No stale-price gate."""
    base = _pregame_base(game, now, suffix, strategy)
    if base is None:
        return None
    base["side"] = "away"
    base["replay"] = str(base["date"]) < from_date
    if not on_day(base["date"]):
        base["reason"] = reason
        return base
    ticker = kalshi.ticker(base["date"], base["away"], base["home"], base["away"])
    return _fill_visitor(base, ticker, base["action"])


def wednesday_visitor_decision(game, now: int):
    """The Wednesday visitor at 15 minutes, or None outside that window."""
    return _visitor_day_decision(
        game, now, "wednesday-visitor", WED, WED_FROM, is_wednesday_slate, "not a Wednesday",
    )


def friday_visitor_decision(game, now: int):
    """The Friday visitor at 15 minutes, or None outside that window."""
    return _visitor_day_decision(
        game, now, "friday-visitor", FRI, FRI_FROM, is_friday_slate, "not a Friday",
    )


def is_main_slate(puck: int) -> bool:
    """00:00 to 02:00 UTC. That is the 7:00 PM Eastern slate."""
    hour = datetime.fromtimestamp(int(puck), timezone.utc).hour
    return hour < 2


def _visitor_lost_meeting(games, home: str, away: str, date: str, game_id) -> bool | None:
    """True when the home club won the last finished meeting before this date.

    None when these clubs have not finished a regular-season game yet. Tonight is skipped.
    """
    latest = None
    for game in games or []:
        if game.get("gameType") != 2:
            continue
        if str(game.get("id")) == str(game_id):
            continue
        day = game.get("gameDate") or ""
        if not day or day >= date:
            continue
        if (game.get("gameState") or "") not in ("OFF", "FINAL"):
            continue
        home_team = game.get("homeTeam") or {}
        away_team = game.get("awayTeam") or {}
        if {home_team.get("abbrev"), away_team.get("abbrev")} != {home, away}:
            continue
        home_score = home_team.get("score")
        away_score = away_team.get("score")
        if home_score is None or away_score is None or home_score == away_score:
            continue
        winner = home_team.get("abbrev") if home_score > away_score else away_team.get("abbrev")
        if latest is None or day > latest[0]:
            latest = (day, winner)
    if latest is None:
        return None
    return latest[1] == home


def visitor_lost_last_meeting(home: str, away: str, date: str, game_id) -> bool | None:
    """The last meeting on the cached season schedule. None when that file is missing."""
    if not home or not away or not date:
        return None
    season = _season(date)
    relative = f"nhl/schedule/{season}/{home}.json"
    payload = cache.load_json(relative)
    if not payload:
        try:
            payload = fetch.fetch_json(
                f"https://api-web.nhle.com/v1/club-schedule-season/{home}/{season}",
                "NHL",
            )
        except (RuntimeError, TimeoutError, OSError):
            return None
        cache.save_json(relative, payload, pretty=False)
    return _visitor_lost_meeting(payload.get("games"), home, away, date, game_id)


def meeting_visitor_decision(game, now: int):
    """The rematch visitor at 15 minutes, or None outside that window."""
    base = _pregame_base(game, now, "meeting-visitor", MEET)
    if base is None:
        return None
    base["side"] = "away"
    base["replay"] = str(base["date"]) < MEET_FROM
    lost = visitor_lost_last_meeting(base["home"], base["away"], base["date"], game.get("id"))
    if lost is None:
        base["reason"] = "no previous meeting"
        return base
    if not lost:
        base["reason"] = "visitor won the last meeting"
        return base
    ticker = kalshi.ticker(base["date"], base["away"], base["home"], base["away"])
    return _fill_visitor(base, ticker, base["action"])


def matched_rest(home_days, away_days) -> bool:
    """Both clubs have the same days off, and that number is at least two."""
    return (
        home_days is not None
        and away_days is not None
        and home_days == away_days
        and home_days >= 2
    )


def even_visitor_decision(game, now: int):
    """The matched-rest visitor at 15 minutes, or None outside that window."""
    base = _pregame_base(game, now, "even-visitor", EVEN)
    if base is None:
        return None
    base["side"] = "away"
    base["replay"] = str(base["date"]) < EVEN_FROM
    home_prior = _prior_trip(base["home"], base["date"], game.get("id"))
    away_prior = _prior_trip(base["away"], base["date"], game.get("id"))
    if not home_prior or not away_prior:
        base["reason"] = "no previous game"
        return base
    home_days = _days(home_prior["date"], base["date"])
    away_days = _days(away_prior["date"], base["date"])
    base["home_days"] = home_days
    base["days"] = away_days
    if not matched_rest(home_days, away_days):
        base["reason"] = "the days off do not match"
        return base
    ticker = kalshi.ticker(base["date"], base["away"], base["home"], base["away"])
    return _fill_visitor(base, ticker, base["action"])


def middle_span(total) -> bool:
    """Five or six combined goals. Anything else, including a missing total, is not this row."""
    return total is not None and 5 <= total <= 6


def _club_schedule(abbrev: str, date: str):
    """This season's games for one club. The cache is used first."""
    season = _season(date)
    relative = f"nhl/schedule/{season}/{abbrev}.json"
    payload = cache.load_json(relative)
    if not payload:
        try:
            payload = fetch.fetch_json(
                f"https://api-web.nhle.com/v1/club-schedule-season/{abbrev}/{season}",
                "NHL",
            )
        except (RuntimeError, TimeoutError, OSError):
            return None
        cache.save_json(relative, payload, pretty=False)
    return payload.get("games") or []


def _previous_total(games, abbrev: str, date: str, game_id):
    """Combined goals in the previous finished regular-season game. Tonight is excluded."""
    previous = None
    for game in games or []:
        if game.get("gameType") != 2:
            continue
        if str(game.get("id")) == str(game_id):
            continue
        day = game.get("gameDate") or ""
        if not day or day >= date:
            continue
        if (game.get("gameState") or "") not in ("OFF", "FINAL"):
            continue
        home = game.get("homeTeam") or {}
        away = game.get("awayTeam") or {}
        if away.get("abbrev") == abbrev:
            scored, allowed = away.get("score"), home.get("score")
        elif home.get("abbrev") == abbrev:
            scored, allowed = home.get("score"), away.get("score")
        else:
            continue
        if previous is None or day > previous["date"]:
            previous = {"date": day, "scored": scored, "allowed": allowed}
    if previous is None or previous["scored"] is None or previous["allowed"] is None:
        return None
    return previous["scored"] + previous["allowed"]


def middle_visitor_decision(game, now: int):
    """The five-or-six visitor at 15 minutes, or None outside that window."""
    base = _pregame_base(game, now, "middle-visitor", MID)
    if base is None:
        return None
    base["side"] = "away"
    base["replay"] = str(base["date"]) < MID_FROM
    games = _club_schedule(base["away"], base["date"])
    if games is None:
        base["reason"] = "no previous game"
        return base
    total = _previous_total(games, base["away"], base["date"], game.get("id"))
    base["previous_total"] = total
    if not middle_span(total):
        base["reason"] = "no previous game" if total is None else "the previous game was not five or six goals"
        return base
    ticker = kalshi.ticker(base["date"], base["away"], base["home"], base["away"])
    return _fill_visitor(base, ticker, base["action"])


def slate_visitor_decision(game, now: int):
    """The 7:00 PM Eastern visitor at 15 minutes, or None outside that window."""
    base = _pregame_base(game, now, "slate-visitor", SLATE)
    if base is None:
        return None
    base["side"] = "away"
    base["replay"] = str(base["date"]) < SLATE_FROM
    if not is_main_slate(base["puck"]):
        base["reason"] = "not the 7:00 PM Eastern slate"
        return base
    ticker = kalshi.ticker(base["date"], base["away"], base["home"], base["away"])
    return _fill_visitor(base, ticker, base["action"])


def rested_visitor_decision(game, now: int):
    """The rested visitor at 15 minutes, or None outside that window."""
    base = _pregame_base(game, now, "rested-visitor", REST)
    if base is None:
        return None
    base["side"] = "away"
    base["replay"] = str(base["date"]) < REST_FROM
    prior = _prior_trip(base["away"], base["date"], game.get("id"))
    if not prior:
        base["reason"] = "no previous game"
        return base
    days = _days(prior["date"], base["date"])
    base["days"] = days
    if not visitor_rested(days):
        base["reason"] = "visitor played fewer than three days ago"
        return base
    ticker = kalshi.ticker(base["date"], base["away"], base["home"], base["away"])
    return _fill_visitor(base, ticker, base["action"])


def home_dog_decision(game, now: int):
    """The home dog at 15 minutes, or None outside that window."""
    base = _pregame_base(game, now, "home-dog", DOG)
    if base is None:
        return None
    ticker = kalshi.ticker(base["date"], base["away"], base["home"], base["home"])
    _fill_home(base, ticker, base["puck"], base["action"])
    return _apply_dog_band(base)


def _fired(row) -> bool:
    """The schedule and the 2 cent gate held. A thin book is still this rule firing."""
    if not row:
        return False
    if row.get("filled"):
        return True
    return row.get("reason") == "less than $25 traded at the ask"


def _stamp_shared(travel_row, road_row) -> bool:
    """Log both. Name the other rule so the two rows are not added as two bets."""
    if not _fired(travel_row) or not _fired(road_row):
        return False
    travel_row["also"] = ROAD
    road_row["also"] = TRAVEL
    return True


def _add_also(row, name: str) -> None:
    current = row.get("also")
    if not current:
        row["also"] = name
        return
    parts = [part.strip() for part in str(current).split(",")]
    if name not in parts:
        row["also"] = f"{current}, {name}"


def _stamp_with_dog(travel_row, road_row, dog_row) -> bool:
    """Name every pregame rule that fired on this game. Do not drop a row."""
    shared = _stamp_shared(travel_row, road_row)
    if not _fired(dog_row):
        return shared
    others = []
    if _fired(travel_row):
        others.append(TRAVEL)
        _add_also(travel_row, DOG)
    if _fired(road_row):
        others.append(ROAD)
        _add_also(road_row, DOG)
    if not others:
        return shared
    dog_row["also"] = ", ".join(others)
    return True


def _stamp_with_sunday(travel_row, road_row, dog_row, sun_row) -> bool:
    """Name Sunday on every home row that also fired. Do not drop a row."""
    if not _fired(sun_row):
        return False
    others = []
    for row, name in ((travel_row, TRAVEL), (road_row, ROAD), (dog_row, DOG)):
        if not _fired(row):
            continue
        others.append(name)
        _add_also(row, SUN)
    if not others:
        return False
    for name in others:
        _add_also(sun_row, name)
    return True


def _stamp_same_side(left, right, left_name: str, right_name: str) -> bool:
    """Name two visitor rows that fired on one game. Do not drop either row."""
    if not _fired(left) or not _fired(right):
        return False
    _add_also(left, right_name)
    _add_also(right, left_name)
    return True


def travel_on_fade(log, games, now: int) -> int:
    """Add the pregame rows inside the 15-minute window. Does not backfill."""
    travel_rows = log.setdefault("travel", [])
    road_rows = log.setdefault("road_b2b", [])
    dog_rows = log.setdefault("home_dog", [])
    rest_rows = log.setdefault("rested_visitor", [])
    sun_rows = log.setdefault("sunday_home", [])
    wed_rows = log.setdefault("wednesday_visitor", [])
    fri_rows = log.setdefault("friday_visitor", [])
    slate_rows = log.setdefault("slate_visitor", [])
    meet_rows = log.setdefault("meeting_visitor", [])
    even_rows = log.setdefault("even_visitor", [])
    mid_rows = log.setdefault("middle_visitor", [])
    travel_by = {row.get("id"): row for row in travel_rows}
    road_by = {row.get("id"): row for row in road_rows}
    dog_by = {row.get("id"): row for row in dog_rows}
    rest_by = {row.get("id"): row for row in rest_rows}
    sun_by = {row.get("id"): row for row in sun_rows}
    wed_by = {row.get("id"): row for row in wed_rows}
    fri_by = {row.get("id"): row for row in fri_rows}
    slate_by = {row.get("id"): row for row in slate_rows}
    meet_by = {row.get("id"): row for row in meet_rows}
    even_by = {row.get("id"): row for row in even_rows}
    mid_by = {row.get("id"): row for row in mid_rows}
    opened = 0
    for game in games or []:
        travel_key = f"{game.get('id')}:travel"
        road_key = f"{game.get('id')}:road-b2b"
        dog_key = f"{game.get('id')}:home-dog"
        rest_key = f"{game.get('id')}:rested-visitor"
        sun_key = f"{game.get('id')}:sunday-home"
        wed_key = f"{game.get('id')}:wednesday-visitor"
        fri_key = f"{game.get('id')}:friday-visitor"
        slate_key = f"{game.get('id')}:slate-visitor"
        meet_key = f"{game.get('id')}:meeting-visitor"
        even_key = f"{game.get('id')}:even-visitor"
        mid_key = f"{game.get('id')}:middle-visitor"
        travel_row = travel_by.get(travel_key)
        road_row = road_by.get(road_key)
        dog_row = dog_by.get(dog_key)
        rest_row = rest_by.get(rest_key)
        sun_row = sun_by.get(sun_key)
        wed_row = wed_by.get(wed_key)
        fri_row = fri_by.get(fri_key)
        slate_row = slate_by.get(slate_key)
        meet_row = meet_by.get(meet_key)
        even_row = even_by.get(even_key)
        mid_row = mid_by.get(mid_key)
        import stopped
        if travel_row is None and stopped.opens(TRAVEL):
            travel_row = travel_decision(game, int(now))
            if travel_row is not None:
                travel_rows.append(travel_row)
                travel_by[travel_key] = travel_row
                opened += 1
        if road_row is None and stopped.opens(ROAD):
            road_row = road_decision(game, int(now))
            if road_row is not None:
                road_rows.append(road_row)
                road_by[road_key] = road_row
                opened += 1
        if dog_row is None and stopped.opens(DOG):
            dog_row = home_dog_decision(game, int(now))
            if dog_row is not None:
                dog_rows.append(dog_row)
                dog_by[dog_key] = dog_row
                opened += 1
        if rest_row is None and stopped.opens(REST):
            rest_row = rested_visitor_decision(game, int(now))
            if rest_row is not None:
                rest_rows.append(rest_row)
                rest_by[rest_key] = rest_row
                opened += 1
        if sun_row is None and stopped.opens(SUN):
            sun_row = sunday_home_decision(game, int(now))
            if sun_row is not None:
                sun_rows.append(sun_row)
                sun_by[sun_key] = sun_row
                opened += 1
        if wed_row is None and stopped.opens(WED):
            wed_row = wednesday_visitor_decision(game, int(now))
            if wed_row is not None:
                wed_rows.append(wed_row)
                wed_by[wed_key] = wed_row
                opened += 1
        if fri_row is None and stopped.opens(FRI):
            fri_row = friday_visitor_decision(game, int(now))
            if fri_row is not None:
                fri_rows.append(fri_row)
                fri_by[fri_key] = fri_row
                opened += 1
        if slate_row is None and stopped.opens(SLATE):
            slate_row = slate_visitor_decision(game, int(now))
            if slate_row is not None:
                slate_rows.append(slate_row)
                slate_by[slate_key] = slate_row
                opened += 1
        if meet_row is None and stopped.opens(MEET):
            meet_row = meeting_visitor_decision(game, int(now))
            if meet_row is not None:
                meet_rows.append(meet_row)
                meet_by[meet_key] = meet_row
                opened += 1
        if even_row is None and stopped.opens(EVEN):
            even_row = even_visitor_decision(game, int(now))
            if even_row is not None:
                even_rows.append(even_row)
                even_by[even_key] = even_row
                opened += 1
        if mid_row is None and stopped.opens(MID):
            mid_row = middle_visitor_decision(game, int(now))
            if mid_row is not None:
                mid_rows.append(mid_row)
                mid_by[mid_key] = mid_row
                opened += 1
        _stamp_with_dog(travel_row, road_row, dog_row)
        _stamp_with_sunday(travel_row, road_row, dog_row, sun_row)
        _stamp_same_side(rest_row, wed_row, REST, WED)
        _stamp_same_side(rest_row, fri_row, REST, FRI)
        _stamp_same_side(rest_row, slate_row, REST, SLATE)
        _stamp_same_side(wed_row, slate_row, WED, SLATE)
        _stamp_same_side(fri_row, slate_row, FRI, SLATE)
        _stamp_same_side(rest_row, meet_row, REST, MEET)
        _stamp_same_side(wed_row, meet_row, WED, MEET)
        _stamp_same_side(fri_row, meet_row, FRI, MEET)
        _stamp_same_side(slate_row, meet_row, SLATE, MEET)
        _stamp_same_side(rest_row, even_row, REST, EVEN)
        _stamp_same_side(wed_row, even_row, WED, EVEN)
        _stamp_same_side(fri_row, even_row, FRI, EVEN)
        _stamp_same_side(slate_row, even_row, SLATE, EVEN)
        _stamp_same_side(meet_row, even_row, MEET, EVEN)
        _stamp_same_side(rest_row, mid_row, REST, MID)
        _stamp_same_side(wed_row, mid_row, WED, MID)
        _stamp_same_side(fri_row, mid_row, FRI, MID)
        _stamp_same_side(slate_row, mid_row, SLATE, MID)
        _stamp_same_side(meet_row, mid_row, MEET, MID)
        _stamp_same_side(even_row, mid_row, EVEN, MID)
    settle_travel(log, games)
    settle_road(log, games)
    settle_home_dog(log, games)
    settle_rested_visitor(log, games)
    settle_sunday_home(log, games)
    settle_wednesday_visitor(log, games)
    settle_friday_visitor(log, games)
    settle_slate_visitor(log, games)
    settle_meeting_visitor(log, games)
    settle_even_visitor(log, games)
    settle_middle_visitor(log, games)
    return opened


def settle_travel(log, games) -> int:
    import alert

    by_id = {}
    for game in games or []:
        by_id[game.get("id")] = game
        by_id[str(game.get("id"))] = game
    graded = 0
    for row in log.get("travel") or []:
        if row.get("status") != "open" or not row.get("filled") or row.get("price") is None:
            if row.get("reason") and row.get("status") == "open" and not row.get("filled"):
                row["status"] = "closed"
            continue
        game = by_id.get(row.get("game_id"))
        if not game or (game.get("gameState") or "") not in alert.FINAL_STATES:
            continue
        home = alert._score(game.get("homeTeam"))
        away = alert._score(game.get("awayTeam"))
        if home is None or away is None:
            continue
        row["won"] = bool(home > away)
        row["home_goals"] = home
        row["away_goals"] = away
        row["profit"] = round(evaluate._bet_profit(row["price"], row["won"]) - float(row.get("fee") or 0.0), 4)
        row["status"] = "settled"
        graded += 1
    rows = [row for row in (log.get("travel") or []) if not row.get("replay")]
    bets = [row for row in rows if row.get("bet")]
    profits = [row["profit"] for row in bets if row.get("status") == "settled" and row.get("profit") is not None]
    money = strategies._money(profits, None, SEED[TRAVEL])
    log["travel_summary"] = {
        "decisions": len(rows),
        "bets": len(bets),
        "fills": sum(1 for row in rows if row.get("filled")),
        "no_fills": sum(1 for row in rows if not row.get("filled")),
        "open": sum(1 for row in bets if row.get("status") == "open"),
        "settled": len(profits),
        "shared": sum(1 for row in rows if row.get("also")),
        "roi": money["roi"],
        "roi_low": money["roi_low"],
        "roi_high": money["roi_high"],
    }
    return graded


def settle_road(log, games) -> int:
    import alert

    by_id = {}
    for game in games or []:
        by_id[game.get("id")] = game
        by_id[str(game.get("id"))] = game
    graded = 0
    for row in log.get("road_b2b") or []:
        if row.get("status") != "open" or not row.get("filled") or row.get("price") is None:
            if row.get("reason") and row.get("status") == "open" and not row.get("filled"):
                row["status"] = "closed"
            continue
        game = by_id.get(row.get("game_id"))
        if not game or (game.get("gameState") or "") not in alert.FINAL_STATES:
            continue
        home = alert._score(game.get("homeTeam"))
        away = alert._score(game.get("awayTeam"))
        if home is None or away is None:
            continue
        row["won"] = bool(home > away)
        row["home_goals"] = home
        row["away_goals"] = away
        row["profit"] = round(evaluate._bet_profit(row["price"], row["won"]) - float(row.get("fee") or 0.0), 4)
        row["status"] = "settled"
        graded += 1
    rows = [row for row in (log.get("road_b2b") or []) if not row.get("replay")]
    bets = [row for row in rows if row.get("bet")]
    profits = [row["profit"] for row in bets if row.get("status") == "settled" and row.get("profit") is not None]
    money = strategies._money(profits, None, SEED[ROAD])
    log["road_b2b_summary"] = {
        "decisions": len(rows),
        "bets": len(bets),
        "fills": sum(1 for row in rows if row.get("filled")),
        "no_fills": sum(1 for row in rows if not row.get("filled")),
        "open": sum(1 for row in bets if row.get("status") == "open"),
        "settled": len(profits),
        "shared": sum(1 for row in rows if row.get("also")),
        "roi": money["roi"],
        "roi_low": money["roi_low"],
        "roi_high": money["roi_high"],
    }
    return graded


def settle_home_dog(log, games) -> int:
    import alert

    by_id = {}
    for game in games or []:
        by_id[game.get("id")] = game
        by_id[str(game.get("id"))] = game
    graded = 0
    for row in log.get("home_dog") or []:
        if row.get("status") != "open" or not row.get("filled") or row.get("price") is None:
            if row.get("reason") and row.get("status") == "open" and not row.get("filled"):
                row["status"] = "closed"
            continue
        game = by_id.get(row.get("game_id"))
        if not game or (game.get("gameState") or "") not in alert.FINAL_STATES:
            continue
        home = alert._score(game.get("homeTeam"))
        away = alert._score(game.get("awayTeam"))
        if home is None or away is None:
            continue
        row["won"] = bool(home > away)
        row["home_goals"] = home
        row["away_goals"] = away
        row["profit"] = round(evaluate._bet_profit(row["price"], row["won"]) - float(row.get("fee") or 0.0), 4)
        row["status"] = "settled"
        graded += 1
    rows = [row for row in (log.get("home_dog") or []) if not row.get("replay")]
    bets = [row for row in rows if row.get("bet")]
    profits = [row["profit"] for row in bets if row.get("status") == "settled" and row.get("profit") is not None]
    money = strategies._money(profits, None, SEED[DOG])
    log["home_dog_summary"] = {
        "decisions": len(rows),
        "bets": len(bets),
        "fills": sum(1 for row in rows if row.get("filled")),
        "no_fills": sum(1 for row in rows if not row.get("filled")),
        "open": sum(1 for row in bets if row.get("status") == "open"),
        "settled": len(profits),
        "shared": sum(1 for row in rows if row.get("also")),
        "roi": money["roi"],
        "roi_low": money["roi_low"],
        "roi_high": money["roi_high"],
    }
    return graded


def settle_rested_visitor(log, games) -> int:
    import alert

    by_id = {}
    for game in games or []:
        by_id[game.get("id")] = game
        by_id[str(game.get("id"))] = game
    graded = 0
    for row in log.get("rested_visitor") or []:
        if row.get("status") != "open" or not row.get("filled") or row.get("price") is None:
            if row.get("reason") and row.get("status") == "open" and not row.get("filled"):
                row["status"] = "closed"
            continue
        game = by_id.get(row.get("game_id"))
        if not game or (game.get("gameState") or "") not in alert.FINAL_STATES:
            continue
        home = alert._score(game.get("homeTeam"))
        away = alert._score(game.get("awayTeam"))
        if home is None or away is None:
            continue
        row["won"] = bool(away > home)
        row["home_goals"] = home
        row["away_goals"] = away
        row["profit"] = round(evaluate._bet_profit(row["price"], row["won"]) - float(row.get("fee") or 0.0), 4)
        row["status"] = "settled"
        graded += 1
    rows = [row for row in (log.get("rested_visitor") or []) if not row.get("replay")]
    bets = [row for row in rows if row.get("bet")]
    profits = [row["profit"] for row in bets if row.get("status") == "settled" and row.get("profit") is not None]
    money = strategies._money(profits, None, SEED[REST])
    log["rested_visitor_summary"] = {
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
    return graded


def settle_sunday_home(log, games) -> int:
    import alert

    by_id = {}
    for game in games or []:
        by_id[game.get("id")] = game
        by_id[str(game.get("id"))] = game
    graded = 0
    for row in log.get("sunday_home") or []:
        if row.get("status") != "open" or not row.get("filled") or row.get("price") is None:
            if row.get("reason") and row.get("status") == "open" and not row.get("filled"):
                row["status"] = "closed"
            continue
        game = by_id.get(row.get("game_id"))
        if not game or (game.get("gameState") or "") not in alert.FINAL_STATES:
            continue
        home = alert._score(game.get("homeTeam"))
        away = alert._score(game.get("awayTeam"))
        if home is None or away is None:
            continue
        row["won"] = bool(home > away)
        row["home_goals"] = home
        row["away_goals"] = away
        row["profit"] = round(evaluate._bet_profit(row["price"], row["won"]) - float(row.get("fee") or 0.0), 4)
        row["status"] = "settled"
        graded += 1
    rows = [row for row in (log.get("sunday_home") or []) if not row.get("replay")]
    bets = [row for row in rows if row.get("bet")]
    profits = [row["profit"] for row in bets if row.get("status") == "settled" and row.get("profit") is not None]
    money = strategies._money(profits, None, SEED[SUN])
    log["sunday_home_summary"] = {
        "decisions": len(rows),
        "bets": len(bets),
        "fills": sum(1 for row in rows if row.get("filled")),
        "no_fills": sum(1 for row in rows if not row.get("filled")),
        "open": sum(1 for row in bets if row.get("status") == "open"),
        "settled": len(profits),
        "shared": sum(1 for row in rows if row.get("also")),
        "roi": money["roi"],
        "roi_low": money["roi_low"],
        "roi_high": money["roi_high"],
    }
    return graded


def _settle_away(log, games, key: str, seed: int) -> int:
    """Grade a visitor moneyline. The home side of that game is a different row."""
    import alert

    by_id = {}
    for game in games or []:
        by_id[game.get("id")] = game
        by_id[str(game.get("id"))] = game
    graded = 0
    for row in log.get(key) or []:
        if row.get("status") != "open" or not row.get("filled") or row.get("price") is None:
            if row.get("reason") and row.get("status") == "open" and not row.get("filled"):
                row["status"] = "closed"
            continue
        game = by_id.get(row.get("game_id"))
        if not game or (game.get("gameState") or "") not in alert.FINAL_STATES:
            continue
        home = alert._score(game.get("homeTeam"))
        away = alert._score(game.get("awayTeam"))
        if home is None or away is None:
            continue
        row["won"] = bool(away > home)
        row["home_goals"] = home
        row["away_goals"] = away
        row["profit"] = round(evaluate._bet_profit(row["price"], row["won"]) - float(row.get("fee") or 0.0), 4)
        row["status"] = "settled"
        graded += 1
    rows = [row for row in (log.get(key) or []) if not row.get("replay")]
    bets = [row for row in rows if row.get("bet")]
    profits = [row["profit"] for row in bets if row.get("status") == "settled" and row.get("profit") is not None]
    money = strategies._money(profits, None, seed)
    log[key + "_summary"] = {
        "decisions": len(rows),
        "bets": len(bets),
        "fills": sum(1 for row in rows if row.get("filled")),
        "no_fills": sum(1 for row in rows if not row.get("filled")),
        "open": sum(1 for row in bets if row.get("status") == "open"),
        "settled": len(profits),
        "shared": sum(1 for row in rows if row.get("also")),
        "roi": money["roi"],
        "roi_low": money["roi_low"],
        "roi_high": money["roi_high"],
    }
    return graded


def settle_wednesday_visitor(log, games) -> int:
    return _settle_away(log, games, "wednesday_visitor", SEED[WED])


def settle_friday_visitor(log, games) -> int:
    return _settle_away(log, games, "friday_visitor", SEED[FRI])


def settle_slate_visitor(log, games) -> int:
    return _settle_away(log, games, "slate_visitor", SEED[SLATE])


def settle_meeting_visitor(log, games) -> int:
    return _settle_away(log, games, "meeting_visitor", SEED[MEET])


def settle_even_visitor(log, games) -> int:
    return _settle_away(log, games, "even_visitor", SEED[EVEN])


def settle_middle_visitor(log, games) -> int:
    return _settle_away(log, games, "middle_visitor", SEED[MID])


def _situation_timeline(pbp: dict) -> dict:
    by_period = {}
    for play in (pbp or {}).get("plays") or []:
        desc = play.get("periodDescriptor") or {}
        if desc.get("periodType") not in (None, "REG"):
            continue
        period = desc.get("number")
        elapsed = live.elapsed_seconds(play.get("timeInPeriod") or "")
        if period is None or elapsed is None:
            continue
        by_period.setdefault(int(period), []).append((elapsed, str(play.get("situationCode") or "")))
    for rows in by_period.values():
        rows.sort()
    return by_period


def _code_at(timeline: dict, period: int, elapsed: int):
    code = None
    for stamp, item in timeline.get(period) or []:
        if stamp <= elapsed:
            code = item
        else:
            break
    return code


def _sheet_plays(summary: dict):
    """ESPN plays with a wall clock. The clock on the sheet is elapsed."""
    rows = []
    goals = []
    for play in (summary or {}).get("plays") or []:
        period = (play.get("period") or {}).get("number")
        wall = play.get("wallclock")
        elapsed = live.elapsed_seconds((play.get("clock") or {}).get("displayValue") or "")
        if not wall or period is None or elapsed is None:
            continue
        try:
            stamp = live._unix(wall)
            period = int(period)
            home = int(play.get("homeScore") or 0)
            away = int(play.get("awayScore") or 0)
        except (TypeError, ValueError):
            continue
        if period < 1 or period > 3:
            continue
        rows.append({
            "period": period,
            "elapsed": elapsed,
            "wall": stamp,
            "home": home,
            "away": away,
        })
        if play.get("scoringPlay"):
            goals.append(stamp)
    return rows, goals


def power_flips(summary: dict, pbp: dict) -> list[dict]:
    """Even strength to a power play, on the first sheet play that shows it."""
    timeline = _situation_timeline(pbp)
    plays, goals = _sheet_plays(summary)
    previous = (1.0, 1.0)
    flips = []
    for play in plays:
        mult = live.situation_multipliers(_code_at(timeline, play["period"], play["elapsed"]))
        if previous == (1.0, 1.0) and (mult[0] == live.PP_RATE or mult[1] == live.PP_RATE):
            flips.append({
                "period": play["period"],
                "elapsed": play["elapsed"],
                "wall": play["wall"],
                "home": play["home"],
                "away": play["away"],
                "home_pp": mult[0] == live.PP_RATE,
                "mult": mult,
                "goal": _near_goal(goals, play["wall"] - 120, play["wall"]),
            })
        previous = mult
    return flips


def _pbp(game_id, use_cache: bool):
    relative = f"nhl/pbp/{game_id}.json"
    if use_cache:
        cached = cache.load_json(relative)
        if isinstance(cached, dict) and cached.get("plays"):
            return cached
    import nhl
    payload = fetch.fetch_json(f"{nhl.NHL_WEB}/v1/gamecenter/{game_id}/play-by-play", "NHL")
    if use_cache and isinstance(payload, dict) and payload.get("plays"):
        cache.save_json(relative, payload, pretty=False)
    return payload


def advance_power(log, games, now: float) -> None:
    """See a power-play whistle and write the row once the fill window can be read."""
    import stopped
    if not stopped.opens(POWER):
        return
    import alert

    now = int(now)
    box = log.setdefault("collect_power", {})
    edges = log.setdefault("edges", [])
    for game in games or []:
        state = game.get("gameState") or ""
        if state not in alert.LIVE_STATES and state not in alert.FINAL_STATES:
            continue
        info = alert._book(log, game)
        event_id = info.get("espn_id")
        if not event_id:
            continue
        final = state in alert.FINAL_STATES
        try:
            summary = _espn(event_id, final)
            pbp = _pbp(game.get("id"), final)
        except (RuntimeError, TimeoutError, OSError):
            continue
        for flip in power_flips(summary, pbp):
            key = f"{game.get('id')}:{flip['wall']}"
            record = box.get(key)
            if record is None:
                if now < flip["wall"]:
                    continue
                record = {"wall": flip["wall"], "detected": now, "done": False}
                box[key] = record
            if record.get("done"):
                continue
            detected = int(record["detected"])
            wall = int(record["wall"])
            action = action_for_horn(wall, detected)
            if action is None or action < detected:
                record["done"] = True
                continue
            if now < action + FILL_WAIT and not final:
                continue
            record["done"] = True
            extra = {
                "period": flip["period"],
                "elapsed": flip["elapsed"],
                "wall": wall,
                "detected": detected,
                "home_score": flip["home"],
                "away_score": flip["away"],
                "side": "home" if flip["home_pp"] else "away",
            }
            if detected - wall > LATE_HORN:
                extra["reason"] = "whistle seen after the fill window"
                edges.append(_row(POWER, game, action, extra))
                continue
            if flip["goal"]:
                extra["reason"] = "goal in the previous two minutes"
                edges.append(_row(POWER, game, action, extra))
                continue
            _finish_power(edges, game, flip, action, extra)
    _mark_one_bet(edges, POWER)
    tally_power(log)


def _finish_power(edges, game, flip, action, extra) -> None:
    date = game.get("gameDate") or (game.get("startTimeUTC") or "")[:10]
    away = (game.get("awayTeam") or {}).get("abbrev")
    home = (game.get("homeTeam") or {}).get("abbrev")
    try:
        puck = int(datetime.fromisoformat(str(game.get("startTimeUTC")).replace("Z", "+00:00")).timestamp())
    except (TypeError, ValueError):
        extra["reason"] = "no puck time"
        edges.append(_row(POWER, game, action, extra))
        return
    minutes = live.minutes_left(flip["period"], flip["elapsed"], "REG")
    if minutes is None or minutes < 1:
        extra["reason"] = "under a minute left"
        edges.append(_row(POWER, game, action, extra))
        return
    home_ticker = kalshi.ticker(date, away, home, home)
    away_ticker = kalshi.ticker(date, away, home, away)
    bet_home = bool(flip["home_pp"])
    ticker = home_ticker if bet_home else away_ticker
    try:
        rows = pull_candles(ticker, puck - 26 * 3600, puck + 4 * 3600)
        home_rows = pull_candles(home_ticker, puck - 26 * 3600, puck + 4 * 3600)
    except (RuntimeError, TimeoutError, OSError):
        extra["reason"] = "Kalshi candles unavailable"
        edges.append(_row(POWER, game, action, extra))
        return
    candles = _candles(rows)
    close = trade_at(_candles(home_rows), puck, REF_FRESH)
    if close is None or not PRICE_LO < close < PRICE_HI:
        extra["reason"] = "no pregame Kalshi price"
        edges.append(_row(POWER, game, action, extra))
        return
    strength = live.strength_for(close)
    home_rate = live.BASE_PER_MINUTE * math.exp(strength)
    away_rate = live.BASE_PER_MINUTE * math.exp(-strength)
    base = live.win_probability(
        flip["home"], flip["away"], home_rate, away_rate, minutes, 1.0, 1.0, "reg",
    )
    home_mult, away_mult = flip["mult"]
    boosted = live.win_probability(
        flip["home"], flip["away"], home_rate, away_rate, minutes, home_mult, away_mult, "reg",
    )
    delta = (boosted - base) if bet_home else ((1.0 - boosted) - (1.0 - base))
    extra["fair_delta"] = round(delta, 4)
    if delta < GAP:
        extra["reason"] = "power-play rates add less than 4 cents"
        edges.append(_row(POWER, game, action, extra))
        return
    pre = trade_at(candles, flip["wall"] - 1, LIVE_FRESH)
    quote = quote_at(candles, action, LIVE_FRESH)
    if pre is None or quote is None:
        extra["reason"] = "no pre-whistle trade or no ask"
        edges.append(_row(POWER, game, action, extra))
        return
    if abs(quote["ask"] - pre) > STALE_MOVE + 1e-9:
        extra["reason"] = "ask moved more than 2 cents from the pre-whistle trade"
        edges.append(_row(POWER, game, action, extra))
        return
    try:
        trades = pull_trades(ticker, action, action + FILL_WAIT)
    except (RuntimeError, TimeoutError, OSError):
        extra["reason"] = "trade list unavailable"
        edges.append(_row(POWER, game, action, extra))
        return
    fill = taker_fill(trades, action, action + FILL_WAIT, quote["ask"])
    extra["our_price"] = quote["ask"]
    extra["ticker"] = ticker
    if fill is None:
        extra["reason"] = "less than $25 traded at the ask"
        edges.append(_row(POWER, game, action, extra))
        return
    price = fill["price"]
    extra.update({
        "filled": True,
        "price": round(price, 4),
        "fill_t": fill["t"],
        "fee": _fee(price),
        "reason": None,
    })
    edges.append(_row(POWER, game, action, extra))


def settle_power(log, games) -> int:
    import alert

    by_id = {}
    for game in games or []:
        by_id[game.get("id")] = game
        by_id[str(game.get("id"))] = game
    graded = 0
    for row in log.get("edges") or []:
        if row.get("strategy") != POWER or row.get("status") != "open":
            continue
        if not row.get("filled") or row.get("price") is None or not row.get("side"):
            if row.get("reason"):
                row["status"] = "closed"
            continue
        game = by_id.get(row.get("game_id"))
        if not game or (game.get("gameState") or "") not in alert.FINAL_STATES:
            continue
        home = alert._score(game.get("homeTeam"))
        away = alert._score(game.get("awayTeam"))
        if home is None or away is None:
            continue
        won = home > away if row["side"] == "home" else away > home
        row["won"] = bool(won)
        row["home_goals"] = home
        row["away_goals"] = away
        row["profit"] = round(evaluate._bet_profit(row["price"], won) - float(row.get("fee") or 0.0), 4)
        row["status"] = "settled"
        graded += 1
    tally_power(log)
    return graded


def tally_power(log) -> None:
    rows = [row for row in (log.get("edges") or []) if row.get("strategy") == POWER and not row.get("replay")]
    bets = [row for row in rows if row.get("bet")]
    profits = [row["profit"] for row in bets if row.get("status") == "settled" and row.get("profit") is not None]
    money = strategies._money(profits, None, SEED[POWER])
    summary = log.setdefault("collect_summary", {})
    summary[POWER] = {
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


def travel_from_watcher(games, now: float, alert_log: dict | None = None) -> None:
    """Write the fade log while the watcher is awake before puck drop.

    The fade job owns the travel rule. It is often asleep at the 15-minute
    mark, and the watcher is already up, so this pass uses the same function.
    Intermission rows are copied across so both strategies sit in that log.
    """
    alert_path = os.environ.get("ALERT_LOG") or ""
    if not alert_path.endswith("alerts.json"):
        return
    path = cache.REPO_ROOT / os.path.dirname(alert_path) / "log.json"
    if not path.exists():
        return
    import json
    log = json.loads(path.read_text(encoding="utf-8"))
    log.setdefault("bets", [])
    log.setdefault("missed", [])
    log.setdefault("runs", [])
    log.setdefault("intermission", [])
    log.setdefault("power_play", [])
    log.setdefault("road_b2b", [])
    log.setdefault("home_dog", [])
    log.setdefault("rested_visitor", [])
    log.setdefault("sunday_home", [])
    log.setdefault("wednesday_visitor", [])
    log.setdefault("friday_visitor", [])
    log.setdefault("slate_visitor", [])
    log.setdefault("meeting_visitor", [])
    log.setdefault("even_visitor", [])
    log.setdefault("middle_visitor", [])
    travel_on_fade(log, games, int(now))
    if alert_log is not None:
        log["intermission"] = [
            row for row in (alert_log.get("edges") or []) if row.get("strategy") == INTERMISSION
        ]
        log["intermission_summary"] = (alert_log.get("collect_summary") or {}).get(INTERMISSION) or {}
        log["power_play"] = [
            row for row in (alert_log.get("edges") or []) if row.get("strategy") == POWER
        ]
        log["power_play_summary"] = (alert_log.get("collect_summary") or {}).get(POWER) or {}
    path.write_text(json.dumps(log, indent=2) + "\n", encoding="utf-8")


def _print_summary(name: str, summary: dict) -> None:
    roi = summary.get("roi")
    roi_text = "not graded yet" if roi is None else f"roi {roi * 100:+.1f}%"
    shared = summary.get("shared") or 0
    overlap = f", {shared} also logged on the other pregame rule" if shared else ""
    print(
        f"{name}: {summary.get('bets') or 0} bets, {summary.get('no_fills') or 0} no-fills, {roi_text}{overlap}",
        flush=True,
    )


def report(log) -> None:
    _print_summary(INTERMISSION, (log.get("collect_summary") or {}).get(INTERMISSION) or {})
    _print_summary(POWER, (log.get("collect_summary") or {}).get(POWER) or {})
    if log.get("travel_summary"):
        _print_summary(TRAVEL, log.get("travel_summary") or {})
    if log.get("road_b2b_summary"):
        _print_summary(ROAD, log.get("road_b2b_summary") or {})
    if log.get("home_dog_summary"):
        _print_summary(DOG, log.get("home_dog_summary") or {})
    if log.get("rested_visitor_summary"):
        _print_summary(REST, log.get("rested_visitor_summary") or {})
    if log.get("sunday_home_summary"):
        _print_summary(SUN, log.get("sunday_home_summary") or {})
    if log.get("wednesday_visitor_summary"):
        _print_summary(WED, log.get("wednesday_visitor_summary") or {})
    if log.get("friday_visitor_summary"):
        _print_summary(FRI, log.get("friday_visitor_summary") or {})
    if log.get("slate_visitor_summary"):
        _print_summary(SLATE, log.get("slate_visitor_summary") or {})
    if log.get("meeting_visitor_summary"):
        _print_summary(MEET, log.get("meeting_visitor_summary") or {})
    if log.get("even_visitor_summary"):
        _print_summary(EVEN, log.get("even_visitor_summary") or {})
    if log.get("middle_visitor_summary"):
        _print_summary(MID, log.get("middle_visitor_summary") or {})


def report_travel(log) -> None:
    _print_summary(TRAVEL, log.get("travel_summary") or {})
    _print_summary(ROAD, log.get("road_b2b_summary") or {})
    _print_summary(DOG, log.get("home_dog_summary") or {})
    _print_summary(REST, log.get("rested_visitor_summary") or {})
    _print_summary(SUN, log.get("sunday_home_summary") or {})
    _print_summary(WED, log.get("wednesday_visitor_summary") or {})
    _print_summary(FRI, log.get("friday_visitor_summary") or {})
    _print_summary(SLATE, log.get("slate_visitor_summary") or {})
    _print_summary(MEET, log.get("meeting_visitor_summary") or {})
    _print_summary(EVEN, log.get("even_visitor_summary") or {})
    _print_summary(MID, log.get("middle_visitor_summary") or {})


def dry_run(now: datetime | None = None) -> int:
    """Tonight's slate. Every printed action time is at or after detection."""
    import paper

    now = now or datetime.now(timezone.utc)
    games = paper._schedule_days(now)
    upcoming = []
    for game in games:
        start = game.get("startTimeUTC") or ""
        if not start:
            continue
        try:
            puck = int(datetime.fromisoformat(start.replace("Z", "+00:00")).timestamp())
        except ValueError:
            continue
        # Tonight is the slate that drops before tomorrow afternoon UTC.
        # Later days in the week feed are not this dry run.
        stamp = int(now.timestamp())
        if puck < stamp - 6 * 3600 or puck > stamp + 18 * 3600:
            continue
        upcoming.append((puck, game))
    upcoming.sort(key=lambda item: item[0])
    print(f"Dry run at {now.isoformat()} for {len(upcoming)} games on tonight's slate")
    print("No period has ended yet. Each line places a horn at the scheduled puck drop and a detection 51 seconds later, the median on the alert log.")
    failures = 0
    for puck, game in upcoming:
        away = game["awayTeam"]["abbrev"]
        home = game["homeTeam"]["abbrev"]
        start = game.get("startTimeUTC")
        state = game.get("gameState")
        # A horn detected 51 seconds after its wall, the median on the ice-paper log.
        wall = puck
        detected = wall + 51
        action = action_for_horn(wall, detected)
        early = action_for_horn(wall, wall - 1)
        ok = action is not None and action >= detected and action >= wall and early is None
        if not ok:
            failures += 1
        print(
            f"  {away} at {home} {start} state {state} "
            f"action {action} >= detection {detected} (wall {wall}) "
            f"{'ok' if ok else 'FAILED'}"
        )
    print(f"action time is at or after detection on {len(upcoming) - failures} of {len(upcoming)} games")
    if failures:
        raise SystemExit("A dry-run action time was earlier than detection.")
    return failures


def dry_run_power() -> int:
    """Every cached power-play whistle. Action time is at or after detection."""
    espn_dir = cache.RAW_DIR / "espn" / "summary"
    pbp_dir = cache.RAW_DIR / "nhl" / "pbp"
    if not espn_dir.exists() or not pbp_dir.exists():
        raise SystemExit("Cached games are not on disk.")
    sheets = {}
    for path in espn_dir.glob("*.json"):
        summary = cache.load_json(f"espn/summary/{path.name}")
        if not isinstance(summary, dict):
            continue
        comp = ((summary.get("header") or {}).get("competitions") or [{}])[0]
        teams = {}
        for side in comp.get("competitors") or []:
            abbrev = live._canon(((side.get("team") or {}).get("abbreviation")) or "")
            teams[side.get("homeAway")] = abbrev
        when = (comp.get("date") or "")[:10]
        if teams.get("away") and teams.get("home") and when:
            sheets[(when, teams["away"], teams["home"])] = summary
    checked = 0
    failures = 0
    games = 0
    for path in sorted(pbp_dir.glob("*.json")):
        pbp = cache.load_json(f"nhl/pbp/{path.name}")
        if not isinstance(pbp, dict) or not pbp.get("plays"):
            continue
        away = live._canon((pbp.get("awayTeam") or {}).get("abbrev") or "")
        home = live._canon((pbp.get("homeTeam") or {}).get("abbrev") or "")
        date = pbp.get("gameDate") or ""
        summary = sheets.get((date, away, home))
        if summary is None and date:
            # The ESPN date is UTC. A late game can fall on the next UTC date.
            year, month, day = (int(part) for part in date.split("-"))
            nxt = (datetime(year, month, day, tzinfo=timezone.utc) + timedelta(days=1)).date().isoformat()
            summary = sheets.get((nxt, away, home))
        if summary is None:
            continue
        games += 1
        for flip in power_flips(summary, pbp):
            wall = flip["wall"]
            detected = wall + 51
            action = action_for_horn(wall, detected)
            early = action_for_horn(wall, wall - 1)
            ok = action is not None and action >= detected and action >= wall and early is None
            checked += 1
            if not ok:
                failures += 1
                print(
                    f"FAILED {away} at {home} {date} wall {wall} action {action} detection {detected}",
                    flush=True,
                )
    print(
        f"Power play dry run: {checked} whistles in {games} cached games, "
        f"action time at or after detection on {checked - failures}",
        flush=True,
    )
    if not checked:
        raise SystemExit("No cached power-play whistles were found.")
    if failures:
        raise SystemExit("A power-play action time was earlier than detection.")
    return failures


ROAD_SAMPLE = (("DET", "NJD"), ("TOR", "DAL"), ("SJS", "LAK"))


def _schedule_view(game) -> dict:
    start = game.get("startTimeUTC") or ""
    puck = int(datetime.fromisoformat(start.replace("Z", "+00:00")).timestamp())
    date = game.get("gameDate") or start[:10]
    away = (game.get("awayTeam") or {}).get("abbrev")
    home = (game.get("homeTeam") or {}).get("abbrev")
    away_prior = _prior_trip(away, date, game.get("id"))
    home_prior = _prior_trip(home, date, game.get("id"))
    away_days = _days(away_prior["date"], date) if away_prior else None
    home_days = _days(home_prior["date"], date) if home_prior else None
    zones = None
    if away_prior:
        away_zone = _zone_hours(away_prior["venue"], date)
        home_zone = _zone_hours(home, date)
        if away_zone is not None and home_zone is not None:
            zones = abs(away_zone - home_zone)
    return {
        "away": away,
        "home": home,
        "date": date,
        "puck": puck,
        "action": puck - PRE_FRESH,
        "state": game.get("gameState") or "",
        "away_days": away_days,
        "home_days": home_days,
        "zones": None if zones is None else round(zones, 2),
        "road": away_days == 1 and home_days != 1,
        "travel": zones is not None and zones >= 2 and away_days in (1, 2),
    }


def dry_run_road(now: datetime | None = None) -> int:
    """Tonight's named slate. Says which pregame rule would fire, and when both would."""
    import paper

    now = now or datetime.now(timezone.utc)
    stamp = int(now.timestamp())
    found = {}
    for game in paper._schedule_days(now):
        away = (game.get("awayTeam") or {}).get("abbrev")
        home = (game.get("homeTeam") or {}).get("abbrev")
        if (away, home) in ROAD_SAMPLE:
            found[(away, home)] = game
    print(f"Road back-to-back dry run at {now.isoformat()}")
    missing = 0
    for away, home in ROAD_SAMPLE:
        game = found.get((away, home))
        if game is None:
            missing += 1
            print(f"  {away} at {home}: not on the schedule feed")
            continue
        view = _schedule_view(game)
        ticker = kalshi.ticker(view["date"], away, home, home)
        try:
            candles = _candles(pull_candles(ticker, view["puck"] - 30 * 3600, view["puck"] + 3600))
        except (RuntimeError, TimeoutError, OSError):
            candles = []
        day_px = trade_at(candles, view["puck"] - 24 * 3600, REF_FRESH)
        posted = stamp >= view["action"]
        cutoff = view["action"] if posted else stamp
        live_px = trade_at(candles, cutoff, PRE_FRESH)
        move = None if day_px is None or live_px is None else live_px - day_px
        stale = move is not None and abs(move) <= STALE_MOVE + 1e-9
        def _verdict(schedule: bool) -> str:
            if not schedule:
                return "would not fire"
            if not posted and move is None:
                return "schedule passes, waiting on the 15-minute trade"
            if not posted and stale:
                return "would fire if the 15-minute trade is still within 2 cents"
            if not posted:
                return "would not fire unless the price is back inside 2 cents at the 15-minute trade"
            if stale:
                return "would fire"
            return "would not fire"

        road_text = _verdict(view["road"])
        travel_text = _verdict(view["travel"])
        road_fire = road_text.startswith("would fire")
        travel_fire = travel_text.startswith("would fire")
        if posted:
            clock = "the 15-minute trade"
        else:
            clock = "the latest trade; the 15-minute trade is not posted yet"
        move_text = "no fresh trade" if move is None else f"{move * 100:+.2f} cents versus the 24-hour trade ({clock})"
        both = ""
        if road_fire and travel_fire:
            both = " Both would fire. Log both, and each row names the other."
        print(
            f"  {away} at {home} {view['date']} state {view['state']} "
            f"action {_iso(view['action'])} "
            f"visitor days {view['away_days']} home days {view['home_days']} zones {view['zones']} "
            f"move {move_text}"
        )
        print(f"    road b2b {road_text}; stale travel {travel_text}.{both}")
    if missing:
        raise SystemExit("A named game was missing from the schedule.")
    return missing


def self_check() -> None:
    if action_for_horn(1_000, 1_051) != 1_051:
        raise RuntimeError("The horn action was not the detection second.")
    if action_for_horn(1_000, 999) is not None:
        raise RuntimeError("A detection before the horn was allowed.")
    if action_for_horn(1_000, 1_051) < 1_051:
        raise RuntimeError("The action time was earlier than detection.")
    early = [{"t": 100, "p": 0.40, "s": 100, "side": "yes"}]
    if taker_fill(early, 120, 200, 0.40) is not None:
        raise RuntimeError("A print before the action counted as a fill.")
    if taker_fill([{"t": 150, "p": 0.30, "s": 200, "side": "yes"}], 120, 200, 0.40) is not None:
        raise RuntimeError("A print well under the ask counted as lifting it.")
    if abs(_fee(0.50) - 0.04) > 1e-9:
        raise RuntimeError("The taker fee moved.")
    if GAP != 0.04 or STALE_MOVE != 0.02 or STAKE != 25 or FILL_WAIT != 120:
        raise RuntimeError("A frozen cutoff moved.")
    if DOG_LO != 0.20 or DOG_HI != 0.40:
        raise RuntimeError("The home-dog price band moved.")
    if not visitor_rested(3) or visitor_rested(2) or visitor_rested(None):
        raise RuntimeError("The rested-visitor day count moved.")
    if REST_FROM != "2026-12-10" or SEED[REST] != 9406:
        raise RuntimeError("The rested-visitor freeze moved.")
    if not is_sunday_slate("2025-10-12") or is_sunday_slate("2025-10-07"):
        raise RuntimeError("The Sunday slate check moved.")
    if SUN_FROM != "2026-12-10" or SEED[SUN] != 9407:
        raise RuntimeError("The Sunday-home freeze moved.")
    if not is_wednesday_slate("2025-10-08") or is_wednesday_slate("2025-10-07"):
        raise RuntimeError("The Wednesday slate check moved.")
    if not is_friday_slate("2025-10-10") or is_friday_slate("2025-10-08"):
        raise RuntimeError("The Friday slate check moved.")
    if WED_FROM != "2026-12-10" or FRI_FROM != "2026-12-10" or SEED[WED] != 9408 or SEED[FRI] != 9409:
        raise RuntimeError("A weekday-visitor freeze moved.")
    seven = int(datetime(2026, 12, 12, 0, 30, tzinfo=timezone.utc).timestamp())
    nine = int(datetime(2026, 12, 12, 2, 0, tzinfo=timezone.utc).timestamp())
    if not is_main_slate(seven) or is_main_slate(nine):
        raise RuntimeError("The 7:00 PM Eastern window moved.")
    if SLATE_FROM != "2026-12-11" or SEED[SLATE] != 9410:
        raise RuntimeError("The slate-visitor freeze moved.")
    if MEET_FROM != "2026-12-12" or SEED[MEET] != 9411:
        raise RuntimeError("The meeting-visitor freeze moved.")
    if EVEN_FROM != "2026-12-13" or SEED[EVEN] != 9412:
        raise RuntimeError("The even-visitor freeze moved.")
    if not matched_rest(2, 2) or not matched_rest(4, 4) or matched_rest(1, 1) or matched_rest(2, 3) or matched_rest(None, 2):
        raise RuntimeError("The matched-rest day count moved.")
    if MID_FROM != "2026-12-14" or SEED[MID] != 9413:
        raise RuntimeError("The middle-visitor freeze moved.")
    if not middle_span(5) or not middle_span(6) or middle_span(4) or middle_span(7) or middle_span(None):
        raise RuntimeError("The five-or-six total moved.")


if __name__ == "__main__":
    import sys
    self_check()
    if "--dry-run-power" in sys.argv:
        dry_run_power()
    elif "--dry-run-road" in sys.argv:
        dry_run_road()
    elif "--dry-run" in sys.argv:
        dry_run()
    else:
        print("paper collect checks passed")
