"""Small checks that do not call the network.

    python3 backtest/test_checks.py
"""

import math

import evaluate
import features
import kalshi
import model
import strategies
import xg
from download import pregame_dollars, snapshots


def check(condition, message):
    if not condition:
        raise SystemExit(f"FAIL: {message}")
    print(f"  ok  {message}")


def test_shot_geometry():
    # Home defends the right net. A home shot at x=-84, y=-9 is aimed at x=-89.
    distance, angle = xg.shot_distance_and_angle(-84, -9, "right", shooter_is_home=True)
    check(abs(distance - math.hypot(5, 9)) < 0.01, "close-in distance")
    check(50 < angle < 70, "close-in angle is wide when the shot is off to the side")
    far = xg.shot_distance_and_angle(0, 0, "right", shooter_is_home=True)
    check(far is not None and far[0] > distance, "a center-ice shot is farther than a slot shot")


def test_logistic_finds_a_positive_link():
    import numpy as np

    values = []
    goals = []
    for point in (2, 1, 0, -1, -2):
        for _ in range(8):
            values.append([point])
            goals.append(1 if point > 0 else 0)
    beta = model.fit_logistic(
        np.array(values, dtype=float),
        np.array(goals, dtype=float),
        np.zeros(len(goals)),
        [0.0],
        [0.5],
    )
    check(float(beta[0]) > 0, "logistic weight is positive when higher input means more wins")


def test_walk_forward_does_not_peek():
    rows = []
    for index in range(40):
        month = index // 28 + 1
        day = index % 28 + 1
        rows.append({
            "game_id": index + 1,
            "date": f"2025-{month:02d}-{day:02d}",
            "scored": True,
            "home_win": 1 if index % 2 == 0 else 0,
            "elo": 0.2 if index % 2 == 0 else -0.2,
            "xg": 0.0,
            "pp": 0.0,
            "pk": 0.0,
            "pen": 0.0,
            "gsax": 0.0,
            "rest": 0.0,
        })
    shared = {
        "date": "2025-03-01",
        "scored": True,
        "elo": 0.4,
        "xg": 0.0,
        "pp": 0.0,
        "pk": 0.0,
        "pen": 0.0,
        "gsax": 0.0,
        "rest": 0.0,
    }
    rows.append({"game_id": 101, "home_win": 1, **shared})
    rows.append({"game_id": 102, "home_win": 0, **shared})
    first = model.walk_forward(rows, {"elo"}, min_train=10)
    flipped = [dict(row) for row in rows]
    flipped[-1]["home_win"] = 1
    flipped[-2]["home_win"] = 0
    second = model.walk_forward(flipped, {"elo"}, min_train=10)
    check(abs(first[101] - first[102]) < 1e-9, "same-day games with the same inputs get the same probability")
    check(abs(first[101] - second[101]) < 1e-9, "flipping today's result does not change today's probability")


def test_features_ignore_the_game_itself():
    def game(game_id, season, date, home_xg, away_xg, home_score=3, away_score=1):
        return {
            "id": game_id,
            "season": season,
            "date": date,
            "start": date + "T00:00:00Z",
            "home_id": 10,
            "away_id": 6,
            "home_abbrev": "TOR",
            "away_abbrev": "BOS",
            "home_name": "Maple Leafs",
            "away_name": "Bruins",
            "home_score": home_score,
            "away_score": away_score,
            "home_starter": "111",
            "away_starter": "222",
            "home_pen": 2,
            "away_pen": 3,
            "home_pp_opps": 3,
            "away_pp_opps": 2,
            "home_pp_goals": 1,
            "away_pp_goals": 0,
            "home_xg": home_xg,
            "away_xg": away_xg,
            "goalie_updates": {
                "111": {"xg": 2.0, "goals": 1, "shots": 25},
                "222": {"xg": 1.5, "goals": 2, "shots": 20},
            },
        }

    prior = []
    for index in range(30):
        prior.append(game(
            index + 1,
            20242025,
            f"2024-11-{(index % 28) + 1:02d}",
            home_xg=2.0,
            away_xg=1.5,
        ))
    # Give the league a plausible power-play sample so the prior check passes.
    for index, item in enumerate(prior):
        item["home_pp_opps"] = 4
        item["away_pp_opps"] = 4
        item["home_pp_goals"] = 1
        item["away_pp_goals"] = 1

    first = game(900, 20252026, "2025-10-28", home_xg=5.0, away_xg=0.2)
    second = game(901, 20252026, "2025-10-29", home_xg=0.1, away_xg=4.0, home_score=1, away_score=4)
    rows, _prior = features.build_feature_table(prior + [first, second])
    by_id = {row["game_id"]: row for row in rows}
    # The first graded game has not played yet this season, so chance quality
    # is just last year's share, shrunk. It must not contain this game's 5.0 xG.
    check(abs(by_id[900]["xg"]) < 0.2, "opening features are shrunk and do not include tonight")

    louder = dict(first)
    louder["home_xg"] = 9.0
    rows_again, _prior = features.build_feature_table(prior + [louder, second])
    again = {row["game_id"]: row for row in rows_again}
    check(again[900]["xg"] == by_id[900]["xg"], "changing tonight's shots does not change tonight's features")
    check(again[901]["xg"] != by_id[901]["xg"], "changing yesterday's shots does change tomorrow")


def test_likely_sit_ignores_tonights_starter():
    def game(game_id, date, home_starter):
        return {
            "id": game_id,
            "season": 20252026,
            "date": date,
            "start": date + "T00:00:00Z",
            "home_id": 10,
            "away_id": 6,
            "home_abbrev": "TOR",
            "away_abbrev": "BOS",
            "home_name": "Maple Leafs",
            "away_name": "Bruins",
            "home_score": 3,
            "away_score": 1,
            "home_starter": home_starter,
            "away_starter": "222",
            "home_pen": 2,
            "away_pen": 3,
            "home_pp_opps": 3,
            "away_pp_opps": 2,
            "home_pp_goals": 1,
            "away_pp_goals": 0,
            "home_xg": 2.0,
            "away_xg": 1.5,
            "goalie_updates": {
                home_starter: {"xg": 2.0, "goals": 1, "shots": 25},
                "222": {"xg": 1.5, "goals": 2, "shots": 20},
            },
        }

    prior = [game(index + 1, f"2025-11-{index + 1:02d}", "111") for index in range(5)]
    tonight = game(90, "2025-11-06", "999")
    rows, _prior = features.build_feature_table(prior + [tonight])
    by_id = {row["game_id"]: row for row in rows}
    check(by_id[90]["home_likely_sit"] == 1, "a usual goalie who played yesterday is a likely sit")
    check(by_id[90]["home_unexpected"] == 1, "a backup tonight is flagged after the fact")

    announced = game(90, "2025-11-06", "111")
    again, _prior = features.build_feature_table(prior + [announced])
    same = {row["game_id"]: row for row in again}
    check(same[90]["home_likely_sit"] == by_id[90]["home_likely_sit"], "changing tonight's starter does not change the sit flag")
    check(same[90]["gsax_expected"] == by_id[90]["gsax_expected"], "the usual-goalie number ignores tonight's starter")
    check(same[90]["home_unexpected"] == 0, "the usual starter is not a surprise")


def test_price_snapshots_and_metrics():
    puck = 1_000_000
    history = [
        {"t": puck - 40 * 3600, "p": 0.40},
        {"t": puck - 20 * 3600, "p": 0.48},
        {"t": puck - 3 * 3600 - 10, "p": 0.50},
        {"t": puck - 10 * 60, "p": 0.60},
        {"t": puck - 60, "p": 0.55},
        {"t": puck + 600, "p": 0.99},
    ]
    earlier = [{"t": puck - 20 * 24 * 3600, "p": 0.33}]
    snap = snapshots(history, puck, earlier)
    check(snap["early"] == 0.40 and snap["kind"] == "24h", "early price is the last trade 24h before puck drop")
    check(snap["close"] == 0.55, "closing price ignores trades after puck drop")
    check(snap["prices"]["open"] == 0.33 and snap["open_is_listing"], "open is the first trade, not the 4-day file")
    check(snap["prices"]["h3"] == 0.50, "3-hour price ignores later trades")
    check(snap["prices"]["m15"] == 0.50, "15-minute price ignores a trade 10 minutes before puck drop")
    check(snap["prices"]["close"] == 0.55, "close is the last trade before puck drop")
    metrics = evaluate.summarize([(0.54, 1), (0.54, 0)])
    check(metrics["games"] == 2, "metrics count games")
    check(0.68 < metrics["log_loss"] < 0.71, "log loss of a 54% home call is near 0.69")


def _plain_game(game_id, season, date, home_score, away_score):
    return {
        "id": game_id,
        "season": season,
        "date": date,
        "start": date + "T23:00:00Z",
        "home_id": 10,
        "away_id": 6,
        "home_abbrev": "TOR",
        "away_abbrev": "BOS",
        "home_name": "Maple Leafs",
        "away_name": "Bruins",
        "home_score": home_score,
        "away_score": away_score,
        "home_starter": "111",
        "away_starter": "222",
        "home_pen": 2,
        "away_pen": 3,
        "home_pp_opps": 4,
        "away_pp_opps": 4,
        "home_pp_goals": 1,
        "away_pp_goals": 1,
        "home_xg": 2.0,
        "away_xg": 1.5,
        "goalie_updates": {
            "111": {"xg": 2.0, "goals": 1, "shots": 25},
            "222": {"xg": 1.5, "goals": 2, "shots": 20},
        },
    }


def test_streak_ignores_tonight_and_does_not_cross_the_summer():
    prior = [
        _plain_game(index + 1, 20242025, f"2025-03-{index + 1:02d}", 6, 1)
        for index in range(4)
    ]
    opener = _plain_game(50, 20252026, "2025-10-08", 1, 5)
    rows, _prior = features.build_feature_table(prior + [opener])
    by_id = {row["game_id"]: row for row in rows}
    check(by_id[50]["home_streak"] == 0, "an April win streak is not a streak in October")
    check(by_id[50]["home_last_margin"] is None, "last year's margin is not tonight's last game")

    wins = [
        _plain_game(index + 1, 20252026, f"2025-11-{index + 1:02d}", 5, 1)
        for index in range(3)
    ]
    tonight = _plain_game(80, 20252026, "2025-11-04", 1, 4)
    built, _prior = features.build_feature_table(wins + [tonight])
    found = {row["game_id"]: row for row in built}
    check(found[80]["home_streak"] == 3, "three earlier wins are a streak of 3 going into tonight")
    check(found[80]["home_last_margin"] == 4, "the last game's margin is knowable before tonight")

    louder = dict(tonight)
    louder["home_score"] = 9
    louder["away_score"] = 0
    again, _prior = features.build_feature_table(wins + [louder])
    changed = {row["game_id"]: row for row in again}
    check(changed[80]["home_streak"] == found[80]["home_streak"], "changing tonight's score does not change tonight's streak")
    check(changed[80]["home_last_margin"] == found[80]["home_last_margin"], "changing tonight's score does not change the previous margin")


def test_kalshi_ticker_fee_and_cutoff():
    name = kalshi.ticker("2026-03-09", "LAK", "CBJ", "CBJ")
    check(name == "KXNHLGAME-26MAR09LACBJ-CBJ", "Los Angeles uses Kalshi's LA code, and the date is the local game date")
    known = kalshi.ticker("2025-12-13", "EDM", "TOR", "TOR")
    check(known == "KXNHLGAME-25DEC13EDMTOR-TOR", "Edmonton at Toronto matches the ticker Kalshi published")
    check(kalshi.taker_fee_per_contract(0.50) == 0.02, "one contract at 50 cents costs 2 cents in Kalshi taker fee")
    check(kalshi.taker_fee_on_stake(0.50) == 0.04, "a $1 stake at 50 cents costs 4 cents in Kalshi taker fee")

    candles = [
        {"end_period_ts": 1000, "price": {"close": "0.40", "previous": "0.40"}, "yes_ask": {"close": "0.42"}},
        {"end_period_ts": 2000, "price": {"close": None, "previous": "0.40"}, "yes_ask": {"close": "0.41"}},
        {"end_period_ts": 5000, "price": {"close": "0.70", "previous": "0.40"}, "yes_ask": {"close": "0.72"}},
    ]
    last, ask = kalshi.price_at(candles, 2000)
    check(last == 0.40 and ask == 0.41, "a minute with no trade keeps the previous price")
    later, later_ask = kalshi.price_at(candles, 1999)
    check(later == 0.40 and later_ask == 0.42, "a candle that ends after the cutoff is ignored")
    check(kalshi.price_at(candles, 5000)[0] == 0.70, "the last trade is used once its minute has ended")

    total, early = pregame_dollars(
        [
            {"timestamp": 10, "size": "5", "price": "0.40"},
            {"timestamp": 20, "size": "2", "price": "0.50"},
            {"timestamp": 30, "size": "100", "price": "0.50"},
        ],
        puck_ts=30,
        early_ts=20,
    )
    check(total == 3.0 and early == 2.0, "a trade at puck drop is left out, and a trade at the early cutoff is not counted early")


def test_gap_bet_uses_the_price_known_at_the_time():
    row = {
        "game_id": 1,
        "date": "2025-11-01",
        "season": 20252026,
        "scored": True,
        "home_win": 1,
        "price_close": 0.55,
        "prices": {"h1": 0.50, "h6": 0.50, "h12": 0.50, "h24": 0.50, "h3": 0.50, "m15": 0.55},
        "poly_fee_rate": 0.0,
        "kalshi_home": {"h1": 0.40, "close": 0.42, "h6": 0.40},
        "kalshi_away": {"h1": 0.60, "close": 0.58, "h6": 0.60},
        "kalshi_home_ask": {"h1": 0.41, "close": 0.43},
        "kalshi_away_ask": {"h1": 0.61, "close": 0.59},
        "home_streak": 0,
        "away_streak": 0,
        "home_last_margin": None,
        "away_last_margin": None,
    }
    gap = strategies._fee_gap(row, "h1", 1.0)
    # Kalshi 0.40 plus 2 cents of fee, Polymarket 0.50 with no fee.
    check(gap is not None and gap > 0.05, "a 10 cent raw gap is still over 5 cents after the Kalshi fee")
    bets = strategies._gap_bets([row], 1.0)
    headline = next(item for item in bets if item["headline"])
    check(headline["bets"] == 1, "the cheaper home price is a bet when the fee-adjusted gap is over 5 cents")
    # A later Kalshi print must not be the 1-hour price.
    leaked = dict(row)
    leaked["kalshi_home"] = {"h1": None, "close": 0.40, "h6": 0.40}
    check(strategies._fee_gap(leaked, "h1", 1.0) is None, "a Kalshi price that is not known yet is not the 1-hour gap")
    agreed = dict(row)
    agreed["kalshi_home"] = {"h1": 0.50, "close": 0.50, "h6": 0.50}
    agreed["prices"] = dict(row["prices"])
    agreed["prices"]["h1"] = 0.50
    agreed["price_close"] = 0.50
    agreed_gap = strategies._fee_gap(agreed, "h1", 1.0)
    check(agreed_gap is not None and abs(agreed_gap) < 0.03, "a fee does not invent a gap when the two prices agree")
    agreed_bets = strategies._gap_bets([agreed], 1.0)
    check(all(item["bets"] == 0 for item in agreed_bets), "equal prices are not a cheaper-side bet")


def main():
    print("Checks")
    test_shot_geometry()
    test_logistic_finds_a_positive_link()
    test_walk_forward_does_not_peek()
    test_features_ignore_the_game_itself()
    test_likely_sit_ignores_tonights_starter()
    test_price_snapshots_and_metrics()
    test_streak_ignores_tonight_and_does_not_cross_the_summer()
    test_kalshi_ticker_fee_and_cutoff()
    test_gap_bet_uses_the_price_known_at_the_time()
    print("All checks passed.")


if __name__ == "__main__":
    main()
