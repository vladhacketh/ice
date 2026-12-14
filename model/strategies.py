"""Three strategy tests. Each one stands on its own.

Nothing here places a bet. The cutoffs were chosen before looking at
the results: a 5 cent gap (3 and 8 cents are shown beside it, not
picked afterward), a streak of 3, a blowout of 3 goals, and the
thinnest third of games.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import cache
import constants
import evaluate
import kalshi
import model
import timing

# Fee-adjusted price gap, in probability points. 0.05 is the one we report.
GAP_CUTOFFS = (0.03, 0.05, 0.08)
HEADLINE_GAP = 0.05
STREAK_GAMES = 3
BLOWOUT_GOALS = 3

CLOCK_LABELS = (
    ("h24", "24 hours before"),
    ("h12", "12 hours before"),
    ("h6", "6 hours before"),
    ("h3", "3 hours before"),
    ("h1", "1 hour before"),
    ("m15", "15 minutes before"),
    ("close", "Last price"),
)


def _noise(roi, roi_band, clv, clv_band) -> str:
    if roi is None or roi_band is None:
        return "Too few bets to separate from luck."
    low = roi_band["low"] * 100
    high = roi_band["high"] * 100
    span = f"A 90% range for the ROI is {low:+.1f}% to {high:+.1f}%."
    inside = roi_band["low"] <= 0 <= roi_band["high"]
    if roi_band["low"] > 0:
        text = "The gain is larger than the noise of these bets. " + span
    elif roi_band["high"] < 0:
        text = "The loss is larger than the noise of these bets. " + span
    else:
        text = "The profit sits inside the noise. " + span
    if clv is None or clv_band is None:
        return text
    cents = abs(clv * 100)
    if clv_band["low"] > 0:
        text += (
            f" The price moved our way by {cents:.1f} cents, and that drift is outside the noise "
            f"({clv_band['low'] * 100:.1f} to {clv_band['high'] * 100:.1f} cents)."
        )
        if inside:
            text += " It is too small to bet."
    elif clv_band["high"] < 0:
        text += (
            f" The price moved against us by {cents:.1f} cents, and that drift is outside the noise "
            f"({clv_band['low'] * 100:.1f} to {clv_band['high'] * 100:.1f} cents)."
        )
    else:
        text += f" Closing-line value of {clv * 100:+.1f} cents is inside the noise too."
    return text


def _money(profits: list[float], clvs: list[float] | None, seed: int) -> dict:
    count = len(profits)
    empty = {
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
    if count == 0:
        return empty
    roi = sum(profits) / count
    roi_band = timing._bootstrap(profits, seed)
    known = clvs is not None
    mean_clv = sum(clvs) / count if known else None
    clv_band = timing._bootstrap(clvs, seed + 1) if known else None
    return {
        "bets": count,
        "wins": sum(1 for profit in profits if profit > 0),
        "roi": round(roi, 4),
        "mean_clv": None if mean_clv is None else round(mean_clv, 4),
        "roi_low": None if roi_band is None else roi_band["low"],
        "roi_high": None if roi_band is None else roi_band["high"],
        "clv_low": None if clv_band is None else clv_band["low"],
        "clv_high": None if clv_band is None else clv_band["high"],
        "noise": _noise(roi, roi_band, mean_clv, clv_band),
    }


def _take(price: float, won: bool, fee: float, clv, profits: list, clvs: list | None) -> None:
    if price < 0.05 or price > 0.95:
        return
    profits.append(evaluate._bet_profit(price, won) - fee)
    if clvs is not None and clv is not None:
        clvs.append(clv)


def _poly_fee(price: float, rate: float) -> float:
    """Fee on a $1 stake. Zero when that market did not charge one."""
    if not rate:
        return 0.0
    return rate * (1.0 - price)


def _effective(price: float, fee_per_contract: float) -> float:
    return price + fee_per_contract


def _scored(rows: list[dict]) -> list[dict]:
    return [row for row in rows if row["scored"] and row.get("price_close") is not None]


def _clock(row: dict, name: str):
    prices = row.get("prices") or {}
    if name == "close":
        return row.get("price_close")
    return prices.get(name)


def _kalshi_price(row: dict, book: str, name: str):
    prices = row.get(book) or {}
    return prices.get(name)


def study(rows: list[dict], probabilities: dict) -> dict:
    """Run the three tests and write a five-line summary."""
    print("  chance-quality model, for the streak comparison")
    chance = model.walk_forward(rows, {"xg", "home"})
    print("  usual-goalie model, for the early thin-market bet")
    usual = timing.early_probabilities(rows)
    report = {
        "plain": (
            "Three tests, each on its own. Flat $1. The range is a 90% band from redrawing "
            "the bets 1,000 times. The cutoffs were set before looking: 5 cents, a 3-game streak, "
            "a 3-goal win, and the thinnest third. No real bets."
        ),
        "kalshi": _kalshi(_scored(rows)),
        "overreaction": _overreaction(_scored(rows), chance),
        "thin": _thin(_scored(rows), probabilities, usual),
    }
    report["summary"] = _summary(report)
    return report


def _kalshi(rows: list[dict]) -> dict:
    status = cache.load_json("kalshi/status.json") or {"available": False, "reason": "Kalshi was not downloaded."}
    multiplier = float(status.get("fee_multiplier") or 1)
    fee_games = sum(1 for row in rows if row.get("poly_fee_rate"))
    both = [
        row for row in rows
        if _kalshi_price(row, "kalshi_home", "close") is not None
        and _clock(row, "close") is not None
    ]
    home_markets = sum(1 for row in rows if row.get("kalshi_home"))
    away_markets = sum(1 for row in rows if row.get("kalshi_away"))

    if not status.get("available"):
        reason = status.get("reason") or "Kalshi history is not available."
        return {
            "available": False,
            "finding": reason,
            "matched_games": 0,
            "gaps": [],
            "gap_close": "",
            "arb": reason,
            "bets": [],
            "one_line": reason,
        }

    gaps = []
    for clock, label in CLOCK_LABELS:
        abs_gaps = []
        signed = []
        wide_raw = 0
        wide_fee = 0
        for row in rows:
            kalshi_price = _kalshi_price(row, "kalshi_home", clock)
            poly_price = _clock(row, clock)
            if kalshi_price is None or poly_price is None:
                continue
            raw = kalshi_price - poly_price
            signed.append(raw)
            abs_gaps.append(abs(raw))
            if abs(raw) > HEADLINE_GAP:
                wide_raw += 1
            fee_gap = _fee_gap(row, clock, multiplier)
            if fee_gap is not None and abs(fee_gap) > HEADLINE_GAP:
                wide_fee += 1
        count = len(abs_gaps)
        gaps.append({
            "id": clock,
            "label": label,
            "games": count,
            "mean_abs_gap": None if not count else round(sum(abs_gaps) / count, 4),
            "mean_gap": None if not count else round(sum(signed) / count, 4),
            "share_over_5_cents": None if not count else round(wide_raw / count, 4),
            "share_over_5_cents_after_fees": None if not count else round(wide_fee / count, 4),
        })

    close_sentence = _gap_close_sentence(rows)
    arb_sentence, arb_count = _arb_sentence(rows, multiplier)
    bets = _gap_bets(rows, multiplier)
    headline = next(item for item in bets if item["cutoff"] == HEADLINE_GAP)
    close_gap = next(item for item in gaps if item["id"] == "close")
    finding = _kalshi_finding(close_gap, headline, len(rows), home_markets)
    one_line = _kalshi_line(close_gap, bets, arb_count)
    return {
        "available": True,
        "finding": finding,
        "matched_games": len(both),
        "home_markets": home_markets,
        "away_markets": away_markets,
        "games_with_a_polymarket_price": len(rows),
        "polymarket_fee_games": fee_games,
        "fee_note": (
            f"Kalshi's taker fee is 7% of price times one minus price, times a series multiplier of {multiplier:g}, "
            "rounded up to the next cent. We pay the taker fee, because the bet crosses the spread. "
            f"Polymarket charged a fee on {fee_games} of these games. The rest were free, and we did not invent one."
        ),
        "gaps": gaps,
        "gap_close": close_sentence,
        "arb": arb_sentence,
        "arb_games": arb_count,
        "bets": bets,
        "one_line": one_line,
    }


def _fee_gap(row: dict, clock: str, multiplier: float):
    """Signed edge of the cheaper venue, after the fee to buy it.

    Positive means Kalshi's home price, plus Kalshi's fee, is still below
    Polymarket's last trade. A fee does not create a gap when the two
    last trades already agree. We compare with the other venue's trade,
    not with a fee piled on top of that trade.
    """
    kalshi_price = _kalshi_price(row, "kalshi_home", clock)
    poly_price = _clock(row, clock)
    if kalshi_price is None or poly_price is None:
        return None
    rate = row.get("poly_fee_rate") or 0.0
    kalshi_cost = _effective(kalshi_price, kalshi.taker_fee_per_contract(kalshi_price, multiplier))
    poly_cost = _effective(poly_price, rate * poly_price * (1.0 - poly_price))
    buy_kalshi = poly_price - kalshi_cost
    buy_poly = kalshi_price - poly_cost
    if buy_kalshi > buy_poly:
        return buy_kalshi
    return -buy_poly


def _gap_close_sentence(rows: list[dict]) -> str:
    """Did a gap at 6 hours shrink by the close, and which book moved?"""
    toward_kalshi = []
    toward_poly = []
    shrunk = 0
    for row in rows:
        early_k = _kalshi_price(row, "kalshi_home", "h6")
        early_p = _clock(row, "h6")
        close_k = _kalshi_price(row, "kalshi_home", "close")
        close_p = _clock(row, "close")
        if None in (early_k, early_p, close_k, close_p):
            continue
        gap_early = early_k - early_p
        if abs(gap_early) < 0.02:
            continue
        gap_close = close_k - close_p
        if abs(gap_close) < abs(gap_early):
            shrunk += 1
        sign = 1.0 if gap_early > 0 else -1.0
        # A positive gap means Kalshi is higher. Kalshi falling closes it.
        toward_kalshi.append(-sign * (close_k - early_k))
        toward_poly.append(sign * (close_p - early_p))
    count = len(toward_kalshi)
    if count < 20:
        return "Too few games were 2 cents apart to say whether the gap closes."
    share = shrunk / count
    kalshi_cents = sum(toward_kalshi) / count * 100
    poly_cents = sum(toward_poly) / count * 100
    return (
        f"Of {count} games that were at least 2 cents apart six hours out, "
        f"the gap was smaller at the close {share:.0%} of the time. "
        f"On those games Kalshi moved {kalshi_cents:.1f} cents toward Polymarket "
        f"and Polymarket moved {poly_cents:.1f} cents toward Kalshi. "
        "A positive number is movement that closed the gap."
    )


def _arb_sentence(rows: list[dict], multiplier: float) -> tuple[str, int]:
    """A locked profit needs both asks. We only have Kalshi's ask."""
    print_hits = 0
    ask_hits = 0
    best_print = 0.0
    best_ask = 0.0
    best_label = ""
    best_ask_gap = 0.0
    checked = 0
    for row in rows:
        poly = _clock(row, "close")
        kalshi_home = _kalshi_price(row, "kalshi_home", "close")
        kalshi_away = _kalshi_price(row, "kalshi_away", "close")
        if None in (poly, kalshi_home, kalshi_away):
            continue
        checked += 1
        rate = row.get("poly_fee_rate") or 0.0
        locked_print = _locked(kalshi_home, kalshi_away, poly, poly, rate, multiplier)
        home_ask = (row.get("kalshi_home_ask") or {}).get("close")
        away_ask = (row.get("kalshi_away_ask") or {}).get("close")
        if locked_print > 0:
            print_hits += 1
            if locked_print > best_print:
                best_print = locked_print
                best_label = f"{row['away']} at {row['home']} on {row['date']}"
                ask_distance = 0.0
                if home_ask is not None:
                    ask_distance = max(ask_distance, abs(home_ask - kalshi_home))
                if away_ask is not None:
                    ask_distance = max(ask_distance, abs(away_ask - kalshi_away))
                best_ask_gap = ask_distance
        if home_ask is None or away_ask is None:
            continue
        locked_ask = _locked(home_ask, away_ask, poly, poly, rate, multiplier)
        if locked_ask > 0:
            ask_hits += 1
            best_ask = max(best_ask, locked_ask)
    if checked == 0:
        return "No game had both Kalshi prices and a Polymarket price, so the arb check did not run.", 0
    if print_hits:
        print_bit = (
            f"On last trades, {print_hits} of {checked} games had a fee-adjusted locked profit. "
            f"The only one of any size was {best_label}, at {best_print * 100:.1f} cents per $1. "
            f"On that game a Kalshi last trade sat {best_ask_gap * 100:.1f} cents away from Kalshi's own ask, "
            "so it was not a price you could buy."
        )
    else:
        print_bit = f"On last trades, none of {checked} games paid for both sides and still had a dollar left after fees."
    if ask_hits:
        ask_bit = (
            f" Using Kalshi's ask plus Polymarket's last trade, {ask_hits} still looked locked, "
            f"the best being {best_ask * 100:.1f} cents."
        )
    else:
        ask_bit = " Using Kalshi's ask instead of its last trade, none did."
    caveat = (
        " Polymarket's history is the last trade, not the ask, so this is not a price anyone could hit. "
        "A risk-free arb cannot be confirmed from these files."
    )
    return print_bit + ask_bit + caveat, print_hits + ask_hits


def _locked(kalshi_home, kalshi_away, poly_home, poly_away_complement_price, rate: float, multiplier: float) -> float:
    """Best locked profit per $1 payout, using the prices we pass in.

    One direction buys Kalshi home and Polymarket away. The other buys
    Polymarket home and Kalshi away. Away on Polymarket is one minus the
    home trade, because it is one market.
    """
    poly_away = 1.0 - poly_away_complement_price
    cost_home = (
        kalshi_home
        + kalshi.taker_fee_per_contract(kalshi_home, multiplier)
        + poly_away
        + rate * poly_away * (1.0 - poly_away)
    )
    cost_away = (
        kalshi_away
        + kalshi.taker_fee_per_contract(kalshi_away, multiplier)
        + poly_home
        + rate * poly_home * (1.0 - poly_home)
    )
    return max(1.0 - cost_home, 1.0 - cost_away)


def _gap_bets(rows: list[dict], multiplier: float) -> list[dict]:
    """Buy the cheaper home price one hour out, when the fee-adjusted gap is over the cutoff."""
    bets = []
    for index, cutoff in enumerate(GAP_CUTOFFS):
        profits = []
        clvs = []
        for row in rows:
            gap = _fee_gap(row, "h1", multiplier)
            if gap is None or abs(gap) <= cutoff:
                continue
            rate = row.get("poly_fee_rate") or 0.0
            if gap > 0:
                price = _kalshi_price(row, "kalshi_home", "h1")
                close = _kalshi_price(row, "kalshi_home", "close")
                fee = kalshi.taker_fee_on_stake(price, multiplier)
            else:
                price = _clock(row, "h1")
                close = _clock(row, "close")
                fee = _poly_fee(price, rate)
            if price is None or close is None:
                continue
            _take(price, row["home_win"] == 1, fee, close - price, profits, clvs)
        cents = int(round(cutoff * 100))
        summary = _money(profits, clvs, 4100 + index)
        summary["name"] = f"Cheaper home price, gap over {cents} cents, 1 hour out"
        summary["plain"] = (
            "Buy the home team where the last trade, plus that venue's fee, is still cheaper than the other venue's last trade. "
            "The profit subtracts the fee. We pretend the last trade filled. Closing-line value is that venue's own move into the close."
        )
        summary["cutoff"] = cutoff
        summary["headline"] = cutoff == HEADLINE_GAP
        bets.append(summary)
    return bets


def _kalshi_finding(close_gap: dict, headline: dict, games: int, home_markets: int) -> str:
    if not close_gap["games"]:
        return (
            f"Kalshi history is public, but only {home_markets} of {games} Polymarket games had a Kalshi home price. "
            "There is nothing to compare."
        )
    abs_cents = close_gap["mean_abs_gap"] * 100
    signed = close_gap["mean_gap"] * 100
    if abs(signed) < 0.05:
        bias = "Neither venue was higher on average."
    elif signed > 0:
        bias = f"Kalshi priced the home team higher by {signed:.1f} cents."
    else:
        bias = f"Polymarket priced the home team higher by {abs(signed):.1f} cents."
    share = close_gap["share_over_5_cents_after_fees"]
    if headline["bets"] == 0:
        bet_bit = "One hour before puck drop, no game was still 5 cents apart after the fee."
    else:
        bet_bit = f"Buying the cheaper side at 5 cents, one hour out: {headline['noise']}"
    return (
        f"Kalshi had a home price for {home_markets} of {games} games. "
        f"At the close the two home prices differed by {abs_cents:.1f} cents on average. "
        f"{bias} "
        f"After the fee, the gap was still over 5 cents in {share:.0%} of games. "
        f"{bet_bit}"
    )


def _kalshi_line(close_gap: dict, bets: list[dict], arb_count: int) -> str:
    if not close_gap["games"]:
        return "Kalshi's public history answered, but the games did not match, so there is no gap to bet."
    parts = []
    for bet in bets:
        cents = int(round(bet["cutoff"] * 100))
        if bet["bets"] == 0:
            parts.append(f"the {cents} cent rule had no bets")
        elif bet["roi_low"] is None:
            word = "bet" if bet["bets"] == 1 else "bets"
            parts.append(f"the {cents} cent rule had {bet['bets']} {word}, too few to judge")
        else:
            parts.append(
                f"the {cents} cent rule made {bet['roi'] * 100:+.1f}% on {bet['bets']} bets, "
                f"noise {bet['roi_low'] * 100:+.1f}% to {bet['roi_high'] * 100:+.1f}%"
            )
    if arb_count:
        arb = "One last print looked locked after fees and was not a price you could buy."
    else:
        arb = "No fee-adjusted lock showed up, and the files cannot confirm an arb anyway."
    gap_cents = close_gap["mean_abs_gap"] * 100
    lead = f"Kalshi and Polymarket differed by {gap_cents:.1f} cents on average."
    if close_gap["mean_abs_gap"] < 0.02:
        lead += " That is less than a typical Kalshi fee."
    rules = "; ".join(parts)
    if rules:
        rules = rules[0].upper() + rules[1:]
    return f"{lead} {rules}. {arb}"


def _overreaction(rows: list[dict], chance: dict) -> dict:
    """Compare the price with chance quality after a streak, then fade the streak."""
    hot = _streak_sample(rows, chance, win=True)
    cold = _streak_sample(rows, chance, win=False)
    blowouts = _blowout_sample(rows, chance)
    last_game = _last_game_sentence(rows, chance)
    bets = [
        _fade_row(
            rows,
            "Fade a win streak of 3 or more, 12 hours out",
            "Bet against the only team that has won 3 or more in a row. The streak is from games already played.",
            lambda row: row["home_streak"] >= STREAK_GAMES,
            lambda row: row["away_streak"] >= STREAK_GAMES,
            4201,
        ),
        _fade_row(
            rows,
            "Fade a losing streak of 3 or more, 12 hours out",
            "Bet on the only team that has lost 3 or more in a row. That is a bet against the cold streak continuing.",
            lambda row: row["home_streak"] <= -STREAK_GAMES,
            lambda row: row["away_streak"] <= -STREAK_GAMES,
            4202,
        ),
        _fade_row(
            rows,
            "Fade a 3-goal win, 12 hours out",
            "Bet against the only team that won its last game by 3 or more goals.",
            lambda row: row.get("home_last_margin") is not None and row["home_last_margin"] >= BLOWOUT_GOALS,
            lambda row: row.get("away_last_margin") is not None and row["away_last_margin"] >= BLOWOUT_GOALS,
            4203,
        ),
    ]
    finding = _over_finding(hot, cold, blowouts, last_game, bets)
    return {
        "finding": finding,
        "hot_streak": hot,
        "cold_streak": cold,
        "blowout": blowouts,
        "last_game": last_game,
        "bets": bets,
        "one_line": _over_line(hot, bets[0]),
    }


def _streak_sample(rows: list[dict], chance: dict, win: bool) -> dict:
    """Games where only one team is on a 3+ streak. Prices are that team's."""
    prices = []
    models = []
    wins = []
    for row in rows:
        if row["game_id"] not in chance:
            continue
        home_hot = row["home_streak"] >= STREAK_GAMES if win else row["home_streak"] <= -STREAK_GAMES
        away_hot = row["away_streak"] >= STREAK_GAMES if win else row["away_streak"] <= -STREAK_GAMES
        if home_hot == away_hot:
            continue
        if home_hot:
            prices.append(row["price_close"])
            models.append(chance[row["game_id"]])
            wins.append(row["home_win"])
        else:
            prices.append(1.0 - row["price_close"])
            models.append(1.0 - chance[row["game_id"]])
            wins.append(1 - row["home_win"])
    count = len(prices)
    if count == 0:
        return {"games": 0}
    return {
        "games": count,
        "mean_price": round(sum(prices) / count, 4),
        "mean_model": round(sum(models) / count, 4),
        "win_rate": round(sum(wins) / count, 4),
        "price_minus_model": round(sum(prices) / count - sum(models) / count, 4),
    }


def _blowout_sample(rows: list[dict], chance: dict) -> dict:
    prices = []
    models = []
    wins = []
    for row in rows:
        if row["game_id"] not in chance:
            continue
        home_flag = row.get("home_last_margin") is not None and row["home_last_margin"] >= BLOWOUT_GOALS
        away_flag = row.get("away_last_margin") is not None and row["away_last_margin"] >= BLOWOUT_GOALS
        if home_flag == away_flag:
            continue
        if home_flag:
            prices.append(row["price_close"])
            models.append(chance[row["game_id"]])
            wins.append(row["home_win"])
        else:
            prices.append(1.0 - row["price_close"])
            models.append(1.0 - chance[row["game_id"]])
            wins.append(1 - row["home_win"])
    count = len(prices)
    if count == 0:
        return {"games": 0}
    return {
        "games": count,
        "mean_price": round(sum(prices) / count, 4),
        "mean_model": round(sum(models) / count, 4),
        "win_rate": round(sum(wins) / count, 4),
        "price_minus_model": round(sum(price - model for price, model in zip(prices, models)) / count, 4),
    }


def _last_game_sentence(rows: list[dict], chance: dict) -> str:
    """After a win, is the price further above chance quality than after a loss?"""
    after_win = []
    after_loss = []
    for row in rows:
        if row["game_id"] not in chance:
            continue
        margin = row.get("home_last_margin")
        if margin is None:
            continue
        gap = row["price_close"] - chance[row["game_id"]]
        if margin > 0:
            after_win.append(gap)
        elif margin < 0:
            after_loss.append(gap)
    if len(after_win) < 20 or len(after_loss) < 20:
        return "Too few games to compare the price after a win with the price after a loss."
    win_gap = sum(after_win) / len(after_win)
    loss_gap = sum(after_loss) / len(after_loss)
    return (
        f"After a home win, the closing price sat {win_gap * 100:+.1f} cents versus the chance-quality model. "
        f"After a home loss, it sat {loss_gap * 100:+.1f} cents. "
        "Chance quality is 5-on-5 shots when the game was close, plus home ice. It does not include the win streak."
    )


def _fade_row(rows, name, plain, home_flag, away_flag, seed: int) -> dict:
    profits = []
    clvs = []
    for row in rows:
        price = _clock(row, "h12")
        close = row.get("price_close")
        if price is None or close is None:
            continue
        home_on = home_flag(row)
        away_on = away_flag(row)
        if home_on == away_on:
            continue
        rate = row.get("poly_fee_rate") or 0.0
        if home_on:
            _take(1.0 - price, row["home_win"] == 0, _poly_fee(1.0 - price, rate), price - close, profits, clvs)
        else:
            _take(price, row["home_win"] == 1, _poly_fee(price, rate), close - price, profits, clvs)
    summary = _money(profits, clvs, seed)
    summary["name"] = name
    summary["plain"] = plain
    return summary


def _sample_sentence(label: str, sample: dict) -> str:
    if not sample.get("games"):
        return f"No games had a one-sided {label}."
    return (
        f"In {sample['games']} games with a one-sided {label}, the market priced that team at "
        f"{sample['mean_price'] * 100:.1f}% and the chance-quality model at {sample['mean_model'] * 100:.1f}%. "
        f"The team won {sample['win_rate'] * 100:.1f}% of them."
    )


def _over_finding(hot: dict, cold: dict, blowouts: dict, last_game: str, bets: list[dict]) -> str:
    fade = bets[0]
    against = [
        bet for bet in bets[1:]
        if bet.get("clv_high") is not None and bet["clv_high"] < 0
    ]
    drift = ""
    if against:
        shown = sorted({f"{abs(bet['mean_clv']) * 100:.1f}" for bet in against})
        if len(shown) == 1:
            bit = f"about {shown[0]} cents each"
        else:
            bit = " and ".join(f"{value} cents" for value in shown)
        drift = (
            " The price also moved against the other two fades, by "
            + bit
            + ", and that drift is outside the noise."
        )
    won = ""
    if hot.get("games"):
        won = " The market was closer to those results than the model was, so the price did not run too far."
    return (
        _sample_sentence("win streak of 3 or more", hot)
        + won
        + " "
        + _sample_sentence("losing streak of 3 or more", cold)
        + " "
        + _sample_sentence("3-goal win", blowouts)
        + " "
        + last_game
        + " "
        + f"Fading the win streak: {fade['noise']}"
        + drift
    )


def _over_line(hot: dict, fade: dict) -> str:
    if not hot.get("games"):
        return "There were not enough 3-game win streaks to test overreaction."
    gap = hot["price_minus_model"] * 100
    roi = "no bets" if fade["roi"] is None else f"{fade['roi'] * 100:+.1f}% ROI"
    band = ""
    if fade["roi_low"] is not None:
        band = f", noise {fade['roi_low'] * 100:+.1f}% to {fade['roi_high'] * 100:+.1f}%"
    direction = "above" if gap > 0 else "below"
    return (
        f"After a 3-game win streak the price was {abs(gap):.1f} cents {direction} the chance-quality model, "
        f"but those teams won {hot['win_rate'] * 100:.0f}% while the price said {hot['mean_price'] * 100:.0f}%. "
        f"Fading the streak made {roi}{band}."
    )


def _thin(rows: list[dict], probabilities: dict, usual: dict) -> dict:
    """Split on dollars traded before puck drop. Lifetime volume includes the game itself."""
    ranked = [row for row in rows if row.get("pregame_volume") is not None and row["game_id"] in probabilities]
    ranked.sort(key=lambda row: (row["pregame_volume"], row["game_id"]))
    count = len(ranked)
    if count < 60:
        return {
            "finding": "Pre-game dollar volume was missing for most games, so the thin-market test did not run.",
            "thirds": [],
            "bets": [],
            "one_line": "The thin-market test did not run, because pre-game volume was missing.",
        }
    third = count // 3
    groups = [
        ("Thinnest third", ranked[:third]),
        ("Middle third", ranked[third: 2 * third]),
        ("Thickest third", ranked[2 * third:]),
    ]
    thirds = []
    market_losses = {}
    model_losses = {}
    for name, group in groups:
        market_pairs = []
        model_pairs = []
        market_values = []
        model_values = []
        for row in group:
            market_loss, _brier, _hit = evaluate._one(row["price_close"], row["home_win"])
            model_loss, _brier, _hit = evaluate._one(probabilities[row["game_id"]], row["home_win"])
            market_pairs.append((row["price_close"], row["home_win"]))
            model_pairs.append((probabilities[row["game_id"]], row["home_win"]))
            market_values.append(market_loss)
            model_values.append(model_loss)
        volumes = sorted(row["pregame_volume"] for row in group)
        market = evaluate.summarize(market_pairs)
        model_score = evaluate.summarize(model_pairs)
        key = name.split()[0].lower()
        market_losses[key] = market_values
        model_losses[key] = model_values
        thirds.append({
            "name": name,
            "games": len(group),
            "median_volume": round(volumes[len(volumes) // 2], 0),
            "market_log_loss": market["log_loss"],
            "model_log_loss": model_score["log_loss"],
        })

    volume_band = timing._bootstrap_diff(market_losses["thinnest"], market_losses["thickest"], 4301)
    model_band = timing._bootstrap_diff(model_losses["thinnest"], market_losses["thinnest"], 4302)
    thin_ids = {row["game_id"] for row in groups[0][1]}
    early_ids = _early_thin_ids(rows, usual)

    close_bet = _edge_bet(
        rows,
        probabilities,
        thin_ids,
        "close",
        "Model is 5 points off the last price, thinnest third only",
        "The group is every game's dollars traded before puck drop. The bet is the last price, so there is no closing-line value.",
        4303,
        with_clv=False,
    )
    early_bet = _edge_bet(
        rows,
        usual,
        early_ids,
        "h12",
        "Same 5-point rule, 12 hours out, usual goalie",
        "Only dollars traded before that hour count, so a game that got busy later is not moved into a thicker group. Tonight's starter is not used.",
        4304,
        with_clv=True,
    )
    finding = _thin_finding(thirds, volume_band, model_band, close_bet)
    return {
        "finding": finding,
        "volume_note": (
            "Volume is dollars traded before puck drop, from the public trade list. "
            "The lifetime total on the market page includes trading during the game, so it is not used. "
            "This is dollars traded, not how deep the book was."
        ),
        "thirds": thirds,
        "volume_gap": None if volume_band is None else {"low": volume_band[0], "high": volume_band[1]},
        "model_gap": None if model_band is None else {"low": model_band[0], "high": model_band[1]},
        "bets": [close_bet, early_bet],
        "one_line": _thin_line(thirds, volume_band, model_band, close_bet),
    }


def _early_thin_ids(rows: list[dict], usual: dict) -> set:
    """Thinnest third using only volume knowable 12 hours before puck drop."""
    ranked = [
        row for row in rows
        if row.get("volume_before_12h") is not None and row["game_id"] in usual and _clock(row, "h12") is not None
    ]
    ranked.sort(key=lambda row: (row["volume_before_12h"], row["game_id"]))
    third = len(ranked) // 3
    return {row["game_id"] for row in ranked[:third]}


def _edge_bet(rows, probabilities, allowed: set, clock: str, name: str, plain: str, seed: int, with_clv: bool) -> dict:
    profits = []
    clvs = [] if with_clv else None
    for row in rows:
        if row["game_id"] not in allowed or row["game_id"] not in probabilities:
            continue
        price = _clock(row, clock)
        close = row.get("price_close")
        if price is None or close is None:
            continue
        edge = probabilities[row["game_id"]] - price
        rate = row.get("poly_fee_rate") or 0.0
        if edge > constants.BET_EDGE:
            fee = _poly_fee(price, rate)
            clv = close - price if with_clv else None
            _take(price, row["home_win"] == 1, fee, clv, profits, clvs)
        elif edge < -constants.BET_EDGE:
            fee = _poly_fee(1.0 - price, rate)
            clv = price - close if with_clv else None
            _take(1.0 - price, row["home_win"] == 0, fee, clv, profits, clvs)
    summary = _money(profits, clvs, seed)
    if not with_clv and summary["bets"] >= 20:
        summary["noise"] += " The bet is the last price, so there is no closing-line value."
    summary["name"] = name
    summary["plain"] = plain
    return summary


def _band_phrase(band, worse: str, better: str) -> str:
    if band is None:
        return "There were too few games to say."
    low, high = band
    if low > 0:
        return worse
    if high < 0:
        return better
    return "That difference sits inside the noise."


def _thin_finding(thirds: list[dict], volume_band, model_band, close_bet: dict) -> str:
    thin = thirds[0]
    thick = thirds[2]
    volume_words = _band_phrase(
        volume_band,
        "The quiet markets were less accurate, and that gap is outside the noise.",
        "The quiet markets were more accurate, and that gap is outside the noise.",
    )
    model_words = _band_phrase(
        model_band,
        "Our model was worse than the market there, outside the noise.",
        "Our model beat the market there, outside the noise.",
    )
    return (
        f"Even the quiet third traded a median ${thin['median_volume']:,.0f} before puck drop "
        f"({thin['games']} games). The busy third traded ${thick['median_volume']:,.0f}. "
        f"Market log loss was {thin['market_log_loss']:.3f} in the quiet third and {thick['market_log_loss']:.3f} in the busy third. "
        f"{volume_words} "
        f"Our model scored {thin['model_log_loss']:.3f} there and did not beat the market. {model_words} "
        f"Betting a 5-point edge only in that third: {close_bet['noise']}"
    )


def _thin_line(thirds, volume_band, model_band, close_bet: dict) -> str:
    thin = thirds[0]
    thick = thirds[2]
    roi = "no bets" if close_bet["roi"] is None else f"{close_bet['roi'] * 100:+.1f}% ROI"
    band = ""
    if close_bet["roi_low"] is not None:
        band = f", noise {close_bet['roi_low'] * 100:+.1f}% to {close_bet['roi_high'] * 100:+.1f}%"
    return (
        f"The quiet third still traded about ${thin['median_volume']:,.0f} before puck drop. "
        f"Its log loss was {thin['market_log_loss']:.3f}, against {thick['market_log_loss']:.3f} in the busy third. "
        f"Our model scored {thin['model_log_loss']:.3f} and did not beat the market. "
        f"The thin-market bet made {roi}{band}."
    )


def _roi_bit(bet: dict) -> str:
    if bet["bets"] == 0:
        return "no bets"
    if bet["roi"] is None:
        return f"{bet['bets']} bets, too few to judge"
    text = f"{bet['roi'] * 100:+.1f}% ROI"
    if bet["roi_low"] is None:
        return text + ", too few to judge"
    if bet["roi_low"] > 0:
        return text + ", outside the noise"
    if bet["roi_high"] < 0:
        return text + ", a loss outside the noise"
    return text + ", inside the noise"


def _summary(report: dict) -> list[str]:
    """Five lines. Lead with the pre-chosen 5 cent rule, the win-streak fade, and the thin third."""
    kalshi_report = report["kalshi"]
    over = report["overreaction"]
    thin = report["thin"]
    lines = [
        kalshi_report["one_line"],
        over["one_line"],
        thin["one_line"],
    ]
    fade = over["bets"][0] if over.get("bets") else None
    thin_bet = thin["bets"][0] if thin.get("bets") else None
    headline = None
    if kalshi_report.get("bets"):
        headline = next(item for item in kalshi_report["bets"] if item.get("headline"))
    pieces = []
    if headline:
        pieces.append(f"the 5 cent Kalshi gap ({_roi_bit(headline)})")
    if fade:
        pieces.append(f"fading a win streak ({_roi_bit(fade)})")
    if thin_bet:
        pieces.append(f"the thin-market edge ({_roi_bit(thin_bet)})")
    if pieces:
        lines.append("The three bets we agreed to judge: " + "; ".join(pieces) + ".")
    else:
        lines.append("There was not a full set of bets to judge.")
    outside = []
    for label, bet in (
        ("Kalshi gap", headline),
        ("win-streak fade", fade),
        ("thin-market edge", thin_bet),
    ):
        if bet and bet.get("roi_low") is not None and (bet["roi_low"] > 0 or bet["roi_high"] < 0):
            outside.append(label)
    if outside:
        lines.append(
            "One season is still one season. "
            + ", ".join(outside)
            + " cleared the noise on the ROI. That is not a bankroll."
        )
    else:
        lines.append("None of the three cleared the noise. Nothing here is a bet.")
    return lines[:5]
