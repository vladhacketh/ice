"""Turn cached play-by-play into one row per game and the shots in it.

The row holds the final score, the starting goalies, special teams, and
(after expected goals are filled in) how good the chances were. Nothing
here looks at Polymarket.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import json
from collections import defaultdict
from pathlib import Path

import cache
import constants
import xg

PARSER_VERSION = 1
XG_VERSION = 1
PROCESSED = cache.REPO_ROOT / "data" / "processed" / "games.json"

SHOT_EVENTS = {"shot-on-goal", "missed-shot", "goal"}
ON_NET_EVENTS = {"shot-on-goal", "goal"}


def _situation(code) -> tuple[int, int, int, int]:
    """away goalie, away skaters, home skaters, home goalie.

    1551 is 5-on-5 with both goalies. 1451 is a home power play
    (away has 4 skaters). Confirmed on the 13 December 2025 sample.
    """
    text = str(code or "1551").zfill(4)
    return int(text[0]), int(text[1]), int(text[2]), int(text[3])


def _is_penalty_we_count(details: dict) -> bool:
    """Minors and majors that say something about discipline.

    Fights, misconducts, and penalty shots do not create a normal
    power play, so they are left out of the penalty rate.
    """
    description = (details.get("descKey") or "").lower()
    type_code = (details.get("typeCode") or "").upper()
    duration = details.get("duration") or 0
    if "fight" in description or "misconduct" in description:
        return False
    if type_code in ("MIS", "GAM", "PS"):
        return False
    return duration > 0


def parse_play_by_play(pbp: dict, game: dict) -> tuple[dict, list[dict]]:
    """Pull shots and special-teams counts out of one game.

    The starting goalie is the goalie who faced the first shot. On a
    sample of games that matched the official `starter` flag.
    """
    home_id = game["home_id"]
    away_id = game["away_id"]
    home_score = 0
    away_score = 0
    prev_home_skaters = 5
    prev_away_skaters = 5
    home_pp_opps = away_pp_opps = 0
    home_pp_goals = away_pp_goals = 0
    home_pen = away_pen = 0
    home_starter = away_starter = None
    shots = []

    for play in pbp.get("plays") or []:
        period = (play.get("periodDescriptor") or {}).get("periodType")
        if period == "SO":
            continue
        event = play.get("typeDescKey")
        details = play.get("details") or {}
        away_goalie, away_skaters, home_skaters, home_goalie = _situation(play.get("situationCode"))

        if event == "penalty" and _is_penalty_we_count(details):
            owner = details.get("eventOwnerTeamId")
            if owner == home_id:
                home_pen += 1
            elif owner == away_id:
                away_pen += 1

        if home_skaters > away_skaters and not (prev_home_skaters > prev_away_skaters):
            home_pp_opps += 1
        elif away_skaters > home_skaters and not (prev_away_skaters > prev_home_skaters):
            away_pp_opps += 1
        prev_home_skaters = home_skaters
        prev_away_skaters = away_skaters

        if event == "goal" and period in ("REG", "OT"):
            owner = details.get("eventOwnerTeamId")
            if home_skaters > away_skaters and owner == home_id:
                home_pp_goals += 1
            elif away_skaters > home_skaters and owner == away_id:
                away_pp_goals += 1

        if event not in SHOT_EVENTS or period not in ("REG", "OT"):
            if event == "goal" and period in ("REG", "OT"):
                owner = details.get("eventOwnerTeamId")
                if owner == home_id:
                    home_score += 1
                elif owner == away_id:
                    away_score += 1
            continue

        owner = details.get("eventOwnerTeamId")
        shooter_is_home = owner == home_id
        geometry = xg.shot_distance_and_angle(
            details.get("xCoord"),
            details.get("yCoord"),
            play.get("homeTeamDefendingSide"),
            shooter_is_home,
        )
        goalie_id = details.get("goalieInNetId")
        if shooter_is_home and away_starter is None and goalie_id:
            away_starter = goalie_id
        if (not shooter_is_home) and home_starter is None and goalie_id:
            home_starter = goalie_id

        if geometry is not None and owner in (home_id, away_id):
            distance, angle = geometry
            flags = xg.shot_type_flags(details.get("shotType"))
            shots.append({
                "game_id": game["id"],
                "date": game["date"],
                "shooter": owner,
                "goalie": goalie_id or 0,
                "is_goal": 1 if event == "goal" else 0,
                "on_net": 1 if event in ON_NET_EVENTS else 0,
                "is_5v5": 1 if str(play.get("situationCode") or "") == "1551" else 0,
                "close": 1 if abs(home_score - away_score) <= 1 else 0,
                "dist": round(distance, 2),
                "angle": round(angle, 2),
                "tip": flags["tip"],
                "slap": flags["slap"],
                "backhand": flags["backhand"],
                "wrap": flags["wrap"],
            })

        if event == "goal":
            if owner == home_id:
                home_score += 1
            elif owner == away_id:
                away_score += 1

    parsed = {
        "home_starter": home_starter,
        "away_starter": away_starter,
        "home_pen": home_pen,
        "away_pen": away_pen,
        "home_pp_opps": home_pp_opps,
        "away_pp_opps": away_pp_opps,
        "home_pp_goals": home_pp_goals,
        "away_pp_goals": away_pp_goals,
        "pbp_home_score": home_score,
        "pbp_away_score": away_score,
        "shots": len(shots),
    }
    return parsed, shots


def _apply_model(beta, shots: list[dict], field: str) -> None:
    for shot in shots:
        shot[field] = xg.predict_shot(beta, shot)


def _shots_before(shots: list[dict], cutoff: str, on_net_only: bool) -> list[dict]:
    chosen = []
    for shot in shots:
        if shot["date"] >= cutoff:
            continue
        if on_net_only and not shot["on_net"]:
            continue
        chosen.append(shot)
    return chosen


def assign_expected_goals(shots: list[dict]) -> dict:
    """Fill `xg` (every unblocked shot) and `net_xg` (shots on goal).

    2024/25 is scored with a model fit on 2024/25. That season is a
    prior: it ended before any game we grade. Each month of 2025/26 is
    scored with a model fit only on shots from before that month.
    """
    prior_cutoff = "2025-10-01"
    prior_shots = _shots_before(shots, prior_cutoff, on_net_only=False)
    prior_on_net = _shots_before(shots, prior_cutoff, on_net_only=True)
    if len(prior_shots) < 1000 or len(prior_on_net) < 1000:
        raise RuntimeError(
            f"Not enough 2024/25 shots to fit expected goals "
            f"({len(prior_shots)} unblocked, {len(prior_on_net)} on net)."
        )
    team_model = xg.fit_shot_model(prior_shots)
    net_model = xg.fit_shot_model(prior_on_net)
    xg.check_distance_makes_sense(team_model)
    xg.check_distance_makes_sense(net_model)
    print(
        "  shot model (2024/25): "
        + ", ".join(
            f"{name} {value:.4f}"
            for name, value in zip(xg.coefficient_names(), team_model)
        )
    )

    by_month = defaultdict(list)
    for shot in shots:
        if shot["date"] < prior_cutoff:
            shot["xg"] = xg.predict_shot(team_model, shot)
            shot["net_xg"] = xg.predict_shot(net_model, shot) if shot["on_net"] else 0.0
        else:
            by_month[shot["date"][:7]].append(shot)

    coefficients = {
        "season": "2024/25",
        "unblocked": [round(float(value), 4) for value in team_model],
        "on_net": [round(float(value), 4) for value in net_model],
    }
    for month in sorted(by_month):
        cutoff = month + "-01"
        # October reuses the 2024/25 model. Later months refit.
        if month != "2025-10":
            train = _shots_before(shots, cutoff, on_net_only=False)
            train_net = _shots_before(shots, cutoff, on_net_only=True)
            team_model = xg.fit_shot_model(train)
            net_model = xg.fit_shot_model(train_net)
            xg.check_distance_makes_sense(team_model)
        _apply_model(team_model, by_month[month], "xg")
        for shot in by_month[month]:
            shot["net_xg"] = xg.predict_shot(net_model, shot) if shot["on_net"] else 0.0
        print(f"  expected goals assigned for {month} ({len(by_month[month])} shots)")
    return coefficients


def _aggregate(game: dict, shots: list[dict]) -> None:
    """Chance quality and goaltending results from this game.

    These update the running totals only after the game is predicted.
    """
    home_xg = 0.0
    away_xg = 0.0
    goalies = defaultdict(lambda: {"xg": 0.0, "goals": 0, "shots": 0})
    for shot in shots:
        if shot["is_5v5"] and shot["close"]:
            if shot["shooter"] == game["home_id"]:
                home_xg += shot["xg"]
            elif shot["shooter"] == game["away_id"]:
                away_xg += shot["xg"]
        if shot["on_net"] and shot["goalie"]:
            bucket = goalies[shot["goalie"]]
            bucket["xg"] += shot["net_xg"]
            bucket["goals"] += shot["is_goal"]
            bucket["shots"] += 1
    game["home_xg"] = home_xg
    game["away_xg"] = away_xg
    game["goalie_updates"] = dict(goalies)


def build(schedule_games: list[dict]) -> tuple[list[dict], dict]:
    """Parse every cached game, or reload the processed file if it matches."""
    if PROCESSED.exists():
        saved = json.loads(PROCESSED.read_text(encoding="utf-8"))
        if saved.get("parser_version") == PARSER_VERSION and saved.get("xg_version") == XG_VERSION:
            print(f"Using processed games at {PROCESSED.relative_to(cache.REPO_ROOT)}")
            return saved["games"], saved["coefficients"]

    print("Reading play-by-play")
    games = []
    shots = []
    missing = 0
    score_mismatches = 0
    for schedule_game in schedule_games:
        payload = cache.load_json(f"nhl/pbp/{schedule_game['id']}.json")
        if payload is None:
            missing += 1
            continue
        parsed, game_shots = parse_play_by_play(payload, schedule_game)
        game = dict(schedule_game)
        game.update(parsed)
        if game["home_score"] is None or game["away_score"] is None:
            continue
        schedule_goals = game["home_score"] + game["away_score"]
        pbp_goals = parsed["pbp_home_score"] + parsed["pbp_away_score"]
        # The official score is one higher after a shootout. A bigger gap
        # means the event feed and the schedule disagree.
        if abs(schedule_goals - pbp_goals) > 1:
            score_mismatches += 1
        games.append(game)
        shots.extend(game_shots)
        if len(games) % 400 == 0:
            print(f"  {len(games)} games read")
    print(f"  parsed {len(games)} games, {len(shots)} shots, {missing} missing files")
    if score_mismatches:
        print(f"  warning: {score_mismatches} games where the event score and the schedule differ by more than a shootout")
    if missing > 20:
        raise RuntimeError(f"{missing} play-by-play files are missing. Download did not finish.")

    print("Fitting expected goals")
    coefficients = assign_expected_goals(shots)
    by_game = defaultdict(list)
    for shot in shots:
        by_game[shot["game_id"]].append(shot)
    for game in games:
        _aggregate(game, by_game[game["id"]])

    # goalie ids become strings in JSON. Keep them as strings on the way
    # back so the feature code does not care which type the file used.
    for game in games:
        game["goalie_updates"] = {str(key): value for key, value in game["goalie_updates"].items()}
        if game["home_starter"] is not None:
            game["home_starter"] = str(game["home_starter"])
        if game["away_starter"] is not None:
            game["away_starter"] = str(game["away_starter"])

    PROCESSED.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "parser_version": PARSER_VERSION,
        "xg_version": XG_VERSION,
        "coefficients": coefficients,
        "games": games,
    }
    PROCESSED.write_text(json.dumps(payload), encoding="utf-8")
    print(f"  saved {PROCESSED.relative_to(cache.REPO_ROOT)}")
    return games, coefficients
