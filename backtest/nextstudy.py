"""Totals, the first half, and the Cup. One summary, five lines.

Nothing in here changes the published moneyline weights or the 2025/26
scores. The extra seasons stay in their own file.
"""

import cup
import lines
import moneyball
import teamgames


def _roi(bet: dict) -> str:
    if not bet or bet.get("roi") is None:
        return "no settled bets"
    text = f"{bet['roi'] * 100:+.1f}% ROI"
    if bet.get("roi_low") is not None:
        text += f", noise {bet['roi_low'] * 100:+.1f}% to {bet['roi_high'] * 100:+.1f}%"
    return text


def _one(row: dict) -> str:
    if not row or row.get("stopped"):
        return row.get("closer") or row.get("plain") or "not enough games"
    return row.get("closer") or ""


def _summary(other: dict, ball: dict, cup_report: dict) -> list[str]:
    by_name = {row["name"]: row for row in other.get("lines") or []}
    over = by_name.get("Over 6.5, 12 hours out") or {}
    puck = by_name.get("Puck line -1.5, 12 hours out") or {}
    puck_bet = puck.get("bets") or {}
    clv = puck_bet.get("mean_clv")
    if clv is None:
        clv_text = "There is no closing-line value on that bet."
    else:
        clv_text = f"Closing-line value was {clv * 100:+.1f} cents."
        if puck_bet.get("clv_low") is not None and puck_bet["clv_low"] <= 0 <= puck_bet["clv_high"]:
            clv_text += " That drift is inside the noise."
    line_1 = (
        f"Totals and the puck line both had more than 200 games. {_one(over).rstrip('.')} "
        f"on over 6.5. {_one(puck).rstrip('.')} on the puck line. "
        f"The 12-hour puck-line bet still made {_roi(puck_bet)}. "
        "Almost every one of those bets was against the favorite laying -1.5, "
        "because our total model thinks blowouts are rarer than they are. "
        f"{clv_text}"
    )

    props = other.get("props") or {}
    periods = other.get("periods") or {}
    prop_bet = next((bet for bet in props.get("bets") or [] if "close" in bet["name"]), None)
    if props.get("stopped"):
        prop_text = props.get("finding") or "Player props stopped."
    else:
        close = props.get("close") or {}
        prop_text = (
            f"Anytime goals: {props.get('games', 0)} games, {props.get('markets', 0)} listed markets, "
            f"{close.get('games', 0)} with a pre-game trade. "
            f"Model log loss {close.get('model_log_loss')}, price {close.get('market_log_loss')}. "
            f"The close bet made {_roi(prop_bet)}. There was no 12-hour trade to compare."
        )
    line_2 = f"{prop_text} {periods.get('finding') or ''}".strip()

    held = ball.get("held") or []
    close_bet = next((bet for bet in ball.get("bets") or [] if "close" in bet["name"]), {})
    if held:
        held_text = "First-half " + " and ".join(held).replace("xg_share", "chance quality").replace("special", "special teams") + " held up."
    else:
        held_text = "No first-half skill stat held up in every season."
    groups = ball.get("groups") or []
    unlucky = [group["unlucky_second_half"] for group in groups if group.get("unlucky_second_half") is not None]
    lucky = [group["lucky_second_half"] for group in groups if group.get("lucky_second_half") is not None]
    unlucky_text = "n/a" if not unlucky else f"{sum(unlucky) / len(unlucky) * 100:.0f}%"
    lucky_text = "n/a" if not lucky else f"{sum(lucky) / len(lucky) * 100:.0f}%"
    line_3 = (
        f"{held_text} Luck was not all luck: unlucky good teams won about {unlucky_text} in the second half, "
        f"lucky good teams about {lucky_text}. Betting the unlucky teams at the close: {_roi(close_bet)}."
    )

    cup_bits = []
    for row in cup_report["rows"]:
        model = "n/a" if row["model"] is None else f"{row['model'] * 100:.0f}% (rank {row['model_rank']})"
        price = "no Polymarket price" if row["polymarket"] is None else f"Polymarket {row['polymarket'] * 100:.0f}% (rank {row['polymarket_rank']})"
        kalshi_price = "no Kalshi price" if row["kalshi"] is None else f"Kalshi {row['kalshi'] * 100:.0f}%"
        cup_bits.append(f"{row['season']} {row['winner'] or '?'} model {model}, {price}, {kalshi_price}")
    line_4 = "Three Cups, not proof. " + ". ".join(cup_bits) + "."

    line_5 = (
        "The totals did not beat the price, and the unlucky-team bet did not either. "
        "The puck-line and anytime-goal bets made money in this one season. "
        "The puck line was not confirmed by the closing line, and the goal props had no 12-hour price. "
        "The 2026/27 Cup table is not a bet."
    )
    return [line_1, line_2, line_3, line_4, line_5]


def study(rows: list[dict]) -> dict:
    records = teamgames.build()
    rounds = cup.all_rounds(records)
    other = lines.study(records)
    ball = moneyball.study(records, rows, rounds)
    cup_report = cup.study(records, ball["held"])
    summary = _summary(other, ball, cup_report)
    return {
        "other_bets": other,
        "moneyball": ball,
        "cup": cup_report,
        "next_summary": summary,
    }
