"""Checks for the new-strategy study. No network and no season scores."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import new_strategies as ns


def test_taker_ignores_prints_before_action():
    trades = [
        {"t": 100, "p": 0.40, "s": 100, "side": "yes"},
        {"t": 130, "p": 0.40, "s": 100, "side": "yes"},
    ]
    fill = ns.taker_fill(trades, action=120, deadline=200, limit=0.40, stake=25, side="yes")
    assert fill is not None
    assert fill["t"] == 130
    assert abs(fill["price"] - 0.40) < 1e-9


def test_taker_respects_size_and_limit():
    thin = [{"t": 150, "p": 0.40, "s": 10, "side": "yes"}]
    assert ns.taker_fill(thin, 120, 200, 0.40, 25, "yes") is None
    rich = [
        {"t": 150, "p": 0.50, "s": 100, "side": "yes"},
        {"t": 160, "p": 0.40, "s": 30, "side": "yes"},
        {"t": 170, "p": 0.41, "s": 40, "side": "yes"},
    ]
    fill = ns.taker_fill(rich, 120, 200, 0.41, 25, "yes")
    assert fill is not None
    assert fill["t"] == 170
    assert fill["price"] <= 0.41 + 1e-9
    assert fill["dollars"] >= 25 - 1e-6


def test_a_print_well_under_the_ask_is_not_a_taker_fill():
    trades = [{"t": 150, "p": 0.30, "s": 200, "side": "yes"}]
    assert ns.taker_fill(trades, 120, 200, 0.40, 25, "yes") is None


def test_no_side_is_not_a_yes_fill():
    trades = [{"t": 150, "p": 0.40, "s": 100, "side": "no"}]
    assert ns.taker_fill(trades, 120, 200, 0.40, 25, "yes") is None


def test_quote_does_not_read_a_later_minute():
    candles = [
        {"end": 60, "ask": 0.40, "bid": 0.38, "close": 0.39},
        {"end": 120, "ask": 0.70, "bid": 0.68, "close": 0.69},
    ]
    quote = ns.quote_at(candles, action=90, stale=180)
    assert quote is not None
    assert abs(quote["ask"] - 0.40) < 1e-9


def test_delay_pushes_the_action_past_the_wall():
    delays = [51, 80, 30]
    action = ns.action_time(1_000, delays, game_id=7, key="pull")
    assert action >= 1_000 + min(delays)
    assert action <= 1_000 + max(delays)
    assert action == ns.action_time(1_000, delays, game_id=7, key="pull")


def test_usual_starter_ignores_tonight():
    history = ["A", "A", "B", "A", "A"]
    assert ns.usual_starter(history) == "A"
    assert ns.usual_starter(["A", "B"]) is None


def test_selection_uses_only_the_rows_it_is_given():
    good = {
        "id": "stale_b2b",
        "bets": 50,
        "roi_low": 0.02,
        "mean_clv": 0.01,
        "clv_coverage": 1,
    }
    weak = {
        "id": "open_drift",
        "bets": 80,
        "roi_low": 0.01,
        "mean_clv": 0.02,
        "clv_coverage": 1,
    }
    short = {
        "id": "venue_gap",
        "bets": 39,
        "roi_low": 0.20,
        "mean_clv": 0.05,
        "clv_coverage": 1,
    }
    negative_clv = {
        "id": "power_play",
        "bets": 60,
        "roi_low": 0.04,
        "mean_clv": -0.01,
        "clv_coverage": 1,
    }
    chosen = ns.select_candidates([short, negative_clv, good, weak])
    assert chosen == ["stale_b2b", "open_drift"]


def test_holdout_must_clear_before_a_rule_is_frozen():
    chosen = ["stale_b2b", "open_drift"]
    oos = {
        "stale_b2b": {"bets": 30, "roi": 0.04, "roi_low": 0.01, "mean_clv": 0.02},
        "open_drift": {"bets": 40, "roi": 0.08, "roi_low": -0.01, "mean_clv": 0.03},
    }
    assert ns.confirm_holdout(chosen, oos) == ["stale_b2b"]


def test_total_price_matches_a_market_it_was_inverted_from():
    price = 0.52
    line = 6.5
    share = 0.54
    lam = ns.implied_total(price, line, share)
    fair = ns.total_over(0, 0, lam, share, 60.0, line)
    assert abs(fair - price) < 0.01


def test_candle_reads_the_dollar_field_names():
    rows = ns._candle_rows({"candlesticks": [{
        "end_period_ts": 10,
        "price": {"close_dollars": "0.4500"},
        "yes_ask": {"close_dollars": "0.4600"},
        "yes_bid": {"close_dollars": "0.4400"},
    }]})
    assert rows == [[10, 0.45, 0.46, 0.44]]


def test_fee_matches_the_published_schedule():
    assert abs(ns.taker_fee(0.50, "quadratic") - 0.04) < 1e-9
    assert abs(ns.maker_fee(0.50, "quadratic_with_maker_fees") - 0.01) < 1e-9
    assert ns.maker_fee(0.50, "quadratic") == 0.0


def test_round44_fifty_cents_splits_the_over_and_utah_is_not_a_border_club():
    assert ns.over_favored(0.50) is True
    assert ns.over_favored(0.62) is True
    assert ns.over_favored(0.49) is False
    assert ns.OVER_FAVOR == 0.50
    assert ns.cross_border("TOR", "BOS") is True
    assert ns.cross_border("BOS", "VAN") is True
    assert ns.cross_border("TOR", "MTL") is False
    assert ns.cross_border("BOS", "NYR") is False
    assert ns.cross_border("UTA", "COL") is False
    prior = []
    for number in range(2, 44):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND44:
        assert text not in seen
    assert ns.ROUND44_SEEDS["tot_over_home"] == 13601
    assert ns.ROUND44_SEEDS["border_home"] == 13605


def test_round43_next_game_is_the_schedule_and_a_finale_has_none():
    games = [
        {"id": 1, "season": 20252026, "date": "2025-10-07", "start": "23:00", "home_abbrev": "BOS", "away_abbrev": "FLA", "home_score": 1, "away_score": 0},
        {"id": 2, "season": 20252026, "date": "2025-10-09", "start": "23:00", "home_abbrev": "BOS", "away_abbrev": "CHI", "home_score": 2, "away_score": 2},
        {"id": 3, "season": 20252026, "date": "2025-10-11", "start": "23:00", "home_abbrev": "DET", "away_abbrev": "BOS", "home_score": 4, "away_score": 1},
        {"id": 4, "season": 20252026, "date": "2025-10-12", "start": "23:00", "home_abbrev": "FLA", "away_abbrev": "TOR", "home_score": 3, "away_score": 2},
        {"id": 5, "season": 20262027, "date": "2026-10-07", "start": "23:00", "home_abbrev": "BOS", "away_abbrev": "FLA", "home_score": 1, "away_score": 1},
    ]
    spots = ns.next_spots(games)
    assert spots[1]["home"] == "home" and spots[1]["away"] == "home"
    assert spots[2]["home"] == "road"
    assert spots[3]["home"] is None and spots[3]["away"] is None
    assert spots[4]["home"] is None
    assert spots[5]["home"] is None and spots[5]["away"] is None
    prior = []
    for number in range(2, 43):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND43:
        assert text not in seen
    assert ns.ROUND43_SEEDS["nest_home"] == 13501
    assert ns.ROUND43_SEEDS["trip_end"] == 13505


def test_round42_home_rink_distance_ignores_the_previous_game_and_the_islanders_are_not_original_six():
    assert ns.rink_hours_apart("BOS", "NYR", "2025-10-07") == 0
    assert ns.rink_hours_apart("LAK", "BOS", "2025-10-07") == 3
    assert ns.rink_hours_apart("CHI", "BOS", "2025-10-07") == 1
    assert ns.rink_hours_apart("COL", "BOS", "2025-10-07") == 2
    assert ns.LONG_TRIP == 2
    assert "NYR" in ns.ORIGINAL_SIX and "TOR" in ns.ORIGINAL_SIX and "CHI" in ns.ORIGINAL_SIX
    assert "NYI" not in ns.ORIGINAL_SIX and "UTA" not in ns.ORIGINAL_SIX
    prior = []
    for number in range(2, 42):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND42:
        assert text not in seen
    assert ns.ROUND42_SEEDS["long_home"] == 13401
    assert ns.ROUND42_SEEDS["six_away"] == 13405


def test_round41_meeting_count_ignores_the_winner_and_utah_is_not_canadian():
    games = [
        {"id": 2, "season": 20252026, "date": "2025-11-01", "start": "20:00", "home_abbrev": "FLA", "away_abbrev": "BOS"},
        {"id": 1, "season": 20252026, "date": "2025-10-07", "start": "23:00", "home_abbrev": "BOS", "away_abbrev": "FLA"},
        {"id": 3, "season": 20252026, "date": "2025-10-07", "start": "18:00", "home_abbrev": "TOR", "away_abbrev": "MTL"},
        {"id": 4, "season": 20262027, "date": "2026-10-07", "start": "23:00", "home_abbrev": "BOS", "away_abbrev": "FLA"},
        {"id": 5, "season": 20252026, "date": "2025-10-09", "start": "02:00", "home_abbrev": "UTA", "away_abbrev": "COL"},
    ]
    counts = ns.prior_meetings(games)
    assert counts[1] == 0 and counts[2] == 1
    assert counts[3] == 0 and counts[4] == 0 and counts[5] == 0
    assert "TOR" in ns.CANADIAN and "MTL" in ns.CANADIAN and "WPG" in ns.CANADIAN
    assert "UTA" not in ns.CANADIAN and "BOS" not in ns.CANADIAN
    prior = []
    for number in range(2, 41):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND41:
        assert text not in seen
    assert ns.ROUND41_SEEDS["first_meet_home"] == 13301
    assert ns.ROUND41_SEEDS["canada_home"] == 13305


def test_round40_slate_counts_the_date_and_a_local_broadcast_is_not_national():
    games = []
    for number in range(1, 9):
        games.append({"id": number, "season": 20252026, "date": "2025-10-07"})
    for number in range(9, 16):
        games.append({"id": number, "season": 20252026, "date": "2025-10-08"})
    games.append({"id": 16, "season": 20262027, "date": "2026-10-07"})
    sizes = ns.slate_sizes(games)
    assert sizes[1] == 8 and sizes[8] == 8
    assert sizes[9] == 7 and sizes[15] == 7
    assert sizes[16] == 1
    assert ns.is_us_national([{"market": "N", "countryCode": "US"}]) is True
    assert ns.is_us_national([{"market": "H", "countryCode": "US"}]) is False
    assert ns.is_us_national([{"market": "N", "countryCode": "CA"}]) is False
    assert ns.is_us_national(None) is False
    assert ns.BUSY_SLATE == 8
    prior = []
    for number in range(2, 40):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND40:
        assert text not in seen
    assert ns.ROUND40_SEEDS["busy_home"] == 13201
    assert ns.ROUND40_SEEDS["national_home"] == 13205


def test_round39_opening_goal_is_not_a_tie_and_overtime_is_left_out():
    sequence = [
        {"kind": "Faceoff", "period": 1, "elapsed": 0, "wall": 1000, "home": 0, "away": 0, "goal": False},
        {"kind": "Goal", "period": 1, "elapsed": 40, "wall": 1100, "home": 1, "away": 0, "goal": True},
        {"kind": "Goal", "period": 1, "elapsed": 200, "wall": 1300, "home": 1, "away": 1, "goal": True},
        {"kind": "Goal", "period": 2, "elapsed": 10, "wall": 2000, "home": 2, "away": 1, "goal": True},
        {"kind": "Goal", "period": 4, "elapsed": 10, "wall": 4000, "home": 2, "away": 2, "goal": True},
    ]
    marks = ns.regulation_marks(sequence)
    assert [mark["wall"] for mark in marks] == [1100, 1300, 2000]
    assert marks[0]["first"] is True and marks[0]["home_scored"] is True and marks[0]["tied"] is False
    assert marks[1]["tied"] is True and marks[1]["away_scored"] is True and marks[1]["first"] is False
    assert marks[2]["tied"] is False and marks[2]["home_scored"] is True
    assert ns.power_play_side((1.0, 1.0), (1.8, 0.55)) is True
    assert ns.power_play_side((1.0, 1.0), (0.55, 1.8)) is False
    assert ns.power_play_side((1.8, 0.55), (1.8, 0.55)) is None
    prior = []
    for number in range(2, 39):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND39:
        assert text not in seen
    assert ns.ROUND39_SEEDS["first_for"] == 13101
    assert ns.ROUND39_SEEDS["pp_plain"] == 13105


def test_round38_other_side_margin_ignores_tonight():
    games = [
        {"id": 1, "season": 20252026, "date": "2025-10-07", "start": 1, "home_abbrev": "BOS", "away_abbrev": "FLA", "home_score": 4, "away_score": 1},
        {"id": 2, "season": 20252026, "date": "2025-10-08", "start": 1, "home_abbrev": "BOS", "away_abbrev": "CHI", "home_score": 2, "away_score": 1},
        {"id": 3, "season": 20252026, "date": "2025-10-09", "start": 1, "home_abbrev": "BOS", "away_abbrev": "DET", "home_score": 3, "away_score": 0},
        {"id": 5, "season": 20252026, "date": "2025-10-11", "start": 1, "home_abbrev": "NYR", "away_abbrev": "TOR", "home_score": 1, "away_score": 3},
        {"id": 7, "season": 20252026, "date": "2025-10-13", "start": 1, "home_abbrev": "NYR", "away_abbrev": "PIT", "home_score": 1, "away_score": 2},
        {"id": 8, "season": 20252026, "date": "2025-10-14", "start": 1, "home_abbrev": "NYR", "away_abbrev": "PHI", "home_score": 2, "away_score": 1},
        {"id": 9, "season": 20252026, "date": "2025-10-15", "start": 1, "home_abbrev": "ANA", "away_abbrev": "VGK", "home_score": 1, "away_score": 4},
        {"id": 10, "season": 20252026, "date": "2025-10-16", "start": 1, "home_abbrev": "SEA", "away_abbrev": "VGK", "home_score": 2, "away_score": 3},
    ]
    form = ns.season_form(games)
    assert form[1]["home_won_by_two"] is False and form[1]["home_lost_by_one"] is False
    assert form[2]["home_won_by_two"] is True and form[2]["home_won_by_one"] is False
    assert form[3]["home_won_by_one"] is True and form[3]["home_won_by_two"] is False
    assert form[7]["home_lost_by_two"] is True and form[7]["home_lost_by_one"] is False
    assert form[8]["home_lost_by_one"] is True and form[8]["home_lost_by_two"] is False
    assert form[10]["away_won_by_two"] is True and form[10]["away_won_by_one"] is False
    prior = []
    for number in range(2, 38):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND38:
        assert text not in seen
    assert ns.ROUND38_SEEDS["fade_won_two_home"] == 13001
    assert ns.ROUND38_SEEDS["fade_lost_one_home"] == 13005


def test_round37_middle_total_ignores_tonight():
    games = [
        {"id": 1, "season": 20252026, "date": "2025-10-07", "start": 1, "home_abbrev": "BOS", "away_abbrev": "FLA", "home_score": 3, "away_score": 2},
        {"id": 2, "season": 20252026, "date": "2025-10-08", "start": 1, "home_abbrev": "BOS", "away_abbrev": "CHI", "home_score": 1, "away_score": 0},
        {"id": 3, "season": 20252026, "date": "2025-10-09", "start": 1, "home_abbrev": "ANA", "away_abbrev": "VGK", "home_score": 4, "away_score": 3},
        {"id": 4, "season": 20252026, "date": "2025-10-10", "start": 1, "home_abbrev": "SEA", "away_abbrev": "VGK", "home_score": 1, "away_score": 0},
        {"id": 5, "season": 20252026, "date": "2025-10-11", "start": 1, "home_abbrev": "TOR", "away_abbrev": "NYR", "home_score": 3, "away_score": 1},
        {"id": 6, "season": 20252026, "date": "2025-10-12", "start": 1, "home_abbrev": "BUF", "away_abbrev": "NYR", "home_score": 2, "away_score": 3},
    ]
    form = ns.season_form(games)
    assert form[1]["home_mid_total"] is False
    assert form[2]["home_mid_total"] is True and form[2]["home_low_total"] is False and form[2]["home_high_total"] is False
    assert form[4]["away_high_total"] is True and form[4]["away_mid_total"] is False
    assert form[6]["away_low_total"] is True and form[6]["away_mid_total"] is False
    prior = []
    for number in range(2, 37):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND37:
        assert text not in seen
    assert ns.ROUND37_SEEDS["mid_home"] == 12901
    assert ns.ROUND37_SEEDS["take_high_away"] == 12905


def test_round36_combined_total_ignores_tonight():
    games = [
        {"id": 1, "season": 20252026, "date": "2025-10-07", "start": 1, "home_abbrev": "BOS", "away_abbrev": "FLA", "home_score": 4, "away_score": 3},
        {"id": 2, "season": 20252026, "date": "2025-10-08", "start": 1, "home_abbrev": "BOS", "away_abbrev": "CHI", "home_score": 1, "away_score": 0},
        {"id": 3, "season": 20252026, "date": "2025-10-09", "start": 1, "home_abbrev": "ANA", "away_abbrev": "VGK", "home_score": 2, "away_score": 1},
        {"id": 4, "season": 20252026, "date": "2025-10-10", "start": 1, "home_abbrev": "SEA", "away_abbrev": "VGK", "home_score": 6, "away_score": 4},
    ]
    form = ns.season_form(games)
    assert form[1]["home_high_total"] is False and form[1]["home_low_total"] is False
    assert form[2]["home_high_total"] is True and form[2]["home_low_total"] is False
    assert form[4]["away_low_total"] is True and form[4]["away_high_total"] is False
    prior = []
    for number in range(2, 36):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND36:
        assert text not in seen
    assert ns.ROUND36_SEEDS["high_home"] == 12801
    assert ns.ROUND36_SEEDS["fade_high_home"] == 12805


def test_round35_allowed_four_ignores_tonight():
    games = [
        {"id": 1, "season": 20252026, "date": "2025-10-07", "start": 1, "home_abbrev": "BOS", "away_abbrev": "FLA", "home_score": 5, "away_score": 1},
        {"id": 2, "season": 20252026, "date": "2025-10-08", "start": 1, "home_abbrev": "BOS", "away_abbrev": "CHI", "home_score": 1, "away_score": 4},
        {"id": 3, "season": 20252026, "date": "2025-10-09", "start": 1, "home_abbrev": "ANA", "away_abbrev": "VGK", "home_score": 2, "away_score": 6},
        {"id": 4, "season": 20252026, "date": "2025-10-10", "start": 1, "home_abbrev": "SEA", "away_abbrev": "VGK", "home_score": 1, "away_score": 0},
        {"id": 5, "season": 20252026, "date": "2025-10-11", "start": 1, "home_abbrev": "TOR", "away_abbrev": "NYR", "home_score": 5, "away_score": 2},
        {"id": 6, "season": 20252026, "date": "2025-10-12", "start": 1, "home_abbrev": "BUF", "away_abbrev": "NYR", "home_score": 1, "away_score": 3},
    ]
    form = ns.season_form(games)
    assert form[1]["home_scored_four"] is False and form[1]["home_allowed_four"] is False
    assert form[2]["home_scored_four"] is True and form[2]["home_allowed_four"] is False
    assert form[4]["away_scored_four"] is True and form[4]["away_allowed_four"] is False
    assert form[6]["away_allowed_four"] is True and form[6]["away_scored_four"] is False
    prior = []
    for number in range(2, 35):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND35:
        assert text not in seen
    assert ns.ROUND35_SEEDS["fade_four_home"] == 12701
    assert ns.ROUND35_SEEDS["fade_leak_home"] == 12705


def test_round34_even_rest_and_four_goals_ignore_tonight():
    rest = [
        {"id": 1, "season": 20252026, "date": "2025-10-07", "start": 1, "home_abbrev": "DET", "away_abbrev": "VGK"},
        {"id": 2, "season": 20252026, "date": "2025-10-08", "start": 1, "home_abbrev": "BOS", "away_abbrev": "FLA"},
        {"id": 3, "season": 20252026, "date": "2025-10-10", "start": 1, "home_abbrev": "BOS", "away_abbrev": "VGK"},
        {"id": 4, "season": 20252026, "date": "2025-10-12", "start": 1, "home_abbrev": "BOS", "away_abbrev": "VGK"},
        {"id": 5, "season": 20252026, "date": "2025-10-13", "start": 1, "home_abbrev": "BOS", "away_abbrev": "VGK"},
    ]
    priors = ns.build_priors(rest, {})
    assert priors[3]["home_days"] == 2 and priors[3]["away_days"] == 3
    assert priors[4]["home_days"] == 2 and priors[4]["away_days"] == 2
    assert priors[5]["home_days"] == 1 and priors[5]["away_days"] == 1
    games = [
        {"id": 1, "season": 20252026, "date": "2025-10-07", "start": 1, "home_abbrev": "BOS", "away_abbrev": "FLA", "home_score": 5, "away_score": 1},
        {"id": 2, "season": 20252026, "date": "2025-10-08", "start": 1, "home_abbrev": "BOS", "away_abbrev": "CHI", "home_score": 2, "away_score": 3},
        {"id": 3, "season": 20252026, "date": "2025-10-09", "start": 1, "home_abbrev": "MTL", "away_abbrev": "OTT", "home_score": 5, "away_score": 4},
        {"id": 4, "season": 20252026, "date": "2025-10-10", "start": 1, "home_abbrev": "WSH", "away_abbrev": "OTT", "home_score": 2, "away_score": 0},
        {"id": 5, "season": 20252026, "date": "2025-10-11", "start": 1, "home_abbrev": "TOR", "away_abbrev": "NYR", "home_score": 3, "away_score": 2},
        {"id": 6, "season": 20252026, "date": "2025-10-12", "start": 1, "home_abbrev": "BUF", "away_abbrev": "NYR", "home_score": 2, "away_score": 1},
    ]
    form = ns.season_form(games)
    assert form[1]["home_scored_four"] is False
    assert form[2]["home_scored_four"] is True
    assert form[4]["away_scored_four"] is True
    assert form[6]["away_scored_four"] is False
    prior = []
    for number in range(2, 34):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND34:
        assert text not in seen
    assert ns.ROUND34_SEEDS["even_rest_home"] == 12601
    assert ns.ROUND34_SEEDS["four_away"] == 12605


def test_round33_rest_edge_and_one_goal_loss_ignore_tonight():
    games = [
        {"id": 1, "season": 20252026, "date": "2025-10-07", "start": 1, "home_abbrev": "BOS", "away_abbrev": "FLA", "home_score": 2, "away_score": 3},
        {"id": 2, "season": 20252026, "date": "2025-10-08", "start": 1, "home_abbrev": "CHI", "away_abbrev": "FLA", "home_score": 4, "away_score": 1},
        {"id": 3, "season": 20252026, "date": "2025-10-10", "start": 1, "home_abbrev": "BOS", "away_abbrev": "FLA", "home_score": 5, "away_score": 0},
        {"id": 4, "season": 20252026, "date": "2025-10-11", "start": 1, "home_abbrev": "TOR", "away_abbrev": "NYR", "home_score": 2, "away_score": 1},
        {"id": 5, "season": 20252026, "date": "2025-10-12", "start": 1, "home_abbrev": "BUF", "away_abbrev": "NYR", "home_score": 0, "away_score": 4},
    ]
    form = ns.season_form(games)
    priors = ns.build_priors(games, {})
    assert priors[1]["home_days"] is None and priors[1]["away_days"] is None
    assert priors[3]["home_days"] == 3 and priors[3]["away_days"] == 2
    assert form[1]["home_lost_by_one"] is False
    assert form[3]["home_lost_by_one"] is True and form[3]["home_lost_by_two"] is False
    assert form[3]["away_lost_by_one"] is False and form[3]["away_lost_by_two"] is True
    assert form[5]["away_lost_by_one"] is True and form[5]["away_won_by_two"] is False
    prior = []
    for number in range(2, 33):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND33:
        assert text not in seen
    assert ns.ROUND33_SEEDS["rest_home"] == 12501
    assert ns.ROUND33_SEEDS["one_loss_away"] == 12505


def test_round32_visitor_margin_and_streaks_ignore_tonight():
    games = [
        {"id": 1, "season": 20252026, "date": "2025-10-07", "start": 1, "home_abbrev": "ANA", "away_abbrev": "VGK", "home_score": 1, "away_score": 4},
        {"id": 2, "season": 20252026, "date": "2025-10-08", "start": 1, "home_abbrev": "SEA", "away_abbrev": "VGK", "home_score": 2, "away_score": 3},
        {"id": 3, "season": 20252026, "date": "2025-10-09", "start": 1, "home_abbrev": "VAN", "away_abbrev": "VGK", "home_score": 0, "away_score": 5},
        {"id": 4, "season": 20252026, "date": "2025-10-10", "start": 1, "home_abbrev": "BOS", "away_abbrev": "FLA", "home_score": 1, "away_score": 4},
        {"id": 5, "season": 20252026, "date": "2025-10-11", "start": 1, "home_abbrev": "BOS", "away_abbrev": "CHI", "home_score": 2, "away_score": 1},
        {"id": 6, "season": 20252026, "date": "2025-10-12", "start": 1, "home_abbrev": "TOR", "away_abbrev": "NYR", "home_score": 3, "away_score": 1},
        {"id": 7, "season": 20252026, "date": "2025-10-13", "start": 1, "home_abbrev": "BUF", "away_abbrev": "NYR", "home_score": 2, "away_score": 0},
        {"id": 8, "season": 20252026, "date": "2025-10-14", "start": 1, "home_abbrev": "PIT", "away_abbrev": "NYR", "home_score": 2, "away_score": 1},
        {"id": 9, "season": 20252026, "date": "2025-10-15", "start": 1, "home_abbrev": "PHI", "away_abbrev": "NYR", "home_score": 1, "away_score": 4},
        {"id": 10, "season": 20252026, "date": "2025-10-16", "start": 1, "home_abbrev": "STL", "away_abbrev": "DET", "home_score": 1, "away_score": 3},
        {"id": 11, "season": 20252026, "date": "2025-10-17", "start": 1, "home_abbrev": "NSH", "away_abbrev": "DET", "home_score": 0, "away_score": 2},
        {"id": 12, "season": 20252026, "date": "2025-10-18", "start": 1, "home_abbrev": "DAL", "away_abbrev": "DET", "home_score": 1, "away_score": 4},
        {"id": 13, "season": 20252026, "date": "2025-10-19", "start": 1, "home_abbrev": "MIN", "away_abbrev": "DET", "home_score": 2, "away_score": 0},
    ]
    form = ns.season_form(games)
    assert form[2]["away_won_by_two"] is True and form[2]["away_won_by_one"] is False
    assert form[3]["away_won_by_one"] is True and form[3]["away_won_by_two"] is False
    assert form[4]["home_lost_by_two"] is False
    assert form[5]["home_lost_by_two"] is True
    assert form[7]["away_lost_by_two"] is True and form[7]["away_lost_three"] is False
    assert form[8]["away_lost_three"] is False
    assert form[9]["away_lost_three"] is True
    assert form[12]["away_won_three"] is False
    assert form[13]["away_won_three"] is True
    prior = []
    for number in range(2, 32):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND32:
        assert text not in seen
    assert ns.ROUND32_SEEDS["one_goal_away"] == 12401
    assert ns.ROUND32_SEEDS["drop_away"] == 12405


def test_round31_margin_and_three_losses_ignore_tonight():
    games = [
        {"id": 1, "season": 20252026, "date": "2025-10-07", "start": 1, "home_abbrev": "BOS", "away_abbrev": "FLA", "home_score": 4, "away_score": 1},
        {"id": 2, "season": 20252026, "date": "2025-10-08", "start": 1, "home_abbrev": "BOS", "away_abbrev": "CHI", "home_score": 2, "away_score": 1},
        {"id": 3, "season": 20252026, "date": "2025-10-09", "start": 1, "home_abbrev": "BOS", "away_abbrev": "DET", "home_score": 3, "away_score": 0},
        {"id": 4, "season": 20252026, "date": "2025-10-10", "start": 1, "home_abbrev": "BOS", "away_abbrev": "MTL", "home_score": 1, "away_score": 0},
        {"id": 5, "season": 20252026, "date": "2025-10-11", "start": 1, "home_abbrev": "NYR", "away_abbrev": "TOR", "home_score": 1, "away_score": 3},
        {"id": 6, "season": 20252026, "date": "2025-10-12", "start": 1, "home_abbrev": "NYR", "away_abbrev": "BUF", "home_score": 0, "away_score": 2},
        {"id": 7, "season": 20252026, "date": "2025-10-13", "start": 1, "home_abbrev": "NYR", "away_abbrev": "PIT", "home_score": 1, "away_score": 2},
        {"id": 8, "season": 20252026, "date": "2025-10-14", "start": 1, "home_abbrev": "NYR", "away_abbrev": "PHI", "home_score": 2, "away_score": 1},
        {"id": 9, "season": 20252026, "date": "2025-10-15", "start": 1, "home_abbrev": "ANA", "away_abbrev": "VGK", "home_score": 1, "away_score": 4},
        {"id": 10, "season": 20252026, "date": "2025-10-16", "start": 1, "home_abbrev": "SEA", "away_abbrev": "VGK", "home_score": 2, "away_score": 3},
    ]
    form = ns.season_form(games)
    assert form[2]["home_won_by_two"] is True and form[2]["home_won_by_one"] is False
    assert form[3]["home_won_by_one"] is True and form[3]["home_won_by_two"] is False
    assert form[3]["home_won_three"] is False
    assert form[4]["home_won_three"] is True
    assert form[7]["home_lost_three"] is False
    assert form[8]["home_lost_three"] is True
    assert form[10]["away_won_by_two"] is True
    prior = []
    for number in range(2, 31):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND31:
        assert text not in seen
    assert ns.ROUND31_SEEDS["won_three_away"] == 12301
    assert ns.ROUND31_SEEDS["blowout_away"] == 12305
    assert "by one goal" in dict(ns.ROUND31)["one_goal_home"]
    assert "by two or more goals" in dict(ns.ROUND31)["blowout_home"]


def test_round30_three_wins_ignore_tonight():
    games = [
        {"id": 1, "season": 20252026, "date": "2025-10-07", "start": 1, "home_abbrev": "FLA", "away_abbrev": "BOS", "home_score": 1, "away_score": 3},
        {"id": 2, "season": 20252026, "date": "2025-10-08", "start": 1, "home_abbrev": "CHI", "away_abbrev": "NYR", "home_score": 1, "away_score": 4},
        {"id": 3, "season": 20252026, "date": "2025-10-09", "start": 1, "home_abbrev": "FLA", "away_abbrev": "CHI", "home_score": 2, "away_score": 1},
        {"id": 4, "season": 20252026, "date": "2025-10-10", "start": 1, "home_abbrev": "BOS", "away_abbrev": "NYR", "home_score": 2, "away_score": 1},
        {"id": 5, "season": 20252026, "date": "2025-10-11", "start": 1, "home_abbrev": "BOS", "away_abbrev": "DET", "home_score": 3, "away_score": 0},
        {"id": 6, "season": 20252026, "date": "2025-10-12", "start": 1, "home_abbrev": "BOS", "away_abbrev": "MTL", "home_score": 2, "away_score": 1},
        {"id": 7, "season": 20252026, "date": "2025-10-13", "start": 1, "home_abbrev": "MTL", "away_abbrev": "CHI", "home_score": 1, "away_score": 2},
    ]
    form = ns.season_form(games)
    assert form[3]["home_won_last"] is False and form[3]["away_won_last"] is False
    assert form[3]["home_gd"] == -2 and form[3]["away_gd"] == -3
    assert form[4]["home_won_last"] is True and form[4]["away_won_last"] is True
    assert form[4]["home_gd"] == 2
    assert form[5]["home_won_two"] is True and form[5]["home_won_three"] is False
    assert form[6]["home_won_three"] is True
    assert form[7]["away_gd"] == -4
    prior = []
    for number in range(2, 30):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND30:
        assert text not in seen
    assert ns.ROUND30_SEEDS["both_lost_away"] == 12201
    assert ns.ROUND30_SEEDS["won_three_home"] == 12205
    assert "previous three games" in dict(ns.ROUND30)["won_three_home"]
    assert "both teams lost" in dict(ns.ROUND30)["both_lost_away"]


def test_round29_both_lost_and_the_other_side_ignore_tonight():
    games = [
        {"id": 1, "season": 20252026, "date": "2025-10-07", "start": 1, "home_abbrev": "FLA", "away_abbrev": "BOS", "home_score": 3, "away_score": 1},
        {"id": 2, "season": 20252026, "date": "2025-10-08", "start": 1, "home_abbrev": "NYR", "away_abbrev": "CHI", "home_score": 4, "away_score": 1},
        {"id": 3, "season": 20252026, "date": "2025-10-09", "start": 1, "home_abbrev": "BOS", "away_abbrev": "CHI", "home_score": 2, "away_score": 1},
        {"id": 4, "season": 20252026, "date": "2025-10-10", "start": 1, "home_abbrev": "BOS", "away_abbrev": "DET", "home_score": 3, "away_score": 1},
        {"id": 5, "season": 20252026, "date": "2025-10-11", "start": 1, "home_abbrev": "BOS", "away_abbrev": "MTL", "home_score": 2, "away_score": 0},
        {"id": 6, "season": 20252026, "date": "2025-10-12", "start": 1, "home_abbrev": "BOS", "away_abbrev": "TOR", "home_score": 1, "away_score": 0},
        {"id": 7, "season": 20252026, "date": "2025-10-13", "start": 1, "home_abbrev": "DET", "away_abbrev": "CHI", "home_score": 2, "away_score": 0},
        {"id": 8, "season": 20252026, "date": "2025-10-14", "start": 1, "home_abbrev": "MTL", "away_abbrev": "CHI", "home_score": 1, "away_score": 2},
        {"id": 9, "season": 20252026, "date": "2025-10-15", "start": 1, "home_abbrev": "DET", "away_abbrev": "NYR", "home_score": 1, "away_score": 3},
    ]
    form = ns.season_form(games)
    assert form[3]["home_won_last"] is False and form[3]["away_won_last"] is False
    assert form[3]["home_gd"] == -2
    assert form[4]["home_won_two"] is False
    assert form[6]["home_won_two"] is True
    assert form[8]["away_lost_two"] is True
    assert form[9]["away_gd"] == 3
    prior = []
    for number in range(2, 29):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND29:
        assert text not in seen
    assert ns.ROUND29_SEEDS["both_lost_home"] == 12101
    assert ns.ROUND29_SEEDS["minus_home_away"] == 12105
    assert "both teams lost" in dict(ns.ROUND29)["both_lost_home"]
    assert "below zero" in dict(ns.ROUND29)["minus_home_away"]


def test_round28_meeting_win_and_split_ignore_tonight():
    games = [
        {"id": 1, "season": 20252026, "date": "2025-10-07", "start": 1, "home_abbrev": "BOS", "away_abbrev": "FLA", "home_score": 3, "away_score": 1},
        {"id": 2, "season": 20252026, "date": "2025-10-08", "start": 1, "home_abbrev": "CHI", "away_abbrev": "NYR", "home_score": 4, "away_score": 1},
        {"id": 3, "season": 20252026, "date": "2025-10-09", "start": 1, "home_abbrev": "MTL", "away_abbrev": "DET", "home_score": 3, "away_score": 1},
        {"id": 4, "season": 20252026, "date": "2025-10-10", "start": 1, "home_abbrev": "BOS", "away_abbrev": "MTL", "home_score": 2, "away_score": 1},
        {"id": 5, "season": 20252026, "date": "2025-10-11", "start": 1, "home_abbrev": "FLA", "away_abbrev": "BOS", "home_score": 1, "away_score": 4},
        {"id": 6, "season": 20252026, "date": "2025-10-12", "start": 1, "home_abbrev": "CHI", "away_abbrev": "NYR", "home_score": 3, "away_score": 0},
        {"id": 7, "season": 20252026, "date": "2025-10-13", "start": 1, "home_abbrev": "DET", "away_abbrev": "CHI", "home_score": 2, "away_score": 1},
        {"id": 8, "season": 20252026, "date": "2025-10-14", "start": 1, "home_abbrev": "BOS", "away_abbrev": "NYR", "home_score": 1, "away_score": 0},
        {"id": 9, "season": 20252026, "date": "2025-10-15", "start": 1, "home_abbrev": "NYR", "away_abbrev": "DET", "home_score": 2, "away_score": 1},
    ]
    form = ns.season_form(games)
    assert form[1]["away_won_meeting"] is False
    assert form[4]["home_won_last"] is True and form[4]["away_won_last"] is True
    assert form[5]["away_won_meeting"] is True
    assert form[5]["home_won_meeting"] is False
    assert form[7]["away_won_two"] is True
    assert form[8]["home_gd"] == 6 and form[8]["away_gd"] == -6
    assert form[9]["home_lost_two"] is True
    assert form[9]["home_gd"] == -7
    prior = []
    for number in range(2, 28):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND28:
        assert text not in seen
    assert ns.ROUND28_SEEDS["won_meet_away"] == 12001
    assert ns.ROUND28_SEEDS["both_won_away"] == 12005
    assert "both teams won" in dict(ns.ROUND28)["both_won_away"]
    assert "below zero" in dict(ns.ROUND28)["split_home"]


def test_round27_spots_and_a_won_meeting_ignore_tonight():
    games = [
        {"id": 1, "season": 20252026, "date": "2025-10-07", "start": 1, "home_abbrev": "BOS", "away_abbrev": "FLA", "home_score": 3, "away_score": 1},
        {"id": 2, "season": 20252026, "date": "2025-10-09", "start": 1, "home_abbrev": "CHI", "away_abbrev": "BOS", "home_score": 1, "away_score": 4},
        {"id": 3, "season": 20252026, "date": "2025-10-11", "start": 1, "home_abbrev": "BOS", "away_abbrev": "FLA", "home_score": 2, "away_score": 0},
        {"id": 4, "season": 20252026, "date": "2025-10-14", "start": 1, "home_abbrev": "BOS", "away_abbrev": "DET", "home_score": 1, "away_score": 2},
    ]
    form = ns.season_form(games)
    assert form[1]["home_won_meeting"] is False
    assert form[1]["away_prev_home"] is None
    assert form[2]["away_prev_home"] is True
    assert form[2]["home_prev_road"] is None
    assert form[3]["home_prev_road"] is True
    assert form[3]["home_prev_home"] is False
    assert form[3]["home_won_meeting"] is True
    assert form[3]["home_lost_meeting"] is False
    assert form[3]["away_gd"] == -2
    assert form[3]["home_gd"] == 5
    assert form[4]["home_prev_home"] is True
    assert form[4]["home_won_meeting"] is False
    assert form[4]["home_gd"] == 7
    prior = []
    for number in range(2, 27):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND27:
        assert text not in seen
    assert ns.ROUND27_SEEDS["depart_away"] == 11901
    assert ns.ROUND27_SEEDS["won_meet_home"] == 11905
    assert "won its previous meeting" in dict(ns.ROUND27)["won_meet_home"]
    assert "below zero" in dict(ns.ROUND27)["minus_away"]


def test_round26_visitor_loss_and_negative_home_ignore_tonight():
    games = [
        {"id": 1, "season": 20252026, "date": "2025-10-07", "start": 1, "home_abbrev": "BOS", "away_abbrev": "FLA", "home_score": 1, "away_score": 3},
        {"id": 2, "season": 20252026, "date": "2025-10-09", "start": 1, "home_abbrev": "CHI", "away_abbrev": "FLA", "home_score": 2, "away_score": 0},
        {"id": 3, "season": 20252026, "date": "2025-10-11", "start": 1, "home_abbrev": "DET", "away_abbrev": "FLA", "home_score": 4, "away_score": 1},
        {"id": 4, "season": 20252026, "date": "2025-10-14", "start": 1, "home_abbrev": "NYR", "away_abbrev": "FLA", "home_score": 3, "away_score": 1},
        {"id": 5, "season": 20252026, "date": "2025-10-16", "start": 1, "home_abbrev": "BOS", "away_abbrev": "TOR", "home_score": 2, "away_score": 1},
    ]
    form = ns.season_form(games)
    assert form[1]["away_prev_road"] is None
    assert form[1]["home_gd"] is None
    assert form[1]["away_lost_two"] is False
    assert form[2]["away_prev_road"] is True
    assert form[2]["away_won_last"] is True
    assert form[2]["away_gd"] == 2
    assert form[2]["away_lost_two"] is False
    assert form[3]["away_won_last"] is False
    assert form[3]["away_lost_two"] is False
    assert form[3]["away_gd"] == 0
    assert form[4]["away_lost_two"] is True
    assert form[4]["away_won_last"] is False
    assert form[4]["away_gd"] < 0
    assert form[5]["home_gd"] == -2
    assert form[5]["home_gd"] < 0
    prior = []
    for number in range(2, 26):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND26:
        assert text not in seen
    assert ns.ROUND26_SEEDS["road_away"] == 11801
    assert ns.ROUND26_SEEDS["minus_home"] == 11805
    assert "below zero" in dict(ns.ROUND26)["minus_home"]
    assert "lost its previous game" in dict(ns.ROUND26)["lost_away"]


def test_round25_visitor_spot_and_streaks_ignore_tonight():
    games = [
        {"id": 1, "season": 20252026, "date": "2025-10-07", "start": 1, "home_abbrev": "BOS", "away_abbrev": "FLA", "home_score": 3, "away_score": 1},
        {"id": 2, "season": 20252026, "date": "2025-10-09", "start": 1, "home_abbrev": "BOS", "away_abbrev": "DET", "home_score": 2, "away_score": 0},
        {"id": 3, "season": 20252026, "date": "2025-10-11", "start": 1, "home_abbrev": "CHI", "away_abbrev": "BOS", "home_score": 1, "away_score": 4},
        {"id": 4, "season": 20252026, "date": "2025-10-14", "start": 1, "home_abbrev": "NYR", "away_abbrev": "FLA", "home_score": 2, "away_score": 1},
        {"id": 5, "season": 20252026, "date": "2025-10-16", "start": 1, "home_abbrev": "BOS", "away_abbrev": "MTL", "home_score": 0, "away_score": 2},
        {"id": 6, "season": 20252026, "date": "2025-10-18", "start": 1, "home_abbrev": "BOS", "away_abbrev": "OTT", "home_score": 1, "away_score": 3},
        {"id": 7, "season": 20252026, "date": "2025-10-20", "start": 1, "home_abbrev": "BOS", "away_abbrev": "TOR", "home_score": 4, "away_score": 1},
    ]
    form = ns.season_form(games)
    assert form[1]["away_prev_road"] is None
    assert form[1]["home_gd"] is None
    assert form[1]["away_won_two"] is False
    assert form[3]["away_prev_home"] is True
    assert form[3]["away_prev_road"] is False
    assert form[3]["away_won_two"] is True
    assert form[3]["home_gd"] is None
    assert form[4]["away_prev_road"] is True
    assert form[4]["away_prev_home"] is False
    assert form[6]["home_lost_two"] is False
    assert form[7]["home_lost_two"] is True
    assert form[7]["home_gd"] is not None and form[7]["home_gd"] > 0
    assert form[7]["home_won_two"] is False
    prior = []
    for number in range(2, 25):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND25:
        assert text not in seen
    assert ns.ROUND25_SEEDS["chase_home"] == 11701
    assert ns.ROUND25_SEEDS["plus_home"] == 11705
    assert "visitor's previous game" in dict(ns.ROUND25)["chase_home"]
    assert "above zero" in dict(ns.ROUND25)["plus_home"]


def test_round24_schedule_spots_ignore_tonight():
    games = [
        {"id": 1, "season": 20252026, "date": "2025-10-07", "start": 1, "home_abbrev": "BOS", "away_abbrev": "FLA", "home_score": 3, "away_score": 1},
        {"id": 2, "season": 20252026, "date": "2025-10-09", "start": 1, "home_abbrev": "CHI", "away_abbrev": "BOS", "home_score": 2, "away_score": 1},
        {"id": 3, "season": 20252026, "date": "2025-10-11", "start": 1, "home_abbrev": "BOS", "away_abbrev": "FLA", "home_score": 0, "away_score": 4},
        {"id": 4, "season": 20252026, "date": "2025-10-13", "start": 1, "home_abbrev": "BOS", "away_abbrev": "FLA", "home_score": 1, "away_score": 0},
    ]
    form = ns.season_form(games)
    assert form[1]["home_prev_road"] is None
    assert form[1]["home_lost_meeting"] is False
    assert form[3]["home_prev_road"] is True
    assert form[3]["home_prev_home"] is False
    assert form[3]["away_lost_meeting"] is True
    assert form[3]["home_lost_meeting"] is False
    assert form[3]["away_won_last"] is False
    assert form[4]["home_prev_home"] is True
    assert form[4]["home_lost_meeting"] is True
    assert form[4]["away_lost_meeting"] is False
    prior = []
    for number in range(2, 24):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND24:
        assert text not in seen
    assert ns.ROUND24_SEEDS["return_home"] == 11601
    assert "on the road" in dict(ns.ROUND24)["return_home"]
    assert "previous meeting" in dict(ns.ROUND24)["revenge_home"]


def test_round23_last_result_and_texts_are_new():
    games = [
        {"id": 1, "season": 20252026, "date": "2025-10-07", "start": 1, "home_abbrev": "BOS", "away_abbrev": "FLA", "home_score": 3, "away_score": 1},
        {"id": 2, "season": 20252026, "date": "2025-10-09", "start": 1, "home_abbrev": "CHI", "away_abbrev": "BOS", "home_score": 1, "away_score": 2},
        {"id": 3, "season": 20252026, "date": "2025-10-11", "start": 1, "home_abbrev": "BOS", "away_abbrev": "DET", "home_score": 4, "away_score": 0},
    ]
    form = ns.season_form(games)
    assert form[1]["away_won_last"] is None
    assert form[1]["home_won_two"] is False
    assert form[2]["away_won_last"] is True
    assert form[2]["home_won_last"] is None
    assert form[3]["home_won_last"] is True
    assert form[3]["home_won_two"] is True
    prior = []
    for number in range(2, 23):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND23:
        assert text not in seen
    assert ns.ROUND23_SEEDS["won_away"] == 11501
    assert "40 and 60" not in dict(ns.ROUND23)["open_under"]
    assert "exactly one goal has been scored" in dict(ns.ROUND23)["p1_one_under"]
    assert "previous two games" in dict(ns.ROUND23)["won_two_home"]


def test_round22_form_ignores_tonight_and_the_texts_are_new():
    games = [
        {"id": 1, "season": 20252026, "date": "2025-10-07", "start": 1, "home_abbrev": "BOS", "away_abbrev": "FLA", "home_score": 3, "away_score": 1},
        {"id": 2, "season": 20252026, "date": "2025-10-09", "start": 1, "home_abbrev": "BOS", "away_abbrev": "CHI", "home_score": 0, "away_score": 2},
        {"id": 3, "season": 20262027, "date": "2026-10-07", "start": 1, "home_abbrev": "BOS", "away_abbrev": "FLA", "home_score": 1, "away_score": 4},
    ]
    form = ns.season_form(games)
    assert form[1]["home_gd"] is None
    assert form[1]["home_won_last"] is None
    assert form[2]["home_gd"] == 2
    assert form[2]["away_gd"] is None
    assert form[2]["home_won_last"] is True
    assert form[3]["home_gd"] is None
    prior = []
    for number in range(2, 22):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND22:
        assert text not in seen
    assert ns.ROUND22_SEEDS["gd_home"] == 11401
    assert "40 and 60" not in dict(ns.ROUND22)["open_over"]
    assert "second period" in dict(ns.ROUND22)["p2_over"]


def test_round21_texts_are_not_already_scored():
    prior = []
    for number in range(2, 21):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND21:
        assert text not in seen
    assert ns.ROUND21_SEEDS["any_away"] == 11301
    assert ns.both_usual_starters({"home_starter": "A", "away_starter": "B", "home_usual": "A", "away_usual": "B"}) is True
    assert ns.both_usual_starters({"home_starter": "A", "away_starter": "B", "home_usual": "C", "away_usual": "B"}) is False
    assert "trailing" in dict(ns.ROUND21)["p1_trailer2"]
    assert "neither team has scored" in dict(ns.ROUND21)["zero_over"]


def test_round20_is_the_main_slate_not_the_tied_home_side():
    from datetime import datetime, timezone
    slate = int(datetime(2026, 12, 12, 0, 30, tzinfo=timezone.utc).timestamp())
    late = int(datetime(2026, 12, 12, 2, 0, tzinfo=timezone.utc).timestamp())
    early = int(datetime(2026, 12, 11, 18, 0, tzinfo=timezone.utc).timestamp())
    assert ns.main_slate(slate) is True
    assert ns.main_slate(late) is False
    assert ns.main_slate(early) is False
    assert ns.start_window(slate) is None
    prior = []
    for number in range(2, 20):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND20:
        assert text not in seen
    assert ns.ROUND20_SEEDS["slate_home"] == 11201
    assert "visitor" in dict(ns.ROUND20)["p1_tied_away"]
    assert "visitor" in dict(ns.ROUND20)["p2_tied_away"]


def test_round19_windows_leave_out_the_main_slate():
    from datetime import datetime, timezone
    late = int(datetime(2026, 12, 12, 2, 0, tzinfo=timezone.utc).timestamp())
    early = int(datetime(2026, 12, 11, 18, 0, tzinfo=timezone.utc).timestamp())
    main_slate = int(datetime(2026, 12, 12, 0, 30, tzinfo=timezone.utc).timestamp())
    six = int(datetime(2026, 12, 11, 23, 0, tzinfo=timezone.utc).timestamp())
    assert ns.start_window(late) == "late"
    assert ns.start_window(early) == "early"
    assert ns.start_window(main_slate) is None
    assert ns.start_window(six) is None
    prior = []
    for number in range(2, 19):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND19:
        assert text not in seen
    assert ns.ROUND19_SEEDS["late_away"] == 11101


def test_round18_texts_are_not_already_scored():
    prior = []
    for number in range(2, 18):
        prior.extend(getattr(ns, f"ROUND{number}"))
    seen = {text for _rule_id, text in prior}
    for _rule_id, text in ns.ROUND18:
        assert text not in seen
    assert ns.ROUND18_SEEDS["any_home"] == 11001
    assert "division" not in dict(ns.ROUND18)["any_home"]
    assert "visitor" not in dict(ns.ROUND18)["p2_home"]
    assert "two or more" in dict(ns.ROUND18)["p1_lead2"]


def test_round17_is_the_remaining_division_sides():
    assert ns.in_division("COL", "Central") is True
    assert ns.in_division("COL", "Pacific") is False
    assert ns.in_division("VGK", "Pacific") is True
    assert ns.in_division("VGK", "Central") is False
    assert ns.in_division("BOS", "Atlantic") is True
    assert ns.in_division("BOS", "Central") is False
    assert ns.in_division("WPG", "Central") is True
    assert ns.in_division("CAR", "Metropolitan") is True
    assert ns.in_division("CAR", "Atlantic") is False


def test_round16_is_not_the_atlantic_home_side():
    assert ns.in_division("NYR", "Metropolitan") is True
    assert ns.in_division("BOS", "Metropolitan") is False
    assert ns.in_division("VGK", "Pacific") is True
    assert ns.in_division("UTA", "Pacific") is False
    assert ns.conference_not_division("BOS", "NYR") is True
    assert ns.conference_not_division("BOS", "TOR") is False
    assert ns.conference_not_division("BOS", "COL") is False


def test_round15_is_not_the_cross_conference_home_side():
    assert ns.in_division("BOS", "Atlantic") is True
    assert ns.in_division("NYR", "Atlantic") is False
    assert ns.in_division("UTA", "Central") is True
    assert ns.in_division("ZZZ", "Atlantic") is False
    assert ns.different_conference("BOS", "COL") is True
    assert ns.different_conference("BOS", "NYR") is False


def test_round14_is_not_the_friday_visitor_or_the_model():
    assert ns.is_friday("2025-10-10") is True
    assert ns.is_friday("2025-10-08") is False
    assert ns.is_october("2025-10-07") is True
    assert ns.is_october("2025-11-01") is False
    assert ns.is_december("2025-12-01") is True
    assert ns.is_december("2025-11-01") is False
    assert ns.same_division("BOS", "TOR") is True
    assert ns.same_division("BOS", "NYR") is False


def test_round13_is_not_the_home_weekday_or_the_visitor_rest():
    assert ns.is_friday("2025-10-10") is True
    assert ns.is_friday("2025-10-07") is False
    assert ns.is_monday("2025-10-06") is True
    assert ns.is_wednesday("2025-10-08") is True
    assert ns.is_november("2025-11-01") is True
    assert ns.is_november("2025-10-01") is False
    assert ns.rested_two(2) is True
    assert ns.rested_two(3) is False
    assert ns.rested_two(1) is False


def test_round12_is_not_three_days_or_a_division_game():
    assert ns.is_monday("2025-10-06") is True
    assert ns.is_monday("2025-10-07") is False
    assert ns.is_sunday("2025-10-12") is True
    assert ns.rested_two(2) is True
    assert ns.rested_two(3) is False
    assert ns.rested_two(1) is False
    assert ns.rested_two(None) is False
    assert ns.conference_not_division("BOS", "NYR") is True
    assert ns.conference_not_division("BOS", "TOR") is False
    assert ns.conference_not_division("BOS", "COL") is False
    assert ns.conference_not_division("UTA", "VGK") is True
    assert ns.conference_not_division("BOS", "ZZZ") is False


def test_round11_is_not_a_division_game_or_the_leader():
    assert ns.is_wednesday("2025-10-08") is True
    assert ns.is_wednesday("2025-10-07") is False
    assert ns.is_sunday("2025-10-12") is True
    assert ns.is_sunday("2025-10-11") is False
    assert ns.is_december("2025-12-01") is True
    assert ns.is_december("2025-11-01") is False
    assert ns.different_conference("BOS", "COL") is True
    assert ns.different_conference("BOS", "NYR") is False
    assert ns.different_conference("UTA", "VGK") is False
    assert ns.different_conference("UTA", "BOS") is True
    assert ns.different_conference("BOS", "ZZZ") is False


def test_round10_is_not_october_or_the_thursday_home_side():
    assert ns.is_november("2025-11-01") is True
    assert ns.is_november("2025-10-09") is False
    assert ns.is_thursday("2025-10-09") is True
    assert ns.is_thursday("2025-11-01") is False
    assert ns.rested_three(3) is True
    assert ns.rested_three(1) is False


def test_round9_is_not_the_tuesday_visitor_or_a_two_day_rest():
    assert ns.same_division("BOS", "TOR") is True
    assert ns.same_division("BOS", "NYR") is False
    assert ns.same_division("UTA", "COL") is True
    assert ns.same_division("UTA", "VGK") is False
    assert ns.same_division("BOS", "ZZZ") is False
    assert ns.rested_three(3) is True
    assert ns.rested_three(2) is False
    assert ns.rested_three(None) is False
    assert ns.is_tuesday("2025-10-07") is True
    assert ns.is_tuesday("2025-10-09") is False


def test_round8_is_not_a_thursday_or_a_saturday():
    assert ns.is_october("2025-10-09") is True
    assert ns.is_october("2025-11-09") is False
    assert ns.is_tuesday("2025-10-07") is True
    assert ns.is_thursday("2025-10-07") is False
    assert ns.is_saturday("2025-10-07") is False


def test_round7_is_not_the_saturday_home_or_the_dip():
    assert ns.is_thursday("2025-10-09") is True
    assert ns.is_saturday("2025-10-09") is False
    assert ns.is_thursday("2025-10-11") is False
    assert ns.price_rose(0.53, 0.50) is True
    assert ns.price_dipped(0.53, 0.50) is False
    assert ns.price_rose(0.51, 0.50) is False


def test_round6_bands_sit_outside_the_scored_ones():
    assert ns.pickem_ask(0.45) is True
    assert ns.pickem_ask(0.40) is False
    assert ns.pickem_ask(0.50) is False
    assert ns.in_band(0.40, ns.DOG_LO, ns.DOG_HI) is True
    assert ns.in_band(0.55, ns.DOG_LO, ns.DOG_HI) is False
    assert ns.price_dipped(0.47, 0.50) is True
    assert ns.price_dipped(0.49, 0.50) is False
    assert ns.is_saturday("2025-10-11") is True
    assert ns.is_saturday("2025-10-12") is False
    assert ns.no_side_ask({"bid": 0.48, "trade": 0.50}) == 0.52
    assert ns.no_side_ask({"bid": 0.40, "trade": 0.50}) is None


def test_round5_bands_do_not_repeat_the_frozen_dog():
    assert ns.in_band(0.55, ns.FAVORITE_LO, ns.FAVORITE_HI) is True
    assert ns.in_band(0.30, ns.FAVORITE_LO, ns.FAVORITE_HI) is False
    assert ns.in_band(0.75, ns.FAVORITE_LO, ns.FAVORITE_HI) is False
    assert ns.neither_played_yesterday({"home_b2b": False, "away_b2b": False}) is True
    assert ns.neither_played_yesterday({"home_b2b": False, "away_b2b": True}) is False
    assert ns.both_usual_starters({"home_starter": "a", "away_starter": "b", "home_usual": "a", "away_usual": "b"}) is True
    assert ns.both_usual_starters({"home_starter": "a", "away_starter": "b", "home_usual": "a", "away_usual": "c"}) is False
    proven = ns.round5_label({"bets": 30, "roi": 0.01}, {"bets": 20, "roi": 0.02})
    watching = ns.round5_label({"bets": 23, "roi": 0.08}, {"bets": 6, "roi": 0.4})
    zero = ns.round5_label({"bets": 40, "roi": 0.05}, {"bets": 25, "roi": 0.0})
    lost = ns.round5_label({"bets": 40, "roi": -0.01}, {"bets": 25, "roi": 0.05})
    assert proven == "proven"
    assert watching == "watching"
    assert zero == "watching"
    assert lost == ""


def test_eastbound_is_not_a_westbound_trip():
    assert ns.flew_east(2) is True
    assert ns.flew_east(3) is True
    assert ns.flew_east(1) is False
    assert ns.flew_east(-2) is False
    assert ns.flew_east(None) is False
    assert ns._recent_games(["2025-10-07", "2025-10-09", "2025-10-10"], "2025-10-11") == 3
    assert ns._recent_games(["2025-10-01"], "2025-10-11") == 0


def test_one_zone_does_not_include_the_frozen_trip():
    assert ns.one_zone(1) is True
    assert ns.one_zone(1.5) is True
    assert ns.one_zone(2) is False
    assert ns.one_zone(0) is False
    assert ns.five_skater_side("1351") is True
    assert ns.five_skater_side("1531") is False
    assert ns.five_skater_side("1451") is None


def test_loose_bar_does_not_require_the_band():
    rows = [
        {"id": "wide", "bets": 20, "roi": 0.11, "roi_low": -0.02, "mean_clv": -0.01, "clv_coverage": 0.5},
        {"id": "thin", "bets": 19, "roi": 0.40, "roi_low": 0.10, "mean_clv": 0.02, "clv_coverage": 1},
        {"id": "loss", "bets": 40, "roi": -0.01, "roi_low": -0.20, "mean_clv": 0.01, "clv_coverage": 1},
    ]
    assert ns.nominate_loose(rows) == ["wide"]
    assert ns.confirm_loose(["wide"], {"wide": {"roi": 0.0}}) == ["wide"]
    assert ns.confirm_loose(["wide"], {"wide": {"roi": -0.001}}) == []
    assert ns.passes_strict(rows[0], {"bets": 20, "roi": 0.05, "roi_low": 0.01, "mean_clv": 0.01}) is False


def test_bets_needed_grows_when_the_noise_grows():
    quiet = ns.bets_for_ten_percent([0.1] * 30)
    noisy = ns.bets_for_ten_percent([1.0, -1.0] * 15)
    assert quiet is not None and noisy is not None
    assert noisy > quiet


if __name__ == "__main__":
    test_a_print_well_under_the_ask_is_not_a_taker_fill()
    test_taker_ignores_prints_before_action()
    test_taker_respects_size_and_limit()
    test_taker_does_not_use_the_other_side = test_no_side_is_not_a_yes_fill
    test_taker_does_not_use_the_other_side()
    test_quote_does_not_read_a_later_minute()
    test_delay_pushes_the_action_past_the_wall()
    test_usual_starter_ignores_tonight()
    test_selection_uses_only_the_rows_it_is_given()
    test_holdout_must_clear_before_a_rule_is_frozen()
    test_total_price_matches_a_market_it_was_inverted_from()
    test_candle_reads_the_dollar_field_names()
    test_fee_matches_the_published_schedule()
    test_round44_fifty_cents_splits_the_over_and_utah_is_not_a_border_club()
    test_round43_next_game_is_the_schedule_and_a_finale_has_none()
    test_round42_home_rink_distance_ignores_the_previous_game_and_the_islanders_are_not_original_six()
    test_round41_meeting_count_ignores_the_winner_and_utah_is_not_canadian()
    test_round40_slate_counts_the_date_and_a_local_broadcast_is_not_national()
    test_round39_opening_goal_is_not_a_tie_and_overtime_is_left_out()
    test_round38_other_side_margin_ignores_tonight()
    test_round37_middle_total_ignores_tonight()
    test_round36_combined_total_ignores_tonight()
    test_round35_allowed_four_ignores_tonight()
    test_round34_even_rest_and_four_goals_ignore_tonight()
    test_round33_rest_edge_and_one_goal_loss_ignore_tonight()
    test_round32_visitor_margin_and_streaks_ignore_tonight()
    test_round31_margin_and_three_losses_ignore_tonight()
    test_round30_three_wins_ignore_tonight()
    test_round29_both_lost_and_the_other_side_ignore_tonight()
    test_round28_meeting_win_and_split_ignore_tonight()
    test_round27_spots_and_a_won_meeting_ignore_tonight()
    test_round26_visitor_loss_and_negative_home_ignore_tonight()
    test_round25_visitor_spot_and_streaks_ignore_tonight()
    test_round24_schedule_spots_ignore_tonight()
    test_round23_last_result_and_texts_are_new()
    test_round22_form_ignores_tonight_and_the_texts_are_new()
    test_round21_texts_are_not_already_scored()
    test_round20_is_the_main_slate_not_the_tied_home_side()
    test_round19_windows_leave_out_the_main_slate()
    test_round18_texts_are_not_already_scored()
    test_round17_is_the_remaining_division_sides()
    test_round16_is_not_the_atlantic_home_side()
    test_round15_is_not_the_cross_conference_home_side()
    test_round14_is_not_the_friday_visitor_or_the_model()
    test_round13_is_not_the_home_weekday_or_the_visitor_rest()
    test_round12_is_not_three_days_or_a_division_game()
    test_round11_is_not_a_division_game_or_the_leader()
    test_round10_is_not_october_or_the_thursday_home_side()
    test_round9_is_not_the_tuesday_visitor_or_a_two_day_rest()
    test_round8_is_not_a_thursday_or_a_saturday()
    test_round7_is_not_the_saturday_home_or_the_dip()
    test_round6_bands_sit_outside_the_scored_ones()
    test_round5_bands_do_not_repeat_the_frozen_dog()
    test_eastbound_is_not_a_westbound_trip()
    test_one_zone_does_not_include_the_frozen_trip()
    test_loose_bar_does_not_require_the_band()
    test_bets_needed_grows_when_the_noise_grows()
    print("new strategy checks passed")
