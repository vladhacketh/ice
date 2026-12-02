"""Replay the 2025/26 regular season and write the results page.

From the repo folder:

    python3 backtest/run_backtest.py

The first run downloads the season. Later runs reuse data/raw/.
"""

import json
import sys

import cache
import confirm
import constants
import download
import evaluate
import features
import nextstudy
import prepare
import strategies
import teamgames
import timing


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def main() -> int:
    bundle = download.download_all()
    games, coefficients = prepare.build(bundle["games"])
    test_games = [game for game in games if game["season"] == constants.TEST_SEASON]
    _check(1200 <= len(test_games) <= 1400, f"Expected about 1,312 regular-season games, found {len(test_games)}.")

    print("Building pre-game features")
    rows, prior = features.build_feature_table(games)
    priced = download.attach_prices(rows, games, bundle["matched"])
    download.attach_strategy_inputs(rows, games, bundle["matched"])
    print(f"  {len(rows)} games in 2025/26, {priced} with a Polymarket price")
    print(
        f"  last season's power play was {prior['league_power_play']:.1%}, "
        f"penalties per team-game {prior['league_penalties_per_game']:.2f}"
    )
    _check(0.15 <= prior["league_power_play"] <= 0.28, "Power-play rate looks wrong.")

    print("Scoring the season (walk-forward)")
    results = evaluate.evaluate(rows)
    print("Timing study")
    usual_probs = timing.early_probabilities(rows)
    results["timing"] = timing.study(rows, results["probabilities"], usual_probs, results["factors"])
    print("Strategy study")
    results["strategies"] = strategies.study(rows, results["probabilities"])
    _check(len(results["strategies"]["summary"]) == 5, "The strategy summary should be five lines.")
    print("Totals, first half, and the Cup")
    results.update(nextstudy.study(rows))
    _check(len(results["next_summary"]) == 5, "The new summary should be five lines.")
    print("Confirming the two leads")
    results["confirm"] = confirm.study(teamgames.build())
    words = {item["verdict"] for item in results["confirm"]["verdicts"]}
    _check(words <= {"real", "maybe", "noise"}, f"Unexpected verdict {words}.")
    _check(len(results["confirm"]["verdicts"]) == 3, "Expected one verdict for each book and one for props.")
    _check(results["timing"]["games"] > 900, "The price ladder is missing for most games.")
    listed_days = results["timing"]["median_days_listed"] or 0
    _check(10 <= listed_days <= 60, f"Markets look listed {listed_days} days out, which is not plausible.")
    scored = results["games_scored_against_market"]
    _check(scored > 900, f"Only {scored} games had a price after the warm-up.")
    _check(0.50 <= results["home_win_rate"] <= 0.60, f"Home win rate {results['home_win_rate']} is not plausible.")
    _check(
        0.50 <= results["mean_home_price"] <= 0.62,
        f"Average home price is {results['mean_home_price']}. The home token may be the away team.",
    )
    _check(0.55 <= results["market"]["log_loss"] <= 0.80, f"Market log loss {results['market']['log_loss']} is not plausible.")
    _check(0.55 <= results["model"]["log_loss"] <= 0.80, f"Model log loss {results['model']['log_loss']} is not plausible.")

    early_kinds = {}
    stale_closes = 0
    for row in rows:
        if not row["scored"] or row.get("price_close") is None:
            continue
        kind = row.get("early_kind") or "missing"
        early_kinds[kind] = early_kinds.get(kind, 0) + 1
        if (row.get("close_age_hours") or 0) > 6:
            stale_closes += 1

    results["early_price_kinds"] = early_kinds
    results["stale_closing_prices"] = stale_closes
    results["prior_season"] = prior
    results["shot_model"] = {
        "names": ["intercept", "distance", "angle", "tip", "slap", "backhand", "wrap"],
        "unblocked_2024_25": coefficients["unblocked"],
        "plain": (
            "Expected goals come from shot distance, angle, and type. "
            "The fit for each month uses only shots from games already played. "
            "Chance quality keeps only 5-on-5 shots from when the score was tied or within one goal."
        ),
    }
    results["method"] = [
        f"Games before {constants.WARMUP_BEFORE} are a warm-up. They train the ratings and are not scored.",
        "Each prediction uses standings, shots, and goalie form from earlier days only.",
        "Home ice, the back-to-back penalty, and the goalie weight are published numbers. They are not fit on 2025/26.",
        "The other weights are re-fit for each date, using only games before that date.",
        "The market number is the last Polymarket trade before puck drop. The early number is about 24 hours before that, or the opening trade if the market opened later.",
        "The timing table reads the last trade at each clock time. The listing price is the first trade, walked back in two-week pieces. A point about every two minutes is enough for the 15-minute snapshot.",
        "Goalie form uses every start since 2024/25 and is pulled toward average by 800 shots. The goalie weight itself is still the published number.",
        "A bet placed before the game uses the usual goalie, not tonight's starter, unless the row says it peeks.",
        "The strategy tests stand on their own. Kalshi prices are the public candles. A thin market is dollars traded before puck drop, not the market's lifetime total. A streak uses only games already played.",
        "Totals use 6.5 and 5.5, and the puck line is -1.5. The scale from chances to goals is frozen on 2024/25. A first-half stat has to line up in every season before it goes into the Cup rating. The 2026/27 Cup table is a preview, not a bet.",
        "The puck-line check uses a wider margin model frozen on 2023/24 scores. The fade is judged at 24 hours when that price exists. Anytime goals use Kalshi's public trades, with the rate fit before 1 February 2026 and tested after.",
        "NHL EDGE tracking is not used. MoneyPuck files are not used.",
        "No real bets were placed.",
    ]

    probabilities = results.pop("probabilities")
    debug_path = cache.REPO_ROOT / "data" / "processed" / "predictions.json"
    debug_path.write_text(
        json.dumps(
            [
                {"game_id": game_id, "home_win_probability": round(probability, 4)}
                for game_id, probability in sorted(probabilities.items())
            ]
        ),
        encoding="utf-8",
    )

    page_path = cache.REPO_ROOT / "web" / "results.json"
    page_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")

    print()
    print(results["headline"]["sentence"])
    print()
    for line in results["summary"]:
        print(f"- {line}")
    print()
    for line in results["strategies"]["summary"]:
        print(f"- {line}")
    print()
    for line in results["next_summary"]:
        print(f"- {line}")
    print()
    for item in results["confirm"]["verdicts"]:
        print(f"- {item['verdict'].upper()}: {item['why']}")
    print()
    print(f"Wrote {page_path}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as error:
        print(f"Backtest failed: {error}")
        sys.exit(1)
