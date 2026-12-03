"""One row per finished regular-season game, for the studies that need more than 2025/26.

2024/25 and 2025/26 expected goals come from the processed file the
moneyline backtest already uses. 2023/24 is fit on itself, as a prior.
2026/27 uses the 2024/25 shot model, which was already finished, so
this season's shots do not train it. Nothing here is written back into
that processed file.
"""

import json
from collections import defaultdict

import cache
import constants
import prepare
import xg

VERSION = 1
PATH = cache.REPO_ROOT / "data" / "processed" / "team_games.json"

# 2023/24 is the Coyotes. Later seasons are Utah. They are not the same row.
EXTRA_TEAMS = {"20232024": ["ARI"], "20242025": [], "20252026": [], "20262027": []}


def is_finished_regular(game: dict) -> bool:
    """A played regular-season game. Future games and playoffs stay out."""
    if game.get("gameType") != 2:
        return False
    if game.get("gameState") not in ("OFF", "FINAL"):
        return False
    return game.get("homeTeam", {}).get("score") is not None


def _seasons() -> list[tuple[str, list[str]]]:
    seasons = []
    for season in ("20232024", "20242025", "20252026", "20262027"):
        seasons.append((season, list(constants.TEAMS) + EXTRA_TEAMS[season]))
    return seasons


def _load_schedules() -> list[dict]:
    games = []
    seen = set()
    for season, teams in _seasons():
        for team in teams:
            payload = cache.load_json(f"nhl/schedule/{season}/{team}.json")
            if not payload:
                continue
            for game in payload.get("games") or []:
                if not is_finished_regular(game):
                    continue
                if game["id"] in seen:
                    continue
                seen.add(game["id"])
                games.append(game)
    games.sort(key=lambda game: (game["gameDate"], game["id"]))
    return games


def _sheet(pbp: dict, home_id: int, away_id: int, home: str, away: str) -> dict:
    """Roster, goals, shots on net, and which team each goalie played for.

    Shootout plays are skipped. A shootout goal is not a shot and not a
    point for these counts.
    """
    roster = []
    for spot in pbp.get("rosterSpots") or []:
        last = spot.get("lastName") or {}
        if isinstance(last, dict):
            last = last.get("default") or ""
        team_id = spot.get("teamId")
        if team_id == home_id:
            team = home
        elif team_id == away_id:
            team = away
        else:
            continue
        roster.append({
            "id": str(spot.get("playerId")),
            "team": team,
            "sweater": spot.get("sweaterNumber"),
            "last": last,
            "pos": spot.get("positionCode") or "",
        })

    goals = defaultdict(int)
    points = defaultdict(int)
    shots = {"home": 0, "away": 0}
    goalie_side = {}
    for play in pbp.get("plays") or []:
        period = (play.get("periodDescriptor") or {}).get("periodType")
        if period not in ("REG", "OT"):
            continue
        event = play.get("typeDescKey")
        details = play.get("details") or {}
        owner = details.get("eventOwnerTeamId")
        if event == "goal":
            scorer = details.get("scoringPlayerId")
            if scorer:
                goals[str(scorer)] += 1
                points[str(scorer)] += 1
            for key in ("assist1PlayerId", "assist2PlayerId"):
                assist = details.get(key)
                if assist:
                    points[str(assist)] += 1
        if event in prepare.ON_NET_EVENTS:
            goalie = details.get("goalieInNetId")
            if owner == home_id:
                shots["home"] += 1
                if goalie:
                    goalie_side[str(goalie)] = "away"
            elif owner == away_id:
                shots["away"] += 1
                if goalie:
                    goalie_side[str(goalie)] = "home"
    return {
        "roster": roster,
        "goals": dict(goals),
        "points": dict(points),
        "home_shots": shots["home"],
        "away_shots": shots["away"],
        "goalie_side": goalie_side,
    }


def _goalie_rows(updates: dict, sides: dict) -> list[dict]:
    rows = []
    for goalie_id, bucket in (updates or {}).items():
        side = sides.get(str(goalie_id))
        if side not in ("home", "away"):
            continue
        rows.append({
            "id": str(goalie_id),
            "side": side,
            "xg": float(bucket.get("xg") or 0),
            "goals": int(bucket.get("goals") or 0),
            "shots": int(bucket.get("shots") or 0),
        })
    return rows


def _score_with_model(beta_team, beta_net, shots: list[dict]) -> tuple[float, float, list[dict]]:
    """5-on-5 close expected goals, and on-net goalie totals, from one fit."""
    home_xg = 0.0
    away_xg = 0.0
    goalies = {}
    for shot in shots:
        shot_xg = xg.predict_shot(beta_team, shot)
        if shot["is_5v5"] and shot["close"]:
            if shot["shooter_side"] == "home":
                home_xg += shot_xg
            else:
                away_xg += shot_xg
        if shot["on_net"] and shot["goalie"]:
            bucket = goalies.setdefault(str(shot["goalie"]), {"xg": 0.0, "goals": 0, "shots": 0, "side": shot["goalie_side"]})
            if shot["on_net"]:
                bucket["xg"] += xg.predict_shot(beta_net, shot)
                bucket["goals"] += shot["is_goal"]
                bucket["shots"] += 1
    rows = []
    for goalie_id, bucket in goalies.items():
        if bucket["side"] not in ("home", "away"):
            continue
        rows.append({
            "id": goalie_id,
            "side": bucket["side"],
            "xg": bucket["xg"],
            "goals": bucket["goals"],
            "shots": bucket["shots"],
        })
    return home_xg, away_xg, rows


def build() -> list[dict]:
    """Load the cache, or build it from the schedules and play-by-play."""
    if PATH.exists():
        saved = json.loads(PATH.read_text(encoding="utf-8"))
        if saved.get("version") == VERSION:
            print(f"Using team games at {PATH.relative_to(cache.REPO_ROOT)} ({len(saved['games'])} games)")
            return saved["games"]

    processed_path = prepare.PROCESSED
    processed = {}
    coefficients = None
    if processed_path.exists():
        blob = json.loads(processed_path.read_text(encoding="utf-8"))
        coefficients = blob.get("coefficients") or {}
        for game in blob.get("games") or []:
            processed[game["id"]] = game

    schedules = _load_schedules()
    print(f"Team games: {len(schedules)} finished regular-season games on the schedules")
    records = []
    fit_shots = {"20232024": []}
    missing = 0
    for schedule in schedules:
        pbp = cache.load_json(f"nhl/pbp/{schedule['id']}.json")
        if not pbp:
            missing += 1
            continue
        home = schedule["homeTeam"]
        away = schedule["awayTeam"]
        home_abbrev = home["abbrev"]
        away_abbrev = away["abbrev"]
        sheet = _sheet(pbp, home["id"], away["id"], home_abbrev, away_abbrev)
        parsed, shots = prepare.parse_play_by_play(pbp, {
            "id": schedule["id"],
            "date": schedule["gameDate"],
            "home_id": home["id"],
            "away_id": away["id"],
        })
        known = processed.get(schedule["id"])
        season = str(schedule["season"])
        record = {
            "id": schedule["id"],
            "season": int(season),
            "date": schedule["gameDate"],
            "start": schedule.get("startTimeUTC") or "",
            "home": home_abbrev,
            "away": away_abbrev,
            "home_name": home["commonName"]["default"],
            "away_name": away["commonName"]["default"],
            "home_goals": parsed["pbp_home_score"],
            "away_goals": parsed["pbp_away_score"],
            "home_win": 1 if (home.get("score") or 0) > (away.get("score") or 0) else 0,
            "home_shots": sheet["home_shots"],
            "away_shots": sheet["away_shots"],
            "home_pp_goals": parsed["home_pp_goals"],
            "home_pp_opps": parsed["home_pp_opps"],
            "away_pp_goals": parsed["away_pp_goals"],
            "away_pp_opps": parsed["away_pp_opps"],
            "home_starter": None if parsed["home_starter"] is None else str(parsed["home_starter"]),
            "away_starter": None if parsed["away_starter"] is None else str(parsed["away_starter"]),
            "roster": sheet["roster"],
            "scorer_goals": sheet["goals"],
            "scorer_points": sheet["points"],
        }
        if known and known.get("home_xg") is not None:
            record["home_xg"] = known["home_xg"]
            record["away_xg"] = known["away_xg"]
            if known.get("home_starter"):
                record["home_starter"] = str(known["home_starter"])
            if known.get("away_starter"):
                record["away_starter"] = str(known["away_starter"])
            record["goalies"] = _goalie_rows(known.get("goalie_updates"), sheet["goalie_side"])
            record["xg_source"] = "processed"
        else:
            for shot in shots:
                shot["shooter_side"] = "home" if shot["shooter"] == home["id"] else "away"
                shot["goalie_side"] = sheet["goalie_side"].get(str(shot["goalie"]))
            record["shots"] = shots
            record["goalies"] = []
            record["xg_source"] = "refit"
            if season == "20232024":
                fit_shots["20232024"].extend(shots)
        records.append(record)
        if len(records) % 400 == 0:
            print(f"  read {len(records)}")
    if missing > 30:
        raise RuntimeError(f"{missing} play-by-play files are missing for the extra seasons.")

    prior_beta = coefficients.get("unblocked") if coefficients else None
    prior_net = coefficients.get("on_net") if coefficients else None
    if not prior_beta or not prior_net:
        raise RuntimeError("The 2024/25 shot model is not in the processed games file.")

    own = fit_shots["20232024"]
    own_net = [shot for shot in own if shot["on_net"]]
    if len(own) < 1000 or len(own_net) < 1000:
        raise RuntimeError("Not enough 2023/24 shots to fit that season on its own.")
    beta_2023 = xg.fit_shot_model(own)
    net_2023 = xg.fit_shot_model(own_net)
    xg.check_distance_makes_sense(beta_2023)
    xg.check_distance_makes_sense(net_2023)
    print("  2023/24 shot model fit on 2023/24")

    for record in records:
        if record["xg_source"] != "refit":
            continue
        if record["season"] == 20232024:
            beta, beta_net = beta_2023, net_2023
        else:
            # 2026/27. The 2024/25 model is in the past. We do not fit on this season.
            beta, beta_net = prior_beta, prior_net
        home_xg, away_xg, goalies = _score_with_model(beta, beta_net, record.pop("shots"))
        record["home_xg"] = home_xg
        record["away_xg"] = away_xg
        record["goalies"] = goalies
    for record in records:
        record.pop("shots", None)

    PATH.parent.mkdir(parents=True, exist_ok=True)
    PATH.write_text(json.dumps({"version": VERSION, "games": records}), encoding="utf-8")
    print(f"  saved {len(records)} team games")
    return records
