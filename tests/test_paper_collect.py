"""The two collecting rules keep the frozen cutoffs and the detection clock."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import ast
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import paper_collect
import paper_merge


def check(ok, message):
    if not ok:
        raise SystemExit(message)


def test_action_is_the_detection():
    paper_collect.self_check()
    wall = 1_700_000_000
    detected = wall + 51
    action = paper_collect.action_for_horn(wall, detected)
    check(action == detected, "the action time was not the detection second")
    check(action >= detected and action >= wall, "the action time was earlier than detection")
    check(paper_collect.action_for_horn(wall, wall) == wall, "a horn seen on its own second was refused")
    check(paper_collect.action_for_horn(wall, wall - 1) is None, "a future horn was treated as seen")


def test_fill_does_not_use_the_detection_print():
    on_the_second = [{"t": 200, "p": 0.40, "s": 100, "side": "yes"}]
    check(paper_collect.taker_fill(on_the_second, 200, 320, 0.40) is None, "the print on the action second counted")
    later = [{"t": 201, "p": 0.40, "s": 100, "side": "yes"}]
    fill = paper_collect.taker_fill(later, 200, 320, 0.40)
    check(fill is not None and fill["t"] == 201, "a later print at the ask did not fill")
    check(
        paper_collect.taker_fill([{"t": 250, "p": 0.41, "s": 100, "side": "yes"}], 200, 320, 0.40) is None,
        "a print above the ask counted",
    )


def test_one_bet_is_the_earliest_fill():
    edges = [
        {"strategy": "intermission", "game_id": 1, "filled": True, "replay": False, "fill_t": 300, "bet": False},
        {"strategy": "intermission", "game_id": 1, "filled": True, "replay": False, "fill_t": 200, "bet": False},
        {"strategy": "goal alert", "game_id": 1, "filled": True, "bet": True},
    ]
    paper_collect._mark_one_bet(edges, "intermission")
    check(edges[1]["bet"] is True, "the later horn was the bet")
    check(edges[0]["bet"] is False, "both horns counted")
    check(edges[2]["bet"] is True, "another strategy was cleared")


def test_power_play_action_is_the_detection():
    wall = 1_700_000_300
    summary = {"plays": [
        {
            "type": {"text": "Faceoff"},
            "period": {"number": 1},
            "clock": {"displayValue": "0:00"},
            "wallclock": "2023-11-14T22:13:20Z",
            "homeScore": 0,
            "awayScore": 0,
        },
        {
            "type": {"text": "Penalty"},
            "period": {"number": 1},
            "clock": {"displayValue": "5:00"},
            "wallclock": "2023-11-14T22:18:20Z",
            "homeScore": 0,
            "awayScore": 0,
        },
    ]}
    # 1551 is even strength. 1451 is a home power play.
    pbp = {"plays": [
        {"periodDescriptor": {"number": 1, "periodType": "REG"}, "timeInPeriod": "0:00", "situationCode": "1551"},
        {"periodDescriptor": {"number": 1, "periodType": "REG"}, "timeInPeriod": "5:00", "situationCode": "1451"},
    ]}
    flips = paper_collect.power_flips(summary, pbp)
    check(len(flips) == 1, "the even-strength sheet was called a power play")
    check(flips[0]["home_pp"] is True, "1451 was not a home power play")
    detected = flips[0]["wall"] + 51
    action = paper_collect.action_for_horn(flips[0]["wall"], detected)
    check(action is not None and action >= detected and action >= flips[0]["wall"], "the power-play action was earlier than detection")
    check(paper_collect.action_for_horn(flips[0]["wall"], flips[0]["wall"] - 1) is None, "a future whistle was treated as seen")
    check(flips[0]["wall"] == wall or flips[0]["wall"] > 0, "the whistle had no wall clock")


def test_both_rules_are_logged_and_named():
    travel = {"filled": True, "reason": None}
    road = {"filled": False, "reason": "less than $25 traded at the ask"}
    check(paper_collect._stamp_shared(travel, road) is True, "both fires were not named")
    check(travel["also"] == "road b2b", "the travel row did not name the road back-to-back")
    check(road["also"] == "stale travel", "the road row did not name stale travel")
    quiet = {"reason": "not a two-zone trip", "filled": False}
    other = {"filled": True, "reason": None}
    check(paper_collect._stamp_shared(quiet, other) is False, "a trip that did not qualify was marked as shared")
    check("also" not in quiet and "also" not in other, "a one-rule game was marked as both")


def test_home_dog_rejects_an_ask_above_40_cents():
    wide = {"our_price": 0.55, "filled": True, "bet": True, "price": 0.55, "fill_t": 10, "fee": 0.02, "reason": None}
    paper_collect._apply_dog_band(wide)
    check(wide["filled"] is False, "a 55 cent ask stayed a home dog")
    check(wide["reason"] == "home ask is outside 20 to 40 cents", "the band reason was missing")
    check(paper_collect._fired(wide) is False, "an ask outside the band counted as a fire")
    dog = {"our_price": 0.33, "filled": True, "bet": True, "reason": None}
    paper_collect._apply_dog_band(dog)
    check(dog["filled"] is True, "a 33 cent ask was dropped")
    travel = {"filled": True, "reason": None}
    road = {"reason": "not a two-zone trip", "filled": False}
    home = {"filled": True, "reason": None}
    check(paper_collect._stamp_with_dog(travel, road, home) is True, "the home dog and travel were not named")
    check(travel["also"] == "home dog", "the travel row did not name the home dog")
    check(home["also"] == "stale travel", "the home dog did not name stale travel")
    check("also" not in road, "a rule that did not fire was named")


def test_a_late_pregame_uses_the_action_ask_and_stops_at_puck():
    """A pass after the action minute still prices that minute, and never the later ask.

    Eight to fourteen minutes late is still before puck drop. The candle
    that ends at the action time is the quote. A candle from the pass
    itself is not. At puck drop, and after it, there is no row.
    """
    from datetime import datetime, timezone

    puck = int(datetime(2026, 12, 15, 0, 30, tzinfo=timezone.utc).timestamp())
    action = puck - 15 * 60
    late = puck - 60
    game = {
        "id": 99,
        "gameDate": "2026-12-14",
        "startTimeUTC": "2026-12-15T00:30:00Z",
        "gameState": "PRE",
        "awayTeam": {"abbrev": "EDM"},
        "homeTeam": {"abbrev": "MTL"},
    }
    candles = [
        [action, 0.40, 0.42, 0.39],
        [late, 0.70, 0.80, 0.69],
    ]
    trades = [
        {"t": action + 30, "side": "yes", "p": 0.42, "s": 100},
        {"t": late, "side": "yes", "p": 0.80, "s": 100},
    ]
    original_candles = paper_collect.pull_candles
    original_trades = paper_collect.pull_trades

    def fake_candles(*_args, **_kwargs):
        return candles

    def fake_trades(*_args, **_kwargs):
        return trades

    paper_collect.pull_candles = fake_candles
    paper_collect.pull_trades = fake_trades
    try:
        row = paper_collect.slate_visitor_decision(game, late)
        check(row is not None, "a pass one minute before puck drop was skipped")
        check(row["our_price"] == 0.42, "the later ask was used")
        check(row.get("price") == 0.42, "the later trade was the fill")
        check(row["fill_t"] == action + 30, "the fill was not the print after the action minute")
        check(paper_collect.slate_visitor_decision(game, action + 8 * 60)["our_price"] == 0.42, "eight minutes late used a later ask")
        only_later = [[late, 0.70, 0.80, 0.69]]

        def later_only(*_args, **_kwargs):
            return only_later

        paper_collect.pull_candles = later_only
        missed = paper_collect.slate_visitor_decision(game, late)
        check(missed is not None, "a pass with no action candle was dropped")
        check(missed.get("filled") is not True, "the current ask was bought")
        check(missed.get("our_price") != 0.80, "the current ask was stored")
        check(missed.get("reason") == "15-minute ask is not tradable", "the miss reason was wrong")
        check(paper_collect.slate_visitor_decision(game, puck) is None, "the puck-drop second was bet")
        check(paper_collect.slate_visitor_decision(game, puck + 30) is None, "after puck drop was bet")
    finally:
        paper_collect.pull_candles = original_candles
        paper_collect.pull_trades = original_trades


def test_a_started_game_is_not_backfilled():
    game = {
        "id": 9,
        "gameDate": "2026-12-09",
        "startTimeUTC": "2026-12-10T00:00:00Z",
        "gameState": "LIVE",
        "awayTeam": {"abbrev": "EDM"},
        "homeTeam": {"abbrev": "TOR"},
    }
    # 15 minutes before puck is 2026-12-09 23:45 UTC. A live game is already started.
    now = 1_765_324_500
    check(paper_collect.travel_decision(game, now) is None, "a started game was backfilled")
    check(paper_collect.road_decision(game, now) is None, "a started road back-to-back was backfilled")
    check(paper_collect.home_dog_decision(game, now) is None, "a started home dog was backfilled")
    check(paper_collect.rested_visitor_decision(game, now) is None, "a started rested visitor was backfilled")
    check(paper_collect.sunday_home_decision(game, now) is None, "a started Sunday home was backfilled")
    check(paper_collect.wednesday_visitor_decision(game, now) is None, "a started Wednesday visitor was backfilled")
    check(paper_collect.friday_visitor_decision(game, now) is None, "a started Friday visitor was backfilled")
    check(paper_collect.slate_visitor_decision(game, now) is None, "a started slate visitor was backfilled")
    check(paper_collect.meeting_visitor_decision(game, now) is None, "a started meeting visitor was backfilled")
    check(paper_collect.even_visitor_decision(game, now) is None, "a started even visitor was backfilled")
    check(paper_collect.middle_visitor_decision(game, now) is None, "a started middle visitor was backfilled")


def test_rested_visitor_needs_three_days():
    check(paper_collect.visitor_rested(3) is True, "three days was not enough")
    check(paper_collect.visitor_rested(4) is True, "four days was not enough")
    check(paper_collect.visitor_rested(2) is False, "two days counted as rested")
    check(paper_collect.visitor_rested(1) is False, "a back-to-back counted as rested")
    check(paper_collect.visitor_rested(None) is False, "an opener counted as rested")
    check(paper_collect.REST_FROM == "2026-12-10", "the rested visitor start date moved")
    check(paper_collect.SEED[paper_collect.REST] == 9406, "the rested visitor seed moved")


def test_sunday_home_is_sunday_only():
    check(paper_collect.is_sunday_slate("2025-10-12") is True, "12 Oct 2025 was not a Sunday")
    check(paper_collect.is_sunday_slate("2025-10-07") is False, "7 Oct 2025 was called a Sunday")
    check(paper_collect.SUN_FROM == "2026-12-10", "the Sunday home start date moved")
    check(paper_collect.SEED[paper_collect.SUN] == 9407, "the Sunday home seed moved")
    travel = {"filled": True, "reason": None, "also": "road b2b"}
    road = {"filled": True, "reason": None, "also": "stale travel"}
    dog = {"reason": "home ask is outside 20 to 40 cents", "filled": False}
    sun = {"filled": True, "reason": None}
    check(paper_collect._stamp_with_sunday(travel, road, dog, sun) is True, "Sunday was not named on the home rows")
    check(travel["also"] == "road b2b, sunday home", "travel did not keep the road name and add Sunday")
    check(road["also"] == "stale travel, sunday home", "road did not keep the travel name and add Sunday")
    check("also" not in dog, "a home dog that did not fire was named")
    check(sun["also"] == "stale travel, road b2b", "Sunday did not name the home rows that fired")
    paper_collect._stamp_with_sunday(travel, road, dog, sun)
    check(travel["also"] == "road b2b, sunday home", "a second pass added Sunday twice")
    check(sun["also"] == "stale travel, road b2b", "a second pass added the home rows twice")
    quiet = {"reason": "not a Sunday", "filled": False}
    lone = {"filled": True, "reason": None}
    check(paper_collect._stamp_with_sunday(lone, dog, dog, quiet) is False, "a non-Sunday was stamped")
    check("also" not in lone, "a non-Sunday named another row")


def test_weekday_visitors_are_one_day_each():
    check(paper_collect.is_wednesday_slate("2025-10-08") is True, "8 Oct 2025 was not a Wednesday")
    check(paper_collect.is_wednesday_slate("2025-10-10") is False, "10 Oct 2025 was called a Wednesday")
    check(paper_collect.is_friday_slate("2025-10-10") is True, "10 Oct 2025 was not a Friday")
    check(paper_collect.is_friday_slate("2025-10-08") is False, "8 Oct 2025 was called a Friday")
    check(paper_collect.WED_FROM == "2026-12-10" and paper_collect.FRI_FROM == "2026-12-10", "a weekday start date moved")
    check(paper_collect.SEED[paper_collect.WED] == 9408, "the Wednesday visitor seed moved")
    check(paper_collect.SEED[paper_collect.FRI] == 9409, "the Friday visitor seed moved")
    rest = {"filled": True, "reason": None}
    wed = {"filled": True, "reason": None}
    check(paper_collect._stamp_same_side(rest, wed, paper_collect.REST, paper_collect.WED) is True, "the shared visitor was not named")
    check(rest["also"] == "wednesday visitor", "the rested visitor did not name Wednesday")
    check(wed["also"] == "rested visitor", "Wednesday did not name the rested visitor")
    paper_collect._stamp_same_side(rest, wed, paper_collect.REST, paper_collect.WED)
    check(rest["also"] == "wednesday visitor", "a second pass named Wednesday twice")
    quiet = {"reason": "not a Wednesday", "filled": False}
    other = {"filled": True, "reason": None}
    check(paper_collect._stamp_same_side(other, quiet, paper_collect.REST, paper_collect.WED) is False, "a non-Wednesday was stamped")
    check("also" not in other, "a non-Wednesday named the rested visitor")


def test_slate_visitor_is_the_seven_pm_window():
    from datetime import datetime, timezone
    seven = int(datetime(2026, 12, 12, 0, 30, tzinfo=timezone.utc).timestamp())
    nine = int(datetime(2026, 12, 12, 2, 0, tzinfo=timezone.utc).timestamp())
    afternoon = int(datetime(2026, 12, 11, 18, 0, tzinfo=timezone.utc).timestamp())
    check(paper_collect.is_main_slate(seven) is True, "7:30 PM Eastern was not the slate")
    check(paper_collect.is_main_slate(nine) is False, "9:00 PM Eastern was called the 7 PM slate")
    check(paper_collect.is_main_slate(afternoon) is False, "an afternoon faceoff was called the 7 PM slate")
    check(paper_collect.SLATE_FROM == "2026-12-11", "the slate visitor start date moved")
    check(paper_collect.SEED[paper_collect.SLATE] == 9410, "the slate visitor seed moved")
    check(paper_collect.SEED[paper_collect.FRI] == 9409, "the Friday visitor seed moved")
    rest = {"filled": True, "reason": None}
    slate = {"filled": True, "reason": None}
    check(paper_collect._stamp_same_side(rest, slate, paper_collect.REST, paper_collect.SLATE) is True, "the shared visitor was not named")
    check(rest["also"] == "slate visitor", "the rested visitor did not name the slate")
    check(slate["also"] == "rested visitor", "the slate did not name the rested visitor")


def test_even_visitor_matches_days_off_and_ignores_tonight():
    from datetime import datetime, timezone
    check(paper_collect.matched_rest(2, 2) is True, "two matching days were skipped")
    check(paper_collect.matched_rest(4, 4) is True, "four matching days were skipped")
    check(paper_collect.matched_rest(1, 1) is False, "a shared back-to-back was an even visitor")
    check(paper_collect.matched_rest(2, 3) is False, "unequal rest was an even visitor")
    check(paper_collect.matched_rest(None, 2) is False, "an opener was an even visitor")
    check(paper_collect.EVEN_FROM == "2026-12-13", "the even visitor start date moved")
    check(paper_collect.SEED[paper_collect.EVEN] == 9412, "the even visitor seed moved")
    check(paper_collect.SEED[paper_collect.MEET] == 9411, "the meeting visitor seed moved")
    game = {
        "id": 9,
        "gameDate": "2026-12-13",
        "startTimeUTC": "2026-12-13T23:00:00Z",
        "gameState": "FUT",
        "awayTeam": {"abbrev": "FLA"},
        "homeTeam": {"abbrev": "BOS"},
    }
    puck = int(datetime(2026, 12, 13, 23, 0, tzinfo=timezone.utc).timestamp())
    now = puck - 10 * 60
    original = paper_collect._prior_trip
    def fake(abbrev, date, game_id):
        return {"BOS": {"date": "2026-12-11"}, "FLA": {"date": "2026-12-10"}}.get(abbrev)
    paper_collect._prior_trip = fake
    try:
        row = paper_collect.even_visitor_decision(game, now)
        check(row["reason"] == "the days off do not match", "unequal days were bought")
        check(row.get("filled") is not True, "a mismatch was filled")
        check(row["home_days"] == 2 and row["days"] == 3, "tonight's date was used as a previous game")
    finally:
        paper_collect._prior_trip = original
    meet = {"filled": True, "reason": None}
    even = {"filled": True, "reason": None}
    check(paper_collect._stamp_same_side(meet, even, paper_collect.MEET, paper_collect.EVEN) is True, "the shared visitor was not named")
    check(meet["also"] == "even visitor", "the meeting did not name the even visitor")
    check(even["also"] == "meeting visitor", "the even visitor did not name the meeting")


def test_middle_visitor_uses_the_previous_total_and_ignores_tonight():
    games = [
        {"id": 1, "gameType": 2, "gameDate": "2026-12-10", "gameState": "OFF", "homeTeam": {"abbrev": "BOS", "score": 3}, "awayTeam": {"abbrev": "FLA", "score": 2}},
        {"id": 9, "gameType": 2, "gameDate": "2026-12-14", "gameState": "FUT", "homeTeam": {"abbrev": "BOS", "score": 1}, "awayTeam": {"abbrev": "FLA", "score": 0}},
    ]
    check(paper_collect._previous_total(games, "FLA", "2026-12-14", 9) == 5, "a five-goal previous game was skipped")
    check(paper_collect.middle_span(5) is True and paper_collect.middle_span(6) is True, "five or six was skipped")
    check(paper_collect.middle_span(4) is False and paper_collect.middle_span(7) is False, "four or seven counted as five or six")
    check(paper_collect.middle_span(None) is False, "a missing total was a bet")
    wide = [
        {"id": 1, "gameType": 2, "gameDate": "2026-12-10", "gameState": "OFF", "homeTeam": {"abbrev": "BOS", "score": 4}, "awayTeam": {"abbrev": "FLA", "score": 3}},
        {"id": 9, "gameType": 2, "gameDate": "2026-12-14", "gameState": "FUT", "homeTeam": {"abbrev": "BOS", "score": 3}, "awayTeam": {"abbrev": "FLA", "score": 2}},
    ]
    check(paper_collect._previous_total(wide, "FLA", "2026-12-14", 9) == 7, "tonight's five-goal score was used")
    check(paper_collect.MID_FROM == "2026-12-14", "the middle visitor start date moved")
    check(paper_collect.SEED[paper_collect.MID] == 9413, "the middle visitor seed moved")
    check(paper_collect.SEED[paper_collect.EVEN] == 9412, "the even visitor seed moved")
    game = {
        "id": 9,
        "gameDate": "2026-12-14",
        "startTimeUTC": "2026-12-14T23:00:00Z",
        "gameState": "FUT",
        "awayTeam": {"abbrev": "FLA"},
        "homeTeam": {"abbrev": "BOS"},
    }
    from datetime import datetime, timezone
    puck = int(datetime(2026, 12, 14, 23, 0, tzinfo=timezone.utc).timestamp())
    now = puck - 10 * 60
    original_schedule = paper_collect._club_schedule
    original_fill = paper_collect._fill_visitor
    def fake_schedule(abbrev, date):
        return wide
    def fake_fill(*_args, **_kwargs):
        raise AssertionError("Kalshi was called")
    paper_collect._club_schedule = fake_schedule
    paper_collect._fill_visitor = fake_fill
    try:
        row = paper_collect.middle_visitor_decision(game, now)
        check(row["reason"] == "the previous game was not five or six goals", "a seven-goal game was bought")
        check(row.get("filled") is not True, "a mismatch was filled")
        check(row["previous_total"] == 7, "tonight's score was the previous total")
    finally:
        paper_collect._club_schedule = original_schedule
        paper_collect._fill_visitor = original_fill
    even = {"filled": True, "reason": None}
    mid = {"filled": True, "reason": None}
    check(paper_collect._stamp_same_side(even, mid, paper_collect.EVEN, paper_collect.MID) is True, "the shared visitor was not named")
    check(even["also"] == "middle visitor", "the even visitor did not name the middle visitor")
    check(mid["also"] == "even visitor", "the middle visitor did not name the even visitor")


def test_meeting_visitor_uses_the_last_finished_meeting():
    games = [
        {"id": 1, "gameType": 2, "gameDate": "2026-10-07", "gameState": "OFF", "homeTeam": {"abbrev": "BOS", "score": 3}, "awayTeam": {"abbrev": "FLA", "score": 1}},
        {"id": 2, "gameType": 2, "gameDate": "2026-11-01", "gameState": "OFF", "homeTeam": {"abbrev": "FLA", "score": 2}, "awayTeam": {"abbrev": "BOS", "score": 4}},
        {"id": 3, "gameType": 2, "gameDate": "2026-12-12", "gameState": "FUT", "homeTeam": {"abbrev": "BOS", "score": 0}, "awayTeam": {"abbrev": "FLA", "score": 0}},
    ]
    check(paper_collect._visitor_lost_meeting(games, "BOS", "FLA", "2026-12-12", 3) is True, "a visitor who lost the last meeting was skipped")
    check(paper_collect._visitor_lost_meeting(games, "FLA", "BOS", "2026-12-12", 3) is False, "a visitor who won the last meeting was bought")
    check(paper_collect._visitor_lost_meeting(games, "BOS", "CHI", "2026-12-12", 9) is None, "a first meeting was a bet")
    check(paper_collect.MEET_FROM == "2026-12-12", "the meeting visitor start date moved")
    check(paper_collect.SEED[paper_collect.MEET] == 9411, "the meeting visitor seed moved")
    check(paper_collect.SEED[paper_collect.SLATE] == 9410, "the slate visitor seed moved")
    slate = {"filled": True, "reason": None}
    meet = {"filled": True, "reason": None}
    check(paper_collect._stamp_same_side(slate, meet, paper_collect.SLATE, paper_collect.MEET) is True, "the shared visitor was not named")
    check(slate["also"] == "meeting visitor", "the slate did not name the meeting")
    check(meet["also"] == "slate visitor", "the meeting did not name the slate")


def _read_tree(name):
    root = os.path.dirname(os.path.dirname(__file__))
    path = os.path.join(root, "scoring", name)
    with open(path, encoding="utf-8") as handle:
        return ast.parse(handle.read(), filename=name)


def _setdefault_lists(tree):
    """Names installed with log.setdefault(name, [])."""
    found = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        if node.func.attr != "setdefault" or len(node.args) < 2:
            continue
        receiver = node.func.value
        if not isinstance(receiver, ast.Name) or receiver.id != "log":
            continue
        key, default = node.args[0], node.args[1]
        if not isinstance(key, ast.Constant) or not isinstance(key.value, str):
            continue
        if isinstance(default, ast.List) and not default.elts:
            found.add(key.value)
    return found


def _summary_prefixes(tree):
    """List names that have a name_summary constant in this file."""
    found = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        text = node.value
        if text.endswith("_summary") and text != "_summary":
            found.add(text[: -len("_summary")])
    return found


def _dynamic_summary_lists(tree):
    """String keys passed into a function that stores log[key + '_summary']."""
    param_by_func = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        for child in ast.walk(node):
            if not isinstance(child, ast.Assign):
                continue
            for target in child.targets:
                if not isinstance(target, ast.Subscript) or not isinstance(target.value, ast.Name):
                    continue
                if target.value.id != "log" or not isinstance(target.slice, ast.BinOp):
                    continue
                if not isinstance(target.slice.op, ast.Add):
                    continue
                left, right = target.slice.left, target.slice.right
                if not isinstance(left, ast.Name) or not isinstance(right, ast.Constant):
                    continue
                if right.value != "_summary":
                    continue
                param_by_func.setdefault(node.name, set()).add(left.id)
    args_of = {
        node.name: [arg.arg for arg in node.args.args]
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef)
    }
    found = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
            continue
        params = param_by_func.get(node.func.id)
        if not params:
            continue
        positions = args_of.get(node.func.id) or []
        for name in params:
            if name not in positions:
                continue
            index = positions.index(name)
            if index < len(node.args):
                value = node.args[index]
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    found.add(value.value)
        for keyword in node.keywords:
            if keyword.arg in params and isinstance(keyword.value, ast.Constant):
                if isinstance(keyword.value.value, str):
                    found.add(keyword.value.value)
    return found


def _expr_is_list(node):
    if isinstance(node, (ast.List, ast.ListComp)):
        return True
    if isinstance(node, ast.BoolOp):
        return any(_expr_is_list(item) for item in node.values)
    return False


def _exported_lists_with_summary(tree):
    """List keys paper.py exports in the same dict as name_summary."""
    found = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        pairs = {}
        for key, value in zip(node.keys, node.values):
            if isinstance(key, ast.Constant) and isinstance(key.value, str):
                pairs[key.value] = value
        for name, value in pairs.items():
            if name.endswith("_summary"):
                continue
            if name + "_summary" not in pairs:
                continue
            if _expr_is_list(value):
                found.add(name)
    return found


def watcher_lists_from_code():
    """Pregame and other watcher lists, read from the collectors.

    A log.setdefault(name, []) list counts when the collectors store
    name_summary for it. A paper.py export counts when that list sits
    beside name_summary. bets, missed, runs, and edges have no summary
    sibling, so they stay with the fade job.
    """
    collect = _read_tree("paper_collect.py")
    paper = _read_tree("paper.py")
    summaries = _summary_prefixes(collect) | _summary_prefixes(paper) | _dynamic_summary_lists(collect)
    from_collect = _setdefault_lists(collect) & summaries
    return from_collect | _exported_lists_with_summary(paper)


def test_watcher_lists_cover_every_collected_log():
    expected = watcher_lists_from_code()
    check(len(expected) > 1, "no watcher lists were read from the collectors")
    missing = sorted(expected - set(paper_merge.WATCHER_LISTS))
    check(not missing, "the watcher merge drops " + ", ".join(missing))


if __name__ == "__main__":
    test_action_is_the_detection()
    test_fill_does_not_use_the_detection_print()
    test_one_bet_is_the_earliest_fill()
    test_power_play_action_is_the_detection()
    test_both_rules_are_logged_and_named()
    test_home_dog_rejects_an_ask_above_40_cents()
    test_a_late_pregame_uses_the_action_ask_and_stops_at_puck()
    test_a_started_game_is_not_backfilled()
    test_rested_visitor_needs_three_days()
    test_sunday_home_is_sunday_only()
    test_weekday_visitors_are_one_day_each()
    test_slate_visitor_is_the_seven_pm_window()
    test_even_visitor_matches_days_off_and_ignores_tonight()
    test_middle_visitor_uses_the_previous_total_and_ignores_tonight()
    test_meeting_visitor_uses_the_last_finished_meeting()
    test_watcher_lists_cover_every_collected_log()
    print("paper collect checks passed")
