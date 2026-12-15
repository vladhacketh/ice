"""Closing prices, and the twenty-minute watcher window. No bets are placed."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import os
import tempfile
import time
from datetime import datetime, timezone

os.environ["ALERT_CHAIN_FLAG"] = tempfile.mktemp(prefix="alert-continue-")

import alert
import paper_clv
import slate_due


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def game(state, start, gid=1):
    text = datetime.fromtimestamp(start, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"id": gid, "gameType": 2, "gameState": state, "startTimeUTC": text}


def test_window_is_twenty_minutes():
    now = time.time()
    check(slate_due.LEAD_SECONDS == 20 * 60, "The lead is twenty minutes.")
    check(alert.in_window(game("FUT", now + 5 * 60), now), "Five minutes out is in.")
    check(alert.in_window(game("FUT", now + 15 * 60), now), "Fifteen minutes out is in.")
    check(alert.in_window(game("FUT", now + 20 * 60), now), "Twenty minutes out is in.")
    check(not alert.in_window(game("FUT", now + 21 * 60), now), "Twenty-one minutes out is in.")
    check(not alert.in_window(game("FUT", now + 2 * 3600), now), "Two hours out is not in.")
    check(alert.in_window(game("LIVE", now - 30 * 60), now), "A live game stays in.")
    check(alert.in_window(game("FUT", now - 60), now), "A start that just passed stays in.")
    check(alert.in_window(game("FINAL", now - 3600), now), "A recent final can still be graded.")
    check(not alert.in_window(game("FINAL", now - 7 * 3600), now), "An old final does not keep the job.")
    check(not slate_due.due_state("FINAL", now - 3600, now), "A finished game starts the gate.")
    check(not slate_due.due_state("OFF", now - 3600, now), "An official game starts the gate.")
    check(slate_due.due_state("LIVE", now - 7 * 3600, now), "A live game does not start the gate.")
    check(slate_due.due_state("CRIT", now - 30 * 60, now), "A critical game does not start the gate.")
    check(slate_due.due_state("PRE", now - 60, now), "A pregame past puck drop does not start the gate.")
    check(slate_due.due_state("FUT", now - 60, now), "A listing past puck drop does not start the gate.")
    check(not slate_due.due_state("PRE", now - 7 * 3600, now), "An old pregame starts the gate.")
    check(slate_due.due_state("FUT", now + 5 * 60, now), "The gate agrees on five minutes.")
    check(slate_due.due_state("FUT", now + 15 * 60, now), "The gate agrees on fifteen minutes.")
    check(slate_due.due_state("FUT", now + 20 * 60, now), "The gate agrees on twenty minutes.")
    check(not slate_due.due_state("FUT", now + 21 * 60, now), "The gate starts twenty-one minutes out.")
    check(not slate_due.due_state("FUT", now + 2 * 3600, now), "The gate agrees on two hours.")


def test_a_final_during_the_run_asks_for_the_fade():
    seen = {}
    live = {"id": 7, "gameState": "LIVE"}
    check(not alert.note_final(seen, live), "The first look at a live game was a finish.")
    check(not alert.note_final(seen, {"id": 7, "gameState": "LIVE"}), "A game that stays live was a finish.")
    check(alert.note_final(seen, {"id": 7, "gameState": "OFF"}), "A game that reached OFF was ignored.")
    already = {}
    check(not alert.note_final(already, {"id": 8, "gameState": "FINAL"}), "A game that was already final counted.")
    check(not alert.note_final(already, {"id": 8, "gameState": "FINAL"}), "A game that stayed final counted.")


def test_job_exits_until_the_lead_and_still_chains():
    now = time.time()
    empty = {"pending": [], "edge_waiting": False}
    later = [game("FUT", now + 2 * 3600)]
    check(not alert._still_needed(later, empty, now, now, 1), "A far puck drop does not hold the job.")
    check(alert._still_needed([game("LIVE", now - 60)], empty, now, now, 1), "A live game holds the job.")
    check(
        alert._still_needed(later, {"pending": [{}], "edge_waiting": False}, now, now, 1),
        "An open fill holds the job.",
    )
    flag = alert.CHAIN_FLAG
    if os.path.exists(flag):
        os.remove(flag)
    alert._chain(time.time() - 100, 10, False, 0, later, empty)
    check(not os.path.exists(flag), "A far game does not chain.")
    alert._chain(time.time() - 100, 10, False, 0, [game("LIVE", now - 60)], empty)
    check(os.path.exists(flag), "A live game at the budget chains.")
    check(open(flag, encoding="utf-8").read().strip() == "1", "The chain asks for the next window.")
    os.remove(flag)
    alert._chain(time.time() - 100, 10, False, alert.MAX_CHAIN, [game("LIVE", now - 60)], empty)
    check(not os.path.exists(flag), "The last allowed window does not chain again.")


def _row(fill, price=0.40, **extra):
    text = datetime.fromtimestamp(fill, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    row = {
        "bet": True,
        "replay": False,
        "strategy": "period total",
        "game_id": 1,
        "ticker": "KXNHL1PTOTAL-26DEC06TEST-2",
        "side": "yes",
        "price": price,
        "fill_at": text,
        "period": 1,
        "status": "open",
    }
    row.update(extra)
    return row


def test_clv_uses_the_later_print_and_marks_a_backfill():
    fill = 1_700_000_000
    horn = fill + 1200
    trades = [
        {"t": fill, "p": 0.40},
        {"t": fill + 120, "p": 0.44},
        {"t": fill + 300, "p": 0.50},
        {"t": fill + 301, "p": 0.90},
        {"t": fill + 1000, "p": 0.55},
    ]

    def quotes(contract, start, end):
        check(contract[0] == "kalshi", "A ticker is a Kalshi contract.")
        return [trade for trade in trades if start < trade["t"] <= end]

    def horn_of(log, row, cache):
        del log, cache
        return horn if row.get("period") == 1 else None

    old = _row(fill)
    log = {"edges": [old, {"bet": False, "strategy": "period total", "replay": False}, {"bet": True, "replay": True, "price": 0.2}]}
    paper_clv.stamp(log, horn + 5, quotes, horn_of)
    check(old["price_5m"] == 0.50, f"Five minutes later is 0.50, got {old.get('price_5m')}.")
    check(old["clv_5m"] == 0.10, f"Five-minute CLV is 0.10, got {old.get('clv_5m')}.")
    check(old["price_close"] == 0.55, f"The period-end price is 0.55, got {old.get('price_close')}.")
    check(old["clv"] == 0.15, f"Close CLV is 0.15, got {old.get('clv')}.")
    check(old["clv_backfill"] is True, "An old row is a backfill.")
    check(old["price"] == 0.40, "The fill price stays put.")
    check("price_5m" not in log["edges"][1], "A no-fill is not priced.")
    check("clv" not in log["edges"][2], "A replay is not priced.")


def test_a_fresh_bet_is_not_a_backfill_and_waits_for_the_horn():
    fill = int(time.time()) - 30
    row = _row(fill, strategy="Brand new period market")
    seen = {"calls": 0}

    def quotes(contract, start, end):
        seen["calls"] += 1
        return [{"t": start + 10, "p": 0.42}]

    def horn_of(log, row, cache):
        del log, row, cache
        return None

    paper_clv.stamp({"edges": [row]}, time.time(), quotes, horn_of)
    check(row["clv_backfill"] is False, "A bet from this run is not a backfill.")
    check(seen["calls"] == 0, "Five minutes have not passed, so no quote yet.")
    check(not row.get("price_close_checked"), "No horn yet, so the close waits.")


def test_a_failed_quote_is_retried():
    fill = 1_700_000_000
    row = _row(fill)
    calls = {"n": 0}

    def quotes(contract, start, end):
        del contract, start, end
        calls["n"] += 1
        return None

    paper_clv.stamp({"edges": [row]}, fill + 10_000, quotes, lambda *args: fill + 5000)
    check(calls["n"] == 2, "Both windows ask once.")
    check(not row.get("price_5m_checked"), "A failed quote is not final.")
    paper_clv.stamp({"edges": [row]}, fill + 10_000, quotes, lambda *args: fill + 5000)
    check(calls["n"] == 4, "The next pass tries again.")


def test_new_strategy_with_a_ticker_is_included():
    fill = 1_700_000_000
    row = _row(fill, strategy="Some later rule", ticker="KXNHL2P-26DEC06NEW-HOM", period=2, side="no", price=0.30)

    def quotes(contract, start, end):
        check(contract == ("kalshi", "KXNHL2P-26DEC06NEW-HOM", "no"), f"Unexpected contract {contract}.")
        return [{"t": start + 60, "p": 0.36}]

    paper_clv.stamp({"edges": [row]}, fill + 800, quotes, lambda *args: fill + 700)
    check(row["price_5m"] == 0.36, "A new strategy with a ticker gets the five-minute price.")
    check(row["clv"] == 0.06, "Its close is on the same contract.")


def main():
    test_window_is_twenty_minutes()
    test_a_final_during_the_run_asks_for_the_fade()
    test_job_exits_until_the_lead_and_still_chains()
    test_clv_uses_the_later_print_and_marks_a_backfill()
    test_a_fresh_bet_is_not_a_backfill_and_waits_for_the_horn()
    test_a_failed_quote_is_retried()
    test_new_strategy_with_a_ticker_is_included()
    print("clv and window checks passed")


if __name__ == "__main__":
    main()
