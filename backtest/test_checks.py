"""Small checks that do not call the network.

    python3 backtest/test_checks.py
"""

import math

import confirm
import cup
import edgehunt
import edgehunt2
import evaluate
import features
import kalshi
import lines
import model
import moneyball
import strategies
import teamgames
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


def test_total_and_puck_line_rules():
    # Poisson(6): P(7 or more) is about 0.394. The tail bin keeps the sum at 1.
    over = lines.over_probability(6.0, 6.5)
    check(abs(over - 0.3937) < 0.01, "over 6.5 when the mean is 6")
    check(lines.over_probability(6.0, 6.5) > lines.over_probability(5.0, 6.5), "a higher mean makes the over more likely")
    even = lines.cover_probability(3.0, 3.0)
    check(even < 0.5, "equal teams do not cover -1.5 half the time")
    check(lines.cover_probability(4.5, 2.0) > 0.6, "a much better team covers -1.5 most nights")
    home = {"sportsMarketType": "spreads", "question": "Spread: Capitals (-1.5)", "outcomes": '["Capitals","Islanders"]'}
    away = {"sportsMarketType": "spreads", "question": "Spread: Islanders (-1.5)", "outcomes": '["Islanders","Capitals"]'}
    plus = {"sportsMarketType": "spreads", "question": "Spread: Islanders (+1.5)", "outcomes": '["Islanders","Capitals"]'}
    side, market = lines.choose_puck_line([away, plus, home], "Capitals", "Islanders")
    check(side == "home" and market is home, "the home -1.5 is the puck line, and +1.5 is not")


def test_first_half_does_not_include_game_42():
    games = [{"date": f"2025-10-{day:02d}", "id": day} for day in range(1, 51)]
    first, rest = moneyball.split_team_games(games)
    check(len(first) == 41 and rest[0]["id"] == 42, "game 42 is not in the first half")
    # A team that has not finished 41 games is not labeled, even if its luck looks bad.
    rows = []
    for index in range(10):
        rows.append({
            "season": 20232024,
            "team": f"T{index}",
            "label_date": f"2023-12-{index + 1:02d}",
            "first": {"xg_share": 0.60, "luck": -5},
        })
    check(moneyball.label_unlucky(rows) == {}, "ten teams are not enough for a median label")


def test_cup_bracket_and_simulation():
    teams = [
        {"abbrev": "NYR", "conference": "E", "division": "M", "division_rank": 1, "wildcard": 0, "points": 114, "league_rank": 1},
        {"abbrev": "CAR", "conference": "E", "division": "M", "division_rank": 2, "wildcard": 0, "points": 111, "league_rank": 2},
        {"abbrev": "NYI", "conference": "E", "division": "M", "division_rank": 3, "wildcard": 0, "points": 94, "league_rank": 8},
        {"abbrev": "WSH", "conference": "E", "division": "M", "division_rank": 4, "wildcard": 2, "points": 91, "league_rank": 12},
        {"abbrev": "FLA", "conference": "E", "division": "A", "division_rank": 1, "wildcard": 0, "points": 110, "league_rank": 3},
        {"abbrev": "BOS", "conference": "E", "division": "A", "division_rank": 2, "wildcard": 0, "points": 109, "league_rank": 4},
        {"abbrev": "TOR", "conference": "E", "division": "A", "division_rank": 3, "wildcard": 0, "points": 102, "league_rank": 6},
        {"abbrev": "TBL", "conference": "E", "division": "A", "division_rank": 4, "wildcard": 1, "points": 98, "league_rank": 10},
        {"abbrev": "DAL", "conference": "W", "division": "C", "division_rank": 1, "wildcard": 0, "points": 113, "league_rank": 2},
        {"abbrev": "WPG", "conference": "W", "division": "C", "division_rank": 2, "wildcard": 0, "points": 110, "league_rank": 5},
        {"abbrev": "COL", "conference": "W", "division": "C", "division_rank": 3, "wildcard": 0, "points": 107, "league_rank": 6},
        {"abbrev": "NSH", "conference": "W", "division": "C", "division_rank": 4, "wildcard": 1, "points": 99, "league_rank": 9},
        {"abbrev": "VAN", "conference": "W", "division": "P", "division_rank": 1, "wildcard": 0, "points": 109, "league_rank": 4},
        {"abbrev": "EDM", "conference": "W", "division": "P", "division_rank": 2, "wildcard": 0, "points": 104, "league_rank": 7},
        {"abbrev": "LAK", "conference": "W", "division": "P", "division_rank": 3, "wildcard": 0, "points": 99, "league_rank": 11},
        {"abbrev": "VGK", "conference": "W", "division": "P", "division_rank": 4, "wildcard": 2, "points": 98, "league_rank": 13},
    ]
    pairs = {tuple(sorted((left["abbrev"], right["abbrev"]))) for left, right in cup.round_one(teams)}
    check(("NYR", "WSH") in pairs, "the better division winner plays the worse wild card")
    check(("FLA", "TBL") in pairs and ("BOS", "TOR") in pairs, "the other division winner plays the better wild card, and 2 plays 3")
    check(("DAL", "VGK") in pairs and ("NSH", "VAN") in pairs, "the West uses the same wild-card rule")
    p_home = cup.game_probability(0, 0, True)
    p_away = cup.game_probability(0, 0, False)
    series = cup.series_win_probability(p_home, p_away)
    check(0.50 < series < 0.60, "home ice makes a series win a little more likely than a coin flip")
    matchups = cup.round_one(teams)
    chances = cup.simulate(matchups, {team["abbrev"]: 0.0 for team in teams}, n=2000, seed=1)
    check(abs(sum(chances.values()) - 1) < 1e-9, "the simulated Cup chances add up to 1")
    check("OTT" not in chances, "a team outside the bracket is not given a Cup chance")
    future = {"gameType": 2, "gameState": "FUT", "homeTeam": {"score": None}}
    check(not teamgames.is_finished_regular(future), "a game that has not been played is not in the rating")


def test_margin_fix_and_verdicts():
    equal = confirm.cover_probability(3.0, 3.0)
    poisson = lines.cover_probability(3.0, 3.0)
    check(equal > poisson, "the wider margin model covers -1.5 more often than a Poisson")
    home, away = confirm.adjust_means(3.0, 3.0)
    check(home > away, "home gets the frozen scoring edge")
    check(abs((home + away) - (6.0 + 2 * confirm.GOAL_BUMP)) < 1e-9, "the goal bump is added to both teams")
    strong = {"bets": 400, "roi_low": 0.02, "clv_low": 0.001}
    weak = {"bets": 400, "roi_low": -0.01, "clv_low": 0.001}
    check(confirm.fade_verdict(0, strong) == "maybe", "a strong fade on the discovery season is maybe, not real")
    check(confirm.fade_verdict(200, strong) == "real", "a strong fade on a second season is real")
    check(confirm.fade_verdict(200, weak) == "noise", "a fade whose ROI includes zero is noise")
    check(confirm.prop_verdict(strong, True) == "real", "a prop lead is real only when the model is also closer")
    check(confirm.prop_verdict(strong, False) == "maybe", "money without a better probability is maybe")
    check(confirm._choose_clock({"h24": 199, "h12": 800, "open": 900}) == "h12", "the clock falls through when 24 hours is thin")
    check(confirm._choose_clock({"h24": 10, "h12": 10, "open": 10}) is None, "a thin book does not get a clock")


def test_paper_rules_and_live_model():
    import paper
    import live

    points = [(100, 0.40), (200, 0.55), (300, 0.70)]
    check(paper.last_price(points, 250) == 0.55, "the 24-hour price ignores a later trade")
    check(paper.last_price(points, 50) is None, "a cutoff before the first trade has no price")
    puck = 2_000_000
    track = paper.TRACK_FROM
    check(paper.TRACK_FROM.isoformat().startswith("2026-12-02"), "tracking starts on 2 December 2026")
    # 23 hours before puck is after the 24-hour moment, and the game has not started.
    moment = int(track.timestamp()) + 24 * 3600
    check(paper.should_open(moment, moment - 23 * 3600, False, False), "a game inside the day is logged")
    check(not paper.should_open(moment, moment - 23 * 3600, True, False), "a started game is not backfilled")
    check(not paper.should_open(moment, moment - 30 * 3600, False, False), "before the 24-hour moment there is no bet yet")
    early = int(track.timestamp()) - 3600
    check(not paper.should_open(early, early - 23 * 3600, False, False), "a 24-hour moment before 2 December is out of scope")
    check(paper.covered(4, 1, "home") and not paper.covered(3, 2, "home"), "a cover is a win by 2 or more")
    check("8 cent" not in paper.RULES_PLAIN and "home team's -1.5" in paper.RULES_PLAIN, "the paper rule is the home -1.5 fade")

    check(abs(live.win_probability(0, 0, live.BASE_PER_MINUTE, live.BASE_PER_MINUTE, 60) - 0.5) < 0.02, "equal teams at 0-0 are a coin flip")
    late = live.win_probability(3, 0, live.BASE_PER_MINUTE, live.BASE_PER_MINUTE, 2)
    check(late > 0.9, "a three-goal lead with two minutes left is almost over")
    check(live.minutes_left(3, 10 * 60, "REG") == 10, "ten minutes elapsed in the third leaves ten minutes")
    check(live.situation_multipliers("1551") == (1.0, 1.0), "1551 is even strength")
    check(live.situation_multipliers("1541")[0] > 1, "the home team on a power play scores faster")
    check(live.situation_multipliers("0651")[0] == live.EMPTY_FOR, "0651 is the home goalie pulled")
    home = live.decide_bet(0.70, 0.50)
    check(home == ("home", 0.50), "an 8 cent gap bets the home team")
    check(live.decide_bet(0.52, 0.50) is None, "a 2 cent gap is not a bet")
    check(live.overreacted(0.40, 0.60, 0.48, 0.42, 0.50), "a price that runs past the model and comes back is an overreaction")
    check(not live.overreacted(0.40, 0.48, 0.47, 0.42, 0.50), "a price that follows the model is not an overreaction")
    check(live.caught_up(0.60, 0.52, 0.50), "a later price closer to the model has caught up")
    strong = {"bets": 200, "roi_low": 0.02}
    check(live.live_verdict(strong, True) == "real", "in-game money plus a closer model is real")
    check(live.live_verdict(strong, False) == "maybe", "in-game money without a closer model is maybe")
    check(live.live_verdict({"bets": 50, "roi_low": 0.02}, True) == "noise", "fewer than 200 in-game bets is noise")
    trade = live.last_trade([(10, 0.4), (50, 0.6), (80, 0.7)], 100, 40)
    check(trade == (80, 0.7), "the post-goal price is the last trade in the window")
    check(live.last_trade([(10, 0.4)], 100, 40) is None, "a trade from before the goal is not the post-goal price")


def test_execution_fill():
    import execute

    trades = [
        {"t": 1000, "p": 0.40, "s": 10, "side": "BUY", "token": "home"},
        {"t": 1060, "p": 0.55, "s": 100, "side": "BUY", "token": "home"},
        {"t": 1070, "p": 0.50, "s": 200, "side": "BUY", "token": "home"},
        {"t": 1065, "p": 0.70, "s": 500, "side": "SELL", "token": "home"},
        {"t": 1062, "p": 0.30, "s": 50, "side": "BUY", "token": "away"},
    ]
    fill = execute.first_buy(trades, "home", 1060, 30)
    check(fill["p"] == 0.55 and fill["t"] == 1060, "the fill is the first ask at the moment we can act")
    check(execute.first_buy(trades, "home", 1030, 20) is None, "a trade before we can act is not a fill")
    dollars = execute.notional_at_or_better(trades, "home", 1060, 60, 0.55)
    check(abs(dollars - 155.0) < 1e-6, "size counts buys at or below the ask")
    check(execute.choose_side(0.70, 0.55, 0.40)[0] == "home", "an ask 15 cents under the model is a home buy")
    check(execute.choose_side(0.40, 0.55, 0.30)[0] == "away", "a cheap away ask is an away buy")
    check(execute.choose_side(0.50, 0.48, 0.48) is None, "a 2 cent gap is not a bet")
    strong = {"bets": 100, "roi": 0.10, "roi_low": 0.02}
    check(execute.execution_verdict(strong, False) == "real", "a cleared range on 100 games is real")
    check(execute.execution_verdict({"bets": 100, "roi": 0.10, "roi_low": -0.01}, False) == "maybe", "a range through zero is maybe")
    check(execute.execution_verdict({"bets": 100, "roi": -0.01, "roi_low": -0.05}, False) == "noise", "a losing fill is noise")
    check(execute.execution_verdict({"bets": 50, "roi": 0.20, "roi_low": 0.05}, False) == "noise", "under 100 games is noise")
    check(execute.execution_verdict(strong, True) == "maybe", "a result carried by ten games is maybe")
    cells = {
        15: {"bets": 100, "roi": 0.10, "roi_low": 0.01},
        30: {"bets": 100, "roi": 0.05, "roi_low": -0.01},
        60: {"bets": 100, "roi": -0.02, "roi_low": -0.10},
        120: {"bets": 10, "roi": None, "roi_low": None},
    }
    check(execute.dies_at(cells) == 30, "the edge dies at the first delay whose range includes zero")
    check(execute.JUDGED_DELAY == 60 and execute.live.LIVE_EDGE == 0.08, "the judged delay and the 8 cents stay put")


def test_goal_alert_rules():
    import alert
    import execute

    check(alert.ALERT_DELAY == 30 and alert.STAKE == 50, "the paper alert waits 30 seconds and needs $50")
    check(alert.FILL_WAIT == 30 and alert.SIZE_WINDOW == 60, "the fill window and the size window stay the ones from the study")
    check(alert.deliver({"id": "x"}) is None, "delivery sends nothing")
    check(alert.delay_seconds(1_000_030, 1_000_000) == 30, "detection delay is when we saw it minus the goal clock")
    check(alert.delay_seconds(1_000, None) is None, "a missing goal clock is not a made-up delay")
    check(alert.action_time(1_000) == 1_030, "we can act 30 seconds after we detect the goal")
    fresh, seen, joined = alert.fresh_goals([], [{"event_id": 1}, {"event_id": 2}], False)
    check(fresh == [] and seen == [1, 2] and joined, "goals already on the board are not alerts")
    fresh, seen, _joined = alert.fresh_goals(seen, [{"event_id": 2}, {"event_id": 3}], True)
    check([item["event_id"] for item in fresh] == [3] and seen == [1, 2, 3], "only a goal that appears later is new")
    goal = {"event_id": 3, "goal_time": 1000, "detect_time": 1010, "period_type": "REG"}
    other = {"event_id": 4, "goal_time": 1100, "detect_time": 1110, "period_type": "REG"}
    later = {"event_id": 5, "goal_time": 1300, "detect_time": 1310, "period_type": "REG"}
    check(alert.other_goal_in_window(goal, [goal, other]), "a second goal inside 2 minutes blocks the first")
    check(not alert.other_goal_in_window(goal, [goal, later]), "a goal after 2 minutes does not block the first")
    check(not alert.regulation({"period_type": "OT", "period": 4}), "overtime is not an alert")
    check(alert.regulation({"period_type": "REG", "period": 2}), "a regulation goal can be an alert")
    trades = [
        {"t": 1000, "p": 0.40, "s": 10, "side": "BUY", "token": "home"},
        {"t": 1060, "p": 0.55, "s": 100, "side": "BUY", "token": "home"},
        {"t": 1070, "p": 0.50, "s": 200, "side": "BUY", "token": "home"},
        {"t": 1065, "p": 0.70, "s": 500, "side": "SELL", "token": "home"},
        {"t": 1062, "p": 0.30, "s": 50, "side": "BUY", "token": "away"},
    ]
    check(alert.first_buy(trades, "home", 1060, 30) == execute.first_buy(trades, "home", 1060, 30), "the alert fill matches the study")
    check(
        abs(alert.notional_at_or_better(trades, "home", 1060, 60, 0.55) - execute.notional_at_or_better(trades, "home", 1060, 60, 0.55)) < 1e-6,
        "the alert size matches the study",
    )
    filled = alert.fill_alert(trades, 0.70, 1060)
    check(filled["side"] == "home" and filled["price"] == 0.55 and filled["dollars"] >= 50, "a $50 home ask under the model is an alert")
    check(alert.fill_alert(trades, 0.50, 1060) is None, "an 8 cent gap that is not there is not an alert")
    thin = [{"t": 1060, "p": 0.40, "s": 10, "side": "BUY", "token": "home"}]
    check(alert.fill_alert(thin, 0.70, 1060) is None, "four dollars at the ask is not a $50 alert")
    check(alert.has_alert([{"game_id": 7}], 7), "a game that already has an alert does not get a second one")
    check(not alert.has_alert([], 7), "a game with no alert can still get one")
    plays = [{
        "scoringPlay": True,
        "period": {"number": 1},
        "clock": {"displayValue": "0:36"},
        "homeScore": 1,
        "awayScore": 0,
        "wallclock": "2026-12-03T00:40:36Z",
    }]
    wall = alert.match_wallclock(plays, 1, "00:36", 1, 0)
    check(wall == alert.live._unix("2026-12-03T00:40:36Z"), "the goal clock is the ESPN wall clock for that goal")
    check(alert.match_wallclock(plays, 1, "00:36", 0, 1) is None, "a 0-0 mixup is not the same goal")
    check(alert.delay_seconds(wall + 18, wall) == 18, "an 18 second lag is 18 seconds")
    log = alert.blank_log()
    log["goals"] = [
        {"delay_seconds": 12},
        {"delay_seconds": 18},
        {"delay_seconds": None},
    ]
    alert.summarize(log)
    check(log["summary"]["alerts"] == 0 and log["summary"]["roi"] is None, "no settled alert means no ROI")
    check(log["summary"]["avg_detection_delay"] == 15.0, "the delay is the average of the goals we actually saw")
    from datetime import datetime, timezone

    now = alert.paper._unix("2026-12-03T00:31:00Z")
    pregame = {"gameState": "PRE", "startTimeUTC": "2026-12-03T00:30:00Z"}
    check(
        alert._still_needed([pregame], {"pending": []}, now, now - 60, alert.BUDGET_SECONDS),
        "a game that has just started and is still pregame stays in the window",
    )
    tomorrow = {"gameState": "FUT", "startTimeUTC": "2026-12-04T00:30:00Z"}
    check(
        not alert._still_needed([tomorrow], {"pending": []}, now, now, alert.BUDGET_SECONDS),
        "a game more than six hours away does not keep the window open",
    )
    soon = {"gameState": "FUT", "startTimeUTC": "2026-12-03T04:00:00Z"}
    check(alert.in_window(soon, now), "a game a few hours away is in the window")
    check(
        alert._still_needed([soon], {"pending": []}, now, now, 2 * 3600),
        "a puck drop a few hours out keeps the job polling past this job's budget",
    )
    check(alert.in_window(pregame, now), "a pregame that has reached its start stays in the window")
    check(
        alert._pause([{"gameState": "FUT", "startTimeUTC": "2027-01-01T00:00:00Z"}], {"pending": []}) == 60,
        "a game that has not started is checked once a minute",
    )
    check(
        alert._pause([pregame], {"pending": []}) == alert.POLL_SECONDS,
        "a game that has reached its start is checked on the fast poll",
    )
    check(alert._still_needed([], {"pending": [{}]}, now, now, alert.BUDGET_SECONDS), "a fill that is still open keeps the window up")
    asked = []

    def fake_days(day):
        asked.append(day.date().isoformat())
        return [{"id": day.date().isoformat(), "startTimeUTC": f"{day.date().isoformat()}T00:00:00Z"}]

    original = alert.paper._schedule_days
    alert.paper._schedule_days = fake_days
    try:
        slate = alert.load_slate(datetime(2026, 12, 3, 0, 20, tzinfo=timezone.utc))
    finally:
        alert.paper._schedule_days = original
    check(asked == ["2026-12-02", "2026-12-03"], "the slate includes yesterday, which is where a midnight start is listed")
    check([game["id"] for game in slate] == ["2026-12-02", "2026-12-03"], "the two days are both kept")


def test_edge_hunt_rules():
    check(edgehunt.MIN_BETS == 100, "a verdict needs 100 bets")
    check(edgehunt.PRICE_MIN == 0.05 and edgehunt.PRICE_MAX == 0.95, "the price band is 5 to 95 cents")
    check(edgehunt.MAX_AGE == 3 * 3600, "a trade older than 3 hours is not the clock price")
    check(edgehunt.MOVE == 0.04, "the late fade starts at 4 cents")
    check(edgehunt.GAP == 0.05, "the book gap is 5 cents after the fee")
    check(edgehunt.ASSUMED_POLY_RATE == 0.05, "a missing Polymarket fee is the 5 cent schedule")
    check(edgehunt.rested_side(True, False) == "away", "the rested team is the one that did not play yesterday")
    check(edgehunt.rested_side(False, False) is None, "both teams rested is not a back-to-back bet")
    check(edgehunt.rested_side(True, True) is None, "both teams tired is not a one-sided back-to-back")
    away_prev = {"date": "2026-01-01", "away_abbrev": "TOR", "home_abbrev": "BOS"}
    game = {"date": "2026-01-03", "away_abbrev": "TOR", "home_abbrev": "MTL"}
    check(edgehunt.on_road_trip(away_prev, game, False), "a road game 2 days later is a road trip")
    check(not edgehunt.on_road_trip(away_prev, game, True), "the home team playing yesterday is not this bet")
    yesterday = {"date": "2026-01-02", "away_abbrev": "TOR", "home_abbrev": "BOS"}
    check(not edgehunt.on_road_trip(yesterday, game, False), "a back-to-back is not the road-trip bet")
    check(edgehunt.late_side(0.40, 0.45) == "away", "a 5 cent rise is faded by buying the away team")
    check(edgehunt.late_side(0.50, 0.45) == "home", "a 5 cent fall is faded by buying the home team")
    check(edgehunt.late_side(0.50, 0.53) is None, "a 3 cent move is not a bet")
    points = [(10, 0.40, 5.0), (200, 0.50, 8.0), (500, 0.70, 9.0)]
    check(edgehunt.last_point(points, 150, 100) is None, "a trade older than the age limit is not used")
    fresh = edgehunt.last_point(points, 250, 100)
    check(fresh is not None and fresh[1] == 0.50, "the last trade at or before the clock is the price")
    check(edgehunt.last_point(points, 250, None)[1] == 0.50, "a later trade is not the close")
    check(edgehunt.cheaper_over(0.40, 0.50, 0.0, 0.0) == "poly", "the book 10 cents cheaper is the bet")
    check(edgehunt.cheaper_over(0.40, 0.44, 0.0, 0.0) is None, "a 4 cent gap is not the 5 cent rule")
    check(edgehunt.settle(True, False) is None, "an exchange that contradicts the score is dropped")
    check(edgehunt.settle("void", True) is None, "a 50-50 resolution is dropped")
    check(edgehunt.settle(None, True) is True, "a missing exchange result uses the score")
    check(edgehunt.settle(False, False) is False, "an exchange that matches the score is kept")
    candle = {"end_period_ts": 50, "price": {"close": "0.46"}, "volume": "12.00"}
    later = {"end_period_ts": 80, "price": {"close": "0.90"}, "volume": "3"}
    parsed = edgehunt.kalshi_points([candle, later], 60)
    check(parsed == [(50, 0.46, 12.0)], "a candle that ends after puck drop is ignored")
    check(edgehunt._team_suffix("KXNHLSPREAD-25DEC13EDMTOR-TB2", "TBL"), "TB2 is Tampa's 1.5 ticker")
    check(not edgehunt._team_suffix("KXNHLSPREAD-25DEC13EDMTOR-TBL2", "TBL"), "TBL2 is not the TB code")
    check(edgehunt.poly_rate({"feesEnabled": False}) == 0.0, "a market with fees off is charged zero")
    check(edgehunt.poly_rate({"feesEnabled": True, "feeSchedule": {"rate": 0.03}}) == 0.03, "a published 3 cent rate is used")
    check(edgehunt.poly_rate({}) == 0.05, "no fee field at all uses the 5 cent schedule")
    check(edgehunt.judge({"bets": 40, "roi_low": 0.1, "mean_clv": 0.01}) == "not enough data", "40 bets is not enough")
    check(edgehunt.judge({"bets": 120, "roi_low": 0.01, "mean_clv": 0.01}) == "real", "a range above zero and a positive close is real")
    check(edgehunt.judge({"bets": 120, "roi_low": 0.01, "mean_clv": -0.01}) == "noise", "a negative close is not real")
    check(edgehunt.judge({"bets": 120, "roi_low": -0.01, "mean_clv": 0.02}) == "noise", "a range that includes zero is noise")


def test_wave2_rules():
    check(edgehunt2.REG_GOALS == 7707 and edgehunt2.REG_GAMES == 1312, "the goal total is the 2024/25 count")
    check(sum(edgehunt2.PERIOD_GOALS) == 7707, "the period shares are the same 7,707 goals")
    check(edgehunt2.POINT_POINTS == 21189 and edgehunt2.POINT_SKATER_GAMES == 47225, "the points prior is the 2024/25 skater count")
    check(edgehunt2.PRIOR_GAMES == 8, "points use the same eight-game shrinkage as anytime goals")
    check(edgehunt2.EDGE == 0.05, "the wave 2 gap is 5 cents")
    check(edgehunt2.CLOCKS == (12, 6), "the clock is 12 hours, then 6, and nothing later")
    check(set(edgehunt2.SEEDS.values()).isdisjoint(set(edgehunt.SEEDS.values())), "wave 2 seeds are not the first six")
    check(edgehunt2.choose_clock({12: 100, 6: 0}) == 12, "100 games at 12 hours keeps that clock")
    check(edgehunt2.choose_clock({12: 99, 6: 100}) == 6, "99 games at 12 hours falls through to 6")
    check(edgehunt2.choose_clock({12: 10, 6: 10}) is None, "neither short clock is stretched to a later one")
    even_home, even_away = edgehunt2.split_rates(0.5)
    check(abs(even_home - even_away) < 0.02, "a coin-flip game splits the goals about evenly")
    home, away = edgehunt2.split_rates(0.62)
    check(home > away, "a 62% home side is given the higher scoring rate")
    home_p, away_p, tie_p = edgehunt2.period_outcome(home, away, 1)
    check(abs(home_p + away_p + tie_p - 1.0) < 1e-9, "a period's three outcomes sum to 1")
    check(home_p > away_p, "the favorite is still the favorite in the first period")
    check(home_p < 0.62, "a period win is less likely than the game win, because of ties")
    check(0.0 < edgehunt2.period_over(home, away, 1, 1.5) < 1.0, "the period total is a probability")
    cold = edgehunt2.point_probability(0, 0)
    check(abs(cold - (1.0 - math.exp(-edgehunt2.point_rate()))) < 1e-12, "a new skater starts at the 2024/25 rate")
    check(edgehunt2.point_probability(10, 10) > cold, "a point-a-game skater is above the prior")
    from datetime import datetime, timezone

    def iso(stamp):
        return datetime.fromtimestamp(stamp, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    puck = 1_700_000_100
    points = edgehunt2.trades_to_points(
        [
            {"created_time": iso(puck - 30), "yes_price_dollars": "0.4000", "count_fp": "5.00"},
            {"created_time": iso(puck - 10), "yes_price_dollars": "0.4200", "count_fp": "7.00"},
            {"created_time": iso(puck + 5), "yes_price_dollars": "0.9000", "count_fp": "100.00"},
        ],
        puck,
    )
    check(len(points) == 1 and points[0][1] == 0.42 and points[0][2] == 12, "one minute keeps the last trade and adds the contracts")
    check(points[0][0] == puck - 10, "the point is the trade time, not a later candle")


def test_wave3_rules():
    import edgehunt3
    import live

    check(edgehunt3.SAVE_SAVES == 64746 and edgehunt3.SAVE_STARTS == 2624, "the save prior is the 2024/25 starter count")
    check(edgehunt3.PRIOR_GAMES == 8, "saves use the same eight-game shrinkage")
    check(edgehunt3.BID_GAP == 0.08 and edgehunt3.REST_SECONDS == 60, "the resting bid is 8 cents for 60 seconds")
    check(edgehunt3.MIN_DOLLARS == 50.0 and edgehunt3.MAKER_FEE == 0.0, "a fill needs $50 and the maker pays no fee")
    check(edgehunt3.CLOCK_HOURS == (1.0, 0.25), "the late clocks are fixed at 1 hour and 15 minutes")
    check(edgehunt3.CLOCK_HOURS != edgehunt2.CLOCKS, "wave 3 does not reuse the 12-hour and 6-hour fallback")
    used = set(edgehunt.SEEDS.values()) | set(edgehunt2.SEEDS.values())
    check(set(edgehunt3.SEEDS.values()).isdisjoint(used), "wave 3 seeds are new")
    check(set(edgehunt3.SEEDS.values()) == set(range(8301, 8314)), "the seeds are 8301 through 8313")
    cold = edgehunt3.shrunk_saves(0, 0)
    check(abs(cold - edgehunt3.save_rate()) < 1e-12, "a new starter begins at the 2024/25 save rate")
    check(edgehunt3.shrunk_saves(300, 10) > cold, "a 30-save starter is above the prior")
    check(abs(edgehunt3.saves_over(cold, cold) - 0.5) < 0.05, "a mean on the strike is about a coin flip")
    markets = [{"floor": 23.5, "ticker": "low"}, {"floor": 24.5, "ticker": "high"}]
    check(edgehunt3.closest_market(markets, 24.0)["ticker"] == "low", "a tie between strikes takes the lower one")
    check(edgehunt3.closest_market(markets, 24.2)["ticker"] == "high", "the closer strike wins when it is not a tie")
    home, away, tie, over = edgehunt3.period_state(3.0, 2.4, 1, 0, 0, 0)
    check(abs(home + away + tie - 1.0) < 1e-9, "a live period still sums to 1")
    check(home > away, "the higher rate is the period favorite from the opening faceoff")
    done = edgehunt3.period_state(3.0, 2.4, 1, 20 * 60, 2, 0)
    check(abs(done[0] - 1.0) < 1e-9 and done[3] == 1.0, "a period that is over, with a lead, stays that way")
    check(edgehunt3.team_over(4, 0.2) == 1.0, "four goals already scored is over 3.5")
    check(abs(edgehunt3.pull_mean(3.0, 10.0, 1.6) - 0.56) < 1e-12, "two empty-net minutes then the base rate")
    check(live.situation_multipliers("0651") == (live.EMPTY_FOR, live.EMPTY_AGAINST), "0651 is the home goalie pulled")
    start = 1_000
    trades = [
        (start, 0.20, 1000),
        (start + 10, 0.40, 100),
        (start + 20, 0.50, 500),
        (start + 30, 0.30, 40),
        (start + 61, 0.10, 1000),
    ]
    hit = edgehunt3.resting_fill(trades, start, start + 60, 0.42, "yes")
    check(hit is not None and hit["price"] == 0.42 and hit["stamp"] == start + 30, "the fill is the bid, once $50 has traded at or below it")
    check(edgehunt3.resting_fill(trades, start, start + 60, 0.35, "yes") is None, "forty dollars at or below the bid is not a fill")
    check(edgehunt3.resting_fill(trades, start, start + 60, 0.04, "yes") is None, "a bid under 5 cents is not posted")
    home_id, away_id = 10, 20
    payload = {"plays": [
        {
            "periodDescriptor": {"periodType": "REG"},
            "typeDescKey": "shot-on-goal",
            "details": {"eventOwnerTeamId": home_id, "goalieInNetId": 99},
        },
        {
            "periodDescriptor": {"periodType": "REG"},
            "typeDescKey": "goal",
            "details": {"eventOwnerTeamId": away_id, "goalieInNetId": 77},
        },
    ]}
    counted = edgehunt3._goalie_lines(payload, {"home_id": home_id, "away_id": away_id})
    check(counted["starter"]["away"] == "99" and counted["saves"]["99"] == 1, "the away starter is the goalie who faced the first home shot")
    check(counted["starter"]["home"] == "77" and counted["saves"]["77"] == 0, "a goal against the home starter is not a save")


def test_wave4_rules():
    import edgehunt4

    edgehunt4.self_check()
    check(True, "wave 4 rules, the penalty-shot label, and the one-bet tie break")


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
    test_total_and_puck_line_rules()
    test_first_half_does_not_include_game_42()
    test_cup_bracket_and_simulation()
    test_margin_fix_and_verdicts()
    test_paper_rules_and_live_model()
    test_execution_fill()
    test_goal_alert_rules()
    test_edge_hunt_rules()
    test_wave2_rules()
    test_wave3_rules()
    test_wave4_rules()
    print("All checks passed.")


if __name__ == "__main__":
    main()
