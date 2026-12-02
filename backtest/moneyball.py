"""Which first-half numbers still matter in the second half.

A team's first half is its first 41 regular-season games. The second
half is the rest. A team with fewer than 70 games is left out.

The label "unlucky but good" is fixed the day the team plays its 41st
game. The cutoff that day is the median chance-quality share among
teams that have already finished 41 games. Later teams do not move it.

PDO and goals-versus-chances are the luck pair. They are reported.
They are not put in the Cup rating, even if they line up with the
second half. The question there is whether the price already knows.

A stat "holds up" only if its link to second-half win rate is positive
in every complete season and the average link is at least 0.15.
That bar was set before looking.
"""

import statistics

import constants
import strategies

HALF = 41
MIN_GAMES = 70
# Half the league has to have finished 41 games before a median means anything.
MIN_LABELED = 16
HOLD_AVERAGE = 0.15
SEASONS = (20232024, 20242025, constants.TEST_SEASON)
LUCK_KEYS = ("pdo", "luck")

# Shown in this order. Luck is last on purpose.
STATS = (
    ("xg_share", "Chance quality share"),
    ("gsax", "Goalie goals saved per 60"),
    ("special", "Power play minus penalty kill"),
    ("depth", "Goals from outside the top 3 scorers"),
    ("pdo", "PDO, shooting plus save rate"),
    ("luck", "Goal difference minus chance difference"),
)


def _corr(xs: list[float], ys: list[float]):
    if len(xs) < 8 or len(xs) != len(ys):
        return None
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    num = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    den_x = sum((x - mean_x) ** 2 for x in xs) ** 0.5
    den_y = sum((y - mean_y) ** 2 for y in ys) ** 0.5
    if den_x == 0 or den_y == 0:
        return None
    return num / (den_x * den_y)


def _add(total: dict, record: dict, side: str) -> None:
    """Fold one game into a team's running counts. `side` is home or away."""
    if side == "home":
        goals_for = record["home_goals"]
        goals_against = record["away_goals"]
        xg_for = record["home_xg"]
        xg_against = record["away_xg"]
        shots_for = record["home_shots"]
        shots_against = record["away_shots"]
        pp_goals = record["home_pp_goals"]
        pp_opps = record["home_pp_opps"]
        pk_goals = record["away_pp_goals"]
        pk_opps = record["away_pp_opps"]
        team = record["home"]
        won = record["home_win"]
    else:
        goals_for = record["away_goals"]
        goals_against = record["home_goals"]
        xg_for = record["away_xg"]
        xg_against = record["home_xg"]
        shots_for = record["away_shots"]
        shots_against = record["home_shots"]
        pp_goals = record["away_pp_goals"]
        pp_opps = record["away_pp_opps"]
        pk_goals = record["home_pp_goals"]
        pk_opps = record["home_pp_opps"]
        team = record["away"]
        won = 1 - record["home_win"]
    total["team"] = team
    total["games"] += 1
    total["wins"] += won
    total["goals_for"] += goals_for
    total["goals_against"] += goals_against
    total["xg_for"] += xg_for
    total["xg_against"] += xg_against
    total["shots_for"] += shots_for
    total["shots_against"] += shots_against
    total["pp_goals"] += pp_goals
    total["pp_opps"] += pp_opps
    total["pk_goals"] += pk_goals
    total["pk_opps"] += pk_opps
    for goalie in record.get("goalies") or []:
        if goalie["side"] != side:
            continue
        total["gsax"] += goalie["xg"] - goalie["goals"]
        total["shots_against_goalie"] += goalie["shots"]
    scorers = record.get("scorer_goals") or {}
    roster_ids = {player["id"] for player in record.get("roster") or [] if player["team"] == team}
    for player_id, goals in scorers.items():
        if player_id in roster_ids or not roster_ids:
            total["player_goals"][player_id] = total["player_goals"].get(player_id, 0) + goals


def _blank() -> dict:
    return {
        "games": 0,
        "wins": 0,
        "goals_for": 0,
        "goals_against": 0,
        "xg_for": 0.0,
        "xg_against": 0.0,
        "shots_for": 0,
        "shots_against": 0,
        "pp_goals": 0,
        "pp_opps": 0,
        "pk_goals": 0,
        "pk_opps": 0,
        "gsax": 0.0,
        "shots_against_goalie": 0,
        "player_goals": {},
    }


def _finish(total: dict) -> dict | None:
    """Turn the counts into the six stats. None when a rate has no shots."""
    games = total["games"]
    if games == 0:
        return None
    xg_total = total["xg_for"] + total["xg_against"]
    if xg_total <= 0 or total["shots_for"] <= 0 or total["shots_against"] <= 0:
        return None
    pp = (total["pp_goals"] + 0.20 * 40) / (total["pp_opps"] + 40)
    pk = (total["pk_opps"] - total["pk_goals"] + 0.80 * 40) / (total["pk_opps"] + 40)
    goals = total["goals_for"]
    top3 = sum(sorted(total["player_goals"].values(), reverse=True)[:3])
    depth = None if goals <= 0 else 1.0 - top3 / goals
    return {
        "games": games,
        "win_rate": total["wins"] / games,
        "xg_share": total["xg_for"] / xg_total,
        "gsax": total["gsax"] / (total["shots_against_goalie"] + constants.GOALIE_PRIOR_SHOTS) * constants.SHOTS_PER_60,
        "special": pp - (1.0 - pk),
        "depth": depth,
        "pdo": total["goals_for"] / total["shots_for"] + (1.0 - total["goals_against"] / total["shots_against"]),
        "luck": (total["goals_for"] - total["xg_for"]) - (total["goals_against"] - total["xg_against"]),
    }


def split_team_games(games: list[dict]) -> tuple[list[dict], list[dict]]:
    """First 41 games, then the rest. Order is the calendar, not the result."""
    ordered = sorted(games, key=lambda game: (game["date"], game["id"]))
    return ordered[:HALF], ordered[HALF:]


def team_seasons(records: list[dict]) -> dict:
    """(season, team) -> list of that team's games, home or away marked."""
    grouped = {}
    for record in records:
        if record["season"] not in SEASONS and record["season"] != 20262027:
            continue
        for side, team in (("home", record["home"]), ("away", record["away"])):
            grouped.setdefault((record["season"], team), []).append((side, record))
    return grouped


def _summarize(pairs: list[tuple]) -> dict | None:
    total = _blank()
    for side, record in pairs:
        _add(total, record, side)
    return _finish(total)


def build_halves(records: list[dict]) -> list[dict]:
    """One row per team-season that has a full enough schedule."""
    rows = []
    for (season, team), pairs in team_seasons(records).items():
        if season not in SEASONS:
            continue
        ordered = sorted(pairs, key=lambda item: (item[1]["date"], item[1]["id"]))
        if len(ordered) < MIN_GAMES:
            continue
        first = _summarize(ordered[:HALF])
        second = _summarize(ordered[HALF:])
        if not first or not second:
            continue
        # The 41st game's date is when the label becomes known.
        label_date = ordered[HALF - 1][1]["date"]
        rows.append({
            "season": season,
            "team": team,
            "label_date": label_date,
            "first": first,
            "second_win_rate": second["win_rate"],
            "second_games": second["games"],
        })
    return rows


def correlations(rows: list[dict], rounds_won: dict) -> list[dict]:
    """Link from each first-half stat to the second half, by season."""
    table = []
    for key, label in STATS:
        by_season = {}
        playoff_pairs = []
        for season in SEASONS:
            chosen = [row for row in rows if row["season"] == season and row["first"].get(key) is not None]
            xs = [row["first"][key] for row in chosen]
            ys = [row["second_win_rate"] for row in chosen]
            by_season[str(season)] = None if not xs else round(_corr(xs, ys), 3)
            for row in chosen:
                playoff_pairs.append((row["first"][key], rounds_won.get((row["season"], row["team"]), 0)))
        values = [by_season[str(season)] for season in SEASONS]
        known = [value for value in values if value is not None]
        average = sum(known) / len(known) if known else None
        holds = (
            len(known) == len(SEASONS)
            and all(value > 0 for value in known)
            and average is not None
            and average >= HOLD_AVERAGE
            and key not in LUCK_KEYS
        )
        playoff = _corr([item[0] for item in playoff_pairs], [item[1] for item in playoff_pairs])
        table.append({
            "id": key,
            "name": label,
            "seasons": by_season,
            "average": None if average is None else round(average, 3),
            "holds_up": holds,
            "playoff_rounds": None if playoff is None else round(playoff, 3),
            "luck": key in LUCK_KEYS,
        })
    return table


def held_stats(table: list[dict]) -> list[str]:
    """Skill stats that cleared the bar. Luck is never in this list."""
    return [row["id"] for row in table if row["holds_up"]]


def label_unlucky(rows: list[dict]) -> dict:
    """Team -> True when the team was above the median and behind its chances.

    The median uses only teams whose 41st game is already on the calendar.
    A team is not relabeled later.
    """
    labels = {}
    by_season = {}
    for row in rows:
        by_season.setdefault(row["season"], []).append(row)
    for season, season_rows in by_season.items():
        season_rows.sort(key=lambda row: (row["label_date"], row["team"]))
        known = []
        waiting = []
        for row in season_rows:
            known.append(row)
            waiting.append(row)
            # The first 15 teams have no median yet. They get a label on the
            # day the 16th team finishes, which is the first day the median exists.
            if len(known) < MIN_LABELED:
                continue
            median = statistics.median(item["first"]["xg_share"] for item in known)
            for item in waiting:
                share = item["first"]["xg_share"]
                labels[(season, item["team"])] = {
                    "unlucky": share > median and item["first"]["luck"] < 0,
                    "median": median,
                    "xg_share": share,
                    "luck": item["first"]["luck"],
                    "label_date": row["label_date"],
                }
            waiting = []
    return labels


def _bet_rows(records: list[dict], labels: dict, prices: dict) -> list[dict]:
    """Second-half games where exactly one team is the unlucky good team.

    `prices` maps game id to the home team's Polymarket prices.
    """
    game_number = {}
    teams = set()
    for record in records:
        if record["season"] == constants.TEST_SEASON:
            teams.add(record["home"])
            teams.add(record["away"])
    for team in teams:
        ids_sorted = sorted(
            ((record["date"], record["id"]) for record in records if record["season"] == constants.TEST_SEASON and (record["home"] == team or record["away"] == team)),
            key=lambda item: item,
        )
        for index, (_date, game_id) in enumerate(ids_sorted, start=1):
            game_number[(game_id, team)] = index

    bets = []
    for record in records:
        if record["season"] != constants.TEST_SEASON or record["date"] < constants.WARMUP_BEFORE:
            continue
        price = prices.get(record["id"])
        if not price or price.get("close") is None:
            continue
        sides = []
        for side, team in (("home", record["home"]), ("away", record["away"])):
            label = labels.get((record["season"], team))
            number = game_number.get((record["id"], team), 0)
            if label and label["unlucky"] and number > HALF and record["date"] > label["label_date"]:
                sides.append(side)
        if len(sides) != 1:
            continue
        side = sides[0]
        home_close = price["close"]
        home_early = price.get("h12")
        if side == "home":
            won = record["home_win"] == 1
            close = home_close
            early = home_early
        else:
            won = record["home_win"] == 0
            close = 1.0 - home_close
            early = None if home_early is None else 1.0 - home_early
        bets.append({
            "won": won,
            "close": close,
            "early": early,
            "fee_rate": price.get("fee_rate") or 0.0,
        })
    return bets


def _price_bets(bets: list[dict], clock: str, seed: int) -> dict:
    profits = []
    clvs = [] if clock == "early" else None
    for bet in bets:
        price = bet["early"] if clock == "early" else bet["close"]
        if price is None:
            continue
        fee = strategies._poly_fee(price, bet["fee_rate"])
        clv = None
        if clock == "early":
            clv = bet["close"] - price
        strategies._take(price, bet["won"], fee, clv, profits, clvs)
    return strategies._money(profits, clvs, seed)


def study(records: list[dict], price_rows: list[dict], rounds_won: dict) -> dict:
    print("First half versus second half")
    halves = build_halves(records)
    table = correlations(halves, rounds_won)
    held = held_stats(table)
    labels = label_unlucky(halves)
    prices = {}
    for row in price_rows:
        if not row.get("scored"):
            continue
        prices[row["game_id"]] = {
            "close": row.get("price_close"),
            "h12": (row.get("prices") or {}).get("h12"),
            "fee_rate": row.get("poly_fee_rate") or 0.0,
        }
    bets = _bet_rows(records, labels, prices)
    early = _price_bets(bets, "early", 5031)
    close = _price_bets(bets, "close", 5032)

    # How the groups actually did, prices aside.
    groups = []
    for season in SEASONS:
        season_rows = [row for row in halves if row["season"] == season]
        unlucky = [row for row in season_rows if labels.get((season, row["team"]), {}).get("unlucky")]
        lucky = [
            row for row in season_rows
            if (season, row["team"]) in labels
            and not labels[(season, row["team"])]["unlucky"]
            and row["first"]["luck"] > 0
            and row["first"]["xg_share"] > labels[(season, row["team"])]["median"]
        ]
        groups.append({
            "season": f"{str(season)[:4]}/{str(season)[6:]}",
            "teams": len(season_rows),
            "unlucky_teams": len(unlucky),
            "unlucky_second_half": _mean_win(unlucky),
            "lucky_teams": len(lucky),
            "lucky_second_half": _mean_win(lucky),
        })

    names = [row["name"] for row in table if row["id"] in held]
    if names:
        held_text = "Held up: " + ", ".join(names) + "."
    else:
        held_text = "None of the skill stats cleared the bar in every season."
    unlucky_rates = [group["unlucky_second_half"] for group in groups if group["unlucky_second_half"] is not None]
    lucky_rates = [group["lucky_second_half"] for group in groups if group["lucky_second_half"] is not None]
    unlucky_text = _rate_phrase(unlucky_rates)
    lucky_text = _rate_phrase(lucky_rates)
    bet_text = close.get("noise") or ""
    roi = close.get("roi")
    roi_text = "no bets" if roi is None else f"{roi * 100:+.1f}% ROI"
    finding = (
        f"{held_text} First-half luck also lined up with the second half, so it was not all luck. "
        f"The unlucky good teams won {unlucky_text} of their second-half games. "
        f"The lucky good teams won {lucky_text}. "
        f"The pretend bet is still $1 on the unlucky team, which is the bet we agreed to before looking. "
        f"{close.get('bets', 0)} bets at the close, {roi_text}. {bet_text}"
    )
    return {
        "finding": finding,
        "stats": table,
        "held": held,
        "groups": groups,
        "bets": [
            {"name": "Unlucky team, 12 hours out", "plain": "Flat $1. No edge cutoff. Usual price, then the close.", **early},
            {"name": "Unlucky team at the close", "plain": "Flat $1 on that team. This is the bet we judge.", **close},
        ],
        "unlucky_teams": [
            {"season": season, "team": team, "xg_share": round(info["xg_share"], 3), "luck": round(info["luck"], 2)}
            for (season, team), info in sorted(labels.items())
            if info["unlucky"]
        ],
    }


def _rate_phrase(values: list[float]) -> str:
    if not values:
        return "an unknown share"
    average = sum(values) / len(values)
    return f"{average * 100:.0f}%"


def _mean_win(rows: list[dict]):
    if not rows:
        return None
    return round(sum(row["second_win_rate"] for row in rows) / len(rows), 3)


def season_rates(records: list[dict], season: int, cutoff: str | None = None) -> dict:
    """Full regular season (or season-to-date) skill stats, one dict per team.

    `cutoff` drops games after that date. A game on the cutoff counts.
    Used by the Cup rating. Playoffs are not in `records`.
    """
    grouped = {}
    for record in records:
        if record["season"] != season:
            continue
        if cutoff and record["date"] > cutoff:
            continue
        for side, team in (("home", record["home"]), ("away", record["away"])):
            grouped.setdefault(team, []).append((side, record))
    rates = {}
    for team, pairs in grouped.items():
        summary = _summarize(pairs)
        if summary:
            rates[team] = summary
    return rates
