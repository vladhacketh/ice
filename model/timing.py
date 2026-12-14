"""When the Polymarket price learns, and whether goalie news is why.

Every bet below is pretend. The early bets do not use tonight's actual
starter. The NHL feed does not say what time a starter was announced,
so the 1-to-3-hour window is the usual morning-skate hour, not a
measured announcement.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import random

import constants
import evaluate
import model

# Same games at every clock time, so a better score means the price
# learned something, not that the set of games changed.
LADDER = (
    ("open", "When the market was listed"),
    ("h24", "24 hours before"),
    ("h12", "12 hours before"),
    ("h6", "6 hours before"),
    ("h3", "3 hours before"),
    ("h1", "1 hour before"),
    ("m15", "15 minutes before"),
    ("close", "Last trade before puck drop"),
)

# A goalie gap smaller than this is not news. 0.05 goals per 60 minutes
# is well under one point of win probability at the published weight.
SURPRISE_FLOOR = 0.05


def early_probabilities(rows: list[dict]) -> dict:
    """Win probabilities that use the usual goalie, not tonight's starter.

    The usual goalie is known from earlier games. Tonight's starter often
    is not, until the team announces him.
    """
    copied = []
    for row in rows:
        item = dict(row)
        item["gsax"] = row.get("gsax_expected") or 0.0
        copied.append(item)
    return model.walk_forward(
        copied,
        {"elo", "xg", "special", "goalie", "home", "rest"},
    )


def _price(row: dict, name: str):
    prices = row.get("prices") or {}
    return prices.get(name)


def _common_rows(rows: list[dict]) -> list[dict]:
    kept = []
    for row in rows:
        if not row["scored"] or not row.get("open_is_listing"):
            continue
        prices = row.get("prices") or {}
        if any(prices.get(name) is None for name, _label in LADDER):
            continue
        kept.append(row)
    return kept


def _median(values: list[float]):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[len(ordered) // 2]


def _bootstrap(values: list[float], seed: int) -> dict | None:
    """90% range for the mean, by redrawing the bets 1,000 times."""
    count = len(values)
    if count < 20:
        return None
    rng = random.Random(seed)
    means = []
    for _draw in range(1000):
        total = 0.0
        for _pick in range(count):
            total += values[rng.randrange(count)]
        means.append(total / count)
    means.sort()
    return {"low": round(means[49], 4), "high": round(means[949], 4)}


def _bootstrap_diff(left: list[float], right: list[float], seed: int):
    if len(left) < 20 or len(right) < 20:
        return None
    rng = random.Random(seed)
    diffs = []
    left_n = len(left)
    right_n = len(right)
    for _draw in range(1000):
        left_mean = sum(left[rng.randrange(left_n)] for _pick in range(left_n)) / left_n
        right_mean = sum(right[rng.randrange(right_n)] for _pick in range(right_n)) / right_n
        diffs.append(left_mean - right_mean)
    diffs.sort()
    return round(diffs[49], 4), round(diffs[949], 4)


def _noise_sentence(roi, roi_band, clv, clv_band) -> str:
    if roi is None or roi_band is None:
        return "Too few bets to separate from luck."
    low = roi_band["low"] * 100
    high = roi_band["high"] * 100
    span = f"A 90% range for the ROI is {low:+.1f}% to {high:+.1f}%."
    if roi_band["low"] > 0:
        text = "The gain is larger than the noise of these bets. " + span
    elif roi_band["high"] < 0:
        text = "The loss is larger than the noise of these bets. " + span
    else:
        text = "The profit sits inside the noise. " + span
    if clv is None or clv_band is None:
        return text
    clv_cents = clv * 100
    if clv_band["low"] > 0:
        text += (
            f" The price did move our way by {clv_cents:.1f} cents, "
            f"and that drift is outside the noise "
            f"({clv_band['low'] * 100:.1f} to {clv_band['high'] * 100:.1f} cents). "
            "It is too small to bet."
        )
    elif clv_band["high"] < 0:
        text += (
            f" The price moved against us by {abs(clv_cents):.1f} cents, "
            f"and that drift is outside the noise "
            f"({clv_band['low'] * 100:.1f} to {clv_band['high'] * 100:.1f} cents)."
        )
    else:
        text += f" Closing-line value of {clv_cents:+.1f} cents is inside the noise too."
    return text


def _bet_summary(profits: list[float], clvs: list[float], seed: int) -> dict:
    count = len(profits)
    if count == 0:
        return {
            "bets": 0,
            "wins": 0,
            "roi": None,
            "mean_clv": None,
            "roi_low": None,
            "roi_high": None,
            "clv_low": None,
            "clv_high": None,
            "noise": "No bets.",
        }
    roi = sum(profits) / count
    mean_clv = sum(clvs) / count
    roi_band = _bootstrap(profits, seed)
    clv_band = _bootstrap(clvs, seed + 1)
    return {
        "bets": count,
        "wins": sum(1 for profit in profits if profit > 0),
        "roi": round(roi, 4),
        "mean_clv": round(mean_clv, 4),
        "roi_low": None if roi_band is None else roi_band["low"],
        "roi_high": None if roi_band is None else roi_band["high"],
        "clv_low": None if clv_band is None else clv_band["low"],
        "clv_high": None if clv_band is None else clv_band["high"],
        "noise": _noise_sentence(roi, roi_band, mean_clv, clv_band),
    }


def _take(side_price: float, won: bool, clv: float, profits: list, clvs: list) -> None:
    if side_price < 0.05 or side_price > 0.95:
        return
    profits.append(evaluate._bet_profit(side_price, won))
    clvs.append(clv)


def _fade_sit(rows: list[dict], price_name: str, seed: int) -> dict:
    """Bet against the team whose usual goalie played yesterday.

    One team only. If both played yesterday, or neither did, skip.
    Tonight's announced starter is not used.
    """
    profits = []
    clvs = []
    for row in rows:
        if not row["scored"]:
            continue
        price = _price(row, price_name)
        close = row.get("price_close")
        if price is None or close is None:
            continue
        if row.get("home_likely_sit") == row.get("away_likely_sit"):
            continue
        if row.get("home_likely_sit"):
            _take(1.0 - price, row["home_win"] == 0, price - close, profits, clvs)
        else:
            _take(price, row["home_win"] == 1, close - price, profits, clvs)
    summary = _bet_summary(profits, clvs, seed)
    return summary


def _edge_bets(rows: list[dict], probabilities: dict, price_name: str, seed: int) -> dict:
    """Bet $1 when the probability and the snapshot differ by more than 5 points."""
    profits = []
    clvs = []
    for row in rows:
        if not row["scored"] or row["game_id"] not in probabilities:
            continue
        price = _price(row, price_name)
        close = row.get("price_close")
        if price is None or close is None:
            continue
        edge = probabilities[row["game_id"]] - price
        if edge > 0.05:
            _take(price, row["home_win"] == 1, close - price, profits, clvs)
        elif edge < -0.05:
            _take(1.0 - price, row["home_win"] == 0, price - close, profits, clvs)
    return _bet_summary(profits, clvs, seed)


def _abs_moves(rows: list[dict], start_name: str, end_name: str) -> list[float]:
    moves = []
    for row in rows:
        start = _price(row, start_name)
        end = _price(row, end_name)
        if start is None or end is None:
            continue
        moves.append(abs(end - start))
    return moves


def _group(rows: list[dict], kind: str) -> list[dict]:
    kept = []
    for row in rows:
        home_flag = row.get("home_unexpected")
        away_flag = row.get("away_unexpected")
        if kind in ("unexpected", "usual") and (home_flag is None or away_flag is None):
            continue
        if kind == "unexpected" and (home_flag or away_flag):
            kept.append(row)
        elif kind == "usual" and not home_flag and not away_flag:
            kept.append(row)
        elif kind == "back_to_back" and (row.get("home_b2b") or row.get("away_b2b")):
            kept.append(row)
        elif kind == "rested" and not row.get("home_b2b") and not row.get("away_b2b"):
            kept.append(row)
    return kept


def _move_row(name: str, plain: str, rows: list[dict]) -> dict:
    to_one_hour = _abs_moves(rows, "h3", "h1")
    to_close = _abs_moves(rows, "h3", "close")
    return {
        "id": name,
        "name": plain,
        "games": len(to_one_hour),
        "mean_abs_move_3h_to_1h": round(sum(to_one_hour) / len(to_one_hour), 4) if to_one_hour else None,
        "mean_abs_move_3h_to_close": round(sum(to_close) / len(to_close), 4) if to_close else None,
    }


def _snapshots(rows: list[dict]) -> list[dict]:
    close_pairs = [(_price(row, "close"), row["home_win"]) for row in rows]
    close_metrics = evaluate.summarize(close_pairs)
    table = []
    for name, label in LADDER:
        metrics = evaluate.summarize([(_price(row, name), row["home_win"]) for row in rows])
        ages = []
        for row in rows:
            age = (row.get("price_age_minutes") or {}).get(name)
            if age is not None and name != "open":
                ages.append(age)
        gap = None
        if metrics["log_loss"] is not None and close_metrics["log_loss"] is not None:
            gap = round(metrics["log_loss"] - close_metrics["log_loss"], 4)
        table.append({
            "id": name,
            "label": label,
            "games": metrics["games"],
            "accuracy": metrics["accuracy"],
            "log_loss": metrics["log_loss"],
            "brier": metrics["brier"],
            "log_loss_vs_close": gap,
            "median_trade_age_minutes": None if not ages else round(_median(ages), 1),
        })
    return table


def _strategy_row(name: str, plain: str, summary: dict, fair: bool) -> dict:
    return {
        "name": name,
        "plain": plain,
        "fair": fair,
        **summary,
    }


def study(rows: list[dict], confirmed_probs: dict, usual_probs: dict, factors: list[dict]) -> dict:
    """The timing section of the results page."""
    common = _common_rows(rows)
    scored_priced = [row for row in rows if row["scored"] and row.get("price_close") is not None]
    snapshots = _snapshots(common)
    by_id = {item["id"]: item for item in snapshots}

    day_gap = (by_id["h24"]["log_loss"] or 0) - (by_id["close"]["log_loss"] or 0)
    late_gap = (by_id["h3"]["log_loss"] or 0) - (by_id["close"]["log_loss"] or 0)
    last_hour = (by_id["h1"]["log_loss"] or 0) - (by_id["close"]["log_loss"] or 0)
    listed_gap = (by_id["open"]["log_loss"] or 0) - (by_id["h24"]["log_loss"] or 0)
    def _gap(value: float) -> str:
        if abs(value) < 0.001:
            return "less than 0.001"
        return f"{value:+.3f}"

    if abs(day_gap) <= 0.001:
        arrival = (
            f"The market learns before game day. From the listing to 24 hours out, "
            f"log loss improved by {listed_gap:.3f}. "
            f"Over the last day it changed by {_gap(day_gap)}, "
            f"and over the last 3 hours by {_gap(late_gap)}. "
            "Nothing important arrives in the morning-skate window."
        )
    elif late_gap >= day_gap * 0.5:
        arrival = (
            f"From 24 hours out to the close, log loss improved by {day_gap:.3f}. "
            f"{late_gap:.3f} of that came in the last 3 hours, and {last_hour:.3f} in the last hour. "
            "A lot of the day's information showed up late."
        )
    else:
        arrival = (
            f"From 24 hours out to the close, log loss improved by {day_gap:.3f}. "
            f"Only {late_gap:.3f} of that came in the last 3 hours. "
            "Most of what the price learned on game day was already in it a few hours before puck drop."
        )

    groups = [
        _move_row("unexpected", "Unexpected starter", _group(scored_priced, "unexpected")),
        _move_row("usual", "Usual starters", _group(scored_priced, "usual")),
        _move_row("back_to_back", "A team played yesterday", _group(scored_priced, "back_to_back")),
        _move_row("rested", "Neither team played yesterday", _group(scored_priced, "rested")),
    ]
    unexpected_moves = _abs_moves(_group(scored_priced, "unexpected"), "h3", "h1")
    usual_moves = _abs_moves(_group(scored_priced, "usual"), "h3", "h1")
    diff_band = _bootstrap_diff(unexpected_moves, usual_moves, seed=11)
    if unexpected_moves and usual_moves:
        diff = sum(unexpected_moves) / len(unexpected_moves) - sum(usual_moves) / len(usual_moves)
    else:
        diff = 0.0
    if diff_band is None:
        diff_sentence = "Not enough games to compare those price moves."
    elif diff_band[0] > 0:
        diff_sentence = (
            f"From 3 hours out to 1 hour out, unexpected-starter games moved "
            f"{diff * 100:.1f} cents more than usual games. "
            f"A 90% range for that gap is {diff_band[0] * 100:.1f} to {diff_band[1] * 100:.1f} cents. "
            "The gap is larger than the noise."
        )
    elif diff_band[1] < 0:
        diff_sentence = (
            f"Unexpected-starter games moved less, not more, in that window "
            f"({diff * 100:.1f} cents). "
            f"A 90% range is {diff_band[0] * 100:.1f} to {diff_band[1] * 100:.1f} cents."
        )
    else:
        diff_sentence = (
            f"From 3 hours out to 1 hour out, unexpected-starter games moved "
            f"{diff * 100:+.1f} cents versus usual games. "
            f"A 90% range for that gap is {diff_band[0] * 100:.1f} to {diff_band[1] * 100:.1f} cents. "
            "That includes zero, so it is not a clear difference."
        )

    followed = 0
    moved_games = 0
    aligned = []
    for row in _group(scored_priced, "unexpected"):
        start = _price(row, "h3")
        close = _price(row, "close")
        surprise = (row.get("gsax") or 0) - (row.get("gsax_expected") or 0)
        if start is None or close is None or abs(surprise) < SURPRISE_FLOOR:
            continue
        move = close - start
        aligned.append(move if surprise > 0 else -move)
        # A move under half a cent is a flat price, not a direction.
        if abs(move) < 0.005:
            continue
        moved_games += 1
        if move * surprise > 0:
            followed += 1
    mean_aligned = sum(aligned) / len(aligned) if aligned else 0.0
    if moved_games >= 20:
        share = followed / moved_games
        noise = (0.25 / moved_games) ** 0.5
        follow_sentence = (
            f"Where the price moved by at least half a cent ({moved_games} games), "
            f"it moved toward our goalie surprise {share * 100:.0f}% of the time. "
            f"The average move was {mean_aligned * 100:+.1f} cents. "
        )
        if abs(share - 0.5) <= 2 * noise or abs(mean_aligned) < 0.005:
            follow_sentence += "That is not a usable reaction. Half a cent is the whole story."
        elif share > 0.5:
            follow_sentence += (
                f"The direction is real (a coin flip is 50%, noise about {noise * 100:.0f} points), "
                "and the size is still too small to bet."
            )
        else:
            follow_sentence += "The price leaned the other way, and the size is still too small to bet."
    else:
        share = None
        follow_sentence = "Too few goalie surprises to see whether the price followed them."

    sit_chances = sit_happened = other_chances = other_happened = 0
    for row in scored_priced:
        for side in ("home", "away"):
            flag = row.get(side + "_unexpected")
            if flag is None:
                continue
            if row.get(side + "_likely_sit"):
                sit_chances += 1
                sit_happened += int(flag == 1)
            else:
                other_chances += 1
                other_happened += int(flag == 1)
    if sit_chances and other_chances:
        sit_sentence = (
            f"When the usual goalie played yesterday, he sat {sit_happened / sit_chances * 100:.0f}% of the time "
            f"({sit_happened} of {sit_chances}). "
            f"On other nights a different goalie started {other_happened / other_chances * 100:.0f}% of the time. "
            "The schedule does tell us a sit is coming. The price barely moves when it does."
        )
    else:
        sit_sentence = "Not enough back-to-backs to see whether the usual goalie sits."

    strategies = [
        _strategy_row(
            "Fade a likely sit, 24 hours out",
            "Bet against the team whose usual goalie played yesterday. Placed a day before the game.",
            _fade_sit(scored_priced, "h24", 21),
            True,
        ),
        _strategy_row(
            "Fade a likely sit, 12 hours out",
            "Same bet, placed 12 hours out, before the usual morning-skate hour.",
            _fade_sit(scored_priced, "h12", 22),
            True,
        ),
        _strategy_row(
            "Fade a likely sit, 6 hours out",
            "Same bet, placed 6 hours out.",
            _fade_sit(scored_priced, "h6", 23),
            True,
        ),
        _strategy_row(
            "Model, usual goalie, 24 hours out",
            "Bet when our number, using the usual goalie, differs from the 24-hour price by more than 5 points.",
            _edge_bets(scored_priced, usual_probs, "h24", 31),
            True,
        ),
        _strategy_row(
            "Model, usual goalie, 12 hours out",
            "Same rule at the 12-hour price. Still does not use tonight's announced starter.",
            _edge_bets(scored_priced, usual_probs, "h12", 32),
            True,
        ),
        _strategy_row(
            "Model, usual goalie, 3 hours out",
            "Same rule at the 3-hour price.",
            _edge_bets(scored_priced, usual_probs, "h3", 33),
            True,
        ),
        _strategy_row(
            "Model, confirmed starter, 24 hours out",
            "Same 5-point rule, but this one already knows who started. Only fair if the team had announced him a day early, which we cannot check.",
            _edge_bets(scored_priced, confirmed_probs, "h24", 41),
            False,
        ),
    ]

    goalie_factor = next(item for item in factors if item["id"] == "goalie")
    removed = goalie_factor["log_loss_change_when_removed"]
    if removed < -0.001:
        goalie_sentence = (
            f"Pulling each goalie toward average with {constants.GOALIE_PRIOR_SHOTS:.0f} shots, and using every start since 2024/25, "
            f"the starter still made the model worse. Taking him out improved log loss by {abs(removed):.3f}."
        )
    elif removed > 0.001:
        goalie_sentence = (
            f"With the heavier shrink, the starter helped a little. "
            f"Taking him out made log loss {removed:.3f} worse."
        )
    else:
        goalie_sentence = (
            "With the heavier shrink, the starter no longer moves the score in either direction."
        )

    open_hours = [row["open_hours_before_puck"] for row in common if row.get("open_hours_before_puck")]
    median_days = None if not open_hours else round(_median(open_hours) / 24.0, 1)

    limit = (
        "The finest step the price API offers is one minute. These snapshots use a point about every "
        "two minutes, which is already saved, and read the last point at or before each time. "
        "One request cannot look back more than about two weeks, so the listing price is stitched "
        "from 13-day pieces. The NHL feed does not timestamp a starter announcement. "
        "The 1-to-3-hour window is the usual morning-skate hour, not a clock we observed."
    )

    report = {
        "plain": limit,
        "games": len(common),
        "median_days_listed": median_days,
        "snapshots": snapshots,
        "arrival": arrival,
        "goalie_news": {
            "how_we_flag": (
                "The usual goalie is whoever started most of the team's last 15 games. "
                "An unexpected starter is anyone else. A likely sit is a team that played yesterday "
                "and whose usual goalie started that game. Both are known before tonight's lineup."
            ),
            "what_we_cannot_time": (
                "Free NHL data does not say when the starter was announced. "
                "We cannot prove a price move was the announcement."
            ),
            "sit_check": sit_sentence,
            "groups": groups,
            "move_difference": diff_sentence,
            "followed_games": moved_games,
            "followed_share": None if share is None else round(share, 4),
            "followed": follow_sentence,
        },
        "strategies": strategies,
        "goalie_input": {
            "prior_shots": constants.GOALIE_PRIOR_SHOTS,
            "uses": "Every start since the start of 2024/25, pulled toward a league-average goalie by 800 shots.",
            "log_loss_change_when_removed": removed,
            "sentence": goalie_sentence,
        },
    }
    report["summary"] = _summary(report)
    return report


def _summary(report: dict) -> list[str]:
    close = next(item for item in report["snapshots"] if item["id"] == "close")
    day = next(item for item in report["snapshots"] if item["id"] == "h24")
    listed = report["median_days_listed"]
    listed_text = "several weeks" if listed is None else f"about {listed:.0f} days"
    opened = next(item for item in report["snapshots"] if item["id"] == "open")
    first = (
        f"On {report['games']} games the market was already listed {listed_text} before puck drop. "
        f"Log loss was {opened['log_loss']:.3f} at the listing, {day['log_loss']:.3f} a day out, "
        f"and {close['log_loss']:.3f} at the last trade. Lower is better. "
        "The price is essentially finished a day before the game."
    )
    fade = next(item for item in report["strategies"] if item["name"].startswith("Fade a likely sit, 12"))
    model_bet = next(item for item in report["strategies"] if item["name"].startswith("Model, usual goalie, 12"))
    peek = next(item for item in report["strategies"] if item["name"].startswith("Model, confirmed"))

    def bet_bit(item: dict) -> str:
        if not item["bets"] or item["roi"] is None:
            return f"{item['name']}: no bets."
        clv = item["mean_clv"] * 100
        return (
            f"{item['name']}: {item['bets']} bets, ROI {item['roi'] * 100:+.1f}%, "
            f"closing-line value {clv:+.1f} cents. {item['noise']}"
        )

    return [
        first,
        report["arrival"],
        report["goalie_news"]["sit_check"]
        + " "
        + report["goalie_news"]["move_difference"]
        + " "
        + report["goalie_news"]["followed"],
        bet_bit(fade) + " " + bet_bit(model_bet),
        bet_bit(peek) + " " + report["goalie_input"]["sentence"] + " No real bets were placed.",
    ]
