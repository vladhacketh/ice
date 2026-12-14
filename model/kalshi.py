"""Kalshi NHL game-winner prices from the public API. No key.

The 2025/26 season settled before Kalshi's historical cutoff, so the
candles come from the historical endpoint. A ticker is built from the
away team, the home team, and the local game date. It is not parsed
back out of the concatenated string, because team codes can be two or
three letters.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import math
from datetime import datetime, timezone

import cache
import fetch

BASE = "https://external-api.kalshi.com/trade-api/v2"
SERIES = "KXNHLGAME"

# Kalshi's codes for the four NHL abbreviations that differ.
TEAM_CODE = {
    "LAK": "LA",
    "NJD": "NJ",
    "SJS": "SJ",
    "TBL": "TB",
}

MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")

# Same clock times as the Polymarket ladder, except the listing print.
CLOCKS = (
    ("h24", 24 * 3600),
    ("h12", 12 * 3600),
    ("h6", 6 * 3600),
    ("h3", 3 * 3600),
    ("h1", 3600),
    ("m15", 15 * 60),
    ("close", 0),
)

# Published taker fee for this series: 0.07 * contracts * price * (1 - price),
# rounded up to the next cent. The series file can scale it by a multiplier.
TAKER_COEF = 0.07

# A known regular-season market, used only to see if history is public.
PROBE_TICKER = "KXNHLGAME-25DEC13EDMTOR-TOR"
PROBE_PUCK = 1765670400


def team_code(abbrev: str) -> str:
    return TEAM_CODE.get(abbrev, abbrev)


def ticker(date: str, away_abbrev: str, home_abbrev: str, side_abbrev: str) -> str:
    """Local game date, away team, then home team, then the side we want."""
    year, month, day = date.split("-")
    stamp = f"{year[2:]}{MONTHS[int(month) - 1]}{int(day):02d}"
    return f"{SERIES}-{stamp}{team_code(away_abbrev)}{team_code(home_abbrev)}-{team_code(side_abbrev)}"


def ceil_cent(dollars: float) -> float:
    """Round up to the next cent. A fee of 1.75 cents becomes 2 cents."""
    return math.ceil(dollars * 100.0 - 1e-9) / 100.0


def taker_fee_per_contract(price: float, multiplier: float = 1.0) -> float:
    """Fee for buying one contract at `price`."""
    return ceil_cent(multiplier * TAKER_COEF * price * (1.0 - price))


def taker_fee_on_stake(price: float, multiplier: float = 1.0) -> float:
    """Fee for spending $1 on contracts at `price`.

    One dollar buys 1/price contracts, so the price cancels and the fee
    is the coef times (1 - price), rounded up to the next cent.
    """
    return ceil_cent(multiplier * TAKER_COEF * (1.0 - price))


def price_at(candles: list, cutoff_ts: int) -> tuple:
    """Last trade and last ask at or before `cutoff_ts`.

    A candle whose minute ends after the cutoff is ignored, so a later
    trade cannot leak in. A minute with no trade keeps the previous trade.
    """
    last = None
    ask = None
    for candle in candles:
        if candle["end_period_ts"] > cutoff_ts:
            break
        traded = candle.get("price") or {}
        if traded.get("close") is not None:
            last = float(traded["close"])
        elif traded.get("previous") is not None:
            last = float(traded["previous"])
        yes_ask = candle.get("yes_ask") or {}
        if yes_ask.get("close") is not None:
            ask = float(yes_ask["close"])
    return last, ask


def _get(url: str):
    """Kalshi JSON, or None when the market does not exist."""
    try:
        return fetch.fetch_json(url, "Kalshi")
    except RuntimeError as error:
        text = str(error)
        if "HTTP 404" in text:
            return None
        if "HTTP 401" in text or "HTTP 403" in text:
            raise RuntimeError(
                "Kalshi asked for a login. The public price history is not available, so this strategy stops."
            ) from error
        raise


def _candles(ticker_name: str, start_ts: int, end_ts: int):
    query = f"start_ts={start_ts}&end_ts={end_ts}&period_interval=1"
    historical = f"{BASE}/historical/markets/{ticker_name}/candlesticks?{query}"
    payload = _get(historical)
    if payload is None:
        payload = _get(f"{BASE}/markets/{ticker_name}/candlesticks?{query}")
    return payload


def history_is_public() -> bool:
    """True when the known December 2025 market still returns candles."""
    query = f"start_ts={PROBE_PUCK - 3600}&end_ts={PROBE_PUCK}&period_interval=60"
    payload = _get(f"{BASE}/historical/markets/{PROBE_TICKER}/candlesticks?{query}")
    if not payload or "candlesticks" not in payload:
        return False
    return len(payload["candlesticks"]) > 0


def _fee_schedule() -> dict:
    cached = cache.load_json("kalshi/series.json")
    if cached:
        return cached
    payload = _get(f"{BASE}/series/{SERIES}") or {}
    series = payload.get("series") or payload
    saved = {
        "fee_type": series.get("fee_type"),
        "fee_multiplier": float(series.get("fee_multiplier") or 1),
    }
    cache.save_json("kalshi/series.json", saved, pretty=False)
    return saved


def _puck(game: dict, info: dict | None) -> int:
    text = ""
    if info:
        text = info.get("game_start") or ""
    text = (text or game.get("start") or "").replace(" ", "T")
    if text.endswith("+00"):
        text = text[:-3] + "+00:00"
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return int(moment.timestamp())


def download_markets(games: list[dict], matched: dict) -> dict:
    """Cache one-minute candles for each 2025/26 game. Returns the fee info.

    If the public history is closed, write that down and download nothing.
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    import constants

    print("Kalshi candles")
    try:
        public = history_is_public()
    except RuntimeError as error:
        cache.save_json("kalshi/status.json", {"available": False, "reason": str(error)}, pretty=False)
        print(f"  {error}")
        return {"available": False}
    if not public:
        reason = (
            "Kalshi's public history did not return the December 2025 game we already know. "
            "This strategy stops."
        )
        cache.save_json("kalshi/status.json", {"available": False, "reason": reason}, pretty=False)
        print(f"  {reason}")
        return {"available": False}

    fees = _fee_schedule()
    jobs = []
    for game in games:
        if game["season"] != constants.TEST_SEASON:
            continue
        info = matched.get(game["id"])
        puck = _puck(game, info)
        start = puck - 26 * 3600
        end = puck
        for side in (game["home_abbrev"], game["away_abbrev"]):
            name = ticker(game["date"], game["away_abbrev"], game["home_abbrev"], side)
            relative = f"kalshi/candles/{name}.json"
            cached = cache.load_json(relative)
            if cached and cached.get("start_ts") == start and cached.get("end_ts") == end:
                continue
            jobs.append((relative, name, start, end, puck))

    print(f"  {len(jobs)} markets to fetch")

    def one(job):
        relative, name, start, end, puck = job
        payload = _candles(name, start, end)
        if payload is None:
            saved = {"start_ts": start, "end_ts": end, "puck_ts": puck, "missing": True, "candlesticks": []}
        else:
            if "candlesticks" not in payload:
                raise RuntimeError(f"Kalshi reply for {name} had no candles.")
            saved = {
                "start_ts": start,
                "end_ts": end,
                "puck_ts": puck,
                "missing": False,
                "candlesticks": payload["candlesticks"],
            }
        cache.save_json(relative, saved, pretty=False)
        return relative

    done = 0
    with ThreadPoolExecutor(4) as pool:
        futures = [pool.submit(one, job) for job in jobs]
        for future in as_completed(futures):
            future.result()
            done += 1
            if done % 200 == 0 or done == len(jobs):
                print(f"  fetched {done}/{len(jobs)}")

    status = {"available": True, "reason": "", "fee_type": fees.get("fee_type"), "fee_multiplier": fees.get("fee_multiplier")}
    cache.save_json("kalshi/status.json", status, pretty=False)
    print(f"  fee type {fees.get('fee_type')}, multiplier {fees.get('fee_multiplier')}")
    return status


def load_side(game: dict, side_abbrev: str) -> dict | None:
    """Prices and asks at each clock time, or None if Kalshi has no market."""
    name = ticker(game["date"], game["away_abbrev"], game["home_abbrev"], side_abbrev)
    payload = cache.load_json(f"kalshi/candles/{name}.json")
    if not payload or payload.get("missing"):
        return None
    candles = sorted(payload.get("candlesticks") or [], key=lambda candle: candle["end_period_ts"])
    puck = payload["puck_ts"]
    prices = {}
    asks = {}
    for clock, seconds in CLOCKS:
        last, ask = price_at(candles, puck - seconds)
        prices[clock] = last
        asks[clock] = ask
    return {"prices": prices, "asks": asks}
