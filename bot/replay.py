"""Dry-run last night's paper bets and print the orders we would send.

Reads the alert log. Does not send an order. A public price check is
optional and uses no account.
"""

import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if str(_ice_root) not in sys.path:
    sys.path.insert(0, str(_ice_root))
import icepath  # noqa: F401

import bot.run as run
import bot.shadow as shadow

KALSHI = "https://external-api.kalshi.com/trade-api/v2"
CLOB = "https://clob.polymarket.com"


def load_alerts(path: str | None = None) -> dict:
    if path:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    raw = subprocess.check_output(
        ["git", "show", "origin/ice-paper:paper/alerts.json"],
        cwd=str(_ice_root),
    )
    return json.loads(raw)


def bets_on(log: dict, day: str) -> list:
    rows = []
    for row in log.get("edges") or []:
        if not row.get("bet") or row.get("replay"):
            continue
        if row.get("date") != day:
            continue
        rows.append(row)
    for row in log.get("alerts") or []:
        if row.get("price") is None or row.get("status") not in ("open", "settled"):
            continue
        if (row.get("date") or "") != day:
            continue
        copied = dict(row)
        copied.setdefault("strategy", "goal alert")
        rows.append(copied)
    rows.sort(key=lambda row: row.get("action_at") or row.get("fill_at") or "")
    return rows


def latest_day(log: dict) -> str:
    days = [
        row.get("date")
        for row in (log.get("edges") or [])
        if row.get("bet") and not row.get("replay") and row.get("date")
    ]
    return max(days) if days else ""


def _line(entry: dict) -> str:
    order = entry.get("order") or {}
    if entry.get("venue") == "kalshi":
        where = order.get("ticker") or entry.get("market_id")
        book = f"{order.get('side')} {order.get('price')} x {order.get('count')}"
    else:
        where = order.get("token_id") or entry.get("market_id")
        book = f"BUY {order.get('price')} x {order.get('size')}"
    tape = entry.get("book") or {}
    if tape.get("error"):
        seen = f"book {tape['error']}"
    elif tape:
        seen = (
            f"book bid {tape.get('best_bid')} ask {tape.get('best_ask')} "
            f"size_at_limit {tape.get('size_at_limit')} fill {tape.get('likely_fill')}"
        )
    else:
        seen = "book missing"
    return (
        f"{entry.get('kind')}  {entry.get('strategy')}  {entry.get('game')}  "
        f"pays {entry.get('limit_price')}  paper {entry.get('paper_price')}  "
        f"{entry.get('style')}  {where}  {book}  {seen}"
    )


def play(log: dict, rows: list, config: dict) -> list:
    found = []
    for row in rows:
        entry = run.handle(log, row, config=config)
        if entry is not None:
            found.append(entry)
    return found


def _public(url: str) -> dict:
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "ice-paper"},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


def quote_kalshi(ticker: str) -> str:
    payload = _public(f"{KALSHI}/markets/{urllib.parse.quote(ticker)}")
    market = payload.get("market") or payload
    return (
        f"Kalshi {ticker} status {market.get('status')} "
        f"yes_bid {market.get('yes_bid_dollars') or market.get('yes_bid')} "
        f"yes_ask {market.get('yes_ask_dollars') or market.get('yes_ask')}"
    )


def _level(levels, high: bool):
    prices = []
    for level in levels or []:
        try:
            prices.append(float(level.get("price")))
        except (TypeError, ValueError, AttributeError):
            continue
    if not prices:
        return None
    return max(prices) if high else min(prices)


def quote_polymarket(token: str) -> str:
    payload = _public(f"{CLOB}/book?token_id={urllib.parse.quote(token)}")
    bid = _level(payload.get("bids"), True)
    ask = _level(payload.get("asks"), False)
    return f"Polymarket book bid {bid} ask {ask}"


def tonight_polymarket() -> str:
    """The public book for tonight's first NHL moneyline. No account."""
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    request = urllib.request.Request(
        f"https://api-web.nhle.com/v1/schedule/{day}",
        headers={"Accept": "application/json", "User-Agent": "ice-paper"},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        slate = json.loads(response.read().decode("utf-8"))
    game = None
    for week in slate.get("gameWeek") or []:
        for item in week.get("games") or []:
            start = item.get("startTimeUTC") or ""
            if start[:10] == day:
                game = item
                break
        if game:
            break
    if game is None:
        return "No NHL game is listed for today."
    away = game["awayTeam"]["abbrev"].lower()
    home = game["homeTeam"]["abbrev"].lower()
    slug = f"nhl-{away}-{home}-{day}"
    event = _public(f"https://gamma-api.polymarket.com/events?slug={urllib.parse.quote(slug)}")
    events = event if isinstance(event, list) else []
    if not events:
        return f"Polymarket has no event {slug}."
    market = (events[0].get("markets") or [None])[0] or {}
    raw = market.get("clobTokenIds")
    tokens = json.loads(raw) if isinstance(raw, str) else (raw or [])
    if not tokens:
        return f"Polymarket event {slug} has no token."
    tape = shadow.quote({
        "venue": "polymarket",
        "market_id": str(tokens[0]),
        "side": "buy",
        "limit_price": 0.50,
    })
    return f"{away.upper()}@{home.upper()} {json.dumps(tape, sort_keys=True)}"


def main() -> int:
    path = None
    if len(sys.argv) > 1:
        path = sys.argv[1]
    log = load_alerts(path)
    day = latest_day(log)
    rows = bets_on(log, day)
    live = run.load_config()
    print(f"Paper bets on {day}: {len(rows)}")
    print(
        "Live allowlist is "
        + (", ".join(live["allowlist"]) if live["allowlist"] else "empty")
        + f". Mode is {live['mode']}."
    )
    folder = tempfile.mkdtemp(prefix="ice-bot-")
    os.environ["BOT_LOG"] = str(Path(folder) / "empty.json")
    skipped = play(log, rows, live)
    orders = [entry for entry in skipped if entry.get("kind") == "dry-run"]
    print(f"With the live config, {len(orders)} shadow orders and {len(skipped) - len(orders)} skips.")
    for entry in skipped:
        if entry.get("kind") == "dry-run":
            print("  " + _line(entry))
        else:
            print(f"  {entry.get('kind')}: {entry.get('strategy')} {entry.get('game')} ({entry.get('reason')})")
    if orders:
        print("Sample shadow row:")
        print(json.dumps(orders[0], sort_keys=True))

    names = sorted({row.get("strategy") for row in rows if row.get("strategy")})
    proof = dict(live)
    proof["allowlist"] = names
    proof["mode"] = "dry-run"
    os.environ["BOT_LOG"] = str(Path(folder) / "proof.json")
    print()
    print(
        "Proof allowlist is the strategies that bet that night. "
        "It is not saved. Risk caps still apply."
    )
    sent = play(log, rows, proof)
    orders = 0
    for entry in sent:
        if entry.get("kind") == "dry-run":
            orders += 1
            print(_line(entry))
            print("  " + json.dumps(entry.get("order"), sort_keys=True))
        else:
            print(f"  {entry.get('kind')}: {entry.get('strategy')} {entry.get('game')} ({entry.get('reason')})")
    print(f"Would-be orders: {orders}")

    print()
    print("Public market check. No account and no order.")
    ticker = next((row.get("ticker") for row in rows if row.get("ticker")), None)
    if ticker:
        try:
            print(quote_kalshi(ticker))
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
            print(f"Kalshi public read failed: {error.__class__.__name__}")
    token = None
    for row in rows:
        info = (log.get("games") or {}).get(str(row.get("game_id"))) or {}
        token = info.get("token")
        if token:
            break
    try:
        print("Tonight's open Polymarket book: " + tonight_polymarket())
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
        print(f"Polymarket public read failed: {error.__class__.__name__}")
    if token:
        try:
            print("Last night's token: " + quote_polymarket(str(token)))
        except urllib.error.HTTPError:
            print("Last night's Polymarket book is already gone. That market has settled.")
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
            print(f"Polymarket public read failed: {error.__class__.__name__}")
    print(f"Proof log: {os.environ['BOT_LOG']}")
    print(f"Ran at {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
