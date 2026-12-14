"""Pre-game features from games that have already been played.

Every value for a game is taken from the state at the start of that
day. The game's own shots, goals, and result are applied only after
the features are stored, so they cannot leak into the prediction.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import math
from collections import defaultdict, deque
from datetime import datetime

import constants


def _days_between(earlier: str, later: str) -> int:
    start = datetime.strptime(earlier, "%Y-%m-%d").date()
    end = datetime.strptime(later, "%Y-%m-%d").date()
    return (end - start).days


def _logit_elo(home_rating: float, away_rating: float) -> float:
    """Elo gap as a log-odds, without home ice.

    Home ice is added separately, at the published 54%. Putting it
    inside Elo as well would count it twice. The rating update itself
    does expect home teams to win more often, so a home team does not
    climb the table just for playing at home.
    """
    return (home_rating - away_rating) / constants.ELO_SCALE * math.log(10)


class Memory:
    """What the model is allowed to remember going into a day."""

    def __init__(self):
        self.elo = defaultdict(lambda: constants.ELO_START)
        self.last_date = {}
        self.xg_for = defaultdict(float)
        self.xg_against = defaultdict(float)
        self.window = defaultdict(lambda: deque(maxlen=constants.XG_WINDOW))
        self.prior_share = {}
        self.pp_goals = defaultdict(float)
        self.pp_opps = defaultdict(float)
        self.pk_goals_against = defaultdict(float)
        self.pk_opps = defaultdict(float)
        self.penalties = defaultdict(float)
        self.games_played = defaultdict(int)
        self.goalie_xg = defaultdict(float)
        self.goalie_goals = defaultdict(float)
        self.goalie_shots = defaultdict(float)
        # Recent starters, oldest first. Used only to name the usual goalie.
        self.recent_starters = defaultdict(lambda: deque(maxlen=constants.GOALIE_USAGE_GAMES))
        self.last_starter = {}
        # Wins in a row are positive, losses in a row are negative.
        # 0 means the last result broke the run, or the team has not played.
        self.streak = defaultdict(int)
        # Goal margin from this team's point of view in its previous game.
        self.last_margin = {}
        self.league_pp = 0.20
        self.league_pen_per_game = 3.5
        self.rolled = False

    def roll_into_test_season(self) -> None:
        """Turn last season into a prior, then start this season's counts at zero."""
        total_goals = sum(self.pp_goals.values())
        total_opps = sum(self.pp_opps.values())
        total_pens = sum(self.penalties.values())
        total_games = sum(self.games_played.values())
        if total_opps >= 500:
            self.league_pp = total_goals / total_opps
        if total_games >= 100:
            self.league_pen_per_game = total_pens / total_games
        if total_opps >= 500 and not (0.12 <= self.league_pp <= 0.30):
            raise RuntimeError(
                f"League power-play rate is {self.league_pp:.1%}, which is not plausible. "
                "The special-teams counts are wrong."
            )

        teams = set(self.elo) | set(self.xg_for) | set(self.games_played)
        for team in teams:
            rating = self.elo[team]
            self.elo[team] = constants.ELO_START + (1.0 - constants.ELO_REGRESS) * (rating - constants.ELO_START)
            total = self.xg_for[team] + self.xg_against[team]
            if total > 0:
                self.prior_share[team] = self.xg_for[team] / total
            else:
                self.prior_share[team] = 0.5

        self.xg_for.clear()
        self.xg_against.clear()
        self.window.clear()
        self.pp_goals.clear()
        self.pp_opps.clear()
        self.pk_goals_against.clear()
        self.pk_opps.clear()
        self.penalties.clear()
        self.games_played.clear()
        # A win streak from April is not a streak in October.
        self.streak.clear()
        self.last_margin.clear()
        # Goalie history, the recent starter list, and the regressed Elo stay.
        # They are the prior. last_date stays too, but October is not the
        # day after April, so no team starts the season on a back-to-back.
        self.rolled = True

    def _xg_share(self, team: str) -> float:
        window = self.window[team]
        goals_for = sum(item[0] for item in window)
        goals_against = sum(item[1] for item in window)
        prior = self.prior_share.get(team, 0.5)
        weight = constants.XG_PRIOR_GOALS
        return (goals_for + weight * prior) / (goals_for + goals_against + weight)

    def _pp(self, team: str) -> float:
        pseudo = constants.SPECIAL_PRIOR_CHANCES
        return (self.pp_goals[team] + self.league_pp * pseudo) / (self.pp_opps[team] + pseudo)

    def _pk(self, team: str) -> float:
        pseudo = constants.SPECIAL_PRIOR_CHANCES
        kills = self.pk_opps[team] - self.pk_goals_against[team]
        league_pk = 1.0 - self.league_pp
        return (kills + league_pk * pseudo) / (self.pk_opps[team] + pseudo)

    def _pen_rate(self, team: str) -> float:
        pseudo = constants.PENALTY_PRIOR_GAMES
        return (self.penalties[team] + self.league_pen_per_game * pseudo) / (
            self.games_played[team] + pseudo
        )

    def _gsax60(self, goalie) -> float:
        if not goalie:
            return 0.0
        key = str(goalie)
        saved = self.goalie_xg[key] - self.goalie_goals[key]
        shots = self.goalie_shots[key] + constants.GOALIE_PRIOR_SHOTS
        return saved / shots * constants.SHOTS_PER_60

    def _expected_starter(self, team: str):
        """The goalie who started most of this team's recent games.

        None until the team has a few starts on record. Ties go to the
        goalie who started more recently. Tonight's starter is not in
        this list yet.
        """
        recent = list(self.recent_starters[team])
        if len(recent) < 3:
            return None
        counts = {}
        latest = {}
        for index, goalie in enumerate(recent):
            counts[goalie] = counts.get(goalie, 0) + 1
            latest[goalie] = index
        return max(counts, key=lambda goalie: (counts[goalie], latest[goalie]))

    def _likely_sit(self, team: str, date: str) -> int:
        """1 when the usual goalie played yesterday.

        That is knowable from the schedule the morning after that game.
        It does not look at who actually started tonight.
        """
        if not self._back_to_back(team, date):
            return 0
        expected = self._expected_starter(team)
        last = self.last_starter.get(team)
        if not expected or not last:
            return 0
        return 1 if str(expected) == str(last) else 0

    def _back_to_back(self, team: str, date: str) -> int:
        previous = self.last_date.get(team)
        if previous is None:
            return 0
        return 1 if _days_between(previous, date) == 1 else 0

    def snapshot(self, game: dict) -> dict:
        """Features knowable on the morning of `game`, plus the final result for scoring."""
        home = game["home_abbrev"]
        away = game["away_abbrev"]
        home_win = 1 if game["home_score"] > game["away_score"] else 0
        home_expected = self._expected_starter(home)
        away_expected = self._expected_starter(away)
        home_starter = game.get("home_starter")
        away_starter = game.get("away_starter")

        def unexpected(actual, expected):
            if not actual or not expected:
                return None
            return 0 if str(actual) == str(expected) else 1

        return {
            "game_id": game["id"],
            "date": game["date"],
            "start": game.get("start") or "",
            "season": game["season"],
            "home": home,
            "away": away,
            "home_name": game["home_name"],
            "away_name": game["away_name"],
            "home_win": home_win,
            "scored": game["date"] >= constants.WARMUP_BEFORE,
            "elo": _logit_elo(self.elo[home], self.elo[away]),
            "xg": self._xg_share(home) - self._xg_share(away),
            "pp": self._pp(home) - self._pp(away),
            "pk": self._pk(home) - self._pk(away),
            "pen": self._pen_rate(away) - self._pen_rate(home),
            "gsax": self._gsax60(home_starter) - self._gsax60(away_starter),
            # Same number, but for the usual goalie rather than tonight's starter.
            # Knowable before any morning-skate announcement.
            "gsax_expected": self._gsax60(home_expected) - self._gsax60(away_expected),
            "rest": self._back_to_back(away, game["date"]) - self._back_to_back(home, game["date"]),
            "home_b2b": self._back_to_back(home, game["date"]),
            "away_b2b": self._back_to_back(away, game["date"]),
            "home_likely_sit": self._likely_sit(home, game["date"]),
            "away_likely_sit": self._likely_sit(away, game["date"]),
            "home_unexpected": unexpected(home_starter, home_expected),
            "away_unexpected": unexpected(away_starter, away_expected),
            "home_streak": self.streak[home],
            "away_streak": self.streak[away],
            "home_last_margin": self.last_margin.get(home),
            "away_last_margin": self.last_margin.get(away),
            "home_bias": 1.0,
        }

    def apply(self, game: dict) -> None:
        """Fold this game's result into memory. Call only after the day's snapshots."""
        home = game["home_abbrev"]
        away = game["away_abbrev"]
        home_win = 1.0 if game["home_score"] > game["away_score"] else 0.0
        expect = 1.0 / (
            1.0 + 10 ** (-((self.elo[home] + constants.ELO_HOME_POINTS) - self.elo[away]) / constants.ELO_SCALE)
        )
        self.elo[home] += constants.ELO_K * (home_win - expect)
        self.elo[away] += constants.ELO_K * ((1.0 - home_win) - (1.0 - expect))

        self.window[home].append((game["home_xg"], game["away_xg"]))
        self.window[away].append((game["away_xg"], game["home_xg"]))
        self.xg_for[home] += game["home_xg"]
        self.xg_against[home] += game["away_xg"]
        self.xg_for[away] += game["away_xg"]
        self.xg_against[away] += game["home_xg"]

        self.pp_goals[home] += game["home_pp_goals"]
        self.pp_opps[home] += game["home_pp_opps"]
        self.pp_goals[away] += game["away_pp_goals"]
        self.pp_opps[away] += game["away_pp_opps"]
        # The other team's power play is this team's penalty kill.
        self.pk_opps[home] += game["away_pp_opps"]
        self.pk_goals_against[home] += game["away_pp_goals"]
        self.pk_opps[away] += game["home_pp_opps"]
        self.pk_goals_against[away] += game["home_pp_goals"]
        self.penalties[home] += game["home_pen"]
        self.penalties[away] += game["away_pen"]
        self.games_played[home] += 1
        self.games_played[away] += 1

        updates = game.get("goalie_updates") or {}
        for goalie_id, update in updates.items():
            key = str(goalie_id)
            self.goalie_xg[key] += update["xg"]
            self.goalie_goals[key] += update["goals"]
            self.goalie_shots[key] += update["shots"]

        if game.get("home_starter"):
            starter = str(game["home_starter"])
            self.recent_starters[home].append(starter)
            self.last_starter[home] = starter
        if game.get("away_starter"):
            starter = str(game["away_starter"])
            self.recent_starters[away].append(starter)
            self.last_starter[away] = starter

        self.last_date[home] = game["date"]
        self.last_date[away] = game["date"]

        margin = game["home_score"] - game["away_score"]
        self._extend_streak(home, margin > 0)
        self._extend_streak(away, margin < 0)
        self.last_margin[home] = margin
        self.last_margin[away] = -margin

    def _extend_streak(self, team: str, won: bool) -> None:
        current = self.streak[team]
        if won:
            self.streak[team] = current + 1 if current > 0 else 1
        else:
            self.streak[team] = current - 1 if current < 0 else -1


def build_feature_table(games: list[dict]) -> tuple[list[dict], dict]:
    """One feature row per 2025/26 game, including the warm-up weeks.

    Also returns a few prior-season facts so the report can show them.
    """
    ordered = sorted(games, key=lambda game: (game["date"], game["id"]))
    memory = Memory()
    rows = []
    index = 0
    while index < len(ordered):
        day = []
        date = ordered[index]["date"]
        while index < len(ordered) and ordered[index]["date"] == date:
            day.append(ordered[index])
            index += 1
        season = day[0]["season"]
        if season == constants.TEST_SEASON and not memory.rolled:
            memory.roll_into_test_season()
        if season == constants.TEST_SEASON:
            for game in day:
                if game["home_score"] == game["away_score"]:
                    continue
                rows.append(memory.snapshot(game))
        for game in day:
            if game["home_score"] == game["away_score"]:
                continue
            memory.apply(game)

    if not memory.rolled:
        raise RuntimeError("The 2024/25 season never got turned into a prior. Check the schedules.")

    prior = {
        "league_power_play": round(memory.league_pp, 4),
        "league_penalties_per_game": round(memory.league_pen_per_game, 3),
    }
    return rows, prior
