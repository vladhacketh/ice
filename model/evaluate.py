"""Score the backtest: accuracy, log loss, factor tests, pretend bets.

Lower log loss is better. Lower Brier score is better. Accuracy is the
share of games where the favorite (the side above 50%) won.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import math

import constants
import model

FACTORS = [
    {
        "id": "elo",
        "name": "Team strength",
        "plain": "How good each team has been in earlier games, from wins and losses only.",
    },
    {
        "id": "xg",
        "name": "Chance quality",
        "plain": "Who has been creating the better 5-on-5 chances when the game was still close, not just who scored.",
    },
    {
        "id": "special",
        "name": "Special teams",
        "plain": "Power play, penalty kill, and how often a team goes to the penalty box.",
    },
    {
        "id": "goalie",
        "name": "Starting goalie",
        "plain": "How many goals the starter has saved above a normal goalie, before this game.",
    },
    {
        "id": "home",
        "name": "Home ice",
        "plain": "Home teams win about 54% of games. That number is published, and we do not refit it.",
    },
    {
        "id": "rest",
        "name": "Rest",
        "plain": "A team that played yesterday, when the opponent did not, is about 4 points worse. Published, not refit.",
    },
]

ALL = {"elo", "xg", "special", "goalie", "home", "rest"}


def _clip(probability: float) -> float:
    return min(1.0 - 1e-6, max(1e-6, probability))


def _one(probability: float, home_win: int) -> tuple[float, float, float]:
    probability = _clip(probability)
    log_loss = -(home_win * math.log(probability) + (1 - home_win) * math.log(1 - probability))
    brier = (probability - home_win) ** 2
    # A dead-even 50% is not a pick, so it does not count toward accuracy.
    if abs(probability - 0.5) < 1e-8:
        return log_loss, brier, None
    picked_home = probability > 0.5
    correct = 1.0 if picked_home == bool(home_win) else 0.0
    return log_loss, brier, correct


def summarize(pairs: list[tuple[float, int]]) -> dict:
    if not pairs:
        return {"games": 0, "log_loss": None, "brier": None, "accuracy": None}
    log_losses = []
    briers = []
    correct = []
    for probability, home_win in pairs:
        log_loss, brier, hit = _one(probability, home_win)
        log_losses.append(log_loss)
        briers.append(brier)
        if hit is not None:
            correct.append(hit)
    games = len(pairs)
    accuracy = round(sum(correct) / len(correct), 4) if correct else None
    return {
        "games": games,
        "log_loss": round(sum(log_losses) / games, 4),
        "brier": round(sum(briers) / games, 4),
        "accuracy": accuracy,
    }


def _mean_se(values: list[float]) -> tuple[float, float]:
    count = len(values)
    mean = sum(values) / count
    if count < 2:
        return mean, 0.0
    variance = sum((value - mean) ** 2 for value in values) / (count - 1)
    return mean, math.sqrt(variance / count)


def _pairs(rows: list[dict], probabilities: dict) -> list[tuple[float, int]]:
    pairs = []
    for row in rows:
        if not row["scored"] or row["game_id"] not in probabilities:
            continue
        pairs.append((probabilities[row["game_id"]], row["home_win"]))
    return pairs


def _fit_cache(rows: list[dict]) -> dict:
    """Fit each distinct factor set once."""
    cache = {}

    def get(include: set[str]) -> dict:
        key = tuple(sorted(include))
        if key not in cache:
            cache[key] = model.walk_forward(rows, include)
        return cache[key]

    return get


def _change_sentence(log_loss_help: float, brier_help: float, accuracy_help: float) -> str:
    """Positive help means the full model got worse when the factor was removed."""

    def piece(label: str, value: float, places: int, percent: bool = False) -> str:
        # 0.0005 log loss, or 0.05 accuracy points, is smaller than we show.
        if abs(value) < 0.0005:
            return f"{label} unchanged"
        shown = abs(value) * (100 if percent else 1)
        number = f"{shown:.{places}f}"
        if percent:
            number = f"{number} points"
        if value > 0:
            return f"{label} {number} worse"
        return f"{label} {number} better"

    return (
        "Removing it made "
        f"{piece('log loss', log_loss_help, 3)}, "
        f"{piece('Brier', brier_help, 3)}, and "
        f"{piece('accuracy', accuracy_help, 1, percent=True)}."
    )


def _factor_table(rows: list[dict], scored_rows: list[dict]) -> tuple[list[dict], dict, dict]:
    fit = _fit_cache(rows)
    full_probs = fit(ALL)
    full = summarize(_pairs(scored_rows, full_probs))
    home_only = summarize(_pairs(scored_rows, fit({"home"})))
    coin = summarize(_pairs(scored_rows, fit(set())))
    table = []
    for factor in FACTORS:
        without = fit(ALL - {factor["id"]})
        dropped = summarize(_pairs(scored_rows, without))
        if factor["id"] == "home":
            added_probs = fit({"home"})
            base_probs = fit(set())
            base_metrics = coin
        else:
            added_probs = fit({"home", factor["id"]})
            base_probs = fit({"home"})
            base_metrics = home_only
        added = summarize(_pairs(scored_rows, added_probs))
        log_loss_help = round(dropped["log_loss"] - full["log_loss"], 4)
        brier_help = round(dropped["brier"] - full["brier"], 4)
        accuracy_help = round((full["accuracy"] or 0) - (dropped["accuracy"] or 0), 4)
        add_log_loss = round(added["log_loss"] - base_metrics["log_loss"], 4)
        if factor["id"] == "home":
            if add_log_loss < -0.001:
                added_sentence = f"Against a coin flip, home ice improved log loss by {abs(add_log_loss):.3f}."
            elif add_log_loss > 0.001:
                added_sentence = f"Against a coin flip, home ice made log loss {add_log_loss:.3f} worse."
            else:
                added_sentence = "Against a coin flip, home ice barely changed log loss."
        elif add_log_loss < -0.001:
            added_sentence = (
                f"On its own, next to home ice, it improved log loss by {abs(add_log_loss):.3f}."
            )
        elif add_log_loss > 0.001:
            added_sentence = (
                f"On its own, next to home ice, it made log loss {add_log_loss:.3f} worse."
            )
        else:
            added_sentence = "On its own, next to home ice, it barely changed the score."
        table.append({
            "id": factor["id"],
            "name": factor["name"],
            "plain": factor["plain"],
            "log_loss_change_when_removed": log_loss_help,
            "brier_change_when_removed": brier_help,
            "accuracy_change_when_removed": accuracy_help,
            "log_loss_change_when_added": add_log_loss,
            "removed": _change_sentence(log_loss_help, brier_help, accuracy_help),
            "added": added_sentence,
        })
    table.sort(key=lambda item: item["log_loss_change_when_removed"], reverse=True)
    return table, full_probs, {"full": full, "home_ice_only": home_only, "coin_flip": coin}


def _market_tests(priced_rows: list[dict]) -> list[dict]:
    """Does a factor improve on the closing price? Weights start at zero."""
    market_pairs = [(row["price_close"], row["home_win"]) for row in priced_rows if row["scored"]]
    market = summarize(market_pairs)
    results = []

    def run(factor_id: str, columns: list[str]) -> dict:
        prior_mean = {name: 0.0 for name in columns}
        prior_pull = {name: 10.0 for name in columns}

        def offset_fn(game):
            return model.logit(game["price_close"])

        probabilities = model.walk_forward(
            priced_rows,
            set(),
            offset_fn=offset_fn,
            prior_mean=prior_mean,
            prior_pull=prior_pull,
        )
        metrics = summarize(_pairs([row for row in priced_rows if row["scored"]], probabilities))
        return metrics

    for factor in FACTORS:
        if factor["id"] == "elo":
            columns = ["elo"]
        elif factor["id"] == "xg":
            columns = ["xg"]
        elif factor["id"] == "special":
            columns = ["pp", "pk", "pen"]
        elif factor["id"] == "goalie":
            columns = ["gsax"]
        elif factor["id"] == "home":
            columns = ["home_bias"]
        else:
            columns = ["rest"]
        metrics = run(factor["id"], columns)
        change = round(metrics["log_loss"] - market["log_loss"], 4)
        if change < -0.001:
            meaning = f"Log loss improved by {abs(change):.3f} on top of the price."
        elif change > 0.001:
            meaning = f"Log loss got worse by {change:.3f}. The price was better alone."
        else:
            meaning = "No real change. The price already reflected this."
        results.append({
            "id": factor["id"],
            "name": factor["name"],
            "plain": factor["plain"],
            "log_loss": metrics["log_loss"],
            "log_loss_change": change,
            "brier_change": round(metrics["brier"] - market["brier"], 4),
            "accuracy_change": round(metrics["accuracy"] - market["accuracy"], 4),
            "meaning": meaning,
        })
    results.sort(key=lambda item: item["log_loss_change"])
    return results


def _bet_profit(side_price: float, won: bool) -> float:
    """Profit on a $1 stake. A price of 0.40 pays $1.50 profit if it wins."""
    if won:
        return (1.0 / side_price) - 1.0
    return -1.0


def _bets(rows: list[dict], probabilities: dict, price_key: str) -> dict:
    profits = []
    clvs = []
    for row in rows:
        if not row["scored"] or row["game_id"] not in probabilities:
            continue
        price = row.get(price_key)
        close = row.get("price_close")
        if price is None or close is None:
            continue
        probability = probabilities[row["game_id"]]
        edge = probability - price
        if edge > constants.BET_EDGE:
            side_price = price
            won = row["home_win"] == 1
            clv = close - price
        elif edge < -constants.BET_EDGE:
            side_price = 1.0 - price
            won = row["home_win"] == 0
            clv = price - close
        else:
            continue
        if side_price < 0.05 or side_price > 0.95:
            continue
        profits.append(_bet_profit(side_price, won))
        clvs.append(clv)
    count = len(profits)
    if count == 0:
        return {"bets": 0, "profit_units": 0.0, "roi": None, "mean_clv": None, "wins": 0}
    profit = sum(profits)
    return {
        "bets": count,
        "wins": sum(1 for profit in profits if profit > 0),
        "profit_units": round(profit, 2),
        "roi": round(profit / count, 4),
        "mean_clv": round(sum(clvs) / count, 4),
    }


def _price_move(rows: list[dict], probabilities: dict) -> dict:
    moves = []
    called = 0
    considered = 0
    for row in rows:
        if not row["scored"]:
            continue
        early = row.get("price_early")
        close = row.get("price_close")
        if early is None or close is None or row["game_id"] not in probabilities:
            continue
        move = close - early
        moves.append(move)
        if abs(move) < 0.01:
            continue
        considered += 1
        model_edge = probabilities[row["game_id"]] - early
        if model_edge * move > 0:
            called += 1
    count = len(moves)
    if count == 0:
        return {"games": 0}
    return {
        "games": count,
        "mean_move_home": round(sum(moves) / count, 4),
        "mean_abs_move": round(sum(abs(move) for move in moves) / count, 4),
        "games_that_moved_a_point": considered,
        "model_called_the_move": called,
        "model_called_share": round(called / considered, 4) if considered else None,
    }


def _headline(model_metrics: dict, market_metrics: dict, diffs: list[float]) -> dict:
    mean, se = _mean_se(diffs)
    # mean is model log loss minus market log loss. Negative means we beat the market.
    clear = abs(mean) > 2 * se
    if mean < 0 and clear:
        answer = "Yes, by a margin larger than the noise of one season."
        beats = True
    elif mean > 0 and clear:
        answer = "No. Polymarket's closing price scored better, by more than the noise."
        beats = False
    else:
        answer = "No. The two scores are close enough that the gap could be luck."
        beats = False
    better = "Our model" if model_metrics["log_loss"] < market_metrics["log_loss"] else "Polymarket"
    sentence = (
        f"{answer} On {market_metrics['games']} games, our log loss was "
        f"{model_metrics['log_loss']:.3f} and Polymarket's was {market_metrics['log_loss']:.3f}. "
        f"Lower is better. {better} has the lower number. "
        f"The average gap is {mean:+.3f} log loss per game, and the noise is about {se:.3f}."
    )
    return {
        "beats_market": beats,
        "answer": answer,
        "sentence": sentence,
        "model_minus_market_log_loss": round(mean, 4),
        "standard_error": round(se, 4),
        "gap_larger_than_noise": clear,
    }


def _summary_lines(report: dict) -> list[str]:
    """Five plain sentences. They follow the numbers, including when the model is weak."""
    headline = report["headline"]
    factors = report["factors"]
    market_factors = report["market_plus_factor"]
    betting = report["betting"]
    full = report["reference"]["full"]
    home_only = report["reference"]["home_ice_only"]

    helpful = [item for item in factors if item["log_loss_change_when_removed"] > 0.001]
    harmful = [item for item in factors if item["log_loss_change_when_removed"] < -0.001]
    if helpful:
        names = " and ".join(item["name"].lower() for item in helpful)
        factor_line = (
            f"{names[:1].upper()}{names[1:]} helped inside the full model, and only by a little. "
        )
    else:
        factor_line = "No factor clearly improved the full model. "
    if harmful:
        worst = min(factors, key=lambda item: item["log_loss_change_when_removed"])
        factor_line += (
            f"{worst['name']} made predictions worse: taking it out improved log loss by "
            f"{abs(worst['log_loss_change_when_removed']):.3f}. "
        )
    if full["log_loss"] > home_only["log_loss"] - 0.001:
        factor_line += "The full formula did not beat a plain home-ice call."

    priced = [item["name"].lower() for item in market_factors if item["log_loss_change"] < -0.001]
    if priced:
        market_line = (
            "On top of the Polymarket price, "
            + " and ".join(priced)
            + " still improved the score a little. The other factors did not."
        )
    else:
        market_line = (
            "None of the six factors improved the Polymarket price. "
            "The market already reflected them."
        )

    early = betting["at_early_price"]
    close = betting["at_closing_price"]
    move = report["price_move"]
    called = move.get("model_called_share")
    if close.get("roi") is None:
        bet_line = "The model was never more than 5 points from the price, so there were no pretend bets."
    else:
        bet_line = (
            f"Pretend $1 bets at the closing price: {close['bets']} bets, "
            f"ROI {close['roi'] * 100:+.1f}%. That is not a profit. "
        )
        if early.get("roi") is not None:
            bet_line += (
                f"Day-before bets: {early['bets']} bets, ROI {early['roi'] * 100:+.1f}%, "
                f"closing-line value {early['mean_clv'] * 100:+.1f} cents. "
            )
        if called is not None:
            bet_line += (
                f"The model was on the side the price later moved {called * 100:.0f}% of the time "
                f"(a coin flip is 50%), but a typical move was only "
                f"{move['mean_abs_move'] * 100:.1f} cents."
            )

    home_rate = report["home_win_rate"]
    if home_rate < 0.53:
        home_note = (
            f"Home teams won {home_rate * 100:.0f}% of these games, "
            "under the 54% figure we took from published research."
        )
    elif home_rate > 0.55:
        home_note = (
            f"Home teams won {home_rate * 100:.0f}% of these games, "
            "over the 54% figure we took from published research."
        )
    else:
        home_note = f"Home teams won {home_rate * 100:.0f}% of these games."
    return [
        headline["sentence"],
        factor_line.strip(),
        market_line,
        bet_line.strip(),
        "No real bets were placed. One season is a noisy test. " + home_note,
    ]


def evaluate(rows: list[dict]) -> dict:
    """Full report for the results page. `rows` are 2025/26 games, warm-up included."""
    scored = [row for row in rows if row["scored"]]
    priced = [row for row in rows if row.get("price_close") is not None]
    scored_priced = [row for row in scored if row.get("price_close") is not None]

    factors, full_probs, references = _factor_table(rows, scored_priced)
    model_metrics = summarize(_pairs(scored_priced, full_probs))
    market_metrics = summarize([(row["price_close"], row["home_win"]) for row in scored_priced])
    diffs = []
    for row in scored_priced:
        model_loss = _one(full_probs[row["game_id"]], row["home_win"])[0]
        market_loss = _one(row["price_close"], row["home_win"])[0]
        diffs.append(model_loss - market_loss)
    headline = _headline(model_metrics, market_metrics, diffs)
    market_factors = _market_tests(priced)

    early_rows = [row for row in scored_priced if row.get("price_early") is not None]
    betting = {
        "edge": constants.BET_EDGE,
        "stake": "1 unit at the price of the side we take",
        "at_closing_price": _bets(scored_priced, full_probs, "price_close"),
        "at_early_price": _bets(early_rows, full_probs, "price_early"),
        "note": (
            "Closing-line value is only meaningful for the day-before bets. "
            "It is how far the last price before puck drop moved toward the side we took. "
            "Bets at the closing price have no closing-line value left."
        ),
    }
    # A bet at the close has CLV of about zero by construction. Don't present that as a finding.
    betting["at_closing_price"]["mean_clv"] = None

    move = _price_move(scored_priced, full_probs)
    home_wins = sum(row["home_win"] for row in scored_priced) / len(scored_priced)
    mean_price = sum(row["price_close"] for row in scored_priced) / len(scored_priced)

    report = {
        "season": "2025/26",
        "warmup_before": constants.WARMUP_BEFORE,
        "games_in_feature_table": len(rows),
        "games_after_warmup": len(scored),
        "games_scored_against_market": len(scored_priced),
        "games_missing_a_price": len(scored) - len(scored_priced),
        "home_win_rate": round(home_wins, 4),
        "mean_home_price": round(mean_price, 4),
        "headline": headline,
        "model": model_metrics,
        "market": market_metrics,
        "reference": references,
        "factors": factors,
        "market_plus_factor": market_factors,
        "price_move": move,
        "betting": betting,
        "probabilities": full_probs,
    }
    report["summary"] = _summary_lines(report)
    return report
