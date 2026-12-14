"""Numbers we take from published hockey research.

They are not adjusted to make the 2025/26 backtest look better.
Home teams win about 54% of games. A team that played yesterday, when
the opponent did not, is about 4 points worse. Both figures are the
ones MoneyPuck publishes. Elo uses the usual 400-point scale.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import math

# Season we grade, and the season we may use as a prior.
TEST_SEASON = 20252026
PRIOR_SEASON = 20242025

# First three weeks are a warm-up. Games before this date train the
# running ratings but are not included in the score.
WARMUP_BEFORE = "2025-10-28"

# Home ice. logit(0.54) is the log-odds form of a 54% home win rate.
HOME_WIN_RATE = 0.54
HOME_LOG_ODDS = math.log(HOME_WIN_RATE / (1.0 - HOME_WIN_RATE))

# One-sided back-to-back. The feature is +1, 0, or -1.
# 0.16 log-odds is about 4 points near a coin flip.
REST_LOG_ODDS = 0.16

# Starting goalie. Feature is the difference in shrunk goals-saved
# above expected per 60 minutes. 0.25 goals per 60 is treated as
# about a 4 point edge (0.25 * 0.64 = 0.16 log-odds).
# This weight is published. Do not change it to fit 2025/26.
GOALIE_LOG_ODDS = 0.64

# Elo. K is the step size for one game. HOME_ELO_POINTS is the same
# 54% home edge, expressed in Elo points, and is used only so that
# home teams do not look stronger just because they play at home.
ELO_START = 1500.0
ELO_K = 8.0
ELO_SCALE = 400.0
ELO_HOME_POINTS = 28.0
# Pull one third of the way back to average before the new season.
ELO_REGRESS = 1.0 / 3.0

# Shrinkage. Small samples get pulled toward the league (or last year).
XG_PRIOR_GOALS = 12.0
XG_WINDOW = 25
SPECIAL_PRIOR_CHANCES = 40.0
PENALTY_PRIOR_GAMES = 10.0
# Pull each goalie toward a league-average saver (zero goals saved
# above expected). 800 shots is about 25 starts. A short hot streak
# cannot swing the number the way 200 shots did. This is shrinkage,
# not a weight fit to the 2025/26 scores.
GOALIE_PRIOR_SHOTS = 800.0
# Recent starts used only to name a team's usual goalie. The
# goals-saved number itself uses every start since 2024/25.
GOALIE_USAGE_GAMES = 15
# A typical start faces about 30 shots an hour. Used to turn
# per-shot goals saved into a per-60 number.
SHOTS_PER_60 = 30.0

# Walk-forward logistic regression starts at these weights and is
# allowed to move if earlier games disagree. Home, rest, and goalie
# are not in this list: those three stay at the published values.
PRIOR_WEIGHT = {
    "elo": 1.0,
    "xg": 2.0,
    "pp": 1.5,
    "pk": 1.2,
    "pen": 0.04,
}
# How hard the fit is pulled back toward PRIOR_WEIGHT.
# Larger means "trust the starting weight more".
PRIOR_PULL = {
    "elo": 20.0,
    "xg": 15.0,
    "pp": 20.0,
    "pk": 20.0,
    "pen": 20.0,
}

# Pretend bet only when our probability and the price differ by this much.
BET_EDGE = 0.05

TEAMS = [
    "ANA", "BOS", "BUF", "CAR", "CBJ", "CGY", "CHI", "COL",
    "DAL", "DET", "EDM", "FLA", "LAK", "MIN", "MTL", "NJD",
    "NSH", "NYI", "NYR", "OTT", "PHI", "PIT", "SEA", "SJS",
    "STL", "TBL", "TOR", "UTA", "VAN", "VGK", "WPG", "WSH",
]

# Polymarket short codes that are not the NHL abbreviation.
POLYMARKET_ABBREV = {
    "was": "WSH",
    "wsh": "WSH",
    "tb": "TBL",
    "la": "LAK",
    "lak": "LAK",
    "nj": "NJD",
    "sj": "SJS",
    "veg": "VGK",
    "las": "VGK",
    "cal": "CGY",
    "nas": "NSH",
    "mon": "MTL",
    "uta": "UTA",
    "utah": "UTA",
}
