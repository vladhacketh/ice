"""Small checks that do not call the network.

    python3 backtest/test_checks.py
"""

import math

import evaluate
import features
import model
import xg
from download import snapshots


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


def main():
    print("Checks")
    test_shot_geometry()
    test_logistic_finds_a_positive_link()
    test_walk_forward_does_not_peek()
    test_features_ignore_the_game_itself()
    test_likely_sit_ignores_tonights_starter()
    test_price_snapshots_and_metrics()
    print("All checks passed.")


if __name__ == "__main__":
    main()
