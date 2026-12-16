"""A goal the NHL takes off the sheet is not bet, and it does not block the next one."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import os
import tempfile
from datetime import datetime, timezone

import alert
import nhl
import paper_periods
import paper_wave8
import webhook
import bot.run as run
import bot.shadow as shadow


def check(ok, message):
    if not ok:
        raise SystemExit(message)


GAME = 2026020539


def _goal_play(event_id, home, away, clock):
    return {
        "typeDescKey": "goal",
        "eventId": event_id,
        "periodDescriptor": {"number": 3, "periodType": "REG"},
        "timeInPeriod": clock,
        "situationCode": "1451" if event_id == 853 else "1551",
        "details": {"homeScore": home, "awayScore": away, "eventOwnerTeamId": 1},
    }


def _sheet(home, away, plays):
    return {
        "homeTeam": {"id": 1, "abbrev": "NJD", "score": home},
        "awayTeam": {"id": 2, "abbrev": "NYR", "score": away},
        "plays": plays,
    }


def _game(home, away):
    return {
        "id": GAME,
        "awayTeam": {"abbrev": "NYR", "score": away},
        "homeTeam": {"abbrev": "NJD", "score": home},
        "gameState": "LIVE",
        "gameDate": "2026-12-15",
    }


def _quiet_book(log, game, now=None, force=False):
    return log.setdefault("games", {}).setdefault(str(game["id"]), {"game_id": game["id"]})


def _quote(_built):
    return {
        "best_bid": 0.89,
        "best_ask": 0.92,
        "bid_size": 100.0,
        "ask_size": 100.0,
        "size_at_limit": 100.0,
        "likely_fill": True,
    }


def test_overturned_goal_is_not_bet_or_the_bet_is_void():
    """NYR@NJD event 853. Score 3-1, then the event is gone and the score is 2-1."""
    sent = []
    original_emit = webhook.emit
    original_book = alert._book
    original_clocks = alert._attach_clocks
    webhook.emit = lambda event: sent.append(event)
    alert._book = _quiet_book
    alert._attach_clocks = lambda log, info: None
    try:
        log = alert.blank_log()
        log["joined"][str(GAME)] = "2026-12-16T00:00:00Z"
        game = _game(3, 1)
        appeared = _sheet(3, 1, [_goal_play(853, 3, 1, "09:41")])
        alert.watch_game(log, game, 1_797_386_904, appeared)
        check(not log["goals"], "the goal was acted on before the second sheet")
        check(log["confirming"] and log["confirming"][0]["event_id"] == 853, "the goal was not held")

        gone = _sheet(2, 1, [
            {
                "typeDescKey": "stoppage",
                "eventId": 45,
                "periodDescriptor": {"number": 3, "periodType": "REG"},
                "timeInPeriod": "09:41",
                "details": {"reason": "referee-or-linesman"},
            },
            {
                "typeDescKey": "faceoff",
                "eventId": 854,
                "periodDescriptor": {"number": 3, "periodType": "REG"},
                "timeInPeriod": "09:41",
                "details": {},
            },
        ])
        game["homeTeam"]["score"] = 2
        alert.watch_game(log, game, 1_797_386_904 + alert.CONFIRM_SECONDS, gone)
        check(not log["goals"], "a goal that failed confirmation was kept")
        check(not log["confirming"], "the dropped goal was still waiting")
        check(not log["edges"] and not log["alerts"], "a bet was opened without confirmation")

        # Confirmed, then the sheet takes it back after a bet was already written.
        log = alert.blank_log()
        log["joined"][str(GAME)] = "2026-12-16T00:00:00Z"
        log["seen"][str(GAME)] = [788]
        log["goals"] = [{
            "game_id": GAME,
            "event_id": 788,
            "detect_at": "2026-12-16T01:58:17Z",
            "detect_time": 1797386297,
            "home_score": 2,
            "away_score": 1,
            "period": 3,
            "period_type": "REG",
            "clock": "04:24",
            "skip": "no fill at the ask",
        }]
        kept = {
            "id": "2026020539:kalshi moneyline:788",
            "game_id": GAME,
            "strategy": "kalshi moneyline",
            "detect_at": "2026-12-16T01:58:17Z",
            "fair": 0.8595,
            "status": "no-fill",
        }
        log["edges"] = [kept]
        game = _game(3, 1)
        still = _sheet(3, 1, [_goal_play(788, 2, 1, "04:24"), _goal_play(853, 3, 1, "09:41")])
        alert.watch_game(log, game, 1_797_386_904, still)
        alert.watch_game(log, game, 1_797_386_904 + alert.CONFIRM_SECONDS, still)
        recorded = [row for row in log["goals"] if row.get("event_id") == 853]
        check(len(recorded) == 1, "a goal that was still on the sheet was not confirmed")
        check(recorded[0].get("status") != "retracted", "a confirmed goal was already retracted")

        bet = {
            "id": "2026020539:kalshi moneyline:853",
            "strategy": "kalshi moneyline",
            "game_id": GAME,
            "away": "NYR",
            "home": "NJD",
            "date": "2026-12-15",
            "side": "home",
            "price": 0.9047,
            "our_price": 0.9047,
            "fair": 0.9847,
            "bet": True,
            "filled": True,
            "status": "open",
            "stake": 50.0,
            "detect_at": "2026-12-16T02:08:24Z",
        }
        log["edges"].append(bet)
        folder = tempfile.mkdtemp(prefix="ice-retract-")
        os.environ["BOT_LOG"] = os.path.join(folder, "log.json")
        os.environ.pop("BOT_ENABLED", None)
        previous_quote = shadow.quote
        shadow.quote = _quote
        dry = run.handle(log, bet, config={
            "mode": "dry-run", "stake": 5, "daily_loss_cap": 20,
            "max_open_exposure": 50, "allowlist": ["kalshi moneyline"],
        }, now=datetime(2026, 12, 16, 2, 10, tzinfo=timezone.utc))
        check(dry["kind"] == "dry-run" and dry["status"] == "open", "the recorded bet was not a dry-run")
        check(dry["paper_price"] == 0.9047, "the dry-run price changed")

        game["homeTeam"]["score"] = 2
        pulled = _sheet(2, 1, [
            _goal_play(788, 2, 1, "04:24"),
            {
                "typeDescKey": "stoppage",
                "eventId": 45,
                "periodDescriptor": {"number": 3, "periodType": "REG"},
                "timeInPeriod": "09:41",
                "details": {"reason": "referee-or-linesman"},
            },
            {
                "typeDescKey": "faceoff",
                "eventId": 854,
                "periodDescriptor": {"number": 3, "periodType": "REG"},
                "timeInPeriod": "09:41",
                "details": {},
            },
        ])
        alert.watch_game(log, game, 1_797_386_904 + 120, pulled)
        shadow.quote = previous_quote

        goal = [row for row in log["goals"] if row.get("event_id") == 853][0]
        check(goal["status"] == "retracted", "the goal was not retracted")
        check(goal.get("retracted_at"), "the retraction has no time")
        check(goal["detect_at"] == recorded[0]["detect_at"], "the retraction replaced detect_at")
        check(goal["home_score"] == 3 and goal["away_score"] == 1, "the retraction replaced the score")
        check(bet["status"] == "void", "the kalshi bet was not void")
        check(bet["fair"] == 0.9847 and bet["price"] == 0.9047, "the void bet lost its price or fair")
        other = [row for row in log["goals"] if row.get("event_id") == 788][0]
        check(other["detect_at"] == "2026-12-16T01:58:17Z", "another goal's detect time moved")
        check(other.get("status") != "retracted", "the earlier goal was retracted")
        check(kept["fair"] == 0.8595 and kept["status"] == "no-fill", "another goal's row was rewritten")
        import bot.logbook as logbook
        saved = logbook.load()
        dry_rows = [row for row in saved["entries"] if row.get("kind") == "dry-run"]
        check(dry_rows and dry_rows[0]["status"] == "void", "the dry-run was not void")
        check(dry_rows[0]["paper_price"] == 0.9047, "the void dry-run lost its price")
        check(any(event.get("type") == "goal retracted" for event in sent), "the webhook did not see goal retracted")

        spy_calls = []

        class Spy:
            def place_order(self, order):
                spy_calls.append("place_order")
                return {"order_id": "x"}

            def balance(self):
                spy_calls.append("balance")
                return 100.0

        os.environ["BOT_ENABLED"] = "true"
        fresh = dict(bet)
        fresh["id"] = "2026020539:puck line:853"
        fresh["strategy"] = "puck line"
        fresh["status"] = "open"
        refused = run.handle(log, fresh, config={
            "mode": "live", "stake": 5, "daily_loss_cap": 20,
            "max_open_exposure": 50, "allowlist": ["puck line"],
        }, now=datetime(2026, 12, 22, 1, 0, tzinfo=timezone.utc), venue=Spy())
        check(refused["reason"] == "goal retracted" and refused["status"] == "void", "a live order was not refused")
        check(spy_calls == [], "a retracted goal opened an order")
    finally:
        webhook.emit = original_emit
        alert._book = original_book
        alert._attach_clocks = original_clocks
        os.environ.pop("BOT_ENABLED", None)
        os.environ.pop("BOT_LOG", None)


def _period_game():
    return {
        "id": GAME,
        "awayTeam": {"abbrev": "NYR"},
        "homeTeam": {"abbrev": "NJD"},
        "gameState": "LIVE",
        "gameDate": "2026-12-15",
    }


def _two_goals(status=None):
    first = {
        "game_id": GAME,
        "event_id": 853,
        "detect_time": 1_000,
        "period": 3,
        "period_type": "REG",
        "clock": "09:41",
        "home_score": 3,
        "away_score": 1,
    }
    if status:
        first["status"] = status
    later = {
        "game_id": GAME,
        "event_id": 890,
        "detect_time": 2_000,
        "goal_time": 2_000,
        "period": 3,
        "period_type": "REG",
        "clock": "12:14",
        "home_score": 2,
        "away_score": 2,
    }
    return first, later


def test_a_retracted_goal_does_not_block_the_next_one():
    """Event 853 missing from a live sheet must not stop event 890."""
    game = _period_game()
    books = {str(GAME): {"complete": True, "winner": {}, "total": {}}}
    original_pbp = paper_periods._pbp
    original_finish = paper_periods._finish_goal
    original_score = paper_periods.period_score
    try:
        blocked = {"edges": [], "goals": [], "period_decided": {}}
        ghost, later = _two_goals()
        paper_periods._pbp = lambda game_id, tapes: {"plays": []}
        paper_periods.period_score = lambda pbp, event_id: None
        paper_periods._one(blocked, game, [ghost, later], None, 10_000, books, {})
        decided = blocked["period_decided"][str(GAME)]
        check("890" not in decided["winner"] and "890" not in decided["total"], "a live miss still decided the next goal")

        calls = []

        def finish(log, game, goal, scored, lam, table, decided, detect, pbp=None, check_book=False):
            calls.append(goal["event_id"])
            event = str(goal["event_id"])
            decided["winner"].append(event)
            decided["total"].append(event)
            return True

        paper_periods._finish_goal = finish
        paper_periods.period_score = lambda pbp, event_id: (3, 1, 1) if str(event_id) == "890" else None
        opened = {"edges": [], "goals": [], "period_decided": {}}
        pulled, nxt = _two_goals("retracted")
        paper_periods._one(opened, game, [pulled, nxt], None, 10_000, books, {})
        decided = opened["period_decided"][str(GAME)]
        check("853" in decided["winner"] and "853" in decided["total"], "the retracted goal was not marked handled")
        check(calls == [890], "the next goal was not decided")
        check(opened["edges"] == [], "a stopped period strategy wrote a row")
    finally:
        paper_periods._pbp = original_pbp
        paper_periods._finish_goal = original_finish
        paper_periods.period_score = original_score

    original_plays = paper_wave8._plays
    original_fetch = nhl.fetch_play_by_play
    original_wave = paper_wave8._finish_goal
    try:
        nhl.fetch_play_by_play = lambda game_id: {"plays": []}
        paper_wave8._plays = lambda game_id, espn_id, tapes: []
        calls = []

        def wave_finish(log, game, goal, others, now, final, pbp, opening, horn):
            if alert.withheld(goal):
                return original_wave(log, game, goal, others, now, final, pbp, opening, horn)
            calls.append(goal["event_id"])
            paper_wave8._seen(log, game["id"])["goals"].append(str(goal["event_id"]))
            return True

        paper_wave8._finish_goal = wave_finish
        log = {"edges": [], "goals": list(_two_goals("retracted")), "wave8_seen": {}, "games": {}}
        paper_wave8._one(log, game, 10_000, {}, {})
        seen = log["wave8_seen"][str(GAME)]["goals"]
        check("853" in seen, "the retracted third-period goal was not marked handled")
        check(calls == [890], "wave 8 did not reach the next goal")
        check(log["edges"] == [], "third-period winner wrote a row for a retracted goal")

        missing = {"edges": [], "goals": [], "wave8_seen": {}, "games": {}}
        ghost, _later = _two_goals()
        held = original_wave(
            missing, game, ghost, [ghost], 10_000, False, {"plays": []}, 0.5, None,
        )
        check(held is False, "a live goal that is still missing was marked handled")
    finally:
        paper_wave8._plays = original_plays
        paper_wave8._finish_goal = original_wave
        nhl.fetch_play_by_play = original_fetch


if __name__ == "__main__":
    test_overturned_goal_is_not_bet_or_the_bet_is_void()
    test_a_retracted_goal_does_not_block_the_next_one()
    print("retracted goal checks passed")
