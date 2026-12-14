"""Clocks, cancels, and the no-lookahead walk. No tape download."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import model
import paper_periods
import paper_wave10
import replay_honest


WALL = 1_700_000_000


def _goal_state(wall, period=1, home=0, away=0):
    return {
        "t": wall,
        "goal": True,
        "period": period,
        "elapsed": 600,
        "minutes": 50.0,
        "code": "1551",
        "clock": "10:00",
        "home": home,
        "away": away,
    }


def _game(trades, delay_wall):
    return {
        "game_id": 77,
        "season": "2026/27",
        "date": "2026-12-09",
        "faceoff": delay_wall - 600,
        "reg_end": delay_wall + 4000,
        "game_end": delay_wall + 5000,
        "strength": 0.0,
        "opening": 0.55,
        "poly": trades,
        "home_score": 1,
        "away_score": 0,
        "fee_rate": 0.0,
        "taker_only": True,
        "states": [_goal_state(delay_wall)],
    }


def _trade(stamp, size=200):
    return {"t": stamp, "token": "home", "side": "BUY", "p": 0.30, "s": size}


def test_bid_clock_does_not_restart_a_wall_minute():
    wall = WALL
    # Median-sized delay leaves a short remainder of a wall+45 minute.
    clock = replay_honest.bid_clock(wall + 45, wall + 51, 60, None, False)
    assert clock == (wall + 51, wall + 105)
    # A delay past the end of that minute is too late.
    assert replay_honest.bid_clock(wall + 45, wall + 105, 60, None, False) is None
    # P1-2 wall+1 minute ends 60 seconds later. A 70 second delay misses it.
    assert replay_honest.bid_clock(wall + 1, wall + 70, 60, None, False) is None
    # A restarted minute opens at detection and runs its own 60 seconds.
    clock = replay_honest.bid_clock(wall + 51, wall + 51, 60, None, True)
    assert clock == (wall + 51, wall + 111)
    # The horn clips the end.
    clock = replay_honest.bid_clock(wall + 51, wall + 51, 60, wall + 80, True)
    assert clock == (wall + 51, wall + 80)


def test_delay_draw_is_stable_and_inside_the_set():
    delays = [11, 51, 932]
    first = replay_honest.sample_delay(9, "1:10:0", delays)
    again = replay_honest.sample_delay(9, "1:10:0", delays)
    other = replay_honest.sample_delay(9, "1:11:0", delays)
    assert first == again
    assert first in delays
    assert other in delays


def test_unknown_goal_does_not_cancel():
    first = {"key": "a", "t": 100, "detected": 150}
    later = {"key": "b", "t": 180, "detected": 400}
    assert replay_honest.known_later(first, [first, later], 120, 150, twins=False) is False
    later["detected"] = 140
    assert replay_honest.known_later(first, [first, later], 120, 150, twins=False) is True
    later["detected"] = 160
    assert replay_honest.known_later(first, [first, later], 120, 150, twins=False) is False
    # A second stamp inside 5 seconds is ignored only by the period rule.
    twin = {"key": "c", "t": 104, "detected": 104}
    assert replay_honest.known_later(first, [first, twin], 60, 150, twins=True) is False
    assert replay_honest.known_later(first, [first, twin], 120, 150, twins=False) is True
    assert replay_honest.jump_blocked(100, [later], 150) is False
    assert replay_honest.jump_blocked(100, [{"t": 150, "detected": 140}], 150) is True


def test_open_second_is_not_a_fill():
    trades = [_trade(990, 10), _trade(1000)]
    kept = replay_honest.drop_second(trades, 1000)
    missed = paper_wave10.decide_bid(kept, 0.60, 1000, 1060, 0.08, 50.0)
    filled = paper_wave10.decide_bid(trades, 0.60, 1000, 1060, 0.08, 50.0)
    assert missed["filled"] is False
    assert filled["filled"] is True
    assert filled["fill_at"] == 1000


def test_goal_alert_ignores_a_print_before_action():
    wall = WALL
    early = wall + 50
    late = wall + 90
    game = _game([_trade(early), _trade(late)], wall)
    books = replay_honest.new_books()
    replay_honest.score_goal_takers(game, replay_honest.goals_of(game, [10]), books)
    # Delay 10. Goal alert acts at wall+40. The print at wall+50 is the fill.
    alert = books["goal alert"].bets
    assert len(alert) == 1
    assert alert[0]["t"] == early
    # Goal alert 6c acts at max(wall+80, wall+40) = wall+80. The early print is gone.
    tight = books["goal alert 6c"].bets
    assert len(tight) == 1
    assert tight[0]["t"] == late


def test_goal_alert_does_not_fill_on_an_early_print_alone():
    wall = WALL
    game = _game([_trade(wall + 20)], wall)
    books = replay_honest.new_books()
    replay_honest.score_goal_takers(game, replay_honest.goals_of(game, [40]), books)
    # Detection is wall+40, action is wall+70. The only print is before that.
    assert books["goal alert"].bets == []
    assert books["goal alert"].moments == ["2026-12-09"]


def test_resting_bid_keeps_only_the_remainder():
    wall = WALL
    quote = _trade(wall + 70, 10)
    fill = _trade(wall + 90)
    game = _game([quote, fill], wall)
    books = replay_honest.new_books()
    goals = replay_honest.goals_of(game, [80])
    # Detection wall+80. The wall+45 minute ends at wall+105. The quote is not a fill.
    replay_honest.score_resting(
        game, goals, books, game["poly"], "resting bid", 0.08, 50.0,
        lambda price: 0.0,
        lambda goal: 0.60,
        lambda fill: True,
    )
    assert len(books["resting bid"].bets) == 1
    assert books["resting bid"].bets[0]["t"] == wall + 90
    books = replay_honest.new_books()
    replay_honest.score_resting(
        game, goals, books, [quote], "resting bid", 0.08, 50.0,
        lambda price: 0.0,
        lambda goal: 0.60,
        lambda fill: True,
    )
    assert books["resting bid"].bets == []
    assert books["resting bid"].moments == ["2026-12-09"]


def test_one_bet_is_the_earliest_fill():
    chosen = replay_honest._keep([
        {"filled": True, "t": 20, "gap": 0.2},
        {"filled": True, "t": 10, "gap": 0.1},
        {"filled": True, "t": 10, "gap": 0.4},
    ])
    assert chosen["t"] == 10
    assert chosen["gap"] == 0.4


def test_verdicts():
    assert replay_honest.judge(0, [], None, None, None) == "not enough data"
    # No season fill rate, so an empty slice is not a failed rule.
    assert replay_honest.judge(4, [], None, None, None) == "not enough data"
    assert replay_honest.judge(10000, [], None, None, None, 10000, 0) == "not enough data"
    # 28 fills in 3038 moments expects 10 bets only after 1085 moments.
    assert replay_honest.moments_for_fills(3038, 28) == 1085
    assert replay_honest.judge(100, [], None, None, None, 3038, 28) == "not enough data"
    assert replay_honest.judge(1085, [], None, None, None, 3038, 28) == "disproven"
    assert replay_honest.judge(4, [1], -0.2, -0.01, 10) == "disproven"
    assert replay_honest.judge(4, [1, 2], 0.01, 0.04, 2) == "disproven"
    assert replay_honest.judge(4, [1, 2], 0.02, 0.20, 2) == "proven"
    assert replay_honest.judge(4, [1], 0.02, 0.20, 50) == "not enough data"
    assert replay_honest.needed_bets([0.1]) is None
    assert replay_honest.needed_bets([0.2, 0.2]) == 1


def _row(index, win, elo):
    day = index + 1
    month = 10 + (day - 1) // 28
    date_day = (day - 1) % 28 + 1
    return {
        "game_id": 1000 + index,
        "date": f"2025-{month:02d}-{date_day:02d}",
        "scored": True,
        "home_win": win,
        "elo": elo,
        "xg": 0.0,
        "pp": 0.0,
        "pk": 0.0,
        "pen": 0.0,
        "gsax": 0.0,
        "rest": 0,
    }


def test_a_later_game_does_not_change_an_earlier_probability():
    rows = [_row(index, index % 2, 0.4 if index % 2 else -0.4) for index in range(50)]
    first = model.walk_forward(rows, paper_periods.INCLUDE)
    added = rows + [_row(50, 1, 0.8)]
    second = model.walk_forward(added, paper_periods.INCLUDE)
    for index in range(50):
        assert first[1000 + index] == second[1000 + index]
    # The game's own result is not in the fit that prices it.
    flipped = [dict(row) for row in rows]
    flipped[0]["home_win"] = 1 - flipped[0]["home_win"]
    third = model.walk_forward(flipped, paper_periods.INCLUDE)
    assert third[1000] == first[1000]
    assert third[1049] != first[1049]
    # Same-day games share one fit, so one result does not price the other.
    shared = [dict(row) for row in rows[:48]]
    left = _row(48, 1, 0.3)
    right = _row(49, 0, -0.3)
    left["date"] = right["date"] = "2025-12-01"
    together = model.walk_forward(shared + [left, right], paper_periods.INCLUDE)
    left["home_win"] = 0
    moved = model.walk_forward(shared + [left, right], paper_periods.INCLUDE)
    assert together[right["game_id"]] == moved[right["game_id"]]


def test_a_missing_period_market_is_not_a_moment():
    wall = WALL
    start = "2025-12-13T00:00:00Z"
    end = "2025-12-13T00:20:00Z"
    game = {
        "date": "2025-12-13",
        "opening": 0.55,
        "prior": 0.55,
        "plays": [
            {"type": {"text": "Period Start"}, "period": {"number": 1}, "wallclock": start},
            {"type": {"text": "Period End"}, "period": {"number": 1}, "wallclock": end},
        ],
        "periods": {"winner": {1: {}}, "total": {1: None}},
        "game_id": 1,
        "season": "2025/26",
        "home_score": 1,
        "away_score": 0,
    }
    goal = {
        "key": "a",
        "t": wall,
        "detected": wall + 40,
        "period": 1,
        "elapsed": 19 * 60 + 30,
        "minutes": 0.5,
        "code": "1551",
        "clock": "00:30",
        "home": 1,
        "away": 0,
    }
    books = replay_honest.new_books()
    replay_honest.score_periods(game, [goal], books, {}, {})
    assert books["period winner"].moments == []
    assert books["period total"].moments == []
    assert books["Third-period winner after a goal"].moments == []


def test_every_audited_rule_is_scored():
    assert len(replay_honest.ORDER) == 20
    assert "fast goal at confirm moneyline" in replay_honest.ORDER
    assert "fast goal at confirm period" in replay_honest.ORDER
    assert "Period winner after a goal P1-2 at detection" in replay_honest.ORDER
    replay_honest.self_check()


if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items()) if name.startswith("test_")]
    for test in tests:
        test()
        print(test.__name__)
    print(f"{len(tests)} passed")
