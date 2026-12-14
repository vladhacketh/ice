"""Logging gaps: goal prices, fade fair, and the watcher slate. No bets change."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(__file__))

import paper
import slate_due
import webhook


def check(name, ok):
    if not ok:
        raise SystemExit(name)


# DET @ NJD, first goal on 10 Dec 2026. prices_before had Kalshi only.
DETECT = 1796861812
HOME = "736571793879527742451751003542086604716348676768708913463580977078011428865"
AWAY = "736571793879527742451751003542086604716348676768708913463580977078011428864"
CONDITION = "0x01a0e28648661ce4a1241210678a35b1e2000000000000000000000000000000"


def _moment(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def _nhl(away, home, state, start, day, gid):
    return {
        "id": gid,
        "gameType": 2,
        "gameState": state,
        "gameDate": day,
        "startTimeUTC": start,
        "awayTeam": {"abbrev": away},
        "homeTeam": {"abbrev": home},
    }


def test_slate_rolls_at_midnight_eastern():
    # 05:00 UTC is midnight Eastern in December. 04:59 is still the previous slate.
    check("before midnight", slate_due.slate_day(_moment("2026-12-10T04:59:00Z")) == "2026-12-09")
    check("after midnight", slate_due.slate_day(_moment("2026-12-10T05:06:00Z")) == "2026-12-10")
    check("half hour later", slate_due.slate_day(_moment("2026-12-10T05:36:00Z")) == "2026-12-10")


def test_watcher_start_skips_finished_games():
    # The 05:06 and 05:36 starts on 10 Dec 2026 listed these three.
    # DET and TOR were already OFF. SJS was live at 05:06 and final at 05:36.
    games = [
        _nhl("DET", "NJD", "OFF", "2026-12-10T00:00:00Z", "2026-12-09", 2026020496),
        _nhl("TOR", "DAL", "OFF", "2026-12-10T00:30:00Z", "2026-12-09", 2026020497),
        _nhl("SJS", "LAK", "LIVE", "2026-12-10T02:30:00Z", "2026-12-09", 2026020498),
    ]
    now = _moment("2026-12-10T05:06:00Z")
    rows = webhook.watcher_rows(games, now)
    check("live only", [row["game"] for row in rows] == ["SJS@LAK"])
    check("start kept", rows[0]["start"] == "2026-12-10T02:30:00Z")
    finished = [
        _nhl("DET", "NJD", "OFF", "2026-12-10T00:00:00Z", "2026-12-09", 2026020496),
        _nhl("TOR", "DAL", "OFF", "2026-12-10T00:30:00Z", "2026-12-09", 2026020497),
        _nhl("SJS", "LAK", "FINAL", "2026-12-10T02:30:00Z", "2026-12-09", 2026020498),
    ]
    check("all final", webhook.watcher_rows(finished, _moment("2026-12-10T05:36:00Z")) == [])
    # Tonight's game, five minutes out, stays. One that is hours away does not.
    soon = _nhl("WSH", "SEA", "FUT", "2026-12-10T05:10:00Z", "2026-12-10", 2026020509)
    later = _nhl("WSH", "SEA", "FUT", "2026-12-11T00:00:00Z", "2026-12-10", 2026020509)
    named = [row["game"] for row in webhook.watcher_rows(games + [soon, later], now)]
    check("soon stays", named == ["SJS@LAK", "WSH@SEA"])
    # A previous-slate game that is not live is not tonight's list.
    stale = _nhl("DET", "NJD", "PRE", "2026-12-10T05:10:00Z", "2026-12-09", 2026020496)
    check("old slate", webhook.watcher_rows([stale, soon], now) == [
        {"game": "WSH@SEA", "start": "2026-12-10T05:10:00Z"},
    ])
    sent = []
    webhook._started = False
    original = webhook.emit
    webhook.emit = sent.append
    try:
        webhook.watcher_start(games, now)
        webhook.watcher_start(games, now)
    finally:
        webhook.emit = original
        webhook._started = False
    check("one event", len(sent) == 1 and sent[0]["type"] == "watcher_start")
    check("event games", [row["game"] for row in sent[0]["games"]] == ["SJS@LAK"])


def _goal_log():
    goal = {
        "game_id": 2026020496,
        "event_id": 401,
        "away": "DET",
        "home": "NJD",
        "detect_time": DETECT,
        "detect_at": "2026-12-10T00:16:52Z",
        "period": 1,
        "clock": "12:00",
        "home_score": 1,
        "away_score": 0,
        "prices_before": {"kalshi": 0.49},
        "skip": "no fill at the ask",
    }
    log = {
        "goals": [goal],
        "alerts": [],
        "edges": [],
        "games": {
            "2026020496": {
                "token": HOME,
                "away_token": AWAY,
                "condition": CONDITION,
            }
        },
        "fast_state": {
            "2026020496": {
                "tape": [
                    {"t": DETECT - 8, "token": "home", "p": 0.49, "venue": "kalshi"},
                ]
            }
        },
    }
    return log, goal


def _trades(before_price, before_at, after_price=None, after_at=None, token=HOME):
    rows = [{
        "token_id": token,
        "price": before_price,
        "size": 40,
        "timestamp": before_at,
        "side": "BUY",
    }]
    if after_price is not None:
        rows.append({
            "token_id": token,
            "price": after_price,
            "size": 12,
            "timestamp": after_at,
            "side": "BUY",
        })
    return {"data": rows}


def test_goal_prices_use_the_book_and_name_the_source():
    log, goal = _goal_log()
    calls = {"book": 0}

    def fake(url):
        if "/book?" in url:
            calls["book"] += 1
            if calls["book"] == 1:
                return {"error": "HTTP 500"}
            return {
                "bids": [{"price": "0.60", "size": "10"}],
                "asks": [{"price": "0.62", "size": "25"}],
            }
        if "/midpoint" in url:
            return {"error": "HTTP 500"}
        if "/trades?" in url:
            return _trades(0.48, DETECT - 40, 0.55, DETECT + 30)
        return {"error": "not found"}

    original = webhook._read_json
    webhook._read_json = fake
    try:
        webhook.capture_goal_prices(log, DETECT + 5)
        check("before", goal["polymarket_before"] == 0.48)
        check("before source", goal["polymarket_before_source"] == "last_trade")
        check("tape filled", goal["prices_before"]["polymarket"] == 0.48)
        check("kalshi kept", goal["prices_before"]["kalshi"] == 0.49)
        check("not after yet", goal.get("polymarket_after") is None)
        # First after attempt finds no book. The trade is kept, then the ask replaces it.
        webhook.capture_goal_prices(log, DETECT + 65)
        check("trade after", goal["polymarket_after"] == 0.55)
        check("trade source", goal["polymarket_after_source"] == "last_trade")
        webhook.capture_goal_prices(log, DETECT + 85)
        check("ask replaces", goal["polymarket_after"] == 0.62)
        check("ask source", goal["polymarket_after_source"] == "ask")
        webhook.capture_goal_prices(log, DETECT + 110)
        check("ask sticks", goal["polymarket_after"] == 0.62)
    finally:
        webhook._read_json = original
    payload = webhook.goal_event(log, goal)
    check("event before", payload["polymarket_before"] == 0.48)
    check("event after", payload["polymarket_after"] == 0.62)
    check("event source", payload["polymarket_after_source"] == "ask")
    check("no silent reason", payload["polymarket_after_reason"] is None)


def test_away_token_and_a_real_miss():
    info = {"token": HOME, "away_token": AWAY, "condition": CONDITION}
    original = webhook._read_json

    def away(url):
        if "/trades?" in url:
            return _trades(0.40, DETECT - 15, token=AWAY)
        return {"error": "not found"}

    webhook._read_json = away
    try:
        quote = webhook.before_quote(info, [], DETECT, DETECT + 5)
    finally:
        webhook._read_json = original
    check("away flip", quote["price"] == 0.6 and quote["source"] == "last_trade")

    def mid_only(url):
        if "/book?" in url:
            return {"bids": [{"price": "0.58", "size": "12"}], "asks": []}
        if "/midpoint" in url:
            return {"mid": "0.59"}
        return {"error": "not found"}

    webhook._read_json = mid_only
    try:
        quote = webhook._book_quote(HOME)
    finally:
        webhook._read_json = original
    check("mid", quote["price"] == 0.59 and quote["source"] == "mid")

    log, goal = _goal_log()

    def nothing(url):
        return {"error": "not found"}

    webhook._read_json = nothing
    try:
        webhook.capture_goal_prices(log, DETECT + 120)
    finally:
        webhook._read_json = original
    check("before null", goal["polymarket_before"] is None)
    check("before reason", bool(goal["polymarket_before_reason"]))
    check("after null", goal["polymarket_after"] is None)
    check("after reason", goal["polymarket_after_reason"] == "empty book and no last trade")
    payload = webhook.goal_event(log, goal)
    check("event keeps reason", payload["polymarket_after"] is None)
    check("event reason", payload["polymarket_after_reason"] == "empty book and no last trade")


def test_fade_logs_fair_and_liquidity_without_changing_the_ticket():
    # WSH @ SEA on the 10 Dec 2026 log. fair was missing and there was no liquidity.
    puck = 1796956200
    cutoff = puck - paper.ENTRY_SECONDS
    bet = {
        "id": "2026020509:kalshi",
        "book": "kalshi",
        "date": "2026-12-10",
        "away": "WSH",
        "home": "SEA",
        "side": "home",
        "question": "Seattle wins by over 1.5 goals",
        "puck": puck,
        "entry_yes": 0.19,
        "entry_no": 0.81,
        "fee": 0.02,
        "close_yes": None,
        "status": "open",
    }
    game = {
        "id": 2026020509,
        "gameDate": "2026-12-10",
        "awayTeam": {"abbrev": "WSH", "commonName": {"default": "Capitals"}},
        "homeTeam": {"abbrev": "SEA", "commonName": {"default": "Kraken"}},
    }
    check("started still out", paper.should_open(puck, puck - 100, True, False) is False)
    favorite = paper.fade_fair(0.70, "home")
    dog = paper.fade_fair(0.40, "home")
    check("favorite covers more", favorite < dog)
    check("fair is a price", 0 < favorite < 1 and 0 < dog < 1)
    original_price = paper._moneyline_price
    original_prints = paper._spread_prints
    paper._moneyline_price = lambda game, cutoff: (0.62, None)
    paper._spread_prints = lambda game, bet, cutoff: [
        {"t": cutoff - 100, "price": 0.19, "size": 50, "side": "BUY"},
        {"t": cutoff - 40, "price": 0.19, "size": 10, "side": "BUY"},
        {"t": cutoff - 20, "price": 0.50, "size": 100, "side": "BUY"},
        {"timestamp": cutoff + 15, "price": 0.19, "size": 999, "side": "BUY"},
    ]
    try:
        paper._stamp_fade(bet, game, puck)
    finally:
        paper._moneyline_price = original_price
        paper._spread_prints = original_prints
    check("entry held", bet["entry_no"] == 0.81 and bet["entry_yes"] == 0.19 and bet["side"] == "home")
    check("fair set", bet["fair"] == paper.fade_fair(0.62, "home"))
    check("fair is not the price", bet["fair"] != bet["entry_no"])
    check("fair source", bet["fair_source"] == "pregame cover model")
    check("volume", bet["liquidity"] == round(50 * 0.19 + 10 * 0.19, 2))
    check("volume source", bet["liquidity_source"] == "volume")
    saved = paper._public_bet(bet)
    check("saved fair", saved["fair"] == bet["fair"] and saved["liquidity"] == bet["liquidity"])
    bare = paper._public_bet({"id": "old", "book": "kalshi", "entry_no": 0.5})
    check("old bet untouched", "fair" not in bare and "liquidity" not in bare)
    # A print older than an hour is the entry size, not the hour's volume.
    older, source = paper.entry_liquidity(
        [{"t": cutoff - 7200, "price": 0.19, "size": 8}],
        0.19,
        cutoff,
    )
    check("old print", older == round(8 * 0.19, 2) and source == "last trade size")
    missing, missing_source = paper.entry_liquidity([], 0.19, cutoff)
    check("no print", missing is None and missing_source is None)

    sent = []
    original_emit = webhook.emit
    webhook.emit = sent.append
    try:
        webhook.bet({
            "strategy": "puck-line fade",
            "game": "WSH@SEA",
            "market": "kalshi home -1.5",
            "side": "no",
            "price": bet["entry_no"],
            "fair": bet["fair"],
            "liquidity": bet["liquidity"],
            "stake": 1,
        })
    finally:
        webhook.emit = original_emit
    check("bet event", sent[0]["fair"] == bet["fair"] and sent[0]["liquidity"] == bet["liquidity"])
    check("payload", json.dumps(sent[0]))


def main():
    test_slate_rolls_at_midnight_eastern()
    test_watcher_start_skips_finished_games()
    test_goal_prices_use_the_book_and_name_the_source()
    test_away_token_and_a_real_miss()
    test_fade_logs_fair_and_liquidity_without_changing_the_ticket()
    print("log gap checks passed")


if __name__ == "__main__":
    main()
