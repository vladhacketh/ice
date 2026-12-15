"""New paper rules for a live watcher. Thresholds stay fixed.

2025/26 picks the rules. 2026/27 is scored once and does not move a
threshold. In-game action is the ESPN clock plus a draw from the goal
delays on the ice-paper log. A fill is a later taker print at the ask.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import argparse
import json
import math
import random
import subprocess
import time
import urllib.parse
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import cache
import download
import evaluate
import fetch
import kalshi
import lines
import live
import nhl
import polymarket
import timing

# Frozen before any 2026/27 profit was read. Do not retune these.
STAKE = 25.0
GAP = 0.04
STALE_MOVE = 0.02
GOALIE_MOVE = 0.01
DRIFT_FLOOR = 0.01
DRIFT_PRIOR = 80
ASK_BAND = 0.01
ASK_THROUGH = 0.06
FILL_WAIT = 120
PRE_FRESH = 15 * 60
LIVE_FRESH = 180
TOTAL_FRESH = 300
REF_FRESH = 6 * 3600
OT_EXTRA = 0.25
MIN_SELECT = 40
MIN_BAND = 20
MIN_HOLDOUT = 20
PRICE_LO = 0.05
PRICE_HI = 0.95
LOCK_COST = 0.99
CLV_AFTER = 300
WORKERS = 6
SEASONS = (20252026, 20262027)
PRIOR_SEASON = 20242025

OUT_MD = cache.REPO_ROOT / "studies" / "new-strategies.md"
OUT_JSON = cache.REPO_ROOT / "studies" / "new-strategies.json"

ZONES = {
    "ANA": "America/Los_Angeles", "BOS": "America/New_York", "BUF": "America/New_York",
    "CAR": "America/New_York", "CBJ": "America/New_York", "CGY": "America/Edmonton",
    "CHI": "America/Chicago", "COL": "America/Denver", "DAL": "America/Chicago",
    "DET": "America/Detroit", "EDM": "America/Edmonton", "FLA": "America/New_York",
    "LAK": "America/Los_Angeles", "MIN": "America/Chicago", "MTL": "America/Toronto",
    "NJD": "America/New_York", "NSH": "America/Chicago", "NYI": "America/New_York",
    "NYR": "America/New_York", "OTT": "America/Toronto", "PHI": "America/New_York",
    "PIT": "America/New_York", "SEA": "America/Los_Angeles", "SJS": "America/Los_Angeles",
    "STL": "America/Chicago", "TBL": "America/New_York", "TOR": "America/Toronto",
    "UTA": "America/Denver", "VAN": "America/Vancouver", "VGK": "America/Los_Angeles",
    "WPG": "America/Winnipeg", "WSH": "America/New_York",
}

SLUG_SHORT = {
    "WSH": ("wsh", "was"), "TBL": ("tb", "tbl"), "LAK": ("la", "lak"),
    "NJD": ("nj", "njd"), "SJS": ("sj", "sjs"), "VGK": ("vgk", "veg", "las"),
    "UTA": ("utah", "uta"),
}

RULES = (
    ("venue_gap", "Fifteen minutes before the opening faceoff, buy the Kalshi moneyline whose ask plus the published taker fee is at least 4 cents under that same side's last Polymarket trade plus that market's fee. The away trade is the away token, not one minus the home token. Pay that ask only when a later taker buy prints within a cent of it and $25 trades there inside 120 seconds."),
    ("cross_lock", "At that same minute, buy one Kalshi side at its ask and the other side on Polymarket when that ask plus the other side's own last Polymarket trade, with both published fees, is 99 cents or less. Both legs need $25 of later taker buys inside 120 seconds, and the Polymarket prints have to stay at or under the price that keeps the pair under 99 cents. A fill on only one book is not a bet."),
    ("stale_b2b", "When exactly one team played yesterday, buy the other team at the 15-minute Kalshi ask, and only when the home price has moved 2 cents or less since the 24-hour trade."),
    ("stale_travel", "Buy the home team at the 15-minute Kalshi ask when the visitor's previous rink was at least two time zones away, that game was one or two days earlier, and the home price has moved 2 cents or less since the 24-hour trade."),
    ("stale_goalie", "Fifteen minutes before faceoff, if exactly one announced starter is not that team's usual starter from earlier games, buy the opponent, and only when the home price has moved 1 cent or less since three hours out."),
    ("open_drift", "Twenty-four hours out, buy the side the close has been drifting toward. The drift is the mean move from the 24-hour trade to the last trade before faceoff on games that had already ended, and only after 80 such games. Bet only when that mean is at least 1 cent and its 90 percent band does not touch zero."),
    ("empty_net", "In the last five minutes, when a team trails by one or two and pulls the goalie, buy the Kalshi over (6.5 when that market is listed, otherwise 5.5) if the empty-net rates add at least 4 cents to the over and the ask is within 2 cents of the pre-pull trade. Act at the ESPN clock plus a draw from the goal-delay distribution."),
    ("intermission", "At the end of the first or second period, plus that same detection delay, buy the Kalshi moneyline when the live win model is at least 4 cents above the ask. Skip the horn when a goal was scored in the last 90 seconds of the period."),
    ("period_revert", "At that same horn, when the period that just ended had no goals or at least four, buy the total side the memoryless Poisson price beats by 4 cents. The mean is the pregame total price, not a number fit to the scores."),
    ("power_play", "When a power play starts, plus the detection delay, buy that team's Kalshi moneyline if the two-minute power-play rates add at least 4 cents and the ask is within 2 cents of the pre-whistle trade. Skip it when a goal was scored in the previous two minutes."),
)

SEEDS = {rule_id: 9101 + index for index, (rule_id, _text) in enumerate(RULES)}

# Round 2. Fixed before the 2026/27 column is read. The 4 cent gap, the 2 cent
# stale move, the $25 fill, and the 120 second window are the same numbers as round 1.
ROUND2 = (
    ("intermission_total", "At the end of the first or second period, plus the detection delay, buy the Kalshi total (6.5 when that market is listed, otherwise 5.5) when the 2024/25 shot model is at least 4 cents above the ask. Remaining goals are that season's per-minute rates, split so the pregame price matches the live win model, times the minutes left. Skip the horn when a goal was scored in the last 90 seconds."),
    ("intermission_p2", "At the end of the second period only, plus the detection delay, buy the Kalshi moneyline when the live win model is at least 4 cents above the ask. Skip the horn when a goal was scored in the last 90 seconds."),
    ("intermission_trail", "At the end of the first or second period, plus the detection delay, buy the trailing team when the live win model is at least 4 cents above that team's ask. A tied game is not a bet. Skip the horn when a goal was scored in the last 90 seconds."),
    ("fade_first", "On the first regulation goal, wait until two minutes after detection and buy the other team if the scoring team's price is up at least 4 cents from the trade before the goal. The fill window runs until five minutes after detection."),
    ("late_trail", "In the last five minutes, when the score is one goal and neither goalie is pulled, buy the trailing team if the live win model is at least 4 cents above the ask. The action time is the detection delay after the first moment the sheet shows that state. A moment with no manpower code is skipped."),
    ("pm_thin", "Fifteen minutes before faceoff, when a Kalshi side has no fresh quote or its bid-ask is wider than 6 cents, buy that same side on Polymarket if its last trade, plus the Polymarket fee, is at least 4 cents under the Kalshi trade plus the Kalshi fee. The Polymarket fill is later buy prints within a cent of that last trade, not above it. Polymarket has no posted ask in this history."),
    ("b2b_goalie", "When exactly one team played yesterday, buy the rested team at the 15-minute Kalshi ask, and only when the home price has moved 2 cents or less since the 24-hour trade and the rested team's announced starter is its usual starter."),
)
ROUND2_SEEDS = {rule_id: 9201 + index for index, (rule_id, _text) in enumerate(ROUND2)}

# Round 3. Fixed before this 2026/27 column is read. Same 4 cent, 2 cent, $25, and 120 second numbers.
ROUND3 = (
    ("road_b2b", "When the visitor played yesterday and the home team did not, buy the home team at the 15-minute Kalshi ask, and only when the home price has moved 2 cents or less since the 24-hour trade."),
    ("home_return", "Buy the home team at the 15-minute Kalshi ask when its previous rink was at least two time zones away, that game was one or two days earlier, and the home price has moved 2 cents or less since the 24-hour trade."),
    ("travel_one_zone", "Buy the home team at the 15-minute Kalshi ask when the visitor's previous rink was at least one time zone away and less than two, that game was one or two days earlier, and the home price has moved 2 cents or less since the 24-hour trade."),
    ("penalty_kill", "When a penalty starts, plus the detection delay, buy the killing team if the penalty-kill model is at least 4 cents above that team's ask and the ask is within 2 cents of the pre-whistle trade. Skip it when a goal was scored in the previous two minutes."),
    ("five_on_three", "When the manpower becomes five skaters against three, plus the detection delay, buy the five-skater team if the power-play rates add at least 4 cents and the ask is within 2 cents of the pre-whistle trade. Skip it when a goal was scored in the previous two minutes."),
    ("pp_horn", "At the end of the first or second period, plus the detection delay, buy the team that is on the power play if the even-strength live win model is at least 4 cents above its ask. Skip the horn when a goal was scored in the last 90 seconds."),
    ("intermission_poly", "At the end of the first or second period, plus the detection delay, buy the Polymarket moneyline when the live win model is at least 4 cents above that side's last trade. Skip the horn when a goal was scored in the last 90 seconds. The fill is later buy prints within a cent of that trade, not above it. Polymarket has no posted ask in this history."),
)
ROUND3_SEEDS = {rule_id: 9301 + index for index, (rule_id, _text) in enumerate(ROUND3)}

# Round 4. Fixed before this 2026/27 column is read. Same 4 cent, 2 cent, $25, and 120 second numbers.
ROUND4 = (
    ("eastbound", "Buy the home team at the 15-minute Kalshi ask when the visitor flew east across at least two time zones, that game was one or two days earlier, and the home price has moved 2 cents or less since the 24-hour trade."),
    ("schedule_density", "Buy the home team at the 15-minute Kalshi ask when the visitor played at least three games in the previous four days, the home team played at most one, and the home price has moved 2 cents or less since the 24-hour trade."),
    ("home_dog", "Buy the home team at the 15-minute Kalshi ask when that ask is between 20 and 40 cents and the home price has moved 2 cents or less since the 24-hour trade."),
    ("road_favorite", "Buy the visitor at the 15-minute Kalshi ask when that ask is between 55 and 70 cents and the home price has moved 2 cents or less since the 24-hour trade."),
    ("tied_p2", "At the end of the second period, when the score is tied, plus the detection delay, buy the Kalshi moneyline when the live win model is at least 4 cents above the ask. Skip the horn when a goal was scored in the last 90 seconds."),
)
ROUND4_SEEDS = {rule_id: 9601 + index for index, (rule_id, _text) in enumerate(ROUND4)}

# Round 5. Fixed before this 2026/27 column is read. Bands were chosen so the quote, not the profit, is common.
ROUND5 = (
    ("home_favorite", "Buy the home team at the 15-minute Kalshi ask when that ask is between 50 and 70 cents and the home price has moved 2 cents or less since the 24-hour trade."),
    ("rested_home", "Buy the home team at the 15-minute Kalshi ask when neither team played yesterday and the home price has moved 2 cents or less since the 24-hour trade."),
    ("usual_starters", "Buy the home team at the 15-minute Kalshi ask when both announced starters are their usual starters and the home price has moved 2 cents or less since the 24-hour trade."),
    ("pregame_over", "Fifteen minutes before faceoff, buy the Kalshi over (6.5 when that market is listed, otherwise 5.5) when that ask is between 40 and 60 cents."),
    ("p2_ten", "Ten minutes into the second period, plus the detection delay, buy the Kalshi moneyline when the live win model is at least 4 cents above the ask. Skip it when a goal was scored in the previous two minutes."),
)
ROUND5_SEEDS = {rule_id: 9701 + index for index, (rule_id, _text) in enumerate(ROUND5)}
FAVORITE_LO = 0.50
FAVORITE_HI = 0.70
OVER_LO = 0.40
OVER_HI = 0.60

# Round 6. Fixed before this 2026/27 column is read. Bands sit outside the rules already scored.
ROUND6 = (
    ("away_dog", "Buy the visitor at the 15-minute Kalshi ask when that ask is between 30 and 50 cents and the home price has moved 2 cents or less since the 24-hour trade."),
    ("home_pickem", "Buy the home team at the 15-minute Kalshi ask when that ask is above 40 cents and below 50 cents and the home price has moved 2 cents or less since the 24-hour trade."),
    ("pregame_under", "Fifteen minutes before faceoff, buy the Kalshi under (the no side of 6.5 when that market is listed, otherwise 5.5) when that no-side ask is between 40 and 60 cents."),
    ("home_dip", "Buy the home team at the 15-minute Kalshi ask when the home price is at least 3 cents lower than the 24-hour trade."),
    ("saturday_home", "On Saturday, buy the home team at the 15-minute Kalshi ask."),
)
ROUND6_SEEDS = {rule_id: 9801 + index for index, (rule_id, _text) in enumerate(ROUND6)}
DOG_LO = 0.30
DOG_HI = 0.50
DIP = 0.03

# Round 7. Fixed before this 2026/27 column is read. None of these texts is in an earlier round.
ROUND7 = (
    ("thursday_home", "On Thursday, buy the home team at the 15-minute Kalshi ask."),
    ("saturday_away", "On Saturday, buy the visitor at the 15-minute Kalshi ask."),
    ("fade_rise", "Buy the visitor at the 15-minute Kalshi ask when the home price is at least 3 cents higher than the 24-hour trade."),
    ("scoring_under", "At the end of the first or second period, when that period had at least two goals, plus the detection delay, buy the Kalshi under (6.5 when that market is listed, otherwise 5.5). Skip the horn when a goal was scored in the last 90 seconds."),
    ("p3_ten", "Ten minutes into the third period, plus the detection delay, buy the Kalshi moneyline when the live win model is at least 4 cents above the ask. Skip it when a goal was scored in the previous two minutes."),
)
ROUND7_SEEDS = {rule_id: 9901 + index for index, (rule_id, _text) in enumerate(ROUND7)}

# Round 8. Fixed before this 2026/27 column is read. None of these texts is in an earlier round.
ROUND8 = (
    ("october_home", "In October, buy the home team at the 15-minute Kalshi ask."),
    ("tuesday_away", "On Tuesday, buy the visitor at the 15-minute Kalshi ask."),
    ("p1_home", "At the end of the first period, plus the detection delay, buy the home team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds."),
    ("lead2", "At the end of the second period, when one team leads by two or more goals, plus the detection delay, buy that team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds."),
    ("p1_trailer", "At the end of the first period, when one team leads by exactly one goal, plus the detection delay, buy the trailing team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds."),
)
ROUND8_SEEDS = {rule_id: 10001 + index for index, (rule_id, _text) in enumerate(ROUND8)}

# Round 9. Fixed before this 2026/27 column is read. None of these texts is in an earlier round.
# Divisions are the 2025/26 alignment. Utah is in the Central. The same clubs play in 2026/27.
DIVISION = {
    "BOS": "Atlantic", "BUF": "Atlantic", "DET": "Atlantic", "FLA": "Atlantic",
    "MTL": "Atlantic", "OTT": "Atlantic", "TBL": "Atlantic", "TOR": "Atlantic",
    "CAR": "Metropolitan", "CBJ": "Metropolitan", "NJD": "Metropolitan", "NYI": "Metropolitan",
    "NYR": "Metropolitan", "PHI": "Metropolitan", "PIT": "Metropolitan", "WSH": "Metropolitan",
    "CHI": "Central", "COL": "Central", "DAL": "Central", "MIN": "Central",
    "NSH": "Central", "STL": "Central", "UTA": "Central", "WPG": "Central",
    "ANA": "Pacific", "CGY": "Pacific", "EDM": "Pacific", "LAK": "Pacific",
    "SEA": "Pacific", "SJS": "Pacific", "VAN": "Pacific", "VGK": "Pacific",
}
ROUND9 = (
    ("tuesday_home", "On Tuesday, buy the home team at the 15-minute Kalshi ask."),
    ("division_home", "Buy the home team at the 15-minute Kalshi ask when the home team and the visitor play in the same division."),
    ("home_rest3", "Buy the home team at the 15-minute Kalshi ask when the home team last played at least three days earlier."),
    ("p1_leader", "At the end of the first period, when one team leads by exactly one goal, plus the detection delay, buy that team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds."),
    ("tied_reg", "At the end of the third period, when the score is tied, plus the detection delay, buy the home team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds."),
)
ROUND9_SEEDS = {rule_id: 10101 + index for index, (rule_id, _text) in enumerate(ROUND9)}

# Round 10. Fixed before this 2026/27 column is read. None of these texts is in an earlier round.
ROUND10 = (
    ("thursday_away", "On Thursday, buy the visitor at the 15-minute Kalshi ask."),
    ("november_home", "In November, buy the home team at the 15-minute Kalshi ask."),
    ("away_rest3", "Buy the visitor at the 15-minute Kalshi ask when the visitor last played at least three days earlier."),
    ("p2_one", "At the end of the second period, when one team leads by exactly one goal, plus the detection delay, buy that team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds."),
    ("p1_tied", "At the end of the first period, when the score is tied, plus the detection delay, buy the home team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds."),
)
ROUND10_SEEDS = {rule_id: 10201 + index for index, (rule_id, _text) in enumerate(ROUND10)}

# Round 11. Fixed before this 2026/27 column is read. None of these texts is in an earlier round.
ROUND11 = (
    ("wednesday_home", "On Wednesday, buy the home team at the 15-minute Kalshi ask."),
    ("sunday_away", "On Sunday, buy the visitor at the 15-minute Kalshi ask."),
    ("december_home", "In December, buy the home team at the 15-minute Kalshi ask."),
    ("inter_home", "Buy the home team at the 15-minute Kalshi ask when the home team and the visitor play in different conferences."),
    ("p2_trailer", "At the end of the second period, when one team leads by exactly one goal, plus the detection delay, buy the trailing team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds."),
)
ROUND11_SEEDS = {rule_id: 10301 + index for index, (rule_id, _text) in enumerate(ROUND11)}

# Round 12. Fixed before this 2026/27 column is read. None of these texts is in an earlier round.
ROUND12 = (
    ("monday_home", "On Monday, buy the home team at the 15-minute Kalshi ask."),
    ("sunday_home", "On Sunday, buy the home team at the 15-minute Kalshi ask."),
    ("conf_home", "Buy the home team at the 15-minute Kalshi ask when the home team and the visitor play in the same conference and in different divisions."),
    ("away_two", "Buy the visitor at the 15-minute Kalshi ask when the visitor last played exactly two days earlier."),
    ("p2_tied", "At the end of the second period, when the score is tied, plus the detection delay, buy the home team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds."),
)
ROUND12_SEEDS = {rule_id: 10401 + index for index, (rule_id, _text) in enumerate(ROUND12)}

# Round 13. Fixed before this 2026/27 column is read. None of these texts is in an earlier round.
ROUND13 = (
    ("monday_away", "On Monday, buy the visitor at the 15-minute Kalshi ask."),
    ("wednesday_away", "On Wednesday, buy the visitor at the 15-minute Kalshi ask."),
    ("friday_away", "On Friday, buy the visitor at the 15-minute Kalshi ask."),
    ("home_two", "Buy the home team at the 15-minute Kalshi ask when the home team last played exactly two days earlier."),
    ("november_away", "In November, buy the visitor at the 15-minute Kalshi ask."),
)
ROUND13_SEEDS = {rule_id: 10501 + index for index, (rule_id, _text) in enumerate(ROUND13)}

# Round 14. Fixed before this 2026/27 column is read. None of these texts is in an earlier round.
ROUND14 = (
    ("friday_home", "On Friday, buy the home team at the 15-minute Kalshi ask."),
    ("october_away", "In October, buy the visitor at the 15-minute Kalshi ask."),
    ("december_away", "In December, buy the visitor at the 15-minute Kalshi ask."),
    ("division_away", "Buy the visitor at the 15-minute Kalshi ask when the home team and the visitor play in the same division."),
    ("p2_ten_home", "At 10:00 of the second period, plus the detection delay, buy the home team at the Kalshi ask. Skip it when a goal was scored in the previous two minutes."),
)
ROUND14_SEEDS = {rule_id: 10601 + index for index, (rule_id, _text) in enumerate(ROUND14)}

# Round 15. Fixed before this 2026/27 column is read. None of these texts is in an earlier round.
ROUND15 = (
    ("atlantic_home", "Buy the home team at the 15-minute Kalshi ask when the home team plays in the Atlantic."),
    ("inter_away", "Buy the visitor at the 15-minute Kalshi ask when the home team and the visitor play in different conferences."),
    ("p1_ten_home", "At 10:00 of the first period, plus the detection delay, buy the home team at the Kalshi ask. Skip it when a goal was scored in the previous two minutes."),
    ("p3_ten_home", "At 10:00 of the third period, plus the detection delay, buy the home team at the Kalshi ask. Skip it when a goal was scored in the previous two minutes."),
    ("p1_away", "At the end of the first period, plus the detection delay, buy the visitor at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds."),
)
ROUND15_SEEDS = {rule_id: 10701 + index for index, (rule_id, _text) in enumerate(ROUND15)}

# Round 16. Fixed before this 2026/27 column is read. None of these texts is in an earlier round.
ROUND16 = (
    ("metro_home", "Buy the home team at the 15-minute Kalshi ask when the home team plays in the Metropolitan."),
    ("pacific_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor plays in the Pacific."),
    ("conf_away", "Buy the visitor at the 15-minute Kalshi ask when the home team and the visitor play in the same conference and in different divisions."),
    ("p2_away", "At the end of the second period, plus the detection delay, buy the visitor at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds."),
    ("lead2_trailer", "At the end of the second period, when one team leads by two or more goals, plus the detection delay, buy the trailing team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds."),
)
ROUND16_SEEDS = {rule_id: 10801 + index for index, (rule_id, _text) in enumerate(ROUND16)}

# Round 17. Fixed before this 2026/27 column is read. None of these texts is in an earlier round.
ROUND17 = (
    ("central_home", "Buy the home team at the 15-minute Kalshi ask when the home team plays in the Central."),
    ("pacific_home", "Buy the home team at the 15-minute Kalshi ask when the home team plays in the Pacific."),
    ("atlantic_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor plays in the Atlantic."),
    ("central_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor plays in the Central."),
    ("metro_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor plays in the Metropolitan."),
)
ROUND17_SEEDS = {rule_id: 10901 + index for index, (rule_id, _text) in enumerate(ROUND17)}

# Round 18. Fixed before this 2026/27 column is read. None of these texts is in an earlier round.
ROUND18 = (
    ("any_home", "Buy the home team at the 15-minute Kalshi ask."),
    ("p2_home", "At the end of the second period, plus the detection delay, buy the home team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds."),
    ("p1_lead2", "At the end of the first period, when one team leads by two or more goals, plus the detection delay, buy that team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds."),
    ("p3_away", "At the end of the third period, plus the detection delay, buy the visitor at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds."),
    ("p1_ten_away", "At 10:00 of the first period, plus the detection delay, buy the visitor at the Kalshi ask. Skip it when a goal was scored in the previous two minutes."),
)
ROUND18_SEEDS = {rule_id: 11001 + index for index, (rule_id, _text) in enumerate(ROUND18)}

# Round 19. Fixed before this 2026/27 column is read. None of these texts is in an earlier round.
ROUND19 = (
    ("late_away", "Buy the visitor at the 15-minute Kalshi ask when the scheduled faceoff is at or after 02:00 UTC and before 17:00 UTC."),
    ("late_home", "Buy the home team at the 15-minute Kalshi ask when the scheduled faceoff is at or after 02:00 UTC and before 17:00 UTC."),
    ("early_home", "Buy the home team at the 15-minute Kalshi ask when the scheduled faceoff is at or after 17:00 UTC and before 23:00 UTC."),
    ("early_away", "Buy the visitor at the 15-minute Kalshi ask when the scheduled faceoff is at or after 17:00 UTC and before 23:00 UTC."),
    ("p2_ten_away", "At 10:00 of the second period, plus the detection delay, buy the visitor at the Kalshi ask. Skip it when a goal was scored in the previous two minutes."),
)
ROUND19_SEEDS = {rule_id: 11101 + index for index, (rule_id, _text) in enumerate(ROUND19)}

# Round 20. Fixed before this 2026/27 column is read. None of these texts is in an earlier round.
ROUND20 = (
    ("slate_home", "Buy the home team at the 15-minute Kalshi ask when the scheduled faceoff is at or after 00:00 UTC and before 02:00 UTC."),
    ("slate_away", "Buy the visitor at the 15-minute Kalshi ask when the scheduled faceoff is at or after 00:00 UTC and before 02:00 UTC."),
    ("p1_tied_away", "At the end of the first period, when the score is tied, plus the detection delay, buy the visitor at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds."),
    ("p2_tied_away", "At the end of the second period, when the score is tied, plus the detection delay, buy the visitor at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds."),
    ("p3_ten_away", "At 10:00 of the third period, plus the detection delay, buy the visitor at the Kalshi ask. Skip it when a goal was scored in the previous two minutes."),
)
ROUND20_SEEDS = {rule_id: 11201 + index for index, (rule_id, _text) in enumerate(ROUND20)}

# Round 21. Fixed before this 2026/27 column is read. None of these texts is in an earlier round.
ROUND21 = (
    ("any_away", "Buy the visitor at the 15-minute Kalshi ask."),
    ("usual_away", "Buy the visitor at the 15-minute Kalshi ask when both announced starters are their usual starters."),
    ("p1_trailer2", "At the end of the first period, when one team leads by two or more goals, plus the detection delay, buy the trailing team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds."),
    ("p3_tied_away", "At the end of the third period, when the score is tied, plus the detection delay, buy the visitor at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds."),
    ("zero_over", "At the end of the first period, when neither team has scored, plus the detection delay, buy the Kalshi over (6.5 when that market is listed, otherwise 5.5). Skip the horn when a goal was scored in the last 90 seconds."),
)
ROUND21_SEEDS = {rule_id: 11301 + index for index, (rule_id, _text) in enumerate(ROUND21)}

# Round 22. Fixed before this 2026/27 column is read. Same fill, fee, delay, and price checks.
ROUND22 = (
    ("gd_home", "Buy the home team at the 15-minute Kalshi ask when the home team's goal differential from games already played this season is higher than the visitor's."),
    ("gd_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor's goal differential from games already played this season is higher than the home team's."),
    ("open_over", "Fifteen minutes before faceoff, buy the Kalshi over (6.5 when that market is listed, otherwise 5.5)."),
    ("p2_over", "At the end of the second period, plus the detection delay, buy the Kalshi over (6.5 when that market is listed, otherwise 5.5). Skip the horn when a goal was scored in the last 90 seconds."),
    ("won_home", "Buy the home team at the 15-minute Kalshi ask when the home team won its previous game this season."),
)
ROUND22_SEEDS = {rule_id: 11401 + index for index, (rule_id, _text) in enumerate(ROUND22)}

# Round 23. Fixed before this 2026/27 column is read. Same fill, fee, delay, and price checks.
ROUND23 = (
    ("won_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor won its previous game this season."),
    ("lost_home", "Buy the home team at the 15-minute Kalshi ask when the home team lost its previous game this season."),
    ("won_two_home", "Buy the home team at the 15-minute Kalshi ask when the home team won its previous two games this season."),
    ("open_under", "Fifteen minutes before faceoff, buy the Kalshi under (the no side of 6.5 when that market is listed, otherwise 5.5)."),
    ("p1_one_under", "At the end of the first period, when exactly one goal has been scored, plus the detection delay, buy the Kalshi under (6.5 when that market is listed, otherwise 5.5). Skip the horn when a goal was scored in the last 90 seconds."),
)
ROUND23_SEEDS = {rule_id: 11501 + index for index, (rule_id, _text) in enumerate(ROUND23)}

# Round 24. Fixed before this 2026/27 column is read. Same fill, fee, delay, and price checks.
ROUND24 = (
    ("return_home", "Buy the home team at the 15-minute Kalshi ask when the home team's previous game this season was on the road."),
    ("homestand_home", "Buy the home team at the 15-minute Kalshi ask when the home team's previous game this season was at home."),
    ("revenge_home", "Buy the home team at the 15-minute Kalshi ask when the home team lost its previous meeting with this visitor this season."),
    ("revenge_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor lost its previous meeting with this home team this season."),
    ("cold_home", "Buy the home team at the 15-minute Kalshi ask when the visitor lost its previous game this season."),
)
ROUND24_SEEDS = {rule_id: 11601 + index for index, (rule_id, _text) in enumerate(ROUND24)}

# Round 25. Fixed before this 2026/27 column is read. Same fill, fee, delay, and price checks.
ROUND25 = (
    ("chase_home", "Buy the home team at the 15-minute Kalshi ask when the visitor's previous game this season was on the road."),
    ("fresh_home", "Buy the home team at the 15-minute Kalshi ask when the visitor's previous game this season was at home."),
    ("won_two_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor won its previous two games this season."),
    ("lost_two_home", "Buy the home team at the 15-minute Kalshi ask when the home team lost its previous two games this season."),
    ("plus_home", "Buy the home team at the 15-minute Kalshi ask when the home team's goal differential from games already played this season is above zero."),
)
ROUND25_SEEDS = {rule_id: 11701 + index for index, (rule_id, _text) in enumerate(ROUND25)}

# Round 26. Fixed before this 2026/27 column is read. Same fill, fee, delay, and price checks.
ROUND26 = (
    ("road_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor's previous game this season was on the road."),
    ("lost_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor lost its previous game this season."),
    ("lost_two_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor lost its previous two games this season."),
    ("plus_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor's goal differential from games already played this season is above zero."),
    ("minus_home", "Buy the home team at the 15-minute Kalshi ask when the home team's goal differential from games already played this season is below zero."),
)
ROUND26_SEEDS = {rule_id: 11801 + index for index, (rule_id, _text) in enumerate(ROUND26)}

# Round 27. Fixed before this 2026/27 column is read. Same fill, fee, delay, and price checks.
ROUND27 = (
    ("depart_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor's previous game this season was at home."),
    ("return_away", "Buy the visitor at the 15-minute Kalshi ask when the home team's previous game this season was on the road."),
    ("stand_away", "Buy the visitor at the 15-minute Kalshi ask when the home team's previous game this season was at home."),
    ("minus_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor's goal differential from games already played this season is below zero."),
    ("won_meet_home", "Buy the home team at the 15-minute Kalshi ask when the home team won its previous meeting with this visitor this season."),
)
ROUND27_SEEDS = {rule_id: 11901 + index for index, (rule_id, _text) in enumerate(ROUND27)}

# Round 28. Fixed before this 2026/27 column is read. Same fill, fee, delay, and price checks.
ROUND28 = (
    ("won_meet_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor won its previous meeting with this home team this season."),
    ("hot_home", "Buy the home team at the 15-minute Kalshi ask when the visitor won its previous two games this season."),
    ("cold_stand_away", "Buy the visitor at the 15-minute Kalshi ask when the home team lost its previous two games this season."),
    ("split_home", "Buy the home team at the 15-minute Kalshi ask when the home team's goal differential from games already played this season is above zero and the visitor's is below zero."),
    ("both_won_away", "Buy the visitor at the 15-minute Kalshi ask when both teams won their previous game this season."),
)
ROUND28_SEEDS = {rule_id: 12001 + index for index, (rule_id, _text) in enumerate(ROUND28)}

# Round 29. Fixed before this 2026/27 column is read. Same fill, fee, delay, and price checks.
ROUND29 = (
    ("both_lost_home", "Buy the home team at the 15-minute Kalshi ask when both teams lost their previous game this season."),
    ("streak_away", "Buy the visitor at the 15-minute Kalshi ask when the home team won its previous two games this season."),
    ("cold_visit_home", "Buy the home team at the 15-minute Kalshi ask when the visitor lost its previous two games this season."),
    ("plus_visit_home", "Buy the home team at the 15-minute Kalshi ask when the visitor's goal differential from games already played this season is above zero."),
    ("minus_home_away", "Buy the visitor at the 15-minute Kalshi ask when the home team's goal differential from games already played this season is below zero."),
)
ROUND29_SEEDS = {rule_id: 12101 + index for index, (rule_id, _text) in enumerate(ROUND29)}

# Round 30. Fixed before this 2026/27 column is read. Same fill, fee, delay, and price checks.
ROUND30 = (
    ("both_lost_away", "Buy the visitor at the 15-minute Kalshi ask when both teams lost their previous game this season."),
    ("both_won_home", "Buy the home team at the 15-minute Kalshi ask when both teams won their previous game this season."),
    ("plus_home_away", "Buy the visitor at the 15-minute Kalshi ask when the home team's goal differential from games already played this season is above zero."),
    ("minus_visit_home", "Buy the home team at the 15-minute Kalshi ask when the visitor's goal differential from games already played this season is below zero."),
    ("won_three_home", "Buy the home team at the 15-minute Kalshi ask when the home team won its previous three games this season."),
)
ROUND30_SEEDS = {rule_id: 12201 + index for index, (rule_id, _text) in enumerate(ROUND30)}

# Round 31. Fixed before this 2026/27 column is read. Same fill, fee, delay, and price checks.
ROUND31 = (
    ("won_three_away", "Buy the visitor at the 15-minute Kalshi ask when the home team won its previous three games this season."),
    ("lost_three_home", "Buy the home team at the 15-minute Kalshi ask when the home team lost its previous three games this season."),
    ("blowout_home", "Buy the home team at the 15-minute Kalshi ask when the home team won its previous game this season by two or more goals."),
    ("one_goal_home", "Buy the home team at the 15-minute Kalshi ask when the home team won its previous game this season by one goal."),
    ("blowout_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor won its previous game this season by two or more goals."),
)
ROUND31_SEEDS = {rule_id: 12301 + index for index, (rule_id, _text) in enumerate(ROUND31)}

# Round 32. Fixed before this 2026/27 column is read. Same fill, fee, delay, and price checks.
ROUND32 = (
    ("one_goal_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor won its previous game this season by one goal."),
    ("lost_three_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor lost its previous three games this season."),
    ("own_three_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor won its previous three games this season."),
    ("drop_home", "Buy the home team at the 15-minute Kalshi ask when the home team lost its previous game this season by two or more goals."),
    ("drop_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor lost its previous game this season by two or more goals."),
)
ROUND32_SEEDS = {rule_id: 12401 + index for index, (rule_id, _text) in enumerate(ROUND32)}

# Round 33. Fixed before this 2026/27 column is read. Same fill, fee, delay, and price checks.
ROUND33 = (
    ("rest_home", "Buy the home team at the 15-minute Kalshi ask when the home team has had more days off since its previous game this season than the visitor has."),
    ("rest_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor has had more days off since its previous game this season than the home team has."),
    ("short_rest_away", "Buy the visitor at the 15-minute Kalshi ask when the home team has had more days off since its previous game this season than the visitor has."),
    ("one_loss_home", "Buy the home team at the 15-minute Kalshi ask when the home team lost its previous game this season by one goal."),
    ("one_loss_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor lost its previous game this season by one goal."),
)
ROUND33_SEEDS = {rule_id: 12501 + index for index, (rule_id, _text) in enumerate(ROUND33)}

# Round 34. Fixed before this 2026/27 column is read. Same fill, fee, delay, and price checks.
ROUND34 = (
    ("even_rest_home", "Buy the home team at the 15-minute Kalshi ask when both clubs have had the same number of days off since their previous game this season, and that number is at least two."),
    ("even_rest_away", "Buy the visitor at the 15-minute Kalshi ask when both clubs have had the same number of days off since their previous game this season, and that number is at least two."),
    ("short_rest_home", "Buy the home team at the 15-minute Kalshi ask when the visitor has had more days off since its previous game this season than the home team has."),
    ("four_home", "Buy the home team at the 15-minute Kalshi ask when the home team scored at least four goals in its previous game this season."),
    ("four_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor scored at least four goals in its previous game this season."),
)
ROUND34_SEEDS = {rule_id: 12601 + index for index, (rule_id, _text) in enumerate(ROUND34)}

# Round 35. Fixed before this 2026/27 column is read. Same fill, fee, delay, and price checks.
ROUND35 = (
    ("fade_four_home", "Buy the visitor at the 15-minute Kalshi ask when the home team scored at least four goals in its previous game this season."),
    ("take_four_away", "Buy the home team at the 15-minute Kalshi ask when the visitor scored at least four goals in its previous game this season."),
    ("leak_home", "Buy the home team at the 15-minute Kalshi ask when the home team allowed at least four goals in its previous game this season."),
    ("leak_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor allowed at least four goals in its previous game this season."),
    ("fade_leak_home", "Buy the visitor at the 15-minute Kalshi ask when the home team allowed at least four goals in its previous game this season."),
)
ROUND35_SEEDS = {rule_id: 12701 + index for index, (rule_id, _text) in enumerate(ROUND35)}

# Round 36. Fixed before this 2026/27 column is read. Same fill, fee, delay, and price checks.
ROUND36 = (
    ("high_home", "Buy the home team at the 15-minute Kalshi ask when the home team's previous game this season had at least seven combined goals."),
    ("high_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor's previous game this season had at least seven combined goals."),
    ("low_home", "Buy the home team at the 15-minute Kalshi ask when the home team's previous game this season had at most four combined goals."),
    ("low_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor's previous game this season had at most four combined goals."),
    ("fade_high_home", "Buy the visitor at the 15-minute Kalshi ask when the home team's previous game this season had at least seven combined goals."),
)
ROUND36_SEEDS = {rule_id: 12801 + index for index, (rule_id, _text) in enumerate(ROUND36)}

# Round 37. Fixed before this 2026/27 column is read. Same fill, fee, delay, and price checks.
ROUND37 = (
    ("mid_home", "Buy the home team at the 15-minute Kalshi ask when the home team's previous game this season had five or six combined goals."),
    ("mid_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor's previous game this season had five or six combined goals."),
    ("fade_mid_home", "Buy the visitor at the 15-minute Kalshi ask when the home team's previous game this season had five or six combined goals."),
    ("fade_low_home", "Buy the visitor at the 15-minute Kalshi ask when the home team's previous game this season had at most four combined goals."),
    ("take_high_away", "Buy the home team at the 15-minute Kalshi ask when the visitor's previous game this season had at least seven combined goals."),
)
ROUND37_SEEDS = {rule_id: 12901 + index for index, (rule_id, _text) in enumerate(ROUND37)}

# Round 38. Fixed before this 2026/27 column is read. Same fill, fee, delay, and price checks.
ROUND38 = (
    ("fade_won_two_home", "Buy the visitor at the 15-minute Kalshi ask when the home team won its previous game this season by two or more goals."),
    ("fade_won_one_home", "Buy the visitor at the 15-minute Kalshi ask when the home team won its previous game this season by one goal."),
    ("take_won_two_away", "Buy the home team at the 15-minute Kalshi ask when the visitor won its previous game this season by two or more goals."),
    ("fade_lost_two_home", "Buy the visitor at the 15-minute Kalshi ask when the home team lost its previous game this season by two or more goals."),
    ("fade_lost_one_home", "Buy the visitor at the 15-minute Kalshi ask when the home team lost its previous game this season by one goal."),
)
ROUND38_SEEDS = {rule_id: 13001 + index for index, (rule_id, _text) in enumerate(ROUND38)}

# Round 39. Fixed before this 2026/27 column is read. Same fill, fee, delay, and price checks.
ROUND39 = (
    ("first_for", "At the first goal of the game, plus the detection delay, buy the team that scored. The goal is a regulation goal."),
    ("first_against", "At the first goal of the game, plus the detection delay, buy the team that was scored on. The goal is a regulation goal."),
    ("tie_home", "When a regulation goal ties the score, plus the detection delay, buy the home team. The opening goal is not a tie."),
    ("tie_away", "When a regulation goal ties the score, plus the detection delay, buy the visitor. The opening goal is not a tie."),
    ("pp_plain", "When a power play starts, plus the detection delay, buy the team on the power play. There is no model gap and no band around the pre-whistle trade. Skip it when a goal was scored in the previous two minutes."),
)
ROUND39_SEEDS = {rule_id: 13101 + index for index, (rule_id, _text) in enumerate(ROUND39)}

# Round 40. Fixed before this 2026/27 column is read. Same fill, fee, delay, and price checks.
BUSY_SLATE = 8
ROUND40 = (
    ("busy_home", "Buy the home team at the 15-minute Kalshi ask when at least eight regular-season games are scheduled that day."),
    ("busy_away", "Buy the visitor at the 15-minute Kalshi ask when at least eight regular-season games are scheduled that day."),
    ("quiet_home", "Buy the home team at the 15-minute Kalshi ask when at most seven regular-season games are scheduled that day."),
    ("quiet_away", "Buy the visitor at the 15-minute Kalshi ask when at most seven regular-season games are scheduled that day."),
    ("national_home", "Buy the home team at the 15-minute Kalshi ask when a United States national broadcast is listed for the game."),
)
ROUND40_SEEDS = {rule_id: 13201 + index for index, (rule_id, _text) in enumerate(ROUND40)}

# Round 41. Fixed before this 2026/27 column is read. Same fill, fee, delay, and price checks.
CANADIAN = frozenset({"CGY", "EDM", "MTL", "OTT", "TOR", "VAN", "WPG"})
ROUND41 = (
    ("first_meet_home", "Buy the home team at the 15-minute Kalshi ask when these clubs have not played a regular-season game against each other yet this season."),
    ("first_meet_away", "Buy the visitor at the 15-minute Kalshi ask when these clubs have not played a regular-season game against each other yet this season."),
    ("later_meet_home", "Buy the home team at the 15-minute Kalshi ask when these clubs have already played a regular-season game against each other this season."),
    ("later_meet_away", "Buy the visitor at the 15-minute Kalshi ask when these clubs have already played a regular-season game against each other this season."),
    ("canada_home", "Buy the home team at the 15-minute Kalshi ask when the game is in a Canadian rink."),
)
ROUND41_SEEDS = {rule_id: 13301 + index for index, (rule_id, _text) in enumerate(ROUND41)}

# Round 42. Fixed before this 2026/27 column is read. Same fill, fee, delay, and price checks.
LONG_TRIP = 2.0
ORIGINAL_SIX = frozenset({"BOS", "CHI", "DET", "MTL", "NYR", "TOR"})
ROUND42 = (
    ("long_home", "Buy the home team at the 15-minute Kalshi ask when the visitor's home rink is at least two hours from tonight's rink."),
    ("long_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor's home rink is at least two hours from tonight's rink."),
    ("short_home", "Buy the home team at the 15-minute Kalshi ask when the visitor's home rink is under two hours from tonight's rink."),
    ("short_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor's home rink is under two hours from tonight's rink."),
    ("six_away", "Buy the visitor at the 15-minute Kalshi ask when the visitor is Boston, Chicago, Detroit, Montreal, the Rangers, or Toronto."),
)
ROUND42_SEEDS = {rule_id: 13401 + index for index, (rule_id, _text) in enumerate(ROUND42)}

# Round 43. Fixed before this 2026/27 column is read. Same fill, fee, delay, and price checks.
ROUND43 = (
    ("nest_home", "Buy the home team at the 15-minute Kalshi ask when the home team's next regular-season game is also at home."),
    ("nest_away", "Buy the visitor at the 15-minute Kalshi ask when the home team's next regular-season game is also at home."),
    ("exit_home", "Buy the home team at the 15-minute Kalshi ask when the home team's next regular-season game is on the road."),
    ("exit_away", "Buy the visitor at the 15-minute Kalshi ask when the home team's next regular-season game is on the road."),
    ("trip_end", "Buy the visitor at the 15-minute Kalshi ask when the visitor's next regular-season game is at home."),
)
ROUND43_SEEDS = {rule_id: 13501 + index for index, (rule_id, _text) in enumerate(ROUND43)}

# Round 44. Fixed before this 2026/27 column is read. Same fill, fee, delay, and price checks.
OVER_FAVOR = 0.50
ROUND44 = (
    ("tot_over_home", "Buy the home team at the 15-minute Kalshi ask when the listed total's over is priced at 50 cents or higher."),
    ("tot_over_away", "Buy the visitor at the 15-minute Kalshi ask when the listed total's over is priced at 50 cents or higher."),
    ("tot_under_home", "Buy the home team at the 15-minute Kalshi ask when the listed total's over is priced under 50 cents."),
    ("tot_under_away", "Buy the visitor at the 15-minute Kalshi ask when the listed total's over is priced under 50 cents."),
    ("border_home", "Buy the home team at the 15-minute Kalshi ask when one club is based in Canada and the other is not."),
)
ROUND44_SEEDS = {rule_id: 13601 + index for index, (rule_id, _text) in enumerate(ROUND44)}
MIN_LOOSE = 20
MAX_NOMINATE = 5
SHARED = (
    "Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. "
    "A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes "
    "(5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. "
    "In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. "
    "A print at or before that second does not count. "
    "On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). "
    "That print counts only when its price is within a cent of the ask and not above it."
)


def taker_fee(price: float, fee_type: str) -> float:
    """Published taker fee on $1 spent. Zero when the series does not use the quadratic schedule."""
    if not fee_type or not str(fee_type).startswith("quadratic"):
        return 0.0
    return kalshi.taker_fee_on_stake(price, 1.0)


def maker_fee(price: float, fee_type: str) -> float:
    """Published maker fee on $1. The game series charges a quarter of the taker rate. Totals do not."""
    if not fee_type or "maker" not in str(fee_type):
        return 0.0
    return kalshi.ceil_cent(0.0175 * (1.0 - price))


def contract_fee(price: float, fee_type: str) -> float:
    if not fee_type or not str(fee_type).startswith("quadratic"):
        return 0.0
    return kalshi.taker_fee_per_contract(price, 1.0)


def poly_contract_fee(price: float, rate: float) -> float:
    if not rate:
        return 0.0
    return rate * price * (1.0 - price)


def bets_for_ten_percent(profits: list[float]):
    """How many bets a true +10 percent return needs before the 90 percent band clears zero."""
    count = len(profits)
    if count < 2:
        return None
    mean = sum(profits) / count
    variance = sum((profit - mean) ** 2 for profit in profits) / (count - 1)
    scale = math.sqrt(variance)
    if scale < 1e-12:
        return 1
    return math.ceil((1.645 * scale / 0.10) ** 2)


def action_time(wall: int, delays: list[int], game_id, key: str) -> int:
    rng = random.Random()
    rng.seed(f"9200:{game_id}:{key}")
    return int(wall) + int(delays[rng.randrange(len(delays))])


def usual_starter(history) -> str | None:
    """The starter a watcher could name from earlier games. Tonight is not in the list."""
    recent = [str(item) for item in list(history)[-15:]]
    if len(recent) < 5:
        return None
    counts = {}
    latest = {}
    for index, goalie in enumerate(recent):
        counts[goalie] = counts.get(goalie, 0) + 1
        latest[goalie] = index
    return max(counts, key=lambda goalie: (counts[goalie], latest[goalie]))


def quote_at(candles: list[dict], action: int, stale: int):
    """Last completed minute at or before `action`. A later minute is not visible yet."""
    chosen = None
    for row in sorted(candles, key=lambda item: item["end"]):
        if row["end"] <= action:
            chosen = row
        else:
            break
    if not chosen or chosen.get("ask") is None or chosen.get("close") is None:
        return None
    if action - chosen["end"] > stale:
        return None
    return {
        "ask": float(chosen["ask"]),
        "bid": None if chosen.get("bid") is None else float(chosen["bid"]),
        "trade": float(chosen["close"]),
        "end": int(chosen["end"]),
    }


def tradable(quote) -> bool:
    if not quote:
        return False
    ask = quote["ask"]
    if ask < PRICE_LO or ask > PRICE_HI:
        return False
    return ask <= quote["trade"] + ASK_THROUGH + 1e-9


# The verdict sets this. The published fill stays the one-cent band.
LIKELY = False


def taker_fill(trades: list[dict], action: int, deadline: int, limit: float, stake: float, side: str, band: float = ASK_BAND):
    """Buy `side` at the posted ask. Later prints within `band` of that ask, and not above it, count."""
    if LIKELY:
        import likely
        found = likely.taker_fill(trades, action, deadline, limit, stake, side)
        if found is None:
            return None
        price = found["price"]
        if price < PRICE_LO or price > PRICE_HI:
            return None
        return {"price": price, "t": found["t"], "dollars": found["dollars"]}
    if deadline <= action or stake <= 0:
        return None
    spent = 0.0
    contracts = 0.0
    last_t = None
    floor = limit - band
    for trade in sorted(trades, key=lambda item: item["t"]):
        if trade.get("side") != side:
            continue
        stamp = trade["t"]
        if stamp <= action or stamp > deadline:
            continue
        price = float(trade["p"])
        if price < floor - 1e-9 or price > limit + 1e-9:
            continue
        room = stake - spent
        if room <= 1e-9:
            break
        take = min(float(trade["s"]), room / price)
        if take <= 0:
            continue
        spent += take * price
        contracts += take
        last_t = stamp
        if spent >= stake - 1e-6:
            break
    if contracts <= 0 or spent < stake - 1e-6:
        return None
    price = spent / contracts
    if price < PRICE_LO or price > PRICE_HI:
        return None
    return {"price": price, "t": last_t, "dollars": spent}


def _over_from_means(home: int, away: int, mu_home: float, mu_away: float, line: float) -> float:
    home_probs = live.poisson_pmf(max(0.0, mu_home))
    away_probs = live.poisson_pmf(max(0.0, mu_away))
    over = 0.0
    for home_goals, home_weight in enumerate(home_probs):
        if not home_weight:
            continue
        for away_goals, away_weight in enumerate(away_probs):
            if not away_weight:
                continue
            total = home + home_goals + away + away_goals
            if home + home_goals == away + away_goals:
                total += 1
            if total > line:
                over += home_weight * away_weight
    return min(1.0, over)


def total_over(home: int, away: int, lam: float, share: float, minutes: float, line: float) -> float:
    """Chance the final total beats `line`. Overtime adds one goal when regulation ends tied."""
    reg = max(0.5, lam - OT_EXTRA)
    scale = max(0.0, minutes) / 60.0
    return _over_from_means(
        home, away, reg * share * scale, reg * (1.0 - share) * scale, line,
    )


def implied_total(price: float, line: float, share: float) -> float:
    low, high = 2.0, 14.0
    for _step in range(28):
        mid = (low + high) / 2.0
        fair = total_over(0, 0, mid, share, 60.0, line)
        if fair < price:
            low = mid
        else:
            high = mid
    return (low + high) / 2.0


def empty_over(home: int, away: int, lam: float, share: float, minutes: float, line: float, home_pulled: bool) -> float:
    reg = max(0.5, lam - OT_EXTRA)
    per_home = reg * share / 60.0
    per_away = reg * (1.0 - share) / 60.0
    boost = min(2.0, max(0.0, minutes))
    rest = max(0.0, minutes - boost)
    if home_pulled:
        home_boost, away_boost = live.EMPTY_FOR, live.EMPTY_AGAINST
    else:
        home_boost, away_boost = live.EMPTY_AGAINST, live.EMPTY_FOR
    mu_home = per_home * home_boost * boost + per_home * rest
    mu_away = per_away * away_boost * boost + per_away * rest
    return _over_from_means(home, away, mu_home, mu_away, line)


def select_candidates(rows: list[dict]) -> list[str]:
    """2025/26 only. At most three. A negative close, or a thin close, stays off."""
    eligible = []
    for row in rows:
        coverage = row.get("clv_coverage")
        if coverage is None or coverage < 0.8:
            continue
        if (row.get("bets") or 0) < MIN_SELECT:
            continue
        if row.get("roi_low") is None or row["roi_low"] <= 0:
            continue
        if row.get("mean_clv") is None or row["mean_clv"] <= 0:
            continue
        eligible.append(row)
    eligible.sort(key=lambda row: row["roi_low"], reverse=True)
    return [row["id"] for row in eligible[:3]]


def confirm_holdout(chosen: list[str], oos: dict) -> list[str]:
    """A frozen rule needs the later season to clear the same bar, on at least 20 bets."""
    kept = []
    for rule_id in chosen:
        row = oos.get(rule_id) or {}
        if (row.get("bets") or 0) < MIN_HOLDOUT:
            continue
        if row.get("roi") is None or row["roi"] <= 0:
            continue
        if row.get("roi_low") is None or row["roi_low"] <= 0:
            continue
        if row.get("mean_clv") is None or row["mean_clv"] <= 0:
            continue
        kept.append(rule_id)
    return kept


def self_check() -> None:
    delays = [51]
    if action_time(1000, delays, 1, "a") != 1051:
        raise RuntimeError("The detection delay did not move the action time.")
    early = [{"t": 100, "p": 0.40, "s": 100, "side": "yes"}]
    if taker_fill(early, 120, 200, 0.40, 25, "yes") is not None:
        raise RuntimeError("A print before the action counted as a fill.")
    bid = [{"t": 150, "p": 0.30, "s": 200, "side": "yes"}]
    if taker_fill(bid, 120, 200, 0.40, 25, "yes") is not None:
        raise RuntimeError("A print well under the ask counted as lifting it.")
    if usual_starter(["A", "A", "A", "A"]) is not None:
        raise RuntimeError("Four starts is not enough to name a usual goalie.")
    if abs(taker_fee(0.50, "quadratic") - 0.04) > 1e-9:
        raise RuntimeError("The taker fee moved.")
    if maker_fee(0.50, "quadratic") != 0.0:
        raise RuntimeError("A taker-only total charged a maker.")
    picked = select_candidates([
        {"id": "short", "bets": 10, "roi_low": 0.2, "mean_clv": 0.1, "clv_coverage": 1},
        {"id": "real", "bets": 40, "roi_low": 0.02, "mean_clv": 0.01, "clv_coverage": 1},
    ])
    if picked != ["real"]:
        raise RuntimeError("Selection kept a short sample or dropped a real one.")
    loose = nominate_loose([
        {"id": "short", "bets": 19, "roi": 0.50},
        {"id": "down", "bets": 30, "roi": -0.01},
        {"id": "up", "bets": 20, "roi": 0.02},
        {"id": "higher", "bets": 25, "roi": 0.10},
    ])
    if loose != ["higher", "up"]:
        raise RuntimeError("The looser bar kept a short sample or a losing one.")
    if confirm_loose(["up", "down"], {"up": {"roi": 0.0}, "down": {"roi": -0.01}}) != ["up"]:
        raise RuntimeError("A negative out-of-sample return was kept.")
    if confirm_loose(["up"], {"up": {"roi": None}}) != []:
        raise RuntimeError("A missing out-of-sample return was kept.")


def _num(value):
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _candles(raw) -> list[dict]:
    rows = []
    for item in raw or []:
        if isinstance(item, dict) and "end" in item:
            rows.append(item)
            continue
        if not isinstance(item, (list, tuple)) or len(item) < 4:
            continue
        rows.append({"end": int(item[0]), "close": item[1], "ask": item[2], "bid": item[3]})
    rows.sort(key=lambda row: row["end"])
    return rows


def trade_at(candles: list[dict], cutoff: int, stale: int):
    chosen = None
    for row in candles:
        if row.get("close") is None:
            continue
        if row["end"] <= cutoff:
            chosen = row
        else:
            break
    if not chosen or cutoff - chosen["end"] > stale:
        return None
    return float(chosen["close"])


def point_at(points: list[tuple[int, float]], cutoff: int, stale: int):
    found = None
    for stamp, price in points:
        if stamp <= cutoff:
            found = (stamp, price)
        else:
            break
    if found is None or cutoff - found[0] > stale:
        return None
    return found[1]


def parse_trade(row: dict):
    # Kalshi's book word "bid" means the taker bought yes. The price is still yes_price.
    side = (row.get("taker_outcome_side") or row.get("taker_side") or "").lower()
    if side not in ("yes", "no"):
        return None
    raw_count = row.get("count_fp")
    if raw_count is None:
        raw_count = row.get("count")
    try:
        count = float(raw_count)
        yes = float(row["yes_price_dollars"])
        no = float(row["no_price_dollars"])
        moment = datetime.fromisoformat(str(row["created_time"]).replace("Z", "+00:00"))
    except (TypeError, ValueError, KeyError):
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    price = yes if side == "yes" else no
    return {"t": int(moment.timestamp()), "p": price, "s": count, "side": side}


def load_delays() -> list[int]:
    raw = subprocess.check_output(
        ["git", "show", "origin/ice-paper:paper/alerts.json"],
        cwd=cache.REPO_ROOT,
    )
    goals = json.loads(raw).get("goals") or []
    delays = []
    for goal in goals:
        delay = goal.get("delay_seconds")
        if isinstance(delay, (int, float)) and 0 < int(delay) < 600:
            delays.append(int(delay))
    if len(delays) < 50:
        raise RuntimeError("The ice-paper goal delays are missing.")
    return delays


def zone_hours(abbrev: str, date: str) -> float:
    moment = datetime.fromisoformat(date + "T18:00:00").replace(tzinfo=ZoneInfo(ZONES[abbrev]))
    return moment.utcoffset().total_seconds() / 3600.0


def start_window(puck: int) -> str | None:
    """Late is 02:00 to 17:00 UTC. Early is 17:00 to 23:00 UTC. The 7:00 PM Eastern slate is neither."""
    hour = datetime.fromtimestamp(int(puck), timezone.utc).hour
    if 2 <= hour < 17:
        return "late"
    if 17 <= hour < 23:
        return "early"
    return None


def main_slate(puck: int) -> bool:
    """00:00 to 02:00 UTC. That is the 7:00 PM Eastern slate, which start_window leaves out."""
    hour = datetime.fromtimestamp(int(puck), timezone.utc).hour
    return hour < 2


def days_between(earlier: str, later: str) -> int:
    start = datetime.strptime(earlier, "%Y-%m-%d").date()
    end = datetime.strptime(later, "%Y-%m-%d").date()
    return (end - start).days


def stamp_of(game: dict) -> str:
    return lines._stamp({"date": game["date"], "away": game["away_abbrev"], "home": game["home_abbrev"]})


def share_of(home_price: float) -> float:
    strength = live.strength_for(home_price)
    home = math.exp(strength)
    away = math.exp(-strength)
    return home / (home + away)


def win_model(home: int, away: int, strength: float, minutes: float, home_mult: float = 1.0, away_mult: float = 1.0) -> float:
    home_rate = live.BASE_PER_MINUTE * math.exp(strength)
    away_rate = live.BASE_PER_MINUTE * math.exp(-strength)
    return live.win_probability(home, away, home_rate, away_rate, minutes, home_mult, away_mult, "reg")


def _schedule_games() -> list[dict]:
    games = []
    seen = set()
    for season in (PRIOR_SEASON,) + SEASONS:
        for team in live_teams():
            payload = cache.load_json(f"nhl/schedule/{season}/{team}.json") or {}
            for game in payload.get("games") or []:
                if not nhl.is_final_regular_season(game, season):
                    continue
                if game["id"] in seen:
                    continue
                seen.add(game["id"])
                games.append(download._slim_game(game))
    games.sort(key=lambda game: (game["date"], game.get("start") or "", game["id"]))
    return games


def live_teams():
    return [
        "ANA", "BOS", "BUF", "CAR", "CBJ", "CGY", "CHI", "COL",
        "DAL", "DET", "EDM", "FLA", "LAK", "MIN", "MTL", "NJD",
        "NSH", "NYI", "NYR", "OTT", "PHI", "PIT", "SEA", "SJS",
        "STL", "TBL", "TOR", "UTA", "VAN", "VGK", "WPG", "WSH",
    ]


def download_schedules() -> None:
    jobs = []
    for season in (PRIOR_SEASON,) + SEASONS:
        for team in live_teams():
            relative = f"nhl/schedule/{season}/{team}.json"
            if cache.exists(relative):
                continue
            url = f"{nhl.NHL_WEB}/v1/club-schedule-season/{team}/{season}"
            jobs.append((relative, url))
    print(f"Schedules to fetch: {len(jobs)}", flush=True)
    _pool(jobs, lambda job: _save_url(job[0], job[1], "NHL"))


def _save_url(relative: str, url: str, source: str):
    if cache.exists(relative):
        return
    try:
        payload = fetch.fetch_json(url, source)
    except RuntimeError as error:
        cache.save_json(relative, {"error": str(error)[:180]}, pretty=False)
        return
    cache.save_json(relative, payload, pretty=False)


def _pool(jobs, fn):
    if not jobs:
        return
    done = 0
    with ThreadPoolExecutor(WORKERS) as pool:
        futures = [pool.submit(fn, job) for job in jobs]
        for future in as_completed(futures):
            future.result()
            done += 1
            if done % 200 == 0 or done == len(jobs):
                print(f"  {done}/{len(jobs)}", flush=True)


def download_events() -> list[dict]:
    events = []
    offset = 0
    while offset <= 8000:
        relative = f"polymarket/events/series-{polymarket.NHL_SERIES_ID}-{offset}.json"
        if not cache.exists(relative):
            _save_url(
                relative,
                f"{polymarket.GAMMA}/events?series_id={polymarket.NHL_SERIES_ID}&limit=50&offset={offset}",
                "Polymarket",
            )
        page = cache.load_json(relative)
        if not isinstance(page, list) or not page:
            break
        events.extend(page)
        print(f"  events offset {offset}: {len(page)}", flush=True)
        if len(page) < 50:
            break
        offset += 50
    return events


def _slug_codes(abbrev: str) -> tuple[str, ...]:
    return SLUG_SHORT.get(abbrev, (abbrev.lower(),))


def match_events(games: list[dict], events: list[dict]) -> dict:
    by_teams = {}
    for game in games:
        if game["season"] not in SEASONS:
            continue
        utc_day = (game.get("start") or "")[:10]
        for day in {game["date"], utc_day}:
            if day:
                by_teams[(game["away_abbrev"], game["home_abbrev"], day)] = game["id"]
    matched = {}
    for event in events:
        found = download.SLUG_RE.match(event.get("slug") or "")
        if not found:
            continue
        away = download._abbrev(found.group(1))
        home = download._abbrev(found.group(2))
        game_id = by_teams.get((away, home, found.group(3)))
        event_day = event.get("eventDate") or ""
        if game_id is None and event_day:
            game_id = by_teams.get((away, home, event_day))
        if game_id is None:
            continue
        market = polymarket.moneyline(event)
        if market is None:
            continue
        game = next(item for item in games if item["id"] == game_id)
        title = event.get("title") or ""
        title_ok = download._name_hit(title, game["away_name"]) and download._name_hit(title, game["home_name"])
        previous = matched.get(game_id)
        if previous and previous["title_ok"] and not title_ok:
            continue
        matched[game_id] = {
            "slug": event.get("slug"),
            "title_ok": title_ok,
            "market": market,
            "game_start": market.get("gameStartTime") or event.get("startTime") or game["start"],
        }
    return matched


def fetch_missing_slugs(games: list[dict], matched: dict) -> None:
    jobs = []
    for game in games:
        if game["season"] not in SEASONS or game["id"] in matched:
            continue
        utc_day = (game.get("start") or "")[:10]
        days = [game["date"]]
        if utc_day and utc_day not in days:
            days.append(utc_day)
        for day in days:
            for away in _slug_codes(game["away_abbrev"]):
                for home in _slug_codes(game["home_abbrev"]):
                    slug = f"nhl-{away}-{home}-{day}"
                    relative = f"polymarket/slug/{slug}.json"
                    if cache.exists(relative):
                        continue
                    jobs.append((relative, f"{polymarket.GAMMA}/events?slug={urllib.parse.quote(slug)}"))
    print(f"Slug lookups: {len(jobs)}", flush=True)
    _pool(jobs, lambda job: _save_url(job[0], job[1], "Polymarket"))
    for game in games:
        if game["id"] in matched or game["season"] not in SEASONS:
            continue
        utc_day = (game.get("start") or "")[:10]
        days = [game["date"]] + ([utc_day] if utc_day and utc_day != game["date"] else [])
        for day in days:
            for away in _slug_codes(game["away_abbrev"]):
                for home in _slug_codes(game["home_abbrev"]):
                    payload = cache.load_json(f"polymarket/slug/nhl-{away}-{home}-{day}.json")
                    event = payload[0] if isinstance(payload, list) and payload else None
                    if not event:
                        continue
                    market = polymarket.moneyline(event)
                    if market is None:
                        continue
                    matched[game["id"]] = {
                        "slug": event.get("slug"),
                        "title_ok": True,
                        "market": market,
                        "game_start": market.get("gameStartTime") or event.get("startTime") or game["start"],
                    }
                    break
                if game["id"] in matched:
                    break
            if game["id"] in matched:
                break


def tokens_of(market: dict, game: dict):
    home = download.home_token(market, game["home_name"], game["away_name"])
    raw_tokens = polymarket.parse_json_list(market.get("clobTokenIds"))
    away = None
    for token in raw_tokens:
        if str(token) != str(home):
            away = str(token)
            break
    condition = market.get("conditionId") or market.get("condition_id")
    return home, away, condition


def puck_of(game: dict, info: dict | None) -> int | None:
    try:
        return download._puck_ts(game, info or {"game_start": game.get("start")})
    except (TypeError, ValueError):
        text = (game.get("start") or "").replace("Z", "+00:00")
        if not text:
            return None
        moment = datetime.fromisoformat(text)
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        return int(moment.timestamp())


def _px(block: dict, name: str):
    """Read a candle field. Settled 2026 markets say close_dollars instead of close."""
    if not isinstance(block, dict):
        return None
    if block.get(name) is not None:
        return _num(block.get(name))
    return _num(block.get(name + "_dollars"))


def _candle_rows(payload) -> list:
    rows = []
    for candle in (payload or {}).get("candlesticks") or []:
        try:
            end = int(candle["end_period_ts"])
        except (KeyError, TypeError, ValueError):
            continue
        rows.append([
            end,
            _px(candle.get("price") or {}, "close"),
            _px(candle.get("yes_ask") or {}, "close"),
            _px(candle.get("yes_bid") or {}, "close"),
        ])
    rows.sort()
    return rows


def ensure_candles(ticker: str, start: int, end: int) -> list:
    relative = f"kalshi/ns/{ticker}.json"
    cached = cache.load_json(relative)
    if cached and cached.get("start") == start and cached.get("end") == end:
        return cached.get("rows") or []
    rows = _pull_candles(ticker, start, end)
    if rows:
        first, last = rows[0][0], rows[-1][0]
        if first > start + 180:
            rows = _merge(rows, _pull_candles(ticker, start, first))
        if last < end - 180:
            rows = _merge(rows, _pull_candles(ticker, last, end))
    cache.save_json(relative, {"start": start, "end": end, "rows": rows}, pretty=False)
    return rows


def _merge(left, right) -> list:
    by_end = {row[0]: row for row in left}
    for row in right:
        by_end[row[0]] = row
    return [by_end[key] for key in sorted(by_end)]


def _pull_candles(ticker: str, start: int, end: int) -> list:
    query = f"start_ts={start}&end_ts={end}&period_interval=1"
    series = ticker.split("-")[0]
    paths = (
        f"historical/markets/{ticker}/candlesticks?{query}",
        f"series/{series}/markets/{ticker}/candlesticks?{query}",
    )
    payload = None
    for path in paths:
        try:
            payload = kalshi._get(f"{kalshi.BASE}/{path}")
        except (RuntimeError, TimeoutError, OSError):
            payload = None
        if payload and payload.get("candlesticks"):
            break
    return _candle_rows(payload)


def ensure_poly(token: str, start: int, end: int) -> list:
    relative = f"polymarket/ns-prices/{token}.json"
    cached = cache.load_json(relative)
    if cached and cached.get("start") == start and cached.get("end") == end:
        return cached.get("rows") or []
    history = None
    for attempt in range(3):
        try:
            history = polymarket.fetch_price_history(token, start, end, fidelity=2)
            break
        except (RuntimeError, TimeoutError, OSError):
            history = None
            time.sleep(1.5 * (attempt + 1))
    if history is None:
        return []
    rows = []
    for item in history or []:
        if item.get("t") is None or item.get("p") is None:
            continue
        rows.append([int(item["t"]), float(item["p"])])
    rows.sort()
    cache.save_json(relative, {"start": start, "end": end, "rows": rows}, pretty=False)
    return rows


def ensure_trades(ticker: str, start: int, end: int) -> list:
    relative = f"kalshi/ns-trades/{ticker}-{start}-{end}.json"
    cached = cache.load_json(relative)
    if cached:
        return cached.get("trades") or []
    trades = []
    cursor = ""
    for _page in range(6):
        query = f"ticker={urllib.parse.quote(ticker)}&min_ts={start}&max_ts={end}&limit=1000"
        if cursor:
            query += "&cursor=" + urllib.parse.quote(cursor, safe="")
        payload = None
        last_error = None
        for root in ("historical/trades", "markets/trades"):
            try:
                payload = kalshi._get(f"{kalshi.BASE}/{root}?{query}")
            except (RuntimeError, TimeoutError, OSError) as error:
                last_error = error
                payload = None
            if payload and payload.get("trades"):
                break
        if payload is None and last_error is not None:
            return []
        payload = payload or {}
        for row in payload.get("trades") or []:
            parsed = parse_trade(row)
            if parsed:
                trades.append(parsed)
        cursor = payload.get("cursor") or ""
        if not cursor or not payload.get("trades"):
            break
    trades.sort(key=lambda item: item["t"])
    cache.save_json(relative, {"trades": trades}, pretty=False)
    return trades


def index_totals() -> dict:
    markets = []
    for root, name in (("historical/markets", "hist"), ("markets", "live")):
        cursor = ""
        for page in range(80):
            relative = f"kalshi/ns-list/{name}-{page}.json"
            cached = cache.load_json(relative)
            if cached:
                batch = cached.get("markets") or []
                cursor = cached.get("cursor") or ""
            else:
                url = f"{kalshi.BASE}/{root}?series_ticker=KXNHLTOTAL&limit=1000"
                if cursor:
                    url += "&cursor=" + urllib.parse.quote(cursor, safe="")
                try:
                    payload = kalshi._get(url) or {}
                except RuntimeError:
                    payload = {}
                batch = payload.get("markets") or []
                cursor = payload.get("cursor") or ""
                cache.save_json(relative, {"markets": batch, "cursor": cursor}, pretty=False)
            markets.extend(batch)
            dates = [lines._ticker_date(item.get("ticker") or "") for item in batch]
            dates = [item for item in dates if item]
            if not batch or not cursor:
                break
            if dates and max(dates) < "2025-10-01":
                break
    by_event = defaultdict(list)
    for market in markets:
        ticker = market.get("ticker") or ""
        parts = ticker.split("-")
        if len(parts) < 3 or not ticker.startswith("KXNHLTOTAL-"):
            continue
        try:
            line = float(market.get("floor_strike"))
        except (TypeError, ValueError):
            continue
        event = "-".join(parts[:2])
        by_event[event].append({
            "ticker": ticker,
            "line": line,
            "result": (market.get("result") or "").lower(),
            "volume": _num(market.get("volume_fp")) or 0.0,
        })
    return by_event


def choose_total(listed: list[dict]):
    if not listed:
        return None
    for line in (6.5, 5.5):
        hits = [item for item in listed if abs(item["line"] - line) < 0.01]
        if hits:
            hits.sort(key=lambda item: item["volume"], reverse=True)
            return hits[0]
    listed = sorted(listed, key=lambda item: (abs(item["line"] - 6.5), -item["volume"]))
    if abs(listed[0]["line"] - 6.5) > 1.5:
        return None
    return listed[0]


def download_scoreboards(dates: list[str]) -> None:
    jobs = []
    for day in dates:
        relative = f"espn/scoreboard/{day}.json"
        if cache.exists(relative):
            continue
        jobs.append((relative, "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard?dates=" + day.replace("-", "")))
    print(f"ESPN scoreboards: {len(jobs)}", flush=True)
    _pool(jobs, lambda job: _save_url(job[0], job[1], "ESPN"))


def espn_ids(dates: list[str]) -> dict:
    found = {}
    for day in dates:
        board = cache.load_json(f"espn/scoreboard/{day}.json") or {}
        for event in board.get("events") or []:
            competition = (event.get("competitions") or [{}])[0]
            away = home = None
            for competitor in competition.get("competitors") or []:
                abbrev = live._canon((competitor.get("team") or {}).get("abbreviation") or "")
                if competitor.get("homeAway") == "home":
                    home = abbrev
                else:
                    away = abbrev
            if away and home and event.get("id"):
                found[(away, home, day)] = str(event["id"])
    return found


def situation_timeline(pbp: dict) -> dict:
    by_period = {}
    for play in (pbp or {}).get("plays") or []:
        desc = play.get("periodDescriptor") or {}
        if desc.get("periodType") not in (None, "REG"):
            continue
        period = desc.get("number")
        elapsed = live.elapsed_seconds(play.get("timeInPeriod") or "")
        if period is None or elapsed is None:
            continue
        by_period.setdefault(int(period), []).append((elapsed, str(play.get("situationCode") or "")))
    for rows in by_period.values():
        rows.sort()
    return by_period


def code_at(timeline: dict, period: int, elapsed: int):
    code = None
    for stamp, item in timeline.get(period) or []:
        if stamp <= elapsed:
            code = item
        else:
            break
    return code


def starters_of(pbp: dict, game: dict):
    home_starter = away_starter = None
    home_id = game.get("home_id")
    away_id = game.get("away_id")
    for play in (pbp or {}).get("plays") or []:
        desc = play.get("periodDescriptor") or {}
        if desc.get("periodType") == "SO":
            continue
        if play.get("typeDescKey") not in ("shot-on-goal", "goal"):
            continue
        details = play.get("details") or {}
        goalie = details.get("goalieInNetId")
        owner = details.get("eventOwnerTeamId")
        if not goalie:
            continue
        if owner == home_id and away_starter is None:
            away_starter = str(goalie)
        if owner == away_id and home_starter is None:
            home_starter = str(goalie)
        if home_starter and away_starter:
            break
    return home_starter, away_starter


def read_espn(summary: dict) -> dict:
    plays = summary.get("plays") or []
    goals = []
    ends = []
    horn = None
    sequence = []
    for play in plays:
        kind = (play.get("type") or {}).get("text") or ""
        period = (play.get("period") or {}).get("number")
        elapsed = live.elapsed_seconds((play.get("clock") or {}).get("displayValue") or "")
        wall = play.get("wallclock")
        if not wall or period is None:
            continue
        try:
            stamp = live._unix(wall)
            home = int(play.get("homeScore") or 0)
            away = int(play.get("awayScore") or 0)
        except (TypeError, ValueError):
            continue
        if kind == "End of Game":
            horn = stamp
        if elapsed is None:
            continue
        sequence.append({"kind": kind, "period": int(period), "elapsed": elapsed, "wall": stamp, "home": home, "away": away, "goal": bool(play.get("scoringPlay"))})
        if play.get("scoringPlay") and int(period) <= 3:
            goals.append(stamp)
        if kind == "Period End" and int(period) in (1, 2):
            ends.append({"period": int(period), "wall": stamp, "home": home, "away": away})
    if horn is None and sequence:
        horn = sequence[-1]["wall"]
    return {"goals": goals, "ends": ends, "horn": horn, "sequence": sequence}


def near_goal(goals: list[int], start: int, end: int) -> bool:
    return any(start <= goal <= end for goal in goals)


def pickem_ask(ask) -> bool:
    """Above 40 cents and below 50. The frozen dog includes 40. The favorite band starts at 50."""
    return ask is not None and 0.40 + 1e-9 < float(ask) < 0.50 - 1e-9


def price_dipped(now, earlier, gap: float = DIP) -> bool:
    return now is not None and earlier is not None and earlier - now >= gap - 1e-9


def is_saturday(date: str) -> bool:
    return datetime.strptime(date, "%Y-%m-%d").weekday() == 5


def is_thursday(date: str) -> bool:
    return datetime.strptime(date, "%Y-%m-%d").weekday() == 3


def is_tuesday(date: str) -> bool:
    return datetime.strptime(date, "%Y-%m-%d").weekday() == 1


def is_october(date: str) -> bool:
    return date[5:7] == "10"


def is_november(date: str) -> bool:
    return date[5:7] == "11"


def is_december(date: str) -> bool:
    return date[5:7] == "12"


def is_wednesday(date: str) -> bool:
    return datetime.strptime(date, "%Y-%m-%d").weekday() == 2


def is_sunday(date: str) -> bool:
    return datetime.strptime(date, "%Y-%m-%d").weekday() == 6


def is_monday(date: str) -> bool:
    return datetime.strptime(date, "%Y-%m-%d").weekday() == 0


def is_friday(date: str) -> bool:
    return datetime.strptime(date, "%Y-%m-%d").weekday() == 4


def conference_not_division(home: str, away: str) -> bool:
    """Same conference, different division. A missing club is not a bet."""
    if DIVISION.get(home) is None or DIVISION.get(away) is None:
        return False
    return (not same_division(home, away)) and (not different_conference(home, away))


def rested_two(days) -> bool:
    """The previous game was exactly two days ago. Yesterday and a three-day rest are not this rule."""
    return days is not None and days == 2


def different_conference(home: str, away: str) -> bool:
    """East is the Atlantic and the Metropolitan. West is the Central and the Pacific."""
    home_group = DIVISION.get(home)
    away_group = DIVISION.get(away)
    if home_group is None or away_group is None:
        return False
    east = ("Atlantic", "Metropolitan")
    return (home_group in east) != (away_group in east)


def in_division(team: str, name: str) -> bool:
    """True when that club is in the named division. A missing club is not a bet."""
    return DIVISION.get(team) == name


def same_division(home: str, away: str) -> bool:
    """True when both clubs are in one of the four divisions fixed above."""
    group = DIVISION.get(home)
    return group is not None and group == DIVISION.get(away)


def rested_three(days) -> bool:
    """The home club's previous game was at least three days ago. An opener has no previous game."""
    return days is not None and days >= 3


def price_rose(now, earlier, gap: float = DIP) -> bool:
    return now is not None and earlier is not None and now - earlier >= gap - 1e-9


def no_side_ask(quote):
    """The under ask, when that side would pass the same price and width checks as a yes ask."""
    if not quote or quote.get("bid") is None or quote.get("trade") is None:
        return None
    ask = 1.0 - float(quote["bid"])
    trade = 1.0 - float(quote["trade"])
    if ask < PRICE_LO or ask > PRICE_HI:
        return None
    if ask > trade + ASK_THROUGH + 1e-9:
        return None
    return ask


def in_band(price, low: float, high: float) -> bool:
    return price is not None and low - 1e-9 <= float(price) <= high + 1e-9


def neither_played_yesterday(prior: dict) -> bool:
    """Both clubs were off yesterday. A season opener counts as off."""
    return not prior.get("home_b2b") and not prior.get("away_b2b")


def both_usual_starters(prior: dict) -> bool:
    home = prior.get("home_starter")
    away = prior.get("away_starter")
    return bool(home and away and home == prior.get("home_usual") and away == prior.get("away_usual"))


def round5_label(inn: dict, out: dict) -> str:
    """Proven needs 30 and 20 bets and a positive return in both seasons. Any other loose-bar pass is watching."""
    inn_roi = inn.get("roi")
    out_roi = out.get("roi")
    inn_bets = inn.get("bets") or 0
    out_bets = out.get("bets") or 0
    if inn_bets >= 30 and out_bets >= 20 and inn_roi is not None and inn_roi > 0 and out_roi is not None and out_roi > 0:
        return "proven"
    if inn_bets >= MIN_LOOSE and inn_roi is not None and inn_roi > 0 and out_roi is not None and out_roi >= 0:
        return "watching"
    return ""


def flew_east(hours) -> bool:
    """The visitor's previous rink was at least two hours west of tonight's rink."""
    return hours is not None and hours >= 2


def _recent_games(dates, day: str) -> int:
    return sum(1 for earlier in dates if 0 < days_between(earlier, day) <= 4)


def build_priors(games: list[dict], starter_map: dict) -> dict:
    last_date = {}
    last_venue = {}
    recent = defaultdict(list)
    starters = defaultdict(lambda: deque(maxlen=15))
    state = {}
    for game in games:
        home = game["home_abbrev"]
        away = game["away_abbrev"]
        home_days = days_between(last_date[home], game["date"]) if home in last_date else None
        away_days = days_between(last_date[away], game["date"]) if away in last_date else None
        venue = last_venue.get(away)
        zones = None
        if venue and away_days is not None and venue in ZONES and home in ZONES:
            zones = abs(zone_hours(venue, game["date"]) - zone_hours(home, game["date"]))
        home_prev = last_venue.get(home)
        home_zones = None
        if home_prev and home_days is not None and home_prev in ZONES and home in ZONES:
            home_zones = abs(zone_hours(home_prev, game["date"]) - zone_hours(home, game["date"]))
        east_hours = None
        if venue and venue in ZONES and home in ZONES:
            east_hours = zone_hours(home, game["date"]) - zone_hours(venue, game["date"])
        actual = starter_map.get(game["id"]) or (None, None)
        state[game["id"]] = {
            "home_b2b": home_days == 1,
            "away_b2b": away_days == 1,
            "away_days": away_days,
            "home_days": home_days,
            "zones": zones,
            "home_zones": home_zones,
            "east_hours": None if east_hours is None else round(east_hours, 2),
            "away_recent": _recent_games(recent[away], game["date"]),
            "home_recent": _recent_games(recent[home], game["date"]),
            "home_usual": usual_starter(starters[home]),
            "away_usual": usual_starter(starters[away]),
            "home_starter": actual[0],
            "away_starter": actual[1],
        }
        last_date[home] = game["date"]
        last_date[away] = game["date"]
        last_venue[home] = home
        last_venue[away] = home
        recent[home].append(game["date"])
        recent[away].append(game["date"])
        if actual[0]:
            starters[home].append(actual[0])
        if actual[1]:
            starters[away].append(actual[1])
    return state


def _intent(game, rule_id, action, deadline, ticker, side, limit, grade, closes, clv_side, fee_type=None, clv_until=None, clv_follow=False):
    return {
        "id": rule_id,
        "game_id": game["id"],
        "season": game["season"],
        "date": game["date"],
        "action": int(action),
        "deadline": int(deadline),
        "ticker": ticker,
        "side": side,
        "limit": float(limit),
        "grade": grade,
        "closes": closes,
        "clv_side": clv_side,
        "fee_type": fee_type or game["fee_type"],
        "clv_until": game["puck"] if clv_until is None else int(clv_until),
        "clv_follow": clv_follow,
    }


def _ml_grade(game, bet_home: bool):
    return {"kind": "home" if bet_home else "away", "home_win": 1 if game["home_score"] > game["away_score"] else 0}


def consider_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    home_c = _candles(books["home"])
    away_c = _candles(books["away"])
    home_points = [(int(row[0]), float(row[1])) for row in books["poly"]]
    away_points = [(int(row[0]), float(row[1])) for row in books.get("poly_away") or []]
    home_now = trade_at(home_c, action, PRE_FRESH)
    home_day = trade_at(home_c, puck - 24 * 3600, REF_FRESH)
    home_3h = trade_at(home_c, puck - 3 * 3600, REF_FRESH)
    poly_home = point_at(home_points, action, PRE_FRESH)
    poly_away = point_at(away_points, action, PRE_FRESH)
    quote_h = quote_at(home_c, action, PRE_FRESH)
    quote_a = quote_at(away_c, action, PRE_FRESH)
    deadline = action + FILL_WAIT
    fee_type = game["fee_type"]
    rate = game["poly_rate"]

    if poly_home is not None or poly_away is not None:
        gaps = []
        for bet_home, quote, poly_price in (
            (True, quote_h, poly_home),
            (False, quote_a, poly_away),
        ):
            if poly_price is None:
                continue
            if not tradable(quote):
                continue
            kalshi_cost = quote["ask"] + contract_fee(quote["ask"], fee_type)
            poly_cost = poly_price + poly_contract_fee(poly_price, rate)
            gap = poly_cost - kalshi_cost
            if gap >= GAP:
                gaps.append((gap, bet_home, quote))
        if gaps:
            gaps.sort(reverse=True)
            _gap, bet_home, quote = gaps[0]
            ticker = game["home_ticker"] if bet_home else game["away_ticker"]
            closes = books["home"] if bet_home else books["away"]
            out.append(_intent(game, "venue_gap", action, deadline, ticker, "yes", quote["ask"], _ml_grade(game, bet_home), closes, "yes"))

        locks = []
        for bet_home, quote, poly_side, poly_price, poly_rows in (
            (True, quote_h, "away", poly_away, books.get("poly_away") or []),
            (False, quote_a, "home", poly_home, books["poly"]),
        ):
            if poly_price is None or not tradable(quote):
                continue
            other = poly_price + poly_contract_fee(max(PRICE_LO, min(PRICE_HI, poly_price)), rate)
            ours = quote["ask"] + contract_fee(quote["ask"], fee_type)
            if ours + other <= LOCK_COST + 0.01:
                locks.append((ours + other, bet_home, quote, poly_side, poly_rows))
        if locks:
            locks.sort()
            _cost, bet_home, quote, poly_side, poly_rows = locks[0]
            ticker = game["home_ticker"] if bet_home else game["away_ticker"]
            out.append({
                "id": "cross_lock",
                "lock": True,
                "game_id": game["id"],
                "season": game["season"],
                "date": game["date"],
                "action": action,
                "deadline": deadline,
                "ticker": ticker,
                "k_limit": quote["ask"],
                "poly_side": poly_side,
                "fee_type": fee_type,
                "poly_rate": rate,
                "closes": books["home"] if bet_home else books["away"],
                "poly": poly_rows,
            })

    prior = game["prior"]
    if home_now is not None and home_day is not None and abs(home_now - home_day) <= STALE_MOVE:
        home_b2b = prior["home_b2b"]
        away_b2b = prior["away_b2b"]
        if home_b2b != away_b2b:
            bet_home = away_b2b and not home_b2b
            quote = quote_h if bet_home else quote_a
            if tradable(quote):
                ticker = game["home_ticker"] if bet_home else game["away_ticker"]
                closes = books["home"] if bet_home else books["away"]
                out.append(_intent(game, "stale_b2b", action, deadline, ticker, "yes", quote["ask"], _ml_grade(game, bet_home), closes, "yes"))
        zones = prior["zones"]
        away_days = prior["away_days"]
        if zones is not None and zones >= 2 and away_days in (1, 2) and tradable(quote_h):
            out.append(_intent(game, "stale_travel", action, deadline, game["home_ticker"], "yes", quote_h["ask"], _ml_grade(game, True), books["home"], "yes"))

    if home_now is not None and home_3h is not None and abs(home_now - home_3h) <= GOALIE_MOVE:
        home_changed = _changed(prior["home_usual"], prior["home_starter"])
        away_changed = _changed(prior["away_usual"], prior["away_starter"])
        if home_changed != away_changed:
            bet_home = away_changed and not home_changed
            quote = quote_h if bet_home else quote_a
            if tradable(quote):
                ticker = game["home_ticker"] if bet_home else game["away_ticker"]
                closes = books["home"] if bet_home else books["away"]
                out.append(_intent(game, "stale_goalie", action, deadline, ticker, "yes", quote["ask"], _ml_grade(game, bet_home), closes, "yes"))


def _changed(usual, actual) -> bool:
    return bool(usual and actual and str(usual) != str(actual))


def consider_drift(game, books, moves: list[tuple[int, float]], out: list) -> None:
    action = game["puck"] - 24 * 3600
    sample = [move for ready, move in moves if ready < action]
    if len(sample) < DRIFT_PRIOR:
        return
    mean = sum(sample) / len(sample)
    variance = sum((move - mean) ** 2 for move in sample) / (len(sample) - 1)
    band = 1.645 * math.sqrt(variance / len(sample))
    if mean - band > DRIFT_FLOOR:
        bet_home = True
    elif mean + band < -DRIFT_FLOOR:
        bet_home = False
    else:
        return
    candles = _candles(books["home"] if bet_home else books["away"])
    quote = quote_at(candles, action, PRE_FRESH)
    if not tradable(quote):
        return
    ticker = game["home_ticker"] if bet_home else game["away_ticker"]
    out.append(_intent(
        game, "open_drift", action, action + FILL_WAIT, ticker, "yes", quote["ask"],
        _ml_grade(game, bet_home), books["home"] if bet_home else books["away"], "yes",
    ))


def consider_live(game, books, feed, delays, out: list) -> None:
    if not feed or feed.get("horn") is None or game.get("strength") is None:
        return
    horn = feed["horn"]
    goals = feed["goals"]
    home_price = game["home_close"]
    total = game.get("total")
    total_c = _candles(books["total"]) if total else []
    home_c = _candles(books["home"])
    away_c = _candles(books["away"])
    timeline = feed["timeline"]
    lam = game.get("lam")
    share = game.get("share")

    for end in feed["ends"]:
        if near_goal(goals, end["wall"] - 90, end["wall"]):
            continue
        action = action_time(end["wall"], delays, game["id"], f"end-{end['period']}")
        if action >= horn:
            continue
        minutes = 40.0 if end["period"] == 1 else 20.0
        model = win_model(end["home"], end["away"], game["strength"], minutes)
        choices = []
        for bet_home, candles in ((True, home_c), (False, away_c)):
            quote = quote_at(candles, action, LIVE_FRESH)
            if not tradable(quote):
                continue
            fair = model if bet_home else 1.0 - model
            if fair - quote["ask"] >= GAP:
                choices.append((fair - quote["ask"], bet_home, quote, candles))
        if choices:
            choices.sort(reverse=True)
            _gap, bet_home, quote, candles = choices[0]
            ticker = game["home_ticker"] if bet_home else game["away_ticker"]
            out.append(_intent(
                game, "intermission", action, min(horn, action + FILL_WAIT), ticker, "yes", quote["ask"],
                _ml_grade(game, bet_home), books["home"] if bet_home else books["away"], "yes",
                clv_until=horn, clv_follow=True,
            ))
        if total and lam is not None and share is not None:
            period_goals = _period_goals(feed, end)
            if period_goals in (0,) or (period_goals is not None and period_goals >= 4):
                _consider_total(game, books, total_c, end, action, horn, lam, share, out)

    previous = (1.0, 1.0)
    seen_empty = False
    for play in feed["sequence"]:
        if play["period"] not in (1, 2, 3):
            continue
        mult = live.situation_multipliers(code_at(timeline, play["period"], play["elapsed"]))
        if previous == (1.0, 1.0) and (mult[0] == live.PP_RATE or mult[1] == live.PP_RATE):
            if not near_goal(goals, play["wall"] - 120, play["wall"]):
                _consider_pp(game, books, home_c, away_c, play, mult, delays, horn, home_price, out)
        empty = mult[0] in (live.EMPTY_FOR, live.EMPTY_AGAINST)
        if not seen_empty and play["period"] == 3 and play["elapsed"] >= 15 * 60 and empty:
            seen_empty = True
            if total and lam is not None and not near_goal(goals, play["wall"] - 120, play["wall"]):
                _consider_empty(game, books, total_c, play, mult, delays, horn, lam, share, out)
        previous = mult


def _period_goals(feed, end):
    start_total = None
    for play in feed["sequence"]:
        if play["kind"] == "Period Start" and play["period"] == end["period"]:
            start_total = play["home"] + play["away"]
            break
    if start_total is None:
        return None
    return (end["home"] + end["away"]) - start_total


def _consider_total(game, books, candles, end, action, horn, lam, share, out) -> None:
    line = game["total"]["line"]
    goals = end["home"] + end["away"]
    if goals > line:
        return
    minutes = 40.0 if end["period"] == 1 else 20.0
    fair = total_over(end["home"], end["away"], lam, share, minutes, line)
    quote = quote_at(candles, action, TOTAL_FRESH)
    if not tradable(quote):
        return
    over_gap = fair - quote["ask"]
    under_gap = None
    if quote.get("bid") is not None:
        no_ask = 1.0 - quote["bid"]
        if PRICE_LO <= no_ask <= PRICE_HI:
            under_gap = (1.0 - fair) - no_ask
    choice = None
    if over_gap >= GAP:
        choice = ("yes", quote["ask"], over_gap, "over")
    if under_gap is not None and under_gap >= GAP and (choice is None or under_gap > choice[2]):
        choice = ("no", 1.0 - quote["bid"], under_gap, "under")
    if choice is None:
        return
    side, limit, _gap, kind = choice
    result = game["total"].get("result") or ""
    out.append(_intent(
        game, "period_revert", action, min(horn, action + FILL_WAIT), game["total"]["ticker"], side, limit,
        {"kind": kind, "result": result, "line": line, "nhl_over": (game["home_score"] + game["away_score"]) > line},
        books["total"], "yes" if side == "yes" else "no",
        fee_type=game["total_fee"], clv_until=horn, clv_follow=True,
    ))


def _consider_pp(game, books, home_c, away_c, play, mult, delays, horn, home_price, out) -> None:
    action = action_time(play["wall"], delays, game["id"], f"pp-{play['wall']}")
    if action >= horn:
        return
    minutes = live.minutes_left(play["period"], play["elapsed"], "REG")
    if minutes is None or minutes < 1:
        return
    base = win_model(play["home"], play["away"], game["strength"], minutes)
    boosted = win_model(play["home"], play["away"], game["strength"], minutes, mult[0], mult[1])
    home_pp = mult[0] == live.PP_RATE
    delta = (boosted - base) if home_pp else ((1.0 - boosted) - (1.0 - base))
    if delta < GAP:
        return
    candles = home_c if home_pp else away_c
    pre = trade_at(candles, play["wall"] - 1, LIVE_FRESH)
    quote = quote_at(candles, action, LIVE_FRESH)
    if pre is None or not tradable(quote):
        return
    if abs(quote["ask"] - pre) > STALE_MOVE:
        return
    ticker = game["home_ticker"] if home_pp else game["away_ticker"]
    book = books["home"] if home_pp else books["away"]
    out.append(_intent(
        game, "power_play", action, min(horn, action + FILL_WAIT), ticker, "yes", quote["ask"],
        _ml_grade(game, home_pp), book, "yes",
        clv_until=horn, clv_follow=True,
    ))


def _consider_empty(game, books, candles, play, mult, delays, horn, lam, share, out) -> None:
    home_pulled = mult[0] == live.EMPTY_FOR
    margin = (play["away"] - play["home"]) if home_pulled else (play["home"] - play["away"])
    if margin not in (1, 2):
        return
    if play["home"] + play["away"] > game["total"]["line"]:
        return
    action = action_time(play["wall"], delays, game["id"], f"empty-{play['wall']}")
    if action >= horn:
        return
    minutes = max(0.0, (20 * 60 - play["elapsed"]) / 60.0)
    if minutes < 0.5:
        return
    line = game["total"]["line"]
    base = total_over(play["home"], play["away"], lam, share, minutes, line)
    boosted = empty_over(play["home"], play["away"], lam, share, minutes, line, home_pulled)
    if boosted - base < GAP:
        return
    pre = trade_at(candles, play["wall"] - 1, TOTAL_FRESH)
    quote = quote_at(candles, action, TOTAL_FRESH)
    if pre is None or not tradable(quote):
        return
    if abs(quote["ask"] - pre) > STALE_MOVE:
        return
    out.append(_intent(
        game, "empty_net", action, min(horn, action + FILL_WAIT), game["total"]["ticker"], "yes", quote["ask"],
        {"kind": "over", "result": game["total"].get("result") or "", "line": line, "nhl_over": (game["home_score"] + game["away_score"]) > line},
        books["total"], "yes",
        fee_type=game["total_fee"], clv_until=horn, clv_follow=True,
    ))


def clv_of(closes, fill_t: int, until: int, side: str, price: float, follow: bool = False):
    target = min(fill_t + CLV_AFTER, until) if follow else until
    last = None
    for row in _candles(closes):
        if row.get("close") is None or row["end"] > target:
            if row["end"] > target:
                break
            continue
        last = float(row["close"])
    if last is None:
        return None
    close = last if side == "yes" else 1.0 - last
    return close - price


def won_of(grade: dict):
    kind = grade["kind"]
    if kind == "home":
        return grade["home_win"] == 1
    if kind == "away":
        return grade["home_win"] == 0
    exchange = grade.get("result")
    nhl_over = grade.get("nhl_over")
    if exchange in ("yes", "no"):
        exchange_over = exchange == "yes"
        if nhl_over is not None and exchange_over != bool(nhl_over):
            return "drop"
        over = exchange_over
    elif nhl_over is None:
        return None
    else:
        over = bool(nhl_over)
    if kind == "over":
        return over
    if kind == "under":
        return not over
    return None


def settle_intent(intent, trades: list[dict]):
    if intent.get("lock"):
        return None
    fill = taker_fill(trades, intent["action"], intent["deadline"], intent["limit"], STAKE, intent["side"])
    if fill is None:
        return None
    won = won_of(intent["grade"])
    if won == "drop":
        return {"drop": True}
    if won is None:
        return None
    if intent.get("poly"):
        fee = (intent.get("poly_rate") or 0.0) * (1.0 - fill["price"])
    else:
        fee = taker_fee(fill["price"], intent["fee_type"])
    profit = evaluate._bet_profit(fill["price"], won) - fee
    clv = clv_of(intent["closes"], fill["t"], intent["clv_until"], intent["clv_side"], fill["price"], intent.get("clv_follow", False))
    return _bet(intent, fill["price"], fill["t"], won, profit, fee, clv)


def _bet(intent, price, stamp, won, profit, fee, clv) -> dict:
    return {
        "id": intent["id"],
        "game_id": intent["game_id"],
        "season": intent["season"],
        "date": intent["date"],
        "price": round(price, 4),
        "t": stamp,
        "won": bool(won),
        "profit": profit,
        "fee": fee,
        "clv": None if clv is None else clv,
    }


def poly_trades(game, side: str, start: int, end: int) -> list[dict]:
    token = game["home_token"] if side == "home" else game["away_token"]
    condition = game.get("condition")
    if not condition or not token:
        return []
    relative = f"polymarket/ns-trades/{condition}-{side}-{start}-{end}.json"
    cached = cache.load_json(relative)
    if cached:
        return cached.get("trades") or []
    other = game["away_token"] if side == "home" else game["home_token"]
    try:
        trades, _complete = __import__("alert")._trades(
            f"https://data-api.polymarket.com/v2/trades?condition={condition}&limit=1000",
            "Polymarket",
            start,
            end,
            lambda row: __import__("alert")._strip_poly(row, token, other or ""),
        )
    except RuntimeError:
        trades = []
    normalized = []
    for trade in trades:
        if trade.get("token") != "home" or trade.get("side") != "BUY":
            continue
        normalized.append({"t": trade["t"], "p": trade["p"], "s": trade["s"], "side": "yes"})
    cache.save_json(relative, {"trades": normalized}, pretty=False)
    return normalized


def settle_lock(intent, game, k_trades, p_trades):
    kalshi_fill = taker_fill(k_trades, intent["action"], intent["deadline"], intent["k_limit"], STAKE, "yes")
    if kalshi_fill is None:
        return None
    room = LOCK_COST - (kalshi_fill["price"] + contract_fee(kalshi_fill["price"], intent["fee_type"]))
    # The Polymarket price still has to leave the pair under 99 cents after its own fee.
    limit = room
    if intent["poly_rate"]:
        limit = room / (1.0 + intent["poly_rate"])
    if limit < PRICE_LO:
        return None
    poly_fill = taker_fill(p_trades, intent["action"], intent["deadline"], min(limit, PRICE_HI), STAKE, "yes", band=1.0)
    if poly_fill is None:
        return None
    cost = (
        kalshi_fill["price"] + contract_fee(kalshi_fill["price"], intent["fee_type"])
        + poly_fill["price"] + poly_contract_fee(poly_fill["price"], intent["poly_rate"])
    )
    if cost >= LOCK_COST or cost < PRICE_LO:
        return None
    profit = evaluate._bet_profit(cost, True)
    close_k = trade_at(_candles(intent["closes"]), game["puck"], PRE_FRESH)
    close_p = point_at([(int(row[0]), float(row[1])) for row in intent["poly"]], game["puck"], PRE_FRESH)
    clv = None
    if close_k is not None and close_p is not None:
        close_cost = close_k + contract_fee(close_k, intent["fee_type"]) + close_p + poly_contract_fee(close_p, intent["poly_rate"])
        clv = close_cost - cost
    return _bet(intent, cost, max(kalshi_fill["t"], poly_fill["t"]), True, profit, 0.0, clv)


def earliest(bets: list[dict]) -> list[dict]:
    kept = {}
    for bet in bets:
        key = (bet["id"], bet["game_id"])
        current = kept.get(key)
        if current is None or bet["t"] < current["t"]:
            kept[key] = bet
    return list(kept.values())


def summarize(bets: list[dict], seed: int) -> dict:
    if not bets:
        return {
            "bets": 0, "wins": 0, "losses": 0, "roi": None, "roi_low": None, "roi_high": None,
            "mean_clv": None, "clv_low": None, "clv_high": None, "clv_coverage": 0, "needed": None,
        }
    profits = [bet["profit"] for bet in bets]
    clvs = [bet["clv"] for bet in bets if bet["clv"] is not None]
    roi_band = timing._bootstrap(profits, seed)
    clv_band = timing._bootstrap(clvs, seed + 1) if len(clvs) >= MIN_BAND else None
    wins = sum(1 for bet in bets if bet["won"])
    return {
        "bets": len(bets),
        "wins": wins,
        "losses": len(bets) - wins,
        "roi": sum(profits) / len(profits),
        "roi_low": None if roi_band is None else roi_band["low"],
        "roi_high": None if roi_band is None else roi_band["high"],
        "mean_clv": None if not clvs else sum(clvs) / len(clvs),
        "clv_low": None if clv_band is None else clv_band["low"],
        "clv_high": None if clv_band is None else clv_band["high"],
        "clv_coverage": len(clvs) / len(bets),
        "needed": bets_for_ten_percent(profits),
    }


def _pct(value) -> str:
    if value is None:
        return ""
    return f"{value * 100:+.1f}%"


def _cents(value) -> str:
    if value is None:
        return ""
    return f"{value * 100:+.1f}c"


def _band(low, high, cents=False) -> str:
    if low is None or high is None:
        return ""
    if cents:
        return f"{low * 100:+.1f}c to {high * 100:+.1f}c"
    return f"{low * 100:+.1f}% to {high * 100:+.1f}%"


def nominate_loose(rows: list[dict]) -> list[str]:
    """2025/26 only. At least 20 bets and a positive return. At most five, highest return first.

    The band does not have to clear zero. That is the bar from 9 December 2026.
    """
    eligible = []
    for row in rows:
        if (row.get("bets") or 0) < MIN_LOOSE:
            continue
        if row.get("roi") is None or row["roi"] <= 0:
            continue
        eligible.append(row)
    eligible.sort(key=lambda row: row["roi"], reverse=True)
    return [row["id"] for row in eligible[:MAX_NOMINATE]]


def confirm_loose(chosen: list[str], oos: dict) -> list[str]:
    """Keep a nominee when 2026/27 was scored and the return is not negative."""
    kept = []
    for rule_id in chosen:
        roi = (oos.get(rule_id) or {}).get("roi")
        if roi is None or roi < 0:
            continue
        kept.append(rule_id)
    return kept


def passes_strict(inn: dict, oos: dict) -> bool:
    """The old bar: 40 bets, band above zero, positive close on 80 percent, and the same out of sample on 20 bets."""
    coverage = inn.get("clv_coverage")
    inn_ok = (
        (inn.get("bets") or 0) >= MIN_SELECT
        and inn.get("roi_low") is not None and inn["roi_low"] > 0
        and inn.get("mean_clv") is not None and inn["mean_clv"] > 0
        and coverage is not None and coverage >= 0.8
    )
    oos_ok = (
        (oos.get("bets") or 0) >= MIN_HOLDOUT
        and oos.get("roi") is not None and oos["roi"] > 0
        and oos.get("roi_low") is not None and oos["roi_low"] > 0
        and oos.get("mean_clv") is not None and oos["mean_clv"] > 0
    )
    return bool(inn_ok and oos_ok)


def _round2_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    for rule_id, _text in ROUND2:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND2_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND2_SEEDS[rule_id] + 100)
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND2])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND2 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict}


def _thin_book(quote) -> bool:
    if not quote or quote.get("bid") is None:
        return True
    return quote["ask"] - quote["bid"] > ASK_THROUGH + 1e-9


def _shot_over(home: int, away: int, home_price: float, minutes: float, line: float) -> float:
    import paper_periods
    home_rate, away_rate = paper_periods.split_rates(home_price)
    return _over_from_means(home, away, home_rate * minutes / 60.0, away_rate * minutes / 60.0, line)


def _poly_closes(points: list[tuple[int, float]]):
    return [[stamp, price, price, price] for stamp, price in points]


def consider_round2(game, books, feed, delays, out: list) -> None:
    """Seven rules. Thresholds are the round-1 numbers. Nothing here reads 2026/27 profits."""
    _round2_pregame(game, books, out)
    if not feed or feed.get("horn") is None or game.get("strength") is None or game.get("home_close") is None:
        return
    _round2_live(game, books, feed, delays, out)


def _round2_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    home_c = _candles(books["home"])
    away_c = _candles(books["away"])
    quote_h = quote_at(home_c, action, PRE_FRESH)
    quote_a = quote_at(away_c, action, PRE_FRESH)
    home_now = trade_at(home_c, action, PRE_FRESH)
    home_day = trade_at(home_c, puck - 24 * 3600, REF_FRESH)
    prior = game.get("prior") or {}
    if home_now is not None and home_day is not None and abs(home_now - home_day) <= STALE_MOVE:
        home_b2b = prior.get("home_b2b")
        away_b2b = prior.get("away_b2b")
        if home_b2b != away_b2b and home_b2b is not None and away_b2b is not None:
            bet_home = bool(away_b2b) and not bool(home_b2b)
            usual = prior.get("home_usual") if bet_home else prior.get("away_usual")
            actual = prior.get("home_starter") if bet_home else prior.get("away_starter")
            quote = quote_h if bet_home else quote_a
            if usual and actual and str(usual) == str(actual) and tradable(quote):
                ticker = game["home_ticker"] if bet_home else game["away_ticker"]
                closes = books["home"] if bet_home else books["away"]
                out.append(_intent(
                    game, "b2b_goalie", action, deadline, ticker, "yes", quote["ask"],
                    _ml_grade(game, bet_home), closes, "yes",
                ))
    _round2_poly(game, books, action, deadline, quote_h, quote_a, out)


def _round2_poly(game, books, action, deadline, quote_h, quote_a, out: list) -> None:
    if not game.get("condition"):
        return
    home_points = [(int(row[0]), float(row[1])) for row in books["poly"]]
    away_points = [(int(row[0]), float(row[1])) for row in books.get("poly_away") or []]
    home_c = _candles(books["home"])
    away_c = _candles(books["away"])
    choices = []
    for bet_home, quote, points, side in (
        (True, quote_h, home_points, "home"),
        (False, quote_a, away_points, "away"),
    ):
        if not _thin_book(quote):
            continue
        candles = home_c if bet_home else away_c
        kalshi_trade = trade_at(candles, action, PRE_FRESH)
        poly_price = point_at(points, action, PRE_FRESH)
        if kalshi_trade is None or poly_price is None:
            continue
        if not PRICE_LO <= poly_price <= PRICE_HI:
            continue
        kalshi_cost = kalshi_trade + contract_fee(kalshi_trade, game["fee_type"])
        poly_cost = poly_price + poly_contract_fee(poly_price, game["poly_rate"])
        gap = kalshi_cost - poly_cost
        if gap >= GAP:
            choices.append((gap, bet_home, side, poly_price, points))
    if not choices:
        return
    choices.sort(reverse=True)
    _gap, bet_home, side, poly_price, points = choices[0]
    out.append({
        "id": "pm_thin",
        "poly": True,
        "poly_side": side,
        "poly_rate": game["poly_rate"],
        "game_id": game["id"],
        "season": game["season"],
        "date": game["date"],
        "action": int(action),
        "deadline": int(deadline),
        "ticker": "poly",
        "side": "yes",
        "limit": float(poly_price),
        "grade": _ml_grade(game, bet_home),
        "closes": _poly_closes(points),
        "clv_side": "yes",
        "fee_type": "",
        "clv_until": game["puck"],
        "clv_follow": False,
    })


def _round2_live(game, books, feed, delays, out: list) -> None:
    horn = feed["horn"]
    goals = feed["goals"]
    total = game.get("total")
    total_c = _candles(books["total"]) if total else []
    home_c = _candles(books["home"])
    away_c = _candles(books["away"])
    timeline = feed.get("timeline") or {}
    for end in feed["ends"]:
        if near_goal(goals, end["wall"] - 90, end["wall"]):
            continue
        action = action_time(end["wall"], delays, game["id"], f"end-{end['period']}")
        if action >= horn:
            continue
        minutes = 40.0 if end["period"] == 1 else 20.0
        model = win_model(end["home"], end["away"], game["strength"], minutes)
        _round2_moneyline(game, books, home_c, away_c, end, action, horn, model, out)
        if total and game.get("home_close") is not None and end["home"] + end["away"] <= total["line"]:
            _round2_total(game, books, total_c, end, action, horn, minutes, out)
    _round2_first(game, books, feed, home_c, away_c, delays, horn, out)
    _round2_late(game, books, feed, home_c, away_c, timeline, delays, horn, out)


def _round2_moneyline(game, books, home_c, away_c, end, action, horn, model, out: list) -> None:
    deadline = min(horn, action + FILL_WAIT)
    choices = []
    for bet_home, candles in ((True, home_c), (False, away_c)):
        quote = quote_at(candles, action, LIVE_FRESH)
        if not tradable(quote):
            continue
        fair = model if bet_home else 1.0 - model
        if fair - quote["ask"] >= GAP:
            choices.append((fair - quote["ask"], bet_home, quote))
    if end["period"] == 2 and choices:
        choices.sort(reverse=True)
        _gap, bet_home, quote = choices[0]
        ticker = game["home_ticker"] if bet_home else game["away_ticker"]
        closes = books["home"] if bet_home else books["away"]
        out.append(_intent(
            game, "intermission_p2", action, deadline, ticker, "yes", quote["ask"],
            _ml_grade(game, bet_home), closes, "yes", clv_until=horn, clv_follow=True,
        ))
    if end["home"] != end["away"]:
        trailer_home = end["home"] < end["away"]
        candles = home_c if trailer_home else away_c
        quote = quote_at(candles, action, LIVE_FRESH)
        fair = model if trailer_home else 1.0 - model
        if tradable(quote) and fair - quote["ask"] >= GAP:
            ticker = game["home_ticker"] if trailer_home else game["away_ticker"]
            closes = books["home"] if trailer_home else books["away"]
            out.append(_intent(
                game, "intermission_trail", action, deadline, ticker, "yes", quote["ask"],
                _ml_grade(game, trailer_home), closes, "yes", clv_until=horn, clv_follow=True,
            ))


def _round2_total(game, books, candles, end, action, horn, minutes, out: list) -> None:
    line = game["total"]["line"]
    fair = _shot_over(end["home"], end["away"], game["home_close"], minutes, line)
    quote = quote_at(candles, action, TOTAL_FRESH)
    if not tradable(quote):
        return
    over_gap = fair - quote["ask"]
    under_gap = None
    if quote.get("bid") is not None:
        no_ask = 1.0 - quote["bid"]
        if PRICE_LO <= no_ask <= PRICE_HI:
            under_gap = (1.0 - fair) - no_ask
    choice = None
    if over_gap >= GAP:
        choice = ("yes", quote["ask"], over_gap, "over")
    if under_gap is not None and under_gap >= GAP and (choice is None or under_gap > choice[2]):
        choice = ("no", 1.0 - quote["bid"], under_gap, "under")
    if choice is None:
        return
    side, limit, _gap, kind = choice
    out.append(_intent(
        game, "intermission_total", action, min(horn, action + FILL_WAIT), game["total"]["ticker"], side, limit,
        {"kind": kind, "result": game["total"].get("result") or "", "line": line,
         "nhl_over": (game["home_score"] + game["away_score"]) > line},
        books["total"], "yes" if side == "yes" else "no",
        fee_type=game["total_fee"], clv_until=horn, clv_follow=True,
    ))


def _round2_first(game, books, feed, home_c, away_c, delays, horn, out: list) -> None:
    previous = None
    goal = None
    for play in feed["sequence"]:
        if play["period"] > 3:
            break
        if play.get("goal") and play["period"] <= 3:
            goal = play
            break
        previous = play
    if goal is None:
        return
    before_home = previous["home"] if previous else 0
    before_away = previous["away"] if previous else 0
    if goal["home"] == before_home + 1 and goal["away"] == before_away:
        scored_home = True
    elif goal["away"] == before_away + 1 and goal["home"] == before_home:
        scored_home = False
    else:
        return
    detected = action_time(goal["wall"], delays, game["id"], "first-goal")
    action = detected + 120
    deadline = min(horn, detected + 300)
    if action >= horn or deadline <= action:
        return
    scored_c = home_c if scored_home else away_c
    before = trade_at(scored_c, goal["wall"] - 1, LIVE_FRESH)
    after = trade_at(scored_c, action, LIVE_FRESH)
    if before is None or after is None or after - before < GAP:
        return
    bet_home = not scored_home
    candles = home_c if bet_home else away_c
    quote = quote_at(candles, action, LIVE_FRESH)
    if not tradable(quote):
        return
    ticker = game["home_ticker"] if bet_home else game["away_ticker"]
    closes = books["home"] if bet_home else books["away"]
    out.append(_intent(
        game, "fade_first", action, deadline, ticker, "yes", quote["ask"],
        _ml_grade(game, bet_home), closes, "yes", clv_until=horn, clv_follow=True,
    ))


def _round2_late(game, books, feed, home_c, away_c, timeline, delays, horn, out: list) -> None:
    for play in feed["sequence"]:
        if play["period"] != 3 or play["elapsed"] < 15 * 60:
            continue
        if abs(play["home"] - play["away"]) != 1:
            continue
        code = code_at(timeline, play["period"], play["elapsed"])
        if not code:
            continue
        mult = live.situation_multipliers(code)
        if live.EMPTY_FOR in mult or live.EMPTY_AGAINST in mult:
            continue
        minutes = live.minutes_left(play["period"], play["elapsed"], "REG")
        if minutes is None or minutes < 0.5:
            continue
        action = action_time(play["wall"], delays, game["id"], f"late-{play['wall']}")
        if action >= horn:
            continue
        trailer_home = play["home"] < play["away"]
        model = win_model(play["home"], play["away"], game["strength"], minutes)
        fair = model if trailer_home else 1.0 - model
        candles = home_c if trailer_home else away_c
        quote = quote_at(candles, action, LIVE_FRESH)
        if not tradable(quote) or fair - quote["ask"] < GAP:
            continue
        ticker = game["home_ticker"] if trailer_home else game["away_ticker"]
        closes = books["home"] if trailer_home else books["away"]
        out.append(_intent(
            game, "late_trail", action, min(horn, action + FILL_WAIT), ticker, "yes", quote["ask"],
            _ml_grade(game, trailer_home), closes, "yes", clv_until=horn, clv_follow=True,
        ))
        return


def render(report: dict) -> str:
    delays = report["delays"]
    lines_out = []
    lines_out.append("# New paper rules")
    lines_out.append("")
    lines_out.append(
        "Written as a study only. The ten rules below were fixed before the 2026/27 column was used to keep or drop one. "
        "2025/26 is the season that can put a rule on the short list. 2026/27 is scored once. "
        "A short list needs at least 40 bets, a 90 percent return band above zero, and a positive close, with a close on at least 80 percent of the bets. "
        "At most three rules, the ones with the highest lower bound. A rule is recommended for the live paper log only when 2026/27 then has at least 20 bets and clears that same bar. "
        "Nothing in this file changes a frozen live rule."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    lines_out.append(
        f"The delay draws are the {delays['n']} goal delays on `paper/alerts.json` in `ice-paper` between 1 and 599 seconds. "
        f"The median is {delays['median']} seconds and the mean is {delays['mean']}."
    )
    lines_out.append("")
    lines_out.append(
        f"Coverage: {report['games']['bet_seasons']} finished regular-season games in the two seasons, "
        f"{report['games']['matched']} with a Polymarket moneyline, {report['games']['kalshi']} with a Kalshi home candle, "
        f"{report['games']['espn']} with an ESPN wall clock, {report['games']['totals']} with a Kalshi total. "
        f"{report['games']['disagreements']} total bets were dropped because the exchange and the NHL score disagreed."
    )
    lines_out.append("")
    lines_out.append(
        "Already retired, and not in this table: the goal-alert taker after a goal, the price jump after a goal, "
        "the in-game -1.5 puck line, market making, and an EPL book. "
        "The unconditional back-to-back, the road-trip moneyline, and the in-game two-book pair that summed to 92 cents were already noise. "
        "The back-to-back and the trip here are the stale-line versions, and the two-book bet is a pregame lock that needs both tapes."
    )
    lines_out.append("")
    lines_out.append("## Results")
    lines_out.append("")
    lines_out.append(
        "In-sample is 2025/26. Out-of-sample is 2026/27. Return is after the published fee, on a $1 stake. "
        "The close is the trade five minutes after an in-game fill, or the last trade before faceoff for a pregame fill, minus the price we paid. "
        "Bets per night divides by the number of dates with a finished game. "
        "Bets for a +10 percent test is how many bets the in-sample noise would need before a true +10 percent return had its 90 percent band above zero. "
        "Under 20 bets, the band is blank."
    )
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |")
    texts = dict(RULES)
    for rule_id, text in RULES:
        inn = report["in"][rule_id]
        out = report["out"][rule_id]
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
            )
        )
    lines_out.append("")
    notes = report.get("notes") or {}
    if notes:
        lines_out.append("## What the tape did")
        lines_out.append("")
        lines_out.append(
            f"The 4 cent venue gap never showed up. Across {notes['gap_quoted']} quoted sides the widest Kalshi discount, after both fees, was {notes['gap_best'] * 100:.1f} cents. "
            f"The pooled move from the 24-hour trade to the last trade before faceoff was {notes['drift_mean'] * 100:+.2f} cents on {notes['drift_n']} games, and the walk-forward mean never cleared the 1 cent floor. "
            f"Kalshi listed a 6.5 or 5.5 total for {report['games']['totals']} of the {report['games']['bet_seasons']} games. The settled total history on the public API begins 22 October 2025."
        )
        lines_out.append("")
    lines_out.append("## What to freeze")
    lines_out.append("")
    if not report["chosen"]:
        lines_out.append("2025/26 did not put any rule on the short list. Nothing here should be frozen.")
    elif not report["frozen"]:
        named = ", ".join(texts[rule_id] for rule_id in report["chosen"])
        lines_out.append(
            f"2025/26 short-listed {len(report['chosen'])} rule(s). 2026/27 did not clear the same bar, so none should be frozen. "
            f"The short list was: {named}"
        )
    else:
        lines_out.append(f"{len(report['frozen'])} rule(s) cleared both seasons. Freeze only these, and only as paper rows.")
        for rule_id in report["frozen"]:
            lines_out.append("")
            lines_out.append(texts[rule_id])
            lines_out.append("")
            lines_out.append(SHARED)
    lines_out.append("")
    lines_out.append(
        "A parallel honest-replay harness was not on this branch, so the delay, the fill, the fee, and the as-of prices are applied in `search/new_strategies.py`."
    )
    lines_out.append("")
    return "\n".join(lines_out)


def _record(row: dict) -> str:
    if not row["bets"]:
        return "0-0"
    return f"{row['wins']}-{row['losses']}"


def _night(row: dict, nights: int) -> str:
    if not nights:
        return ""
    per = row["bets"] / nights
    return f"{row['bets']} / {per:.2f}"


def _cell(summary: dict, nights: int) -> dict:
    item = dict(summary)
    item["per_night"] = None if not nights else summary["bets"] / nights
    return item


def _round3_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    for rule_id, _text in ROUND3:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND3_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND3_SEEDS[rule_id] + 100)
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND3])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND3 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict}


def consider_round3(game, books, feed, delays, out: list) -> None:
    """Seven rules near the rows that cleared the looser bar. Thresholds are not fit to 2026/27."""
    _round3_pregame(game, books, out)
    if not feed or feed.get("horn") is None or game.get("strength") is None:
        return
    _round3_special(game, books, feed, delays, out)
    _round3_horn(game, books, feed, delays, out)


def _round3_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    home_c = _candles(books["home"])
    quote = quote_at(home_c, action, PRE_FRESH)
    home_now = trade_at(home_c, action, PRE_FRESH)
    home_day = trade_at(home_c, puck - 24 * 3600, REF_FRESH)
    if home_now is None or home_day is None or abs(home_now - home_day) > STALE_MOVE or not tradable(quote):
        return
    prior = game.get("prior") or {}
    if prior.get("away_b2b") and not prior.get("home_b2b"):
        out.append(_intent(
            game, "road_b2b", action, deadline, game["home_ticker"], "yes", quote["ask"],
            _ml_grade(game, True), books["home"], "yes",
        ))
    zones = prior.get("home_zones")
    if zones is not None and zones >= 2 and prior.get("home_days") in (1, 2):
        out.append(_intent(
            game, "home_return", action, deadline, game["home_ticker"], "yes", quote["ask"],
            _ml_grade(game, True), books["home"], "yes",
        ))
    if one_zone(prior.get("zones")) and prior.get("away_days") in (1, 2):
        out.append(_intent(
            game, "travel_one_zone", action, deadline, game["home_ticker"], "yes", quote["ask"],
            _ml_grade(game, True), books["home"], "yes",
        ))


def _round3_special(game, books, feed, delays, out: list) -> None:
    horn = feed["horn"]
    goals = feed["goals"]
    timeline = feed.get("timeline") or {}
    home_c = _candles(books["home"])
    away_c = _candles(books["away"])
    previous = (1.0, 1.0)
    previous_five = None
    for play in feed["sequence"]:
        if play["period"] not in (1, 2, 3):
            continue
        code = code_at(timeline, play["period"], play["elapsed"])
        mult = live.situation_multipliers(code)
        if previous == (1.0, 1.0) and (mult[0] == live.PP_RATE or mult[1] == live.PP_RATE):
            # The killing team is the side that is not on the power play.
            home_pp = mult[0] == live.PP_RATE
            _special_side(
                game, books, play, delays, horn, goals, not home_pp, mult,
                "penalty_kill", f"pk-{play['wall']}", out, home_c, away_c, use_delta=False,
            )
        five = five_skater_side(code)
        if five is not None and previous_five is None:
            home_five = bool(five)
            advantage = (live.PP_RATE, live.PK_RATE) if home_five else (live.PK_RATE, live.PP_RATE)
            _special_side(
                game, books, play, delays, horn, goals, home_five, advantage,
                "five_on_three", f"five-{play['wall']}", out, home_c, away_c, use_delta=True,
            )
        previous = mult
        previous_five = five


def _special_side(game, books, play, delays, horn, goals, bet_home, mult, rule_id, key, out, home_c, away_c, use_delta: bool) -> None:
    if near_goal(goals, play["wall"] - 120, play["wall"]):
        return
    action = action_time(play["wall"], delays, game["id"], key)
    if action >= horn:
        return
    minutes = live.minutes_left(play["period"], play["elapsed"], "REG")
    if minutes is None or minutes < 1:
        return
    base = win_model(play["home"], play["away"], game["strength"], minutes)
    boosted = win_model(play["home"], play["away"], game["strength"], minutes, mult[0], mult[1])
    fair = boosted if bet_home else 1.0 - boosted
    even = base if bet_home else 1.0 - base
    if use_delta:
        if fair - even < GAP:
            return
    candles = home_c if bet_home else away_c
    pre = trade_at(candles, play["wall"] - 1, LIVE_FRESH)
    quote = quote_at(candles, action, LIVE_FRESH)
    if pre is None or not tradable(quote):
        return
    if abs(quote["ask"] - pre) > STALE_MOVE:
        return
    if not use_delta and fair - quote["ask"] < GAP:
        return
    ticker = game["home_ticker"] if bet_home else game["away_ticker"]
    closes = books["home"] if bet_home else books["away"]
    out.append(_intent(
        game, rule_id, action, min(horn, action + FILL_WAIT), ticker, "yes", quote["ask"],
        _ml_grade(game, bet_home), closes, "yes", clv_until=horn, clv_follow=True,
    ))


def _round3_horn(game, books, feed, delays, out: list) -> None:
    horn = feed["horn"]
    goals = feed["goals"]
    timeline = feed.get("timeline") or {}
    home_c = _candles(books["home"])
    away_c = _candles(books["away"])
    home_points = [(int(row[0]), float(row[1])) for row in books["poly"]]
    away_points = [(int(row[0]), float(row[1])) for row in books.get("poly_away") or []]
    for end in feed["ends"]:
        if near_goal(goals, end["wall"] - 90, end["wall"]):
            continue
        action = action_time(end["wall"], delays, game["id"], f"end-{end['period']}")
        if action >= horn:
            continue
        minutes = 40.0 if end["period"] == 1 else 20.0
        model = win_model(end["home"], end["away"], game["strength"], minutes)
        code = code_at(timeline, end["period"], 20 * 60)
        mult = live.situation_multipliers(code)
        if mult[0] == live.PP_RATE or mult[1] == live.PP_RATE:
            bet_home = mult[0] == live.PP_RATE
            candles = home_c if bet_home else away_c
            quote = quote_at(candles, action, LIVE_FRESH)
            fair = model if bet_home else 1.0 - model
            if tradable(quote) and fair - quote["ask"] >= GAP:
                ticker = game["home_ticker"] if bet_home else game["away_ticker"]
                closes = books["home"] if bet_home else books["away"]
                out.append(_intent(
                    game, "pp_horn", action, min(horn, action + FILL_WAIT), ticker, "yes", quote["ask"],
                    _ml_grade(game, bet_home), closes, "yes", clv_until=horn, clv_follow=True,
                ))
        if not game.get("condition"):
            continue
        choices = []
        for bet_home, points, side in ((True, home_points, "home"), (False, away_points, "away")):
            price = point_at(points, action, LIVE_FRESH)
            if price is None or not PRICE_LO <= price <= PRICE_HI:
                continue
            fair = model if bet_home else 1.0 - model
            if fair - price >= GAP:
                choices.append((fair - price, bet_home, side, price, points))
        if not choices:
            continue
        choices.sort(reverse=True)
        _gap, bet_home, side, price, points = choices[0]
        out.append({
            "id": "intermission_poly",
            "poly": True,
            "poly_side": side,
            "poly_rate": game.get("poly_rate") or 0.0,
            "game_id": game["id"],
            "season": game["season"],
            "date": game["date"],
            "action": int(action),
            "deadline": int(min(horn, action + FILL_WAIT)),
            "ticker": "poly",
            "side": "yes",
            "limit": float(price),
            "grade": _ml_grade(game, bet_home),
            "closes": _poly_closes(points),
            "clv_side": "yes",
            "fee_type": "",
            "clv_until": int(horn),
            "clv_follow": True,
        })


def five_skater_side(code):
    """Home has five against three, or away does. None when it is not five-on-three."""
    text = str(code or "").strip()
    if text.isdigit() and len(text) < 4:
        text = text.zfill(4)
    if len(text) != 4 or not text.isdigit():
        return None
    away_goalie, away_skaters, home_skaters, home_goalie = (int(text[0]), int(text[1]), int(text[2]), int(text[3]))
    if away_goalie != 1 or home_goalie != 1:
        return None
    if home_skaters == 5 and away_skaters == 3:
        return True
    if away_skaters == 5 and home_skaters == 3:
        return False
    return None


def one_zone(zones) -> bool:
    """A one-hour trip. The frozen travel rule already takes two hours or more."""
    return zones is not None and 1 <= zones < 2


def _round4_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    for rule_id, _text in ROUND4:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND4_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND4_SEEDS[rule_id] + 100)
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND4])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND4 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict}


def consider_round4(game, books, feed, delays, out: list) -> None:
    """Five rules that are not in the earlier tables. Thresholds are not fit to 2026/27."""
    _round4_pregame(game, books, out)
    _round4_tied(game, books, feed, delays, out)


def _round4_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    home_c = _candles(books["home"])
    away_c = _candles(books["away"])
    quote_h = quote_at(home_c, action, PRE_FRESH)
    quote_a = quote_at(away_c, action, PRE_FRESH)
    home_now = trade_at(home_c, action, PRE_FRESH)
    home_day = trade_at(home_c, puck - 24 * 3600, REF_FRESH)
    if home_now is None or home_day is None or abs(home_now - home_day) > STALE_MOVE:
        return
    prior = game.get("prior") or {}
    if tradable(quote_h) and flew_east(prior.get("east_hours")) and prior.get("away_days") in (1, 2):
        out.append(_intent(
            game, "eastbound", action, deadline, game["home_ticker"], "yes", quote_h["ask"],
            _ml_grade(game, True), books["home"], "yes",
        ))
    if (
        tradable(quote_h)
        and (prior.get("away_recent") or 0) >= 3
        and (prior.get("home_recent") or 0) <= 1
    ):
        out.append(_intent(
            game, "schedule_density", action, deadline, game["home_ticker"], "yes", quote_h["ask"],
            _ml_grade(game, True), books["home"], "yes",
        ))
    if tradable(quote_h) and 0.20 - 1e-9 <= quote_h["ask"] <= 0.40 + 1e-9:
        out.append(_intent(
            game, "home_dog", action, deadline, game["home_ticker"], "yes", quote_h["ask"],
            _ml_grade(game, True), books["home"], "yes",
        ))
    if tradable(quote_a) and 0.55 - 1e-9 <= quote_a["ask"] <= 0.70 + 1e-9:
        out.append(_intent(
            game, "road_favorite", action, deadline, game["away_ticker"], "yes", quote_a["ask"],
            _ml_grade(game, False), books["away"], "yes",
        ))


def _round4_tied(game, books, feed, delays, out: list) -> None:
    if not feed or feed.get("horn") is None or game.get("strength") is None:
        return
    horn = feed["horn"]
    goals = feed["goals"]
    home_c = _candles(books["home"])
    away_c = _candles(books["away"])
    for end in feed["ends"]:
        if end["period"] != 2 or end["home"] != end["away"]:
            continue
        if near_goal(goals, end["wall"] - 90, end["wall"]):
            continue
        action = action_time(end["wall"], delays, game["id"], "tied-p2")
        if action >= horn:
            continue
        model = win_model(end["home"], end["away"], game["strength"], 20.0)
        choices = []
        for bet_home, candles in ((True, home_c), (False, away_c)):
            quote = quote_at(candles, action, LIVE_FRESH)
            if not tradable(quote):
                continue
            fair = model if bet_home else 1.0 - model
            if fair - quote["ask"] >= GAP:
                choices.append((fair - quote["ask"], bet_home, quote))
        if not choices:
            continue
        choices.sort(reverse=True)
        _gap, bet_home, quote = choices[0]
        ticker = game["home_ticker"] if bet_home else game["away_ticker"]
        closes = books["home"] if bet_home else books["away"]
        out.append(_intent(
            game, "tied_p2", action, min(horn, action + FILL_WAIT), ticker, "yes", quote["ask"],
            _ml_grade(game, bet_home), closes, "yes", clv_until=horn, clv_follow=True,
        ))


def _round5_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND5:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND5_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND5_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND5])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND5 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round5(game, books, feed, delays, out: list) -> None:
    """Five broad rules that are not in the earlier tables. Thresholds are not fit to 2026/27."""
    _round5_pregame(game, books, out)
    _round5_p2(game, books, feed, delays, out)


def _round5_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    home_c = _candles(books["home"])
    quote_h = quote_at(home_c, action, PRE_FRESH)
    home_now = trade_at(home_c, action, PRE_FRESH)
    home_day = trade_at(home_c, puck - 24 * 3600, REF_FRESH)
    stale = home_now is not None and home_day is not None and abs(home_now - home_day) <= STALE_MOVE
    prior = game.get("prior") or {}
    if stale and tradable(quote_h) and in_band(quote_h["ask"], FAVORITE_LO, FAVORITE_HI):
        out.append(_intent(
            game, "home_favorite", action, deadline, game["home_ticker"], "yes", quote_h["ask"],
            _ml_grade(game, True), books["home"], "yes",
        ))
    if stale and tradable(quote_h) and neither_played_yesterday(prior):
        out.append(_intent(
            game, "rested_home", action, deadline, game["home_ticker"], "yes", quote_h["ask"],
            _ml_grade(game, True), books["home"], "yes",
        ))
    if stale and tradable(quote_h) and both_usual_starters(prior):
        out.append(_intent(
            game, "usual_starters", action, deadline, game["home_ticker"], "yes", quote_h["ask"],
            _ml_grade(game, True), books["home"], "yes",
        ))
    total = game.get("total")
    if not total:
        return
    total_c = _candles(books["total"])
    quote_t = quote_at(total_c, action, PRE_FRESH)
    if not tradable(quote_t) or not in_band(quote_t["ask"], OVER_LO, OVER_HI):
        return
    line = total["line"]
    out.append(_intent(
        game, "pregame_over", action, deadline, total["ticker"], "yes", quote_t["ask"],
        {"kind": "over", "result": total.get("result") or "", "line": line, "nhl_over": (game["home_score"] + game["away_score"]) > line},
        books["total"], "yes", fee_type=game["total_fee"],
    ))


def _round5_p2(game, books, feed, delays, out: list) -> None:
    if not feed or feed.get("horn") is None or game.get("strength") is None:
        return
    horn = feed["horn"]
    play = None
    for item in feed["sequence"]:
        if item["period"] == 2 and item["elapsed"] >= 10 * 60:
            play = item
            break
    if play is None or near_goal(feed["goals"], play["wall"] - 120, play["wall"]):
        return
    action = action_time(play["wall"], delays, game["id"], "p2-ten")
    if action >= horn:
        return
    model = win_model(play["home"], play["away"], game["strength"], 30.0)
    home_c = _candles(books["home"])
    away_c = _candles(books["away"])
    choices = []
    for bet_home, candles in ((True, home_c), (False, away_c)):
        quote = quote_at(candles, action, LIVE_FRESH)
        if not tradable(quote):
            continue
        fair = model if bet_home else 1.0 - model
        if fair - quote["ask"] >= GAP:
            choices.append((fair - quote["ask"], bet_home, quote))
    if not choices:
        return
    choices.sort(reverse=True)
    _gap, bet_home, quote = choices[0]
    ticker = game["home_ticker"] if bet_home else game["away_ticker"]
    closes = books["home"] if bet_home else books["away"]
    out.append(_intent(
        game, "p2_ten", action, min(horn, action + FILL_WAIT), ticker, "yes", quote["ask"],
        _ml_grade(game, bet_home), closes, "yes", clv_until=horn, clv_follow=True,
    ))


def _round6_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND6:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND6_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND6_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND6])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND6 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round6(game, books, out: list) -> None:
    """Five broad rules that are not in the earlier tables. Thresholds are not fit to 2026/27."""
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    home_c = _candles(books["home"])
    away_c = _candles(books["away"])
    quote_h = quote_at(home_c, action, PRE_FRESH)
    quote_a = quote_at(away_c, action, PRE_FRESH)
    home_now = trade_at(home_c, action, PRE_FRESH)
    home_day = trade_at(home_c, puck - 24 * 3600, REF_FRESH)
    stale = home_now is not None and home_day is not None and abs(home_now - home_day) <= STALE_MOVE
    if stale and tradable(quote_a) and in_band(quote_a["ask"], DOG_LO, DOG_HI):
        out.append(_intent(
            game, "away_dog", action, deadline, game["away_ticker"], "yes", quote_a["ask"],
            _ml_grade(game, False), books["away"], "yes",
        ))
    if stale and tradable(quote_h) and pickem_ask(quote_h["ask"]):
        out.append(_intent(
            game, "home_pickem", action, deadline, game["home_ticker"], "yes", quote_h["ask"],
            _ml_grade(game, True), books["home"], "yes",
        ))
    if price_dipped(home_now, home_day) and tradable(quote_h):
        out.append(_intent(
            game, "home_dip", action, deadline, game["home_ticker"], "yes", quote_h["ask"],
            _ml_grade(game, True), books["home"], "yes",
        ))
    if is_saturday(game["date"]) and tradable(quote_h):
        out.append(_intent(
            game, "saturday_home", action, deadline, game["home_ticker"], "yes", quote_h["ask"],
            _ml_grade(game, True), books["home"], "yes",
        ))
    total = game.get("total")
    if not total:
        return
    quote_t = quote_at(_candles(books["total"]), action, PRE_FRESH)
    under = no_side_ask(quote_t)
    if under is None or not in_band(under, OVER_LO, OVER_HI):
        return
    line = total["line"]
    out.append(_intent(
        game, "pregame_under", action, deadline, total["ticker"], "no", under,
        {"kind": "under", "result": total.get("result") or "", "line": line, "nhl_over": (game["home_score"] + game["away_score"]) > line},
        books["total"], "no", fee_type=game["total_fee"],
    ))


def _round7_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND7:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND7_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND7_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND7])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND7 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round7(game, books, feed, delays, out: list) -> None:
    """Five broad rules that are not in the earlier tables. Thresholds are not fit to 2026/27."""
    _round7_pregame(game, books, out)
    _round7_horn(game, books, feed, delays, out)
    _round7_p3(game, books, feed, delays, out)


def _round7_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    home_c = _candles(books["home"])
    away_c = _candles(books["away"])
    quote_h = quote_at(home_c, action, PRE_FRESH)
    quote_a = quote_at(away_c, action, PRE_FRESH)
    home_now = trade_at(home_c, action, PRE_FRESH)
    home_day = trade_at(home_c, puck - 24 * 3600, REF_FRESH)
    if is_thursday(game["date"]) and tradable(quote_h):
        out.append(_intent(
            game, "thursday_home", action, deadline, game["home_ticker"], "yes", quote_h["ask"],
            _ml_grade(game, True), books["home"], "yes",
        ))
    if is_saturday(game["date"]) and tradable(quote_a):
        out.append(_intent(
            game, "saturday_away", action, deadline, game["away_ticker"], "yes", quote_a["ask"],
            _ml_grade(game, False), books["away"], "yes",
        ))
    if price_rose(home_now, home_day) and tradable(quote_a):
        out.append(_intent(
            game, "fade_rise", action, deadline, game["away_ticker"], "yes", quote_a["ask"],
            _ml_grade(game, False), books["away"], "yes",
        ))


def _round7_horn(game, books, feed, delays, out: list) -> None:
    total = game.get("total")
    if not total or not feed or feed.get("horn") is None:
        return
    horn = feed["horn"]
    total_c = _candles(books["total"])
    line = total["line"]
    for end in feed["ends"]:
        if end["period"] not in (1, 2):
            continue
        goals = _period_goals(feed, end)
        if goals is None or goals < 2:
            continue
        if near_goal(feed["goals"], end["wall"] - 90, end["wall"]):
            continue
        action = action_time(end["wall"], delays, game["id"], f"under2-{end['period']}")
        if action >= horn:
            continue
        under = no_side_ask(quote_at(total_c, action, TOTAL_FRESH))
        if under is None:
            continue
        out.append(_intent(
            game, "scoring_under", action, min(horn, action + FILL_WAIT), total["ticker"], "no", under,
            {"kind": "under", "result": total.get("result") or "", "line": line, "nhl_over": (game["home_score"] + game["away_score"]) > line},
            books["total"], "no", fee_type=game["total_fee"], clv_until=horn, clv_follow=True,
        ))


def _round7_p3(game, books, feed, delays, out: list) -> None:
    if not feed or feed.get("horn") is None or game.get("strength") is None:
        return
    horn = feed["horn"]
    play = None
    for item in feed["sequence"]:
        if item["period"] == 3 and item["elapsed"] >= 10 * 60:
            play = item
            break
    if play is None or near_goal(feed["goals"], play["wall"] - 120, play["wall"]):
        return
    action = action_time(play["wall"], delays, game["id"], "p3-ten")
    if action >= horn:
        return
    model = win_model(play["home"], play["away"], game["strength"], 10.0)
    choices = []
    for bet_home, candles in ((True, _candles(books["home"])), (False, _candles(books["away"]))):
        quote = quote_at(candles, action, LIVE_FRESH)
        if not tradable(quote):
            continue
        fair = model if bet_home else 1.0 - model
        if fair - quote["ask"] >= GAP:
            choices.append((fair - quote["ask"], bet_home, quote))
    if not choices:
        return
    choices.sort(reverse=True)
    _gap, bet_home, quote = choices[0]
    ticker = game["home_ticker"] if bet_home else game["away_ticker"]
    closes = books["home"] if bet_home else books["away"]
    out.append(_intent(
        game, "p3_ten", action, min(horn, action + FILL_WAIT), ticker, "yes", quote["ask"],
        _ml_grade(game, bet_home), closes, "yes", clv_until=horn, clv_follow=True,
    ))


def _round8_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND8:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND8_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND8_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND8])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND8 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round8(game, books, feed, delays, out: list) -> None:
    """Five broad rules that are not in the earlier tables. Thresholds are not fit to 2026/27."""
    _round8_pregame(game, books, out)
    _round8_live(game, books, feed, delays, out)


def _round8_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    if is_october(game["date"]):
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "october_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if is_tuesday(game["date"]):
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "tuesday_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))


def _round8_live(game, books, feed, delays, out: list) -> None:
    if not feed or feed.get("horn") is None:
        return
    horn = feed["horn"]
    home_c = _candles(books["home"])
    away_c = _candles(books["away"])
    for end in feed["ends"]:
        if near_goal(feed["goals"], end["wall"] - 90, end["wall"]):
            continue
        action = action_time(end["wall"], delays, game["id"], f"r8-{end['period']}")
        if action >= horn:
            continue
        margin = end["home"] - end["away"]
        if end["period"] == 1:
            quote = quote_at(home_c, action, LIVE_FRESH)
            if tradable(quote):
                out.append(_intent(
                    game, "p1_home", action, min(horn, action + FILL_WAIT), game["home_ticker"], "yes", quote["ask"],
                    _ml_grade(game, True), books["home"], "yes", clv_until=horn, clv_follow=True,
                ))
            if abs(margin) == 1:
                bet_home = margin < 0
                candles = home_c if bet_home else away_c
                trailer = quote_at(candles, action, LIVE_FRESH)
                if tradable(trailer):
                    ticker = game["home_ticker"] if bet_home else game["away_ticker"]
                    closes = books["home"] if bet_home else books["away"]
                    out.append(_intent(
                        game, "p1_trailer", action, min(horn, action + FILL_WAIT), ticker, "yes", trailer["ask"],
                        _ml_grade(game, bet_home), closes, "yes", clv_until=horn, clv_follow=True,
                    ))
        if end["period"] == 2 and abs(margin) >= 2:
            bet_home = margin > 0
            candles = home_c if bet_home else away_c
            quote = quote_at(candles, action, LIVE_FRESH)
            if not tradable(quote):
                continue
            ticker = game["home_ticker"] if bet_home else game["away_ticker"]
            closes = books["home"] if bet_home else books["away"]
            out.append(_intent(
                game, "lead2", action, min(horn, action + FILL_WAIT), ticker, "yes", quote["ask"],
                _ml_grade(game, bet_home), closes, "yes", clv_until=horn, clv_follow=True,
            ))


def _round9_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND9:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND9_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND9_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND9])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND9 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round9(game, books, feed, delays, out: list) -> None:
    """Five broad rules that are not in the earlier tables. Thresholds are not fit to 2026/27."""
    _round9_pregame(game, books, out)
    _round9_live(game, books, feed, delays, out)


def _round9_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
    if not tradable(quote):
        return
    prior = game.get("prior") or {}
    if is_tuesday(game["date"]):
        out.append(_intent(
            game, "tuesday_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
            _ml_grade(game, True), books["home"], "yes",
        ))
    if same_division(game["home_abbrev"], game["away_abbrev"]):
        out.append(_intent(
            game, "division_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
            _ml_grade(game, True), books["home"], "yes",
        ))
    if rested_three(prior.get("home_days")):
        out.append(_intent(
            game, "home_rest3", action, deadline, game["home_ticker"], "yes", quote["ask"],
            _ml_grade(game, True), books["home"], "yes",
        ))


def _round9_live(game, books, feed, delays, out: list) -> None:
    if not feed or feed.get("horn") is None:
        return
    horn = feed["horn"]
    home_c = _candles(books["home"])
    away_c = _candles(books["away"])
    ends = [end for end in feed["ends"] if end["period"] == 1]
    for play in feed["sequence"]:
        if play["kind"] == "Period End" and play["period"] == 3:
            ends.append(play)
    for end in ends:
        if near_goal(feed["goals"], end["wall"] - 90, end["wall"]):
            continue
        action = action_time(end["wall"], delays, game["id"], f"r9-{end['period']}")
        if action >= horn:
            continue
        margin = end["home"] - end["away"]
        if end["period"] == 1 and abs(margin) == 1:
            bet_home = margin > 0
            candles = home_c if bet_home else away_c
            quote = quote_at(candles, action, LIVE_FRESH)
            if not tradable(quote):
                continue
            ticker = game["home_ticker"] if bet_home else game["away_ticker"]
            closes = books["home"] if bet_home else books["away"]
            out.append(_intent(
                game, "p1_leader", action, min(horn, action + FILL_WAIT), ticker, "yes", quote["ask"],
                _ml_grade(game, bet_home), closes, "yes", clv_until=horn, clv_follow=True,
            ))
        if end["period"] == 3 and margin == 0:
            quote = quote_at(home_c, action, LIVE_FRESH)
            if not tradable(quote):
                continue
            out.append(_intent(
                game, "tied_reg", action, min(horn, action + FILL_WAIT), game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes", clv_until=horn, clv_follow=True,
            ))


def _round10_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND10:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND10_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND10_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND10])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND10 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round10(game, books, feed, delays, out: list) -> None:
    """Five broad rules that are not in the earlier tables. Thresholds are not fit to 2026/27."""
    _round10_pregame(game, books, out)
    _round10_live(game, books, feed, delays, out)


def _round10_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    prior = game.get("prior") or {}
    if is_thursday(game["date"]):
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "thursday_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if is_november(game["date"]):
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "november_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if rested_three(prior.get("away_days")):
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "away_rest3", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))


def _round10_live(game, books, feed, delays, out: list) -> None:
    if not feed or feed.get("horn") is None:
        return
    horn = feed["horn"]
    home_c = _candles(books["home"])
    away_c = _candles(books["away"])
    for end in feed["ends"]:
        if end["period"] not in (1, 2):
            continue
        if near_goal(feed["goals"], end["wall"] - 90, end["wall"]):
            continue
        action = action_time(end["wall"], delays, game["id"], f"r10-{end['period']}")
        if action >= horn:
            continue
        margin = end["home"] - end["away"]
        deadline = min(horn, action + FILL_WAIT)
        if end["period"] == 2 and abs(margin) == 1:
            bet_home = margin > 0
            candles = home_c if bet_home else away_c
            quote = quote_at(candles, action, LIVE_FRESH)
            if not tradable(quote):
                continue
            ticker = game["home_ticker"] if bet_home else game["away_ticker"]
            closes = books["home"] if bet_home else books["away"]
            out.append(_intent(
                game, "p2_one", action, deadline, ticker, "yes", quote["ask"],
                _ml_grade(game, bet_home), closes, "yes", clv_until=horn, clv_follow=True,
            ))
        if end["period"] == 1 and margin == 0:
            quote = quote_at(home_c, action, LIVE_FRESH)
            if not tradable(quote):
                continue
            out.append(_intent(
                game, "p1_tied", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes", clv_until=horn, clv_follow=True,
            ))


def _round11_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND11:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND11_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND11_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND11])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND11 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round11(game, books, feed, delays, out: list) -> None:
    """Five broad rules that are not in the earlier tables. Thresholds are not fit to 2026/27."""
    _round11_pregame(game, books, out)
    _round11_live(game, books, feed, delays, out)


def _round11_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    if is_wednesday(game["date"]):
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "wednesday_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if is_sunday(game["date"]):
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "sunday_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if is_december(game["date"]):
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "december_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if different_conference(game["home_abbrev"], game["away_abbrev"]):
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "inter_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))


def _round11_live(game, books, feed, delays, out: list) -> None:
    if not feed or feed.get("horn") is None:
        return
    horn = feed["horn"]
    home_c = _candles(books["home"])
    away_c = _candles(books["away"])
    for end in feed["ends"]:
        if end["period"] != 2:
            continue
        if near_goal(feed["goals"], end["wall"] - 90, end["wall"]):
            continue
        action = action_time(end["wall"], delays, game["id"], "r11-2")
        if action >= horn:
            continue
        margin = end["home"] - end["away"]
        if abs(margin) != 1:
            continue
        bet_home = margin < 0
        candles = home_c if bet_home else away_c
        quote = quote_at(candles, action, LIVE_FRESH)
        if not tradable(quote):
            continue
        ticker = game["home_ticker"] if bet_home else game["away_ticker"]
        closes = books["home"] if bet_home else books["away"]
        out.append(_intent(
            game, "p2_trailer", action, min(horn, action + FILL_WAIT), ticker, "yes", quote["ask"],
            _ml_grade(game, bet_home), closes, "yes", clv_until=horn, clv_follow=True,
        ))


def _round12_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND12:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND12_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND12_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND12])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND12 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round12(game, books, feed, delays, out: list) -> None:
    """Five broad rules that are not in the earlier tables. Thresholds are not fit to 2026/27."""
    _round12_pregame(game, books, out)
    _round12_live(game, books, feed, delays, out)


def _round12_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    prior = game.get("prior") or {}
    if is_monday(game["date"]):
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "monday_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if is_sunday(game["date"]):
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "sunday_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if conference_not_division(game["home_abbrev"], game["away_abbrev"]):
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "conf_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if rested_two(prior.get("away_days")):
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "away_two", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))


def _round12_live(game, books, feed, delays, out: list) -> None:
    if not feed or feed.get("horn") is None:
        return
    horn = feed["horn"]
    home_c = _candles(books["home"])
    for end in feed["ends"]:
        if end["period"] != 2:
            continue
        if near_goal(feed["goals"], end["wall"] - 90, end["wall"]):
            continue
        if end["home"] != end["away"]:
            continue
        action = action_time(end["wall"], delays, game["id"], "r12-2")
        if action >= horn:
            continue
        quote = quote_at(home_c, action, LIVE_FRESH)
        if not tradable(quote):
            continue
        out.append(_intent(
            game, "p2_tied", action, min(horn, action + FILL_WAIT), game["home_ticker"], "yes", quote["ask"],
            _ml_grade(game, True), books["home"], "yes", clv_until=horn, clv_follow=True,
        ))


def _round13_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND13:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND13_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND13_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND13])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND13 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round13(game, books, out: list) -> None:
    """Five broad rules that are not in the earlier tables. Thresholds are not fit to 2026/27."""
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    prior = game.get("prior") or {}
    if is_monday(game["date"]):
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "monday_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if is_wednesday(game["date"]):
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "wednesday_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if is_friday(game["date"]):
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "friday_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if rested_two(prior.get("home_days")):
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "home_two", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if is_november(game["date"]):
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "november_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))


def _round14_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND14:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND14_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND14_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND14])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND14 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round14(game, books, feed, delays, out: list) -> None:
    """Five broad rules that are not in the earlier tables. Thresholds are not fit to 2026/27."""
    _round14_pregame(game, books, out)
    _round14_p2(game, books, feed, delays, out)


def _round14_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    if is_friday(game["date"]):
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "friday_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if is_october(game["date"]):
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "october_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if is_december(game["date"]):
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "december_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if same_division(game["home_abbrev"], game["away_abbrev"]):
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "division_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))


def _round14_p2(game, books, feed, delays, out: list) -> None:
    if not feed or feed.get("horn") is None:
        return
    horn = feed["horn"]
    play = None
    for item in feed["sequence"]:
        if item["period"] == 2 and item["elapsed"] >= 10 * 60:
            play = item
            break
    if play is None or near_goal(feed["goals"], play["wall"] - 120, play["wall"]):
        return
    action = action_time(play["wall"], delays, game["id"], "r14-p2")
    if action >= horn:
        return
    quote = quote_at(_candles(books["home"]), action, LIVE_FRESH)
    if not tradable(quote):
        return
    out.append(_intent(
        game, "p2_ten_home", action, min(horn, action + FILL_WAIT), game["home_ticker"], "yes", quote["ask"],
        _ml_grade(game, True), books["home"], "yes", clv_until=horn, clv_follow=True,
    ))


def _round15_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND15:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND15_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND15_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND15])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND15 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round15(game, books, feed, delays, out: list) -> None:
    """Five broad rules that are not in the earlier tables. Thresholds are not fit to 2026/27."""
    _round15_pregame(game, books, out)
    _round15_live(game, books, feed, delays, out)


def _round15_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    if in_division(game["home_abbrev"], "Atlantic"):
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "atlantic_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if different_conference(game["home_abbrev"], game["away_abbrev"]):
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "inter_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))


def _round15_clock(game, books, feed, delays, out: list, period: int, rule_id: str) -> None:
    if not feed or feed.get("horn") is None:
        return
    horn = feed["horn"]
    play = None
    for item in feed["sequence"]:
        if item["period"] == period and item["elapsed"] >= 10 * 60:
            play = item
            break
    if play is None or near_goal(feed["goals"], play["wall"] - 120, play["wall"]):
        return
    action = action_time(play["wall"], delays, game["id"], f"r15-p{period}")
    if action >= horn:
        return
    quote = quote_at(_candles(books["home"]), action, LIVE_FRESH)
    if not tradable(quote):
        return
    out.append(_intent(
        game, rule_id, action, min(horn, action + FILL_WAIT), game["home_ticker"], "yes", quote["ask"],
        _ml_grade(game, True), books["home"], "yes", clv_until=horn, clv_follow=True,
    ))


def _round15_live(game, books, feed, delays, out: list) -> None:
    _round15_clock(game, books, feed, delays, out, 1, "p1_ten_home")
    _round15_clock(game, books, feed, delays, out, 3, "p3_ten_home")
    if not feed or feed.get("horn") is None:
        return
    horn = feed["horn"]
    for end in feed["ends"]:
        if end["period"] != 1:
            continue
        if near_goal(feed["goals"], end["wall"] - 90, end["wall"]):
            continue
        action = action_time(end["wall"], delays, game["id"], "r15-1")
        if action >= horn:
            continue
        quote = quote_at(_candles(books["away"]), action, LIVE_FRESH)
        if not tradable(quote):
            continue
        out.append(_intent(
            game, "p1_away", action, min(horn, action + FILL_WAIT), game["away_ticker"], "yes", quote["ask"],
            _ml_grade(game, False), books["away"], "yes", clv_until=horn, clv_follow=True,
        ))


def _round16_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND16:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND16_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND16_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND16])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND16 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round16(game, books, feed, delays, out: list) -> None:
    """Five broad rules that are not in the earlier tables. Thresholds are not fit to 2026/27."""
    _round16_pregame(game, books, out)
    _round16_live(game, books, feed, delays, out)


def _round16_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    if in_division(game["home_abbrev"], "Metropolitan"):
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "metro_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if in_division(game["away_abbrev"], "Pacific"):
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "pacific_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if conference_not_division(game["home_abbrev"], game["away_abbrev"]):
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "conf_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))


def _round16_live(game, books, feed, delays, out: list) -> None:
    if not feed or feed.get("horn") is None:
        return
    horn = feed["horn"]
    away_c = _candles(books["away"])
    home_c = _candles(books["home"])
    for end in feed["ends"]:
        if end["period"] != 2:
            continue
        if near_goal(feed["goals"], end["wall"] - 90, end["wall"]):
            continue
        action = action_time(end["wall"], delays, game["id"], "r16-2")
        if action >= horn:
            continue
        quote = quote_at(away_c, action, LIVE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "p2_away", action, min(horn, action + FILL_WAIT), game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes", clv_until=horn, clv_follow=True,
            ))
        margin = end["home"] - end["away"]
        if abs(margin) < 2:
            continue
        bet_home = margin < 0
        candles = home_c if bet_home else away_c
        quote = quote_at(candles, action, LIVE_FRESH)
        if not tradable(quote):
            continue
        ticker = game["home_ticker"] if bet_home else game["away_ticker"]
        closes = books["home"] if bet_home else books["away"]
        out.append(_intent(
            game, "lead2_trailer", action, min(horn, action + FILL_WAIT), ticker, "yes", quote["ask"],
            _ml_grade(game, bet_home), closes, "yes", clv_until=horn, clv_follow=True,
        ))


def _round17_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND17:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND17_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND17_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND17])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND17 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round17(game, books, out: list) -> None:
    """Five division sides that are not in the earlier tables. Thresholds are not fit to 2026/27."""
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    if in_division(game["home_abbrev"], "Central"):
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "central_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if in_division(game["home_abbrev"], "Pacific"):
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "pacific_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if in_division(game["away_abbrev"], "Atlantic"):
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "atlantic_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if in_division(game["away_abbrev"], "Central"):
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "central_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if in_division(game["away_abbrev"], "Metropolitan"):
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "metro_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))


def _round18_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND18:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND18_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND18_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND18])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND18 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round18(game, books, feed, delays, out: list) -> None:
    """Five broad rules that are not in the earlier tables. Thresholds are not fit to 2026/27."""
    _round18_pregame(game, books, out)
    _round18_live(game, books, feed, delays, out)


def _round18_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
    if tradable(quote):
        out.append(_intent(
            game, "any_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
            _ml_grade(game, True), books["home"], "yes",
        ))


def _round18_clock_away(game, books, feed, delays, out: list) -> None:
    if not feed or feed.get("horn") is None:
        return
    horn = feed["horn"]
    play = None
    for item in feed["sequence"]:
        if item["period"] == 1 and item["elapsed"] >= 10 * 60:
            play = item
            break
    if play is None or near_goal(feed["goals"], play["wall"] - 120, play["wall"]):
        return
    action = action_time(play["wall"], delays, game["id"], "r18-p1")
    if action >= horn:
        return
    quote = quote_at(_candles(books["away"]), action, LIVE_FRESH)
    if not tradable(quote):
        return
    out.append(_intent(
        game, "p1_ten_away", action, min(horn, action + FILL_WAIT), game["away_ticker"], "yes", quote["ask"],
        _ml_grade(game, False), books["away"], "yes", clv_until=horn, clv_follow=True,
    ))


def _round18_live(game, books, feed, delays, out: list) -> None:
    _round18_clock_away(game, books, feed, delays, out)
    if not feed or feed.get("horn") is None:
        return
    horn = feed["horn"]
    home_c = _candles(books["home"])
    away_c = _candles(books["away"])
    ends = list(feed["ends"])
    for play in feed["sequence"]:
        if play["kind"] == "Period End" and play["period"] == 3:
            ends.append(play)
    for end in ends:
        if near_goal(feed["goals"], end["wall"] - 90, end["wall"]):
            continue
        if end["period"] == 2:
            action = action_time(end["wall"], delays, game["id"], "r18-2")
            if action < horn:
                quote = quote_at(home_c, action, LIVE_FRESH)
                if tradable(quote):
                    out.append(_intent(
                        game, "p2_home", action, min(horn, action + FILL_WAIT), game["home_ticker"], "yes", quote["ask"],
                        _ml_grade(game, True), books["home"], "yes", clv_until=horn, clv_follow=True,
                    ))
        elif end["period"] == 1:
            margin = end["home"] - end["away"]
            if abs(margin) < 2:
                continue
            action = action_time(end["wall"], delays, game["id"], "r18-1")
            if action >= horn:
                continue
            bet_home = margin > 0
            candles = home_c if bet_home else away_c
            quote = quote_at(candles, action, LIVE_FRESH)
            if not tradable(quote):
                continue
            ticker = game["home_ticker"] if bet_home else game["away_ticker"]
            closes = books["home"] if bet_home else books["away"]
            out.append(_intent(
                game, "p1_lead2", action, min(horn, action + FILL_WAIT), ticker, "yes", quote["ask"],
                _ml_grade(game, bet_home), closes, "yes", clv_until=horn, clv_follow=True,
            ))
        elif end["period"] == 3:
            action = action_time(end["wall"], delays, game["id"], "r18-3")
            if action >= horn:
                continue
            quote = quote_at(away_c, action, LIVE_FRESH)
            if not tradable(quote):
                continue
            out.append(_intent(
                game, "p3_away", action, min(horn, action + FILL_WAIT), game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes", clv_until=horn, clv_follow=True,
            ))


def _round19_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND19:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND19_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND19_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND19])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND19 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round19(game, books, feed, delays, out: list) -> None:
    """Five broad rules that are not in the earlier tables. Thresholds are not fit to 2026/27."""
    _round19_pregame(game, books, out)
    _round19_live(game, books, feed, delays, out)


def _round19_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    window = start_window(puck)
    if window == "late":
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "late_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "late_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    elif window == "early":
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "early_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "early_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))


def _round19_live(game, books, feed, delays, out: list) -> None:
    if not feed or feed.get("horn") is None:
        return
    horn = feed["horn"]
    play = None
    for item in feed["sequence"]:
        if item["period"] == 2 and item["elapsed"] >= 10 * 60:
            play = item
            break
    if play is None or near_goal(feed["goals"], play["wall"] - 120, play["wall"]):
        return
    action = action_time(play["wall"], delays, game["id"], "r19-p2")
    if action >= horn:
        return
    quote = quote_at(_candles(books["away"]), action, LIVE_FRESH)
    if not tradable(quote):
        return
    out.append(_intent(
        game, "p2_ten_away", action, min(horn, action + FILL_WAIT), game["away_ticker"], "yes", quote["ask"],
        _ml_grade(game, False), books["away"], "yes", clv_until=horn, clv_follow=True,
    ))


def _round20_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND20:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND20_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND20_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND20])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND20 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round20(game, books, feed, delays, out: list) -> None:
    """Five broad rules that are not in the earlier tables. Thresholds are not fit to 2026/27."""
    _round20_pregame(game, books, out)
    _round20_live(game, books, feed, delays, out)


def _round20_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    if not main_slate(puck):
        return
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
    if tradable(quote):
        out.append(_intent(
            game, "slate_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
            _ml_grade(game, True), books["home"], "yes",
        ))
    quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
    if tradable(quote):
        out.append(_intent(
            game, "slate_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
            _ml_grade(game, False), books["away"], "yes",
        ))


def _round20_live(game, books, feed, delays, out: list) -> None:
    if not feed or feed.get("horn") is None:
        return
    horn = feed["horn"]
    away_c = _candles(books["away"])
    play = None
    for item in feed["sequence"]:
        if item["period"] == 3 and item["elapsed"] >= 10 * 60:
            play = item
            break
    if play is not None and not near_goal(feed["goals"], play["wall"] - 120, play["wall"]):
        action = action_time(play["wall"], delays, game["id"], "r20-p3")
        if action < horn:
            quote = quote_at(away_c, action, LIVE_FRESH)
            if tradable(quote):
                out.append(_intent(
                    game, "p3_ten_away", action, min(horn, action + FILL_WAIT), game["away_ticker"], "yes", quote["ask"],
                    _ml_grade(game, False), books["away"], "yes", clv_until=horn, clv_follow=True,
                ))
    for end in feed["ends"]:
        if end["period"] not in (1, 2) or end["home"] != end["away"]:
            continue
        if near_goal(feed["goals"], end["wall"] - 90, end["wall"]):
            continue
        action = action_time(end["wall"], delays, game["id"], f"r20-{end['period']}")
        if action >= horn:
            continue
        quote = quote_at(away_c, action, LIVE_FRESH)
        if not tradable(quote):
            continue
        rule_id = "p1_tied_away" if end["period"] == 1 else "p2_tied_away"
        out.append(_intent(
            game, rule_id, action, min(horn, action + FILL_WAIT), game["away_ticker"], "yes", quote["ask"],
            _ml_grade(game, False), books["away"], "yes", clv_until=horn, clv_follow=True,
        ))


def _round21_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND21:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND21_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND21_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND21])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND21 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def season_form(games: list[dict]) -> dict:
    """Goal differential and the previous result from games already played this season.

    Tonight's score is not in the row. A season opener has no previous game.
    Equal differentials are not a side. The next season starts at zero.
    """
    ordered = sorted(
        (game for game in games if game.get("season") in SEASONS),
        key=lambda game: (game.get("date") or "", game.get("start") or 0, game.get("id") or 0),
    )
    scored_for = defaultdict(int)
    scored_against = defaultdict(int)
    played = defaultdict(int)
    last_win = {}
    recent_wins = defaultdict(lambda: deque(maxlen=2))
    recent_three = defaultdict(lambda: deque(maxlen=3))
    last_margin = {}
    last_for = {}
    last_against = {}
    last_spot = {}
    meetings = {}
    out = {}
    for game in ordered:
        season = game["season"]
        home = game["home_abbrev"]
        away = game["away_abbrev"]
        home_key = (season, home)
        away_key = (season, away)
        pair = (season, frozenset((home, away)))
        home_gd = None if not played[home_key] else scored_for[home_key] - scored_against[home_key]
        away_gd = None if not played[away_key] else scored_for[away_key] - scored_against[away_key]
        home_recent = recent_wins[home_key]
        away_recent = recent_wins[away_key]
        home_three = recent_three[home_key]
        away_three = recent_three[away_key]
        home_margin = last_margin.get(home_key)
        away_margin = last_margin.get(away_key)
        home_for = last_for.get(home_key)
        away_for = last_for.get(away_key)
        home_against = last_against.get(home_key)
        away_against = last_against.get(away_key)
        spot = last_spot.get(home_key)
        away_spot = last_spot.get(away_key)
        winner = meetings.get(pair)
        out[game["id"]] = {
            "home_gd": home_gd,
            "away_gd": away_gd,
            "home_won_last": last_win.get(home_key),
            "away_won_last": last_win.get(away_key),
            "home_won_two": len(home_recent) == 2 and all(home_recent),
            "home_won_three": len(home_three) == 3 and all(home_three),
            "home_lost_three": len(home_three) == 3 and not any(home_three),
            "home_won_by_two": home_margin is not None and home_margin >= 2,
            "home_won_by_one": home_margin is not None and home_margin == 1,
            "away_won_by_two": away_margin is not None and away_margin >= 2,
            "away_won_by_one": away_margin is not None and away_margin == 1,
            "home_lost_by_two": home_margin is not None and home_margin <= -2,
            "away_lost_by_two": away_margin is not None and away_margin <= -2,
            "home_lost_by_one": home_margin is not None and home_margin == -1,
            "away_lost_by_one": away_margin is not None and away_margin == -1,
            "home_scored_four": home_for is not None and home_for >= 4,
            "away_scored_four": away_for is not None and away_for >= 4,
            "home_allowed_four": home_against is not None and home_against >= 4,
            "away_allowed_four": away_against is not None and away_against >= 4,
            "home_high_total": home_for is not None and home_against is not None and home_for + home_against >= 7,
            "away_high_total": away_for is not None and away_against is not None and away_for + away_against >= 7,
            "home_low_total": home_for is not None and home_against is not None and home_for + home_against <= 4,
            "away_low_total": away_for is not None and away_against is not None and away_for + away_against <= 4,
            "home_mid_total": home_for is not None and home_against is not None and 5 <= home_for + home_against <= 6,
            "away_mid_total": away_for is not None and away_against is not None and 5 <= away_for + away_against <= 6,
            "away_won_three": len(away_three) == 3 and all(away_three),
            "away_lost_three": len(away_three) == 3 and not any(away_three),
            "away_won_two": len(away_recent) == 2 and all(away_recent),
            "home_lost_two": len(home_recent) == 2 and not any(home_recent),
            "away_lost_two": len(away_recent) == 2 and not any(away_recent),
            "home_prev_road": None if spot is None else spot == "away",
            "home_prev_home": None if spot is None else spot == "home",
            "away_prev_road": None if away_spot is None else away_spot == "away",
            "away_prev_home": None if away_spot is None else away_spot == "home",
            "home_lost_meeting": winner is not None and winner != home,
            "away_lost_meeting": winner is not None and winner != away,
            "home_won_meeting": winner is not None and winner == home,
            "away_won_meeting": winner is not None and winner == away,
        }
        home_score = game.get("home_score")
        away_score = game.get("away_score")
        if home_score is None or away_score is None:
            continue
        try:
            home_score = int(home_score)
            away_score = int(away_score)
        except (TypeError, ValueError):
            continue
        scored_for[home_key] += home_score
        scored_against[home_key] += away_score
        scored_for[away_key] += away_score
        scored_against[away_key] += home_score
        played[home_key] += 1
        played[away_key] += 1
        if home_score != away_score:
            last_win[home_key] = home_score > away_score
            last_win[away_key] = away_score > home_score
            recent_wins[home_key].append(home_score > away_score)
            recent_wins[away_key].append(away_score > home_score)
            recent_three[home_key].append(home_score > away_score)
            recent_three[away_key].append(away_score > home_score)
            last_margin[home_key] = home_score - away_score
            last_margin[away_key] = away_score - home_score
            last_for[home_key] = home_score
            last_for[away_key] = away_score
            last_against[home_key] = away_score
            last_against[away_key] = home_score
            meetings[pair] = home if home_score > away_score else away
        last_spot[home_key] = "home"
        last_spot[away_key] = "away"
    return out


def consider_round24(game, books, feed, delays, out: list) -> None:
    """Five broad pregame rules. Thresholds are not fit to 2026/27."""
    _round24_pregame(game, books, out)


def _round24_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    form = game.get("form") or {}
    if form.get("home_prev_road") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "return_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if form.get("home_prev_home") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "homestand_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if form.get("home_lost_meeting") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "revenge_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if form.get("away_lost_meeting") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "revenge_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if form.get("away_won_last") is False:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "cold_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))


def _round24_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND24:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND24_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND24_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND24])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND24 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round25(game, books, feed, delays, out: list) -> None:
    """Five broad pregame rules. Thresholds are not fit to 2026/27."""
    _round25_pregame(game, books, out)


def _round25_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    form = game.get("form") or {}
    if form.get("away_prev_road") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "chase_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if form.get("away_prev_home") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "fresh_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if form.get("away_won_two") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "won_two_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if form.get("home_lost_two") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "lost_two_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    home_gd = form.get("home_gd")
    if home_gd is not None and home_gd > 0:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "plus_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))


def _round25_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND25:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND25_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND25_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND25])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND25 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round26(game, books, feed, delays, out: list) -> None:
    """Five broad pregame rules. Thresholds are not fit to 2026/27."""
    _round26_pregame(game, books, out)


def _round26_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    form = game.get("form") or {}
    if form.get("away_prev_road") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "road_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if form.get("away_won_last") is False:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "lost_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if form.get("away_lost_two") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "lost_two_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    away_gd = form.get("away_gd")
    if away_gd is not None and away_gd > 0:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "plus_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    home_gd = form.get("home_gd")
    if home_gd is not None and home_gd < 0:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "minus_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))


def _round26_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND26:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND26_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND26_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND26])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND26 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round27(game, books, feed, delays, out: list) -> None:
    """Five broad pregame rules. Thresholds are not fit to 2026/27."""
    _round27_pregame(game, books, out)


def _round27_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    form = game.get("form") or {}
    if form.get("away_prev_home") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "depart_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if form.get("home_prev_road") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "return_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if form.get("home_prev_home") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "stand_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    away_gd = form.get("away_gd")
    if away_gd is not None and away_gd < 0:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "minus_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if form.get("home_won_meeting") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "won_meet_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))


def _round27_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND27:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND27_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND27_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND27])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND27 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round28(game, books, feed, delays, out: list) -> None:
    """Five broad pregame rules. Thresholds are not fit to 2026/27."""
    _round28_pregame(game, books, out)


def _round28_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    form = game.get("form") or {}
    if form.get("away_won_meeting") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "won_meet_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if form.get("away_won_two") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "hot_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if form.get("home_lost_two") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "cold_stand_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    home_gd = form.get("home_gd")
    away_gd = form.get("away_gd")
    if home_gd is not None and away_gd is not None and home_gd > 0 and away_gd < 0:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "split_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if form.get("home_won_last") is True and form.get("away_won_last") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "both_won_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))


def _round28_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND28:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND28_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND28_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND28])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND28 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round29(game, books, feed, delays, out: list) -> None:
    """Five broad pregame rules. Thresholds are not fit to 2026/27."""
    _round29_pregame(game, books, out)


def _round29_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    form = game.get("form") or {}
    if form.get("home_won_last") is False and form.get("away_won_last") is False:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "both_lost_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if form.get("home_won_two") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "streak_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if form.get("away_lost_two") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "cold_visit_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    away_gd = form.get("away_gd")
    if away_gd is not None and away_gd > 0:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "plus_visit_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    home_gd = form.get("home_gd")
    if home_gd is not None and home_gd < 0:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "minus_home_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))


def _round29_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND29:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND29_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND29_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND29])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND29 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round30(game, books, feed, delays, out: list) -> None:
    """Five broad pregame rules. Thresholds are not fit to 2026/27."""
    _round30_pregame(game, books, out)


def _round30_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    form = game.get("form") or {}
    if form.get("home_won_last") is False and form.get("away_won_last") is False:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "both_lost_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if form.get("home_won_last") is True and form.get("away_won_last") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "both_won_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    home_gd = form.get("home_gd")
    if home_gd is not None and home_gd > 0:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "plus_home_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    away_gd = form.get("away_gd")
    if away_gd is not None and away_gd < 0:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "minus_visit_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if form.get("home_won_three") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "won_three_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))


def _round30_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND30:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND30_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND30_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND30])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND30 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round31(game, books, feed, delays, out: list) -> None:
    """Five broad pregame rules. Thresholds are not fit to 2026/27."""
    _round31_pregame(game, books, out)


def _round31_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    form = game.get("form") or {}
    if form.get("home_won_three") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "won_three_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if form.get("home_lost_three") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "lost_three_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if form.get("home_won_by_two") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "blowout_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if form.get("home_won_by_one") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "one_goal_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if form.get("away_won_by_two") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "blowout_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))


def _round31_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND31:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND31_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND31_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND31])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND31 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round32(game, books, feed, delays, out: list) -> None:
    """Five broad pregame rules. Thresholds are not fit to 2026/27."""
    _round32_pregame(game, books, out)


def _round32_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    form = game.get("form") or {}
    if form.get("away_won_by_one") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "one_goal_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if form.get("away_lost_three") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "lost_three_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if form.get("away_won_three") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "own_three_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if form.get("home_lost_by_two") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "drop_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if form.get("away_lost_by_two") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "drop_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))


def _round32_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND32:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND32_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND32_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND32])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND32 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round33(game, books, feed, delays, out: list) -> None:
    """Five broad pregame rules. Thresholds are not fit to 2026/27."""
    _round33_pregame(game, books, out)


def _round33_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    form = game.get("form") or {}
    prior = game.get("prior") or {}
    home_days = prior.get("home_days")
    away_days = prior.get("away_days")
    home_more = home_days is not None and away_days is not None and home_days > away_days
    away_more = home_days is not None and away_days is not None and away_days > home_days
    if home_more:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "rest_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "short_rest_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if away_more:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "rest_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if form.get("home_lost_by_one") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "one_loss_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if form.get("away_lost_by_one") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "one_loss_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))


def _round33_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND33:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND33_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND33_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND33])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND33 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round34(game, books, feed, delays, out: list) -> None:
    """Five broad pregame rules. Thresholds are not fit to 2026/27."""
    _round34_pregame(game, books, out)


def _round34_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    form = game.get("form") or {}
    prior = game.get("prior") or {}
    home_days = prior.get("home_days")
    away_days = prior.get("away_days")
    even = home_days is not None and home_days == away_days and home_days >= 2
    away_more = home_days is not None and away_days is not None and away_days > home_days
    if even:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "even_rest_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "even_rest_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if away_more:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "short_rest_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if form.get("home_scored_four") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "four_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if form.get("away_scored_four") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "four_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))


def _round34_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND34:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND34_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND34_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND34])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND34 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round35(game, books, feed, delays, out: list) -> None:
    """Five broad pregame rules. Thresholds are not fit to 2026/27."""
    _round35_pregame(game, books, out)


def _round35_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    form = game.get("form") or {}
    if form.get("home_scored_four") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "fade_four_home", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if form.get("away_scored_four") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "take_four_away", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if form.get("home_allowed_four") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "leak_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "fade_leak_home", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if form.get("away_allowed_four") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "leak_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))


def _round35_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND35:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND35_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND35_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND35])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND35 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round36(game, books, feed, delays, out: list) -> None:
    """Five broad pregame rules. Thresholds are not fit to 2026/27."""
    _round36_pregame(game, books, out)


def _round36_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    form = game.get("form") or {}
    if form.get("home_high_total") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "high_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "fade_high_home", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if form.get("away_high_total") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "high_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if form.get("home_low_total") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "low_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if form.get("away_low_total") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "low_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))


def _round36_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND36:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND36_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND36_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND36])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND36 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round37(game, books, feed, delays, out: list) -> None:
    """Five broad pregame rules. Thresholds are not fit to 2026/27."""
    _round37_pregame(game, books, out)


def _round37_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    form = game.get("form") or {}
    if form.get("home_mid_total") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "mid_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "fade_mid_home", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if form.get("away_mid_total") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "mid_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if form.get("home_low_total") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "fade_low_home", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if form.get("away_high_total") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "take_high_away", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))


def _round37_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND37:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND37_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND37_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND37])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND37 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round38(game, books, feed, delays, out: list) -> None:
    """Five broad pregame rules. Thresholds are not fit to 2026/27."""
    _round38_pregame(game, books, out)


def _round38_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    form = game.get("form") or {}
    specs = (
        ("home_won_by_two", "fade_won_two_home", False),
        ("home_won_by_one", "fade_won_one_home", False),
        ("away_won_by_two", "take_won_two_away", True),
        ("home_lost_by_two", "fade_lost_two_home", False),
        ("home_lost_by_one", "fade_lost_one_home", False),
    )
    for flag, rule_id, home_side in specs:
        if form.get(flag) is not True:
            continue
        book_key = "home" if home_side else "away"
        ticker = game["home_ticker"] if home_side else game["away_ticker"]
        quote = quote_at(_candles(books[book_key]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, rule_id, action, deadline, ticker, "yes", quote["ask"],
                _ml_grade(game, home_side), books[book_key], "yes",
            ))


def _round38_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND38:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND38_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND38_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND38])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND38 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def regulation_marks(sequence) -> list[dict]:
    """Regulation goals, in order. The opening goal is not a tie. Overtime is left out."""
    previous_home = 0
    previous_away = 0
    marks = []
    for play in sequence or []:
        period = play.get("period")
        if period not in (1, 2, 3):
            continue
        home = int(play.get("home") or 0)
        away = int(play.get("away") or 0)
        if play.get("goal"):
            home_scored = home > previous_home and away == previous_away
            away_scored = away > previous_away and home == previous_home
            opening = previous_home == 0 and previous_away == 0
            marks.append({
                "wall": int(play["wall"]),
                "period": int(period),
                "home": home,
                "away": away,
                "home_scored": home_scored,
                "away_scored": away_scored,
                "first": opening and (home_scored or away_scored),
                "tied": home == away and home > 0 and (home_scored or away_scored),
            })
        previous_home = home
        previous_away = away
    return marks


def power_play_side(previous, mult):
    """Home is True, away is False, and None when this play did not start a power play."""
    if previous != (1.0, 1.0):
        return None
    if mult[0] == live.PP_RATE:
        return True
    if mult[1] == live.PP_RATE:
        return False
    return None


def consider_round39(game, books, feed, delays, out: list) -> None:
    """Five broad live rules. Thresholds are not fit to 2026/27."""
    _round39_live(game, books, feed, delays, out)


def _round39_emit(game, books, rule_id, action, horn, bet_home, out) -> None:
    candles = _candles(books["home"] if bet_home else books["away"])
    quote = quote_at(candles, action, LIVE_FRESH)
    if not tradable(quote):
        return
    ticker = game["home_ticker"] if bet_home else game["away_ticker"]
    closes = books["home"] if bet_home else books["away"]
    out.append(_intent(
        game, rule_id, action, min(horn, action + FILL_WAIT), ticker, "yes", quote["ask"],
        _ml_grade(game, bet_home), closes, "yes", clv_until=horn, clv_follow=True,
    ))


def _round39_live(game, books, feed, delays, out: list) -> None:
    if not feed or feed.get("horn") is None:
        return
    horn = feed["horn"]
    goals = feed.get("goals") or []
    marks = regulation_marks(feed.get("sequence") or [])
    first = next((mark for mark in marks if mark["first"]), None)
    if first is not None and (first["home_scored"] or first["away_scored"]):
        action = action_time(first["wall"], delays, game["id"], "first-goal")
        later = near_goal(goals, first["wall"] + 1, action)
        if action < horn and not later:
            bet_home = first["home_scored"]
            _round39_emit(game, books, "first_for", action, horn, bet_home, out)
            _round39_emit(game, books, "first_against", action, horn, not bet_home, out)
    for mark in marks:
        if not mark["tied"]:
            continue
        if not (mark["home_scored"] or mark["away_scored"]):
            continue
        action = action_time(mark["wall"], delays, game["id"], f"tie-{mark['wall']}")
        if action >= horn or near_goal(goals, mark["wall"] + 1, action):
            continue
        _round39_emit(game, books, "tie_home", action, horn, True, out)
        _round39_emit(game, books, "tie_away", action, horn, False, out)
    timeline = feed.get("timeline") or {}
    previous = (1.0, 1.0)
    for play in feed.get("sequence") or []:
        if play.get("period") not in (1, 2, 3):
            continue
        code = code_at(timeline, play["period"], play["elapsed"])
        mult = live.situation_multipliers(code)
        side = power_play_side(previous, mult)
        previous = mult
        if side is None:
            continue
        if near_goal(goals, play["wall"] - 120, play["wall"]):
            continue
        action = action_time(play["wall"], delays, game["id"], f"pp-{play['wall']}")
        if action >= horn:
            continue
        _round39_emit(game, books, "pp_plain", action, horn, side, out)


def _round39_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND39:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND39_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND39_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND39])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND39 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def slate_sizes(games: list[dict]) -> dict:
    """How many regular-season games share each game's date, within that season."""
    counts = {}
    for game in games:
        key = (game["season"], game["date"])
        counts[key] = counts.get(key, 0) + 1
    return {game["id"]: counts[(game["season"], game["date"])] for game in games}


def is_us_national(broadcasts) -> bool:
    """A listed United States national broadcast. A local listing is not this row."""
    for item in broadcasts or []:
        if item.get("market") == "N" and item.get("countryCode") == "US":
            return True
    return False


def national_game_ids() -> set:
    """Game ids whose cached schedule lists a United States national broadcast."""
    found = set()
    for season in (PRIOR_SEASON,) + SEASONS:
        for team in live_teams():
            payload = cache.load_json(f"nhl/schedule/{season}/{team}.json") or {}
            for game in payload.get("games") or []:
                if game.get("gameType") != 2:
                    continue
                if is_us_national(game.get("tvBroadcasts")):
                    found.add(game["id"])
    return found


def consider_round40(game, books, feed, delays, out: list) -> None:
    """Five broad pregame rules. Thresholds are not fit to 2026/27."""
    _round40_pregame(game, books, out)


def _round40_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    slate = game.get("slate")
    specs = []
    if slate is not None and slate >= BUSY_SLATE:
        specs.append(("busy_home", True))
        specs.append(("busy_away", False))
    elif slate is not None:
        specs.append(("quiet_home", True))
        specs.append(("quiet_away", False))
    if game.get("national") is True:
        specs.append(("national_home", True))
    for rule_id, home_side in specs:
        book_key = "home" if home_side else "away"
        ticker = game["home_ticker"] if home_side else game["away_ticker"]
        quote = quote_at(_candles(books[book_key]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, rule_id, action, deadline, ticker, "yes", quote["ask"],
                _ml_grade(game, home_side), books[book_key], "yes",
            ))


def _round40_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND40:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND40_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND40_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND40])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND40 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def prior_meetings(games: list[dict]) -> dict:
    """How many regular-season games these clubs have already played this season.

    The count is the schedule only. The winner of an earlier game is not in it.
    Tonight's game is not counted before itself.
    """
    ordered = sorted(games, key=lambda game: (game["date"], game.get("start") or "", game["id"]))
    seen = {}
    out = {}
    for game in ordered:
        pair = (game["season"], *sorted((game["home_abbrev"], game["away_abbrev"])))
        out[game["id"]] = seen.get(pair, 0)
        seen[pair] = seen.get(pair, 0) + 1
    return out


def consider_round41(game, books, feed, delays, out: list) -> None:
    """Five broad pregame rules. Thresholds are not fit to 2026/27."""
    _round41_pregame(game, books, out)


def _round41_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    meetings = game.get("meetings")
    specs = []
    if meetings == 0:
        specs.append(("first_meet_home", True))
        specs.append(("first_meet_away", False))
    elif meetings is not None and meetings >= 1:
        specs.append(("later_meet_home", True))
        specs.append(("later_meet_away", False))
    if game.get("home_abbrev") in CANADIAN:
        specs.append(("canada_home", True))
    for rule_id, home_side in specs:
        book_key = "home" if home_side else "away"
        ticker = game["home_ticker"] if home_side else game["away_ticker"]
        quote = quote_at(_candles(books[book_key]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, rule_id, action, deadline, ticker, "yes", quote["ask"],
                _ml_grade(game, home_side), books[book_key], "yes",
            ))


def _round41_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND41:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND41_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND41_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND41])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND41 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def rink_hours_apart(home: str, away: str, date: str) -> float:
    """Hours between the two clubs' own home rinks. The previous game is not in it."""
    return abs(zone_hours(home, date) - zone_hours(away, date))


def consider_round42(game, books, feed, delays, out: list) -> None:
    """Five broad pregame rules. Thresholds are not fit to 2026/27."""
    _round42_pregame(game, books, out)


def _round42_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    gap = rink_hours_apart(game["home_abbrev"], game["away_abbrev"], game["date"])
    specs = []
    if gap >= LONG_TRIP:
        specs.append(("long_home", True))
        specs.append(("long_away", False))
    else:
        specs.append(("short_home", True))
        specs.append(("short_away", False))
    if game.get("away_abbrev") in ORIGINAL_SIX:
        specs.append(("six_away", False))
    for rule_id, home_side in specs:
        book_key = "home" if home_side else "away"
        ticker = game["home_ticker"] if home_side else game["away_ticker"]
        quote = quote_at(_candles(books[book_key]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, rule_id, action, deadline, ticker, "yes", quote["ask"],
                _ml_grade(game, home_side), books[book_key], "yes",
            ))


def _round42_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND42:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND42_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND42_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND42])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND42 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def next_spots(games: list[dict]) -> dict:
    """Where each club is scheduled next. 'home' or 'road'. A finale is absent.

    The walk uses the schedule order only. Tonight's score is not in it, and
    neither is the rink of the previous game.
    """
    ordered = sorted(games, key=lambda game: (game["date"], game.get("start") or "", game["id"]))
    by_team = {}
    for game in ordered:
        for side, abbrev in (("home", game["home_abbrev"]), ("road", game["away_abbrev"])):
            by_team.setdefault((game["season"], abbrev), []).append((game["id"], side))
    out = {}
    for rows in by_team.values():
        for index, (game_id, side) in enumerate(rows):
            nxt = rows[index + 1][1] if index + 1 < len(rows) else None
            slot = out.setdefault(game_id, {})
            slot["home" if side == "home" else "away"] = nxt
    return out


def consider_round43(game, books, feed, delays, out: list) -> None:
    """Five broad pregame rules. Thresholds are not fit to 2026/27."""
    _round43_pregame(game, books, out)


def _round43_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    spot = game.get("next_spot") or {}
    home_next = spot.get("home")
    specs = []
    if home_next == "home":
        specs.append(("nest_home", True))
        specs.append(("nest_away", False))
    elif home_next == "road":
        specs.append(("exit_home", True))
        specs.append(("exit_away", False))
    if spot.get("away") == "home":
        specs.append(("trip_end", False))
    for rule_id, home_side in specs:
        book_key = "home" if home_side else "away"
        ticker = game["home_ticker"] if home_side else game["away_ticker"]
        quote = quote_at(_candles(books[book_key]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, rule_id, action, deadline, ticker, "yes", quote["ask"],
                _ml_grade(game, home_side), books[book_key], "yes",
            ))


def _round43_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND43:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND43_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND43_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND43])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND43 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def over_favored(ask: float) -> bool:
    """The listed total's over ask is 50 cents or higher. The moneyline is a separate bet."""
    return ask >= OVER_FAVOR


def cross_border(home: str, away: str) -> bool:
    """One club's home is in Canada and the other's is not. The rink of tonight's game is not the test."""
    return (home in CANADIAN) != (away in CANADIAN)


def consider_round44(game, books, feed, delays, out: list) -> None:
    """Five broad pregame rules. Thresholds are not fit to 2026/27."""
    _round44_pregame(game, books, out)


def _round44_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    specs = []
    if game.get("total"):
        quote = quote_at(_candles(books["total"]), action, PRE_FRESH)
        if tradable(quote):
            favored = ("tot_over_home", "tot_over_away") if over_favored(quote["ask"]) else ("tot_under_home", "tot_under_away")
            specs.append((favored[0], True))
            specs.append((favored[1], False))
    if cross_border(game["home_abbrev"], game["away_abbrev"]):
        specs.append(("border_home", True))
    for rule_id, home_side in specs:
        book_key = "home" if home_side else "away"
        ticker = game["home_ticker"] if home_side else game["away_ticker"]
        quote = quote_at(_candles(books[book_key]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, rule_id, action, deadline, ticker, "yes", quote["ask"],
                _ml_grade(game, home_side), books[book_key], "yes",
            ))


def _round44_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND44:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND44_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND44_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND44])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND44 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round23(game, books, feed, delays, out: list) -> None:
    """Five broad rules that are not in the earlier tables. Thresholds are not fit to 2026/27."""
    _round23_pregame(game, books, out)
    _round23_live(game, books, feed, delays, out)


def _under_grade(game, total) -> dict:
    line = total["line"]
    return {
        "kind": "under",
        "result": total.get("result") or "",
        "line": line,
        "nhl_over": (game["home_score"] + game["away_score"]) > line,
    }


def _round23_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    form = game.get("form") or {}
    if form.get("away_won_last") is True:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "won_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if form.get("home_won_last") is False:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "lost_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if form.get("home_won_two") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "won_two_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    total = game.get("total")
    if not total:
        return
    under = no_side_ask(quote_at(_candles(books["total"]), action, PRE_FRESH))
    if under is None:
        return
    out.append(_intent(
        game, "open_under", action, deadline, total["ticker"], "no", under,
        _under_grade(game, total), books["total"], "no", fee_type=game["total_fee"],
    ))


def _round23_live(game, books, feed, delays, out: list) -> None:
    if not feed or feed.get("horn") is None:
        return
    horn = feed["horn"]
    total = game.get("total")
    if not total:
        return
    for end in feed["ends"]:
        if end["period"] != 1 or end["home"] + end["away"] != 1:
            continue
        if near_goal(feed["goals"], end["wall"] - 90, end["wall"]):
            continue
        action = action_time(end["wall"], delays, game["id"], "r23-1")
        if action >= horn:
            continue
        under = no_side_ask(quote_at(_candles(books["total"]), action, TOTAL_FRESH))
        if under is None:
            continue
        out.append(_intent(
            game, "p1_one_under", action, min(horn, action + FILL_WAIT), total["ticker"], "no", under,
            _under_grade(game, total), books["total"], "no", fee_type=game["total_fee"], clv_until=horn, clv_follow=True,
        ))


def _round23_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND23:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND23_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND23_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND23])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND23 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round22(game, books, feed, delays, out: list) -> None:
    """Five broad rules that are not in the earlier tables. Thresholds are not fit to 2026/27."""
    _round22_pregame(game, books, out)
    _round22_live(game, books, feed, delays, out)


def _round22_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    form = game.get("form") or {}
    home_gd = form.get("home_gd")
    away_gd = form.get("away_gd")
    if home_gd is not None and away_gd is not None and home_gd > away_gd:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "gd_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    if home_gd is not None and away_gd is not None and away_gd > home_gd:
        quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "gd_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))
    if form.get("home_won_last") is True:
        quote = quote_at(_candles(books["home"]), action, PRE_FRESH)
        if tradable(quote):
            out.append(_intent(
                game, "won_home", action, deadline, game["home_ticker"], "yes", quote["ask"],
                _ml_grade(game, True), books["home"], "yes",
            ))
    total = game.get("total")
    if not total:
        return
    quote_t = quote_at(_candles(books["total"]), action, PRE_FRESH)
    if not tradable(quote_t):
        return
    line = total["line"]
    out.append(_intent(
        game, "open_over", action, deadline, total["ticker"], "yes", quote_t["ask"],
        {"kind": "over", "result": total.get("result") or "", "line": line, "nhl_over": (game["home_score"] + game["away_score"]) > line},
        books["total"], "yes", fee_type=game["total_fee"],
    ))


def _round22_live(game, books, feed, delays, out: list) -> None:
    if not feed or feed.get("horn") is None:
        return
    horn = feed["horn"]
    total = game.get("total")
    if not total:
        return
    for end in feed["ends"]:
        if end["period"] != 2 or near_goal(feed["goals"], end["wall"] - 90, end["wall"]):
            continue
        action = action_time(end["wall"], delays, game["id"], "r22-2")
        if action >= horn:
            continue
        quote = quote_at(_candles(books["total"]), action, TOTAL_FRESH)
        if not tradable(quote):
            continue
        line = total["line"]
        out.append(_intent(
            game, "p2_over", action, min(horn, action + FILL_WAIT), total["ticker"], "yes", quote["ask"],
            {"kind": "over", "result": total.get("result") or "", "line": line, "nhl_over": (game["home_score"] + game["away_score"]) > line},
            books["total"], "yes", fee_type=game["total_fee"], clv_until=horn, clv_follow=True,
        ))


def _round22_block(bets: list[dict]) -> dict:
    inn = {}
    out = {}
    labels = {}
    for rule_id, _text in ROUND22:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, ROUND22_SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, ROUND22_SEEDS[rule_id] + 100)
        labels[rule_id] = round5_label(inn[rule_id], out[rule_id])
    nominated = nominate_loose([{"id": rule_id, **inn[rule_id]} for rule_id, _text in ROUND22])
    kept = confirm_loose(nominated, out)
    strict = [rule_id for rule_id, _text in ROUND22 if passes_strict(inn[rule_id], out[rule_id])]
    return {"in": inn, "out": out, "nominated": nominated, "kept": kept, "strict": strict, "labels": labels}


def consider_round21(game, books, feed, delays, out: list) -> None:
    """Five broad rules that are not in the earlier tables. Thresholds are not fit to 2026/27."""
    _round21_pregame(game, books, out)
    _round21_live(game, books, feed, delays, out)


def _round21_pregame(game, books, out: list) -> None:
    puck = game["puck"]
    action = puck - 15 * 60
    deadline = action + FILL_WAIT
    quote = quote_at(_candles(books["away"]), action, PRE_FRESH)
    if tradable(quote):
        out.append(_intent(
            game, "any_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
            _ml_grade(game, False), books["away"], "yes",
        ))
        if both_usual_starters(game.get("prior") or {}):
            out.append(_intent(
                game, "usual_away", action, deadline, game["away_ticker"], "yes", quote["ask"],
                _ml_grade(game, False), books["away"], "yes",
            ))


def _round21_live(game, books, feed, delays, out: list) -> None:
    if not feed or feed.get("horn") is None:
        return
    horn = feed["horn"]
    away_c = _candles(books["away"])
    home_c = _candles(books["home"])
    for end in feed["ends"]:
        if end["period"] != 1 or near_goal(feed["goals"], end["wall"] - 90, end["wall"]):
            continue
        action = action_time(end["wall"], delays, game["id"], "r21-1")
        if action >= horn:
            continue
        margin = end["home"] - end["away"]
        if abs(margin) >= 2:
            bet_home = margin < 0
            candles = home_c if bet_home else away_c
            quote = quote_at(candles, action, LIVE_FRESH)
            if tradable(quote):
                ticker = game["home_ticker"] if bet_home else game["away_ticker"]
                closes = books["home"] if bet_home else books["away"]
                out.append(_intent(
                    game, "p1_trailer2", action, min(horn, action + FILL_WAIT), ticker, "yes", quote["ask"],
                    _ml_grade(game, bet_home), closes, "yes", clv_until=horn, clv_follow=True,
                ))
        if end["home"] == 0 and end["away"] == 0:
            total = game.get("total")
            if total:
                quote = quote_at(_candles(books["total"]), action, TOTAL_FRESH)
                if tradable(quote):
                    line = total["line"]
                    out.append(_intent(
                        game, "zero_over", action, min(horn, action + FILL_WAIT), total["ticker"], "yes", quote["ask"],
                        {"kind": "over", "result": total.get("result") or "", "line": line, "nhl_over": (game["home_score"] + game["away_score"]) > line},
                        books["total"], "yes", fee_type=game["total_fee"], clv_until=horn, clv_follow=True,
                    ))
    for play in feed["sequence"]:
        if play["kind"] != "Period End" or play["period"] != 3:
            continue
        if play["home"] != play["away"] or near_goal(feed["goals"], play["wall"] - 90, play["wall"]):
            continue
        action = action_time(play["wall"], delays, game["id"], "r21-3")
        if action >= horn:
            continue
        quote = quote_at(away_c, action, LIVE_FRESH)
        if not tradable(quote):
            continue
        out.append(_intent(
            game, "p3_tied_away", action, min(horn, action + FILL_WAIT), game["away_ticker"], "yes", quote["ask"],
            _ml_grade(game, False), books["away"], "yes", clv_until=horn, clv_follow=True,
        ))


def _consider_all(game, books, moves, feed, delays, intents) -> None:
    """Every published round on one game. One failure is reported by the caller."""
    consider_pregame(game, books, intents)
    consider_drift(game, books, moves, intents)
    if feed:
        consider_live(game, books, feed, delays, intents)
    for consider in (
        consider_round2, consider_round3, consider_round4, consider_round5,
        consider_round7, consider_round8, consider_round9, consider_round10,
        consider_round11, consider_round12, consider_round14, consider_round15,
        consider_round16, consider_round18, consider_round19, consider_round20,
        consider_round21, consider_round22, consider_round23, consider_round24,
        consider_round25, consider_round26, consider_round27, consider_round28,
        consider_round29, consider_round30, consider_round31, consider_round32,
        consider_round33, consider_round34, consider_round35, consider_round36,
        consider_round37, consider_round38, consider_round39, consider_round40,
        consider_round41, consider_round42, consider_round43, consider_round44,
    ):
        consider(game, books, feed, delays, intents)
    consider_round6(game, books, intents)
    consider_round13(game, books, intents)
    consider_round17(game, books, intents)


def run(limit: int = 0, round2: bool = False, round3: bool = False, round4: bool = False, round5: bool = False, round6: bool = False, round7: bool = False, round8: bool = False, round9: bool = False, round10: bool = False, round11: bool = False, round12: bool = False, round13: bool = False, round14: bool = False, round15: bool = False, round16: bool = False, round17: bool = False, round18: bool = False, round19: bool = False, round20: bool = False, round21: bool = False, round22: bool = False, round23: bool = False, round24: bool = False, round25: bool = False, round26: bool = False, round27: bool = False, round28: bool = False, round29: bool = False, round30: bool = False, round31: bool = False, round32: bool = False, round33: bool = False, round34: bool = False, round35: bool = False, round36: bool = False, round37: bool = False, round38: bool = False, round39: bool = False, round40: bool = False, round41: bool = False, round42: bool = False, round43: bool = False, round44: bool = False, all_rounds: bool = False) -> dict:
    if all_rounds:
        round2 = round3 = round4 = round5 = round6 = round7 = round8 = round9 = True
        round10 = round11 = round12 = round13 = round14 = round15 = round16 = round17 = True
        round18 = round19 = round20 = round21 = round22 = round23 = round24 = round25 = True
        round26 = round27 = round28 = round29 = round30 = round31 = round32 = round33 = True
        round34 = round35 = round36 = round37 = round38 = round39 = round40 = round41 = True
        round42 = round43 = round44 = True
    self_check()
    delays = load_delays()
    ordered = sorted(delays)
    delay_info = {
        "n": len(delays),
        "median": ordered[len(ordered) // 2],
        "mean": round(sum(delays) / len(delays), 1),
    }
    print(f"Delays: {delay_info}", flush=True)
    download_schedules()
    games = _schedule_games()
    bet_games = [game for game in games if game["season"] in SEASONS]
    if limit:
        bet_games = bet_games[:limit]
        keep = {game["id"] for game in bet_games}
        games = [game for game in games if game["season"] == PRIOR_SEASON or game["id"] in keep]
    print(f"Games: {len(bet_games)} to score, {len(games)} in the prior walk", flush=True)
    events = download_events()
    matched = match_events(games, events)
    fetch_missing_slugs(games, matched)
    print(f"Matched moneylines: {len(matched)}", flush=True)

    game_fee = lines._series_fee("KXNHLGAME")
    total_fee = lines._series_fee("KXNHLTOTAL")
    fee_type = game_fee.get("fee_type") or ""
    total_type = total_fee.get("fee_type") or ""
    totals = index_totals()
    dates = sorted({game["date"] for game in bet_games})
    download_scoreboards(dates)
    ids = espn_ids(dates)

    jobs = []
    prepared = []
    for game in bet_games:
        info = matched.get(game["id"])
        puck = puck_of(game, info)
        if puck is None:
            continue
        if game.get("home_score") is None or game.get("away_score") is None:
            continue
        game = dict(game)
        game["puck"] = puck
        game["fee_type"] = fee_type
        game["total_fee"] = total_type
        game["home_ticker"] = kalshi.ticker(game["date"], game["away_abbrev"], game["home_abbrev"], game["home_abbrev"])
        game["away_ticker"] = kalshi.ticker(game["date"], game["away_abbrev"], game["home_abbrev"], game["away_abbrev"])
        start = puck - 26 * 3600
        end = puck + 4 * 3600
        jobs.append((game["home_ticker"], start, end))
        jobs.append((game["away_ticker"], start, end))
        listed = choose_total(totals.get(f"KXNHLTOTAL-{stamp_of(game)}") or [])
        if listed:
            game["total"] = listed
            jobs.append((listed["ticker"], start, end))
        if info:
            home_token, away_token, condition = tokens_of(info["market"], game)
            game["home_token"] = home_token
            game["away_token"] = away_token
            game["condition"] = condition
            game["poly_rate"] = lines._fee_rate(info["market"])
            # Past the horn. A file that stops at faceoff has no intermission price. The pregame lookup still stops at its own minute.
            window = (puck - 4 * 86400, puck + 4 * 3600)
            if home_token:
                jobs.append(("poly", home_token, window[0], window[1]))
            if away_token:
                jobs.append(("poly", away_token, window[0], window[1]))
        else:
            game["poly_rate"] = 0.0
        espn = ids.get((game["away_abbrev"], game["home_abbrev"], game["date"]))
        game["espn_id"] = espn
        prepared.append(game)

    candle_jobs = [job for job in jobs if job[0] != "poly"]
    poly_jobs = [job for job in jobs if job[0] == "poly"]
    print(f"Candles: {len(candle_jobs)}  Polymarket prices: {len(poly_jobs)}", flush=True)
    _pool(candle_jobs, lambda job: ensure_candles(job[0], job[1], job[2]))
    _pool(poly_jobs, lambda job: ensure_poly(job[1], job[2], job[3]))

    espn_jobs = []
    pbp_jobs = []
    for game in prepared:
        if game.get("espn_id"):
            relative = f"espn/summary/{game['espn_id']}.json"
            if not cache.exists(relative):
                espn_jobs.append((relative, "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/summary?event=" + game["espn_id"]))
        relative = f"nhl/pbp/{game['id']}.json"
        if not cache.exists(relative):
            pbp_jobs.append((relative, f"{nhl.NHL_WEB}/v1/gamecenter/{game['id']}/play-by-play"))
    print(f"ESPN summaries: {len(espn_jobs)}  play-by-play: {len(pbp_jobs)}", flush=True)
    _pool(espn_jobs, lambda job: _save_url(job[0], job[1], "ESPN"))
    _pool(pbp_jobs, lambda job: _save_url(job[0], job[1], "NHL"))

    starter_map = {}
    for game in games:
        if game["season"] == PRIOR_SEASON:
            continue
        pbp = cache.load_json(f"nhl/pbp/{game['id']}.json")
        if not pbp or pbp.get("error"):
            continue
        starter_map[game["id"]] = starters_of(pbp, game)
    priors = build_priors(games, starter_map)

    moves = []
    books_by_id = {}
    for game in prepared:
        game["prior"] = priors.get(game["id"]) or {}
        home_rows = cache.load_json(f"kalshi/ns/{game['home_ticker']}.json") or {}
        away_rows = cache.load_json(f"kalshi/ns/{game['away_ticker']}.json") or {}
        poly_rows = []
        poly_away = []
        if game.get("home_token"):
            poly_rows = (cache.load_json(f"polymarket/ns-prices/{game['home_token']}.json") or {}).get("rows") or []
        if game.get("away_token"):
            poly_away = (cache.load_json(f"polymarket/ns-prices/{game['away_token']}.json") or {}).get("rows") or []
        total_rows = []
        if game.get("total"):
            total_rows = (cache.load_json(f"kalshi/ns/{game['total']['ticker']}.json") or {}).get("rows") or []
        books_by_id[game["id"]] = {
            "home": home_rows.get("rows") or [],
            "away": away_rows.get("rows") or [],
            "poly": poly_rows,
            "poly_away": poly_away,
            "total": total_rows,
        }
        home_c = _candles(books_by_id[game["id"]]["home"])
        h24 = trade_at(home_c, game["puck"] - 24 * 3600, REF_FRESH)
        close = trade_at(home_c, game["puck"], REF_FRESH)
        game["home_close"] = close
        if h24 is not None and close is not None:
            moves.append((game["puck"] + 4 * 3600, close - h24))
        if close is not None:
            game["strength"] = live.strength_for(close)
            game["share"] = math.exp(game["strength"]) / (math.exp(game["strength"]) + math.exp(-game["strength"]))
        if close is not None and game.get("total") and game.get("share") is not None:
            over_price = trade_at(_candles(total_rows), game["puck"], REF_FRESH)
            if over_price is not None and PRICE_LO < over_price < PRICE_HI:
                game["lam"] = implied_total(over_price, game["total"]["line"], game["share"])

    if all_rounds or round22 or round23 or round24 or round25 or round26 or round27 or round28 or round29 or round30 or round31 or round32 or round33 or round34 or round35 or round36 or round37 or round38:
        form = season_form(games)
        for game in prepared:
            game["form"] = form.get(game["id"]) or {}

    if all_rounds or round40:
        sizes = slate_sizes([game for game in games if game["season"] in SEASONS])
        nationals = national_game_ids()
        for game in prepared:
            game["slate"] = sizes.get(game["id"])
            game["national"] = game["id"] in nationals

    if all_rounds or round41:
        meetings = prior_meetings([game for game in games if game["season"] in SEASONS])
        for game in prepared:
            game["meetings"] = meetings.get(game["id"])

    if all_rounds or round43:
        spots = next_spots([game for game in games if game["season"] in SEASONS])
        for game in prepared:
            game["next_spot"] = spots.get(game["id"]) or {}

    intents = []
    disagreements = 0
    for index, game in enumerate(prepared):
        books = books_by_id[game["id"]]
        summary = cache.load_json(f"espn/summary/{game['espn_id']}.json") if game.get("espn_id") else None
        pbp = cache.load_json(f"nhl/pbp/{game['id']}.json")
        feed = None
        if summary and not summary.get("error"):
            feed = read_espn(summary)
            feed["timeline"] = situation_timeline(pbp) if pbp and not pbp.get("error") else {}
        if all_rounds:
            try:
                _consider_all(game, books, moves, feed, delays, intents)
            except Exception as error:
                print(f"  game {game.get('id')} skipped: {type(error).__name__}: {error}", flush=True)
            if (index + 1) % 100 == 0 or index + 1 == len(prepared):
                print(f"  considered {index + 1}/{len(prepared)} intents {len(intents)}", flush=True)
            continue
        if round44:
            consider_round44(game, books, feed, delays, intents)
        elif round43:
            consider_round43(game, books, feed, delays, intents)
        elif round42:
            consider_round42(game, books, feed, delays, intents)
        elif round41:
            consider_round41(game, books, feed, delays, intents)
        elif round40:
            consider_round40(game, books, feed, delays, intents)
        elif round39:
            consider_round39(game, books, feed, delays, intents)
        elif round38:
            consider_round38(game, books, feed, delays, intents)
        elif round37:
            consider_round37(game, books, feed, delays, intents)
        elif round36:
            consider_round36(game, books, feed, delays, intents)
        elif round35:
            consider_round35(game, books, feed, delays, intents)
        elif round34:
            consider_round34(game, books, feed, delays, intents)
        elif round33:
            consider_round33(game, books, feed, delays, intents)
        elif round32:
            consider_round32(game, books, feed, delays, intents)
        elif round31:
            consider_round31(game, books, feed, delays, intents)
        elif round30:
            consider_round30(game, books, feed, delays, intents)
        elif round29:
            consider_round29(game, books, feed, delays, intents)
        elif round28:
            consider_round28(game, books, feed, delays, intents)
        elif round27:
            consider_round27(game, books, feed, delays, intents)
        elif round26:
            consider_round26(game, books, feed, delays, intents)
        elif round25:
            consider_round25(game, books, feed, delays, intents)
        elif round24:
            consider_round24(game, books, feed, delays, intents)
        elif round23:
            consider_round23(game, books, feed, delays, intents)
        elif round22:
            consider_round22(game, books, feed, delays, intents)
        elif round21:
            consider_round21(game, books, feed, delays, intents)
        elif round20:
            consider_round20(game, books, feed, delays, intents)
        elif round19:
            consider_round19(game, books, feed, delays, intents)
        elif round18:
            consider_round18(game, books, feed, delays, intents)
        elif round17:
            consider_round17(game, books, intents)
        elif round16:
            consider_round16(game, books, feed, delays, intents)
        elif round15:
            consider_round15(game, books, feed, delays, intents)
        elif round14:
            consider_round14(game, books, feed, delays, intents)
        elif round13:
            consider_round13(game, books, intents)
        elif round12:
            consider_round12(game, books, feed, delays, intents)
        elif round11:
            consider_round11(game, books, feed, delays, intents)
        elif round10:
            consider_round10(game, books, feed, delays, intents)
        elif round9:
            consider_round9(game, books, feed, delays, intents)
        elif round8:
            consider_round8(game, books, feed, delays, intents)
        elif round7:
            consider_round7(game, books, feed, delays, intents)
        elif round6:
            consider_round6(game, books, intents)
        elif round5:
            consider_round5(game, books, feed, delays, intents)
        elif round4:
            consider_round4(game, books, feed, delays, intents)
        elif round3:
            consider_round3(game, books, feed, delays, intents)
        elif round2:
            consider_round2(game, books, feed, delays, intents)
        else:
            consider_pregame(game, books, intents)
            consider_drift(game, books, moves, intents)
            if feed:
                consider_live(game, books, feed, delays, intents)

    print(f"Intents: {len(intents)}", flush=True)
    trade_jobs = sorted({
        (item["ticker"], item["action"], item["deadline"])
        for item in intents
        if not item.get("poly")
    })
    print(f"Trade windows: {len(trade_jobs)}", flush=True)
    _pool(trade_jobs, lambda job: ensure_trades(job[0], job[1], job[2]))

    bets = []
    for intent in intents:
        if intent.get("lock"):
            game = next(item for item in prepared if item["id"] == intent["game_id"])
            k_trades = ensure_trades(intent["ticker"], intent["action"], intent["deadline"])
            p_trades = poly_trades(game, intent["poly_side"], intent["action"], intent["deadline"])
            bet = settle_lock(intent, game, k_trades, p_trades)
        elif intent.get("poly"):
            game = next(item for item in prepared if item["id"] == intent["game_id"])
            raw = poly_trades(game, intent["poly_side"], intent["action"], intent["deadline"])
            trades = [
                {"t": row["t"], "p": row["p"], "s": row["s"], "side": "yes"}
                for row in raw
                if row.get("side") == "BUY"
            ]
            bet = settle_intent(intent, trades)
        else:
            trades = ensure_trades(intent["ticker"], intent["action"], intent["deadline"])
            bet = settle_intent(intent, trades)
        if bet and bet.get("drop"):
            disagreements += 1
            continue
        if bet:
            bets.append(bet)
    bets = earliest(bets)
    print(f"Bets: {len(bets)}", flush=True)
    notes = _notes(prepared, books_by_id, moves)

    nights = {}
    for season in SEASONS:
        nights[str(season)] = len({game["date"] for game in prepared if game["season"] == season})
    inn = {}
    out = {}
    for rule_id, _text in RULES:
        inn_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20252026]
        out_bets = [bet for bet in bets if bet["id"] == rule_id and bet["season"] == 20262027]
        inn[rule_id] = summarize(inn_bets, SEEDS[rule_id])
        out[rule_id] = summarize(out_bets, SEEDS[rule_id] + 100)
    chosen = select_candidates([{"id": rule_id, **inn[rule_id]} for rule_id, _text in RULES])
    frozen = confirm_holdout(chosen, out)
    kalshi_games = 0
    espn_games = 0
    total_games = 0
    for game in prepared:
        home_rows = books_by_id[game["id"]]["home"]
        if home_rows:
            kalshi_games += 1
        if game.get("espn_id") and cache.exists(f"espn/summary/{game['espn_id']}.json"):
            espn_games += 1
        if game.get("total"):
            total_games += 1
    return {
        "delays": delay_info,
        "games": {
            "bet_seasons": len(prepared),
            "matched": sum(1 for game in prepared if game.get("home_token")),
            "kalshi": kalshi_games,
            "espn": espn_games,
            "totals": total_games,
            "disagreements": disagreements,
        },
        "nights": nights,
        "in": inn,
        "out": out,
        "chosen": chosen,
        "frozen": frozen,
        "bets": bets,
        "fees": {"game": game_fee, "total": total_fee},
        "notes": notes,
        "limited": bool(limit),
        "round2": _round2_block(bets) if round2 else None,
        "round3": _round3_block(bets) if round3 else None,
        "round4": _round4_block(bets) if round4 else None,
        "round5": _round5_block(bets) if round5 else None,
        "round6": _round6_block(bets) if round6 else None,
        "round7": _round7_block(bets) if round7 else None,
        "round8": _round8_block(bets) if round8 else None,
        "round9": _round9_block(bets) if round9 else None,
        "round10": _round10_block(bets) if round10 else None,
        "round11": _round11_block(bets) if round11 else None,
        "round12": _round12_block(bets) if round12 else None,
        "round13": _round13_block(bets) if round13 else None,
        "round14": _round14_block(bets) if round14 else None,
        "round15": _round15_block(bets) if round15 else None,
        "round16": _round16_block(bets) if round16 else None,
        "round17": _round17_block(bets) if round17 else None,
        "round18": _round18_block(bets) if round18 else None,
        "round19": _round19_block(bets) if round19 else None,
        "round20": _round20_block(bets) if round20 else None,
        "round21": _round21_block(bets) if round21 else None,
        "round22": _round22_block(bets) if round22 else None,
        "round23": _round23_block(bets) if round23 else None,
        "round24": _round24_block(bets) if round24 else None,
        "round25": _round25_block(bets) if round25 else None,
        "round26": _round26_block(bets) if round26 else None,
        "round27": _round27_block(bets) if round27 else None,
        "round28": _round28_block(bets) if round28 else None,
        "round29": _round29_block(bets) if round29 else None,
        "round30": _round30_block(bets) if round30 else None,
        "round31": _round31_block(bets) if round31 else None,
        "round32": _round32_block(bets) if round32 else None,
        "round33": _round33_block(bets) if round33 else None,
        "round34": _round34_block(bets) if round34 else None,
        "round35": _round35_block(bets) if round35 else None,
        "round36": _round36_block(bets) if round36 else None,
        "round37": _round37_block(bets) if round37 else None,
        "round38": _round38_block(bets) if round38 else None,
        "round39": _round39_block(bets) if round39 else None,
        "round40": _round40_block(bets) if round40 else None,
        "round41": _round41_block(bets) if round41 else None,
        "round42": _round42_block(bets) if round42 else None,
        "round43": _round43_block(bets) if round43 else None,
        "round44": _round44_block(bets) if round44 else None,
    }


def _notes(prepared, books_by_id, moves) -> dict:
    """Facts about the tape. Not an input to selection."""
    best = 0.0
    quoted = 0
    for game in prepared:
        books = books_by_id[game["id"]]
        action = game["puck"] - 15 * 60
        home_points = [(int(row[0]), float(row[1])) for row in books["poly"]]
        away_points = [(int(row[0]), float(row[1])) for row in books.get("poly_away") or []]
        prices = (
            (quote_at(_candles(books["home"]), action, PRE_FRESH), point_at(home_points, action, PRE_FRESH)),
            (quote_at(_candles(books["away"]), action, PRE_FRESH), point_at(away_points, action, PRE_FRESH)),
        )
        for quote, poly in prices:
            if poly is None or not tradable(quote):
                continue
            quoted += 1
            gap = (poly + poly_contract_fee(poly, game["poly_rate"])) - (quote["ask"] + contract_fee(quote["ask"], game["fee_type"]))
            if gap > best:
                best = gap
    sample = [move for _ready, move in moves]
    mean = 0.0 if not sample else sum(sample) / len(sample)
    return {"gap_quoted": quoted, "gap_best": best, "drift_n": len(sample), "drift_mean": mean}


def _bars(rule_id: str, inn: dict, out: dict, kept: set[str], strict: set[str]) -> str:
    marks = []
    if rule_id in kept:
        marks.append("new")
    if rule_id in strict:
        marks.append("old")
    return ", ".join(marks)


def render_round2(report: dict, published: dict) -> str:
    block = report["round2"]
    texts = dict(ROUND2)
    published_texts = dict(RULES)
    lines_out = ["## Round 2", ""]
    lines_out.append(
        "Appended on 9 December 2026. The seven rules below were fixed before this 2026/27 column was used to keep or drop one. "
        "The fill, the fee, the delay draw, and the as-of prices are the same as the table above. "
        "A rule is nominated from 2025/26 when it has at least 20 bets and a positive return after fees. "
        "The 90 percent band does not have to sit above zero. It is kept when 2026/27 was scored and that return is positive or zero. "
        "At most five are recommended, the ones with the highest 2025/26 return, counting the round-1 rules under this same bar. "
        "A rule that would also have cleared the old bar (40 bets, band above zero, positive close on at least 80 percent of bets, and the same out of sample on at least 20 bets) is marked old."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Bars |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    kept = set(block["kept"])
    strict = set(block["strict"])
    for rule_id, text in ROUND2:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {bars} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                bars=_bars(rule_id, inn, out, kept, strict),
            )
        )
    lines_out.append("")
    pool = []
    for rule_id, text in RULES:
        inn = published["in"][rule_id]
        out = published["out"][rule_id]
        if (inn.get("bets") or 0) >= MIN_LOOSE and inn.get("roi") is not None and inn["roi"] > 0 and out.get("roi") is not None and out["roi"] >= 0:
            pool.append({"id": rule_id, "roi": inn["roi"], "text": text, "strict": passes_strict(inn, out), "source": "round 1"})
    for rule_id in block["kept"]:
        pool.append({
            "id": rule_id,
            "roi": block["in"][rule_id]["roi"],
            "text": texts[rule_id],
            "strict": rule_id in strict,
            "source": "round 2",
        })
    pool.sort(key=lambda row: row["roi"], reverse=True)
    recommended = pool[:MAX_NOMINATE]
    lines_out.append("## What to freeze after round 2")
    lines_out.append("")
    lines_out.append(
        "The round-1 table above used the old bar, and under that bar nothing was frozen. "
        "The looser bar is applied here to that published table and to round 2. The round-1 numbers were not rescored."
    )
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in set(block["kept"])]
    if dropped:
        names = "; ".join(texts[rule_id] for rule_id in dropped)
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: " + names
        )
        lines_out.append("")
        if "intermission_p2" in dropped:
            lines_out.append(
                "The second-period moneyline is a slice of the intermission rule already in the live paper log. "
                "Its 2025/26 band sits above zero. 2026/27 lost money, so the live rule stays the first and second period together. The slice is not a new cutoff."
            )
            lines_out.append("")
    if not recommended:
        lines_out.append("No rule cleared the looser bar. Nothing further should be frozen.")
    else:
        lines_out.append(f"{len(recommended)} rule(s) to freeze as live paper rows. They are not claims that the backtest was proven.")
        for row in recommended:
            mark = " It would also have cleared the old bar." if row["strict"] else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(f"From {row['source']}. 2025/26 return {_pct(row['roi'])}.{mark}")
            lines_out.append("")
            lines_out.append(row["text"])
        lines_out.append("")
        lines_out.append(SHARED)
    outside = pool[MAX_NOMINATE:]
    if outside:
        lines_out.append("")
        lines_out.append(
            "These also cleared the looser bar and sit outside the five because the 2025/26 return was lower: "
            + "; ".join(published_texts.get(row["id"], texts.get(row["id"], row["id"])) for row in outside)
            + "."
        )
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round2(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round2(report, published)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 2"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round2"] = {
        "in": report["round2"]["in"],
        "out": report["round2"]["out"],
        "nominated": report["round2"]["nominated"],
        "kept": report["round2"]["kept"],
        "strict": report["round2"]["strict"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND2)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round3(report: dict) -> str:
    block = report["round3"]
    texts = dict(ROUND3)
    lines_out = ["## Round 3", ""]
    lines_out.append(
        "Appended on 9 December 2026. These seven rules were fixed before this 2026/27 column was used. "
        "They sit next to the rows that cleared the looser bar: rest and travel, special teams, and the intermission on Polymarket. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule is nominated from 2025/26 when it has at least 20 bets and a positive return after fees. "
        "It is kept when 2026/27 was scored and that return is positive or zero. "
        "At most five are recommended, the highest 2025/26 returns. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Bars |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    kept = set(block["kept"])
    strict = set(block["strict"])
    for rule_id, text in ROUND3:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {bars} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                bars=_bars(rule_id, inn, out, kept, strict),
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 3")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in kept]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)[:MAX_NOMINATE]
    if not ranked:
        lines_out.append("No round-3 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        lines_out.append(f"{len(ranked)} round-3 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        for rule_id in ranked:
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(f"2025/26 return {_pct(block['in'][rule_id]['roi'])}.{mark}")
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round3(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round3(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 3"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round3"] = {
        "in": report["round3"]["in"],
        "out": report["round3"]["out"],
        "nominated": report["round3"]["nominated"],
        "kept": report["round3"]["kept"],
        "strict": report["round3"]["strict"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND3)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round4(report: dict) -> str:
    block = report["round4"]
    texts = dict(ROUND4)
    lines_out = ["## Round 4", ""]
    lines_out.append(
        "Appended on 9 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule is nominated from 2025/26 when it has at least 20 bets and a positive return after fees. "
        "It is kept when 2026/27 was scored and that return is positive or zero. "
        "At most five are recommended, the highest 2025/26 returns. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Bars |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    kept = set(block["kept"])
    strict = set(block["strict"])
    for rule_id, text in ROUND4:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {bars} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                bars=_bars(rule_id, inn, out, kept, strict),
            )
        )
    lines_out.append("")
    lines_out.append("No visitor in these two seasons played three games in the previous four days, so the dense-schedule rule had no candidates.")
    lines_out.append("")
    lines_out.append("## What to freeze after round 4")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in kept]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)[:MAX_NOMINATE]
    if not ranked:
        lines_out.append("No round-4 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        lines_out.append(f"{len(ranked)} round-4 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        for rule_id in ranked:
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(f"2025/26 return {_pct(block['in'][rule_id]['roi'])}.{mark}")
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round4(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round4(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 4"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round4"] = {
        "in": report["round4"]["in"],
        "out": report["round4"]["out"],
        "nominated": report["round4"]["nominated"],
        "kept": report["round4"]["kept"],
        "strict": report["round4"]["strict"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND4)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round5(report: dict) -> str:
    block = report["round5"]
    texts = dict(ROUND5)
    lines_out = ["## Round 5", ""]
    lines_out.append(
        "Appended on 9 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "The bands were chosen because the quote is common, not because a return looked good. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND5:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 5")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-5 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        lines_out.append(f"{len(ranked)} round-5 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round5(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round5(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 5"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round5"] = {
        "in": report["round5"]["in"],
        "out": report["round5"]["out"],
        "nominated": report["round5"]["nominated"],
        "kept": report["round5"]["kept"],
        "strict": report["round5"]["strict"],
        "labels": report["round5"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND5)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round6(report: dict) -> str:
    block = report["round6"]
    texts = dict(ROUND6)
    lines_out = ["## Round 6", ""]
    lines_out.append(
        "Appended on 9 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "The road-dog band stops at 50 cents, below the visitor band already scored at 55 to 70. "
        "The home band is above 40 cents and below 50, so it does not sit on the frozen 20-to-40 dog or the 50-to-70 favorite. "
        "The under is the no side of the total. The 3 cent dip is a fall, not the 2 cent stale gate. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND6:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 6")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-6 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        lines_out.append(f"{len(ranked)} round-6 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round6(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round6(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 6"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round6"] = {
        "in": report["round6"]["in"],
        "out": report["round6"]["out"],
        "nominated": report["round6"]["nominated"],
        "kept": report["round6"]["kept"],
        "strict": report["round6"]["strict"],
        "labels": report["round6"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND6)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round7(report: dict) -> str:
    block = report["round7"]
    texts = dict(ROUND7)
    lines_out = ["## Round 7", ""]
    lines_out.append(
        "Appended on 9 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "Thursday is not the Saturday home rule. Saturday here buys the visitor. "
        "The 3 cent rise buys the visitor. The earlier dip bought the home side after a fall. "
        "The under is after a period with at least two goals, with no model cutoff. "
        "The third-period clock is not the second-period clock. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND7:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 7")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-7 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        lines_out.append(f"{len(ranked)} round-7 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round7(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round7(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 7"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round7"] = {
        "in": report["round7"]["in"],
        "out": report["round7"]["out"],
        "nominated": report["round7"]["nominated"],
        "kept": report["round7"]["kept"],
        "strict": report["round7"]["strict"],
        "labels": report["round7"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND7)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round8(report: dict) -> str:
    block = report["round8"]
    texts = dict(ROUND8)
    lines_out = ["## Round 8", ""]
    lines_out.append(
        "Appended on 9 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "October is not a weekday already scored. Tuesday buys the visitor, not the Thursday or Saturday home side. "
        "The first horn buys the home team with no model. "
        "A two-goal lead at the second horn buys the leader with no model. "
        "A one-goal game at the first horn buys the trailer with no model. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND8:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 8")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-8 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        lines_out.append(
            "The clock was after 20:00 UTC on 9 December 2026, so these passes are waiting to freeze. "
            "They are not wired into the live paper log in this pull request."
        )
        lines_out.append("")
        lines_out.append("## Waiting to freeze")
        lines_out.append("")
        lines_out.append(f"{len(ranked)} round-8 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round8(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round8(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 8"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round8"] = {
        "in": report["round8"]["in"],
        "out": report["round8"]["out"],
        "nominated": report["round8"]["nominated"],
        "kept": report["round8"]["kept"],
        "strict": report["round8"]["strict"],
        "labels": report["round8"]["labels"],
        "waiting_to_freeze": report["round8"]["kept"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND8)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round9(report: dict) -> str:
    block = report["round9"]
    texts = dict(ROUND9)
    lines_out = ["## Round 9", ""]
    lines_out.append(
        "Appended on 9 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "Tuesday here buys the home team. The Tuesday visitor was a different side. "
        "A division game uses the 2025/26 alignment, with Utah in the Central, and the same clubs in 2026/27. "
        "Three days is the home club only. It is not the rule where neither club played yesterday, and it has no stale-price gate. "
        "The one-goal leader is not the trailer. "
        "A tie at the end of the third period is the break before overtime, not a tied second period. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND9:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 9")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-9 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        lines_out.append(
            "The clock was after 20:00 UTC on 9 December 2026, so these passes are waiting to freeze. "
            "They are not wired into the live paper log in this pull request."
        )
        lines_out.append("")
        lines_out.append("## Waiting to freeze")
        lines_out.append("")
        lines_out.append(f"{len(ranked)} round-9 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round9(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round9(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 9"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round9"] = {
        "in": report["round9"]["in"],
        "out": report["round9"]["out"],
        "nominated": report["round9"]["nominated"],
        "kept": report["round9"]["kept"],
        "strict": report["round9"]["strict"],
        "labels": report["round9"]["labels"],
        "waiting_to_freeze": report["round9"]["kept"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND9)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round10(report: dict) -> str:
    block = report["round10"]
    texts = dict(ROUND10)
    lines_out = ["## Round 10", ""]
    lines_out.append(
        "Appended on 10 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "Thursday here buys the visitor. The Thursday home side was a different bet. "
        "November is not October. "
        "Three days is the visitor only. The earlier three-day rule bought the home club, and this one has no stale-price gate. "
        "A one-goal lead at the second horn buys the leader. The two-goal lead and the first-period leader are different rules. "
        "A tie at the first horn buys the home team with no model. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND10:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 10")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-10 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        lines_out.append(
            "The clock was inside 08:00 to 20:00 UTC on 10 December 2026, and no NHL game was in progress, "
            "so a pass here is frozen as a live paper row."
        )
        lines_out.append("")
        lines_out.append(f"{len(ranked)} round-10 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round10(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round10(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 10"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round10"] = {
        "in": report["round10"]["in"],
        "out": report["round10"]["out"],
        "nominated": report["round10"]["nominated"],
        "kept": report["round10"]["kept"],
        "strict": report["round10"]["strict"],
        "labels": report["round10"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND10)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round11(report: dict) -> str:
    block = report["round11"]
    texts = dict(ROUND11)
    lines_out = ["## Round 11", ""]
    lines_out.append(
        "Appended on 10 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "Wednesday buys the home team. Sunday buys the visitor. "
        "December is not October or November. "
        "A different conference is not the same-division rule. East is the Atlantic and the Metropolitan. "
        "West is the Central and the Pacific, with Utah in the Central. "
        "A one-goal game at the second horn buys the trailer. The leader in that spot was a different bet. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND11:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 11")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-11 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        lines_out.append(
            "The clock was inside 08:00 to 20:00 UTC on 10 December 2026, and no NHL game was in progress, "
            "so a pass here is frozen as a live paper row."
        )
        lines_out.append("")
        lines_out.append(f"{len(ranked)} round-11 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round11(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round11(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 11"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round11"] = {
        "in": report["round11"]["in"],
        "out": report["round11"]["out"],
        "nominated": report["round11"]["nominated"],
        "kept": report["round11"]["kept"],
        "strict": report["round11"]["strict"],
        "labels": report["round11"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND11)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round12(report: dict) -> str:
    block = report["round12"]
    texts = dict(ROUND12)
    lines_out = ["## Round 12", ""]
    lines_out.append(
        "Appended on 10 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "Monday buys the home team. Sunday here buys the home team. The Sunday visitor was a different bet. "
        "The same conference and a different division is not the same-division rule and not the cross-conference rule. "
        "East is the Atlantic and the Metropolitan. West is the Central and the Pacific, with Utah in the Central. "
        "Exactly two days is the visitor only. It is not the three-day visitor rule and not a back-to-back. "
        "A tie at the second horn buys the home team with no model. The first-period tie was a different horn. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND12:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 12")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-12 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        lines_out.append(
            "The clock was inside 08:00 to 20:00 UTC on 10 December 2026, and no NHL game was in progress, "
            "so a pass here is frozen as a live paper row."
        )
        lines_out.append("")
        lines_out.append(f"{len(ranked)} round-12 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round12(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round12(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 12"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round12"] = {
        "in": report["round12"]["in"],
        "out": report["round12"]["out"],
        "nominated": report["round12"]["nominated"],
        "kept": report["round12"]["kept"],
        "strict": report["round12"]["strict"],
        "labels": report["round12"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND12)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round13(report: dict) -> str:
    block = report["round13"]
    texts = dict(ROUND13)
    lines_out = ["## Round 13", ""]
    lines_out.append(
        "Appended on 10 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "Monday here buys the visitor. The Monday home side was a different bet. "
        "Wednesday here buys the visitor. The Wednesday home side was a different bet. "
        "Friday has not been scored before. This one buys the visitor. "
        "Exactly two days is the home club. The earlier two-day rule bought the visitor. "
        "It is not the three-day home rule and not a back-to-back. "
        "November here buys the visitor. The November home side was a different bet. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND13:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 13")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-13 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        lines_out.append(
            "The clock was inside 08:00 to 20:00 UTC on 10 December 2026, and no NHL game was in progress, "
            "so a pass here is frozen as a live paper row."
        )
        lines_out.append("")
        lines_out.append(f"{len(ranked)} round-13 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round13(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round13(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 13"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round13"] = {
        "in": report["round13"]["in"],
        "out": report["round13"]["out"],
        "nominated": report["round13"]["nominated"],
        "kept": report["round13"]["kept"],
        "strict": report["round13"]["strict"],
        "labels": report["round13"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND13)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round14(report: dict) -> str:
    block = report["round14"]
    texts = dict(ROUND14)
    lines_out = ["## Round 14", ""]
    lines_out.append(
        "Appended on 10 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "Friday here buys the home team. The Friday visitor was a different bet. "
        "October here buys the visitor. The October home side was a different bet. "
        "December here buys the visitor. The December home side was a different bet. "
        "The same division here buys the visitor. The same-division home side was a different bet. "
        "At 10:00 of the second period this buys the home team, with no model. "
        "The earlier 10:00 rule required the live win model to be at least 4 cents above the ask, and it could buy either side. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND14:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 14")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-14 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        lines_out.append(
            "The clock was inside 08:00 to 20:00 UTC on 10 December 2026, and no NHL game was in progress, "
            "so a pass here is frozen as a live paper row."
        )
        lines_out.append("")
        lines_out.append(f"{len(ranked)} round-14 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round14(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round14(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 14"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round14"] = {
        "in": report["round14"]["in"],
        "out": report["round14"]["out"],
        "nominated": report["round14"]["nominated"],
        "kept": report["round14"]["kept"],
        "strict": report["round14"]["strict"],
        "labels": report["round14"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND14)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round15(report: dict) -> str:
    block = report["round15"]
    texts = dict(ROUND15)
    lines_out = ["## Round 15", ""]
    lines_out.append(
        "Appended on 10 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "The Atlantic is the home club's division. The other three divisions are not this rule. "
        "A different conference here buys the visitor. The cross-conference home side was a different bet. "
        "East is the Atlantic and the Metropolitan. West is the Central and the Pacific, with Utah in the Central. "
        "10:00 of the first period buys the home team, with no model. "
        "The first horn, and 10:00 of the second period, were different moments. "
        "10:00 of the third period buys the home team, with no model. "
        "The earlier third-period 10:00 rule required the live win model to be at least 4 cents above the ask. "
        "The first horn here buys the visitor. The first-horn home side was a different bet. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND15:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 15")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-15 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        lines_out.append(
            "The 08:00 to 20:00 UTC window on 10 December 2026 closes before a live row can be wired. "
            "No NHL game was in progress. A pass here is waiting to freeze. It is not a live paper row yet."
        )
        lines_out.append("")
        lines_out.append(f"{len(ranked)} round-15 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round15(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round15(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 15"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round15"] = {
        "in": report["round15"]["in"],
        "out": report["round15"]["out"],
        "nominated": report["round15"]["nominated"],
        "kept": report["round15"]["kept"],
        "strict": report["round15"]["strict"],
        "labels": report["round15"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND15)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round16(report: dict) -> str:
    block = report["round16"]
    texts = dict(ROUND16)
    lines_out = ["## Round 16", ""]
    lines_out.append(
        "Appended on 10 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "The Metropolitan is the home club's division. The Atlantic home side was a different division. "
        "The Pacific here is the visitor's club. "
        "The same conference and a different division here buys the visitor. The home side of that matchup was a different bet. "
        "East is the Atlantic and the Metropolitan. West is the Central and the Pacific, with Utah in the Central. "
        "The second horn here buys the visitor, with no score filter. "
        "A two-goal lead at that horn buys the trailer. The two-goal leader was a different bet. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND16:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 16")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-16 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        lines_out.append(
            "The clock was past 20:00 UTC on 10 December 2026, so a pass here is waiting to freeze. "
            "It is not a live paper row yet. No NHL game was in progress."
        )
        lines_out.append("")
        lines_out.append(f"{len(ranked)} round-16 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round16(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round16(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 16"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round16"] = {
        "in": report["round16"]["in"],
        "out": report["round16"]["out"],
        "nominated": report["round16"]["nominated"],
        "kept": report["round16"]["kept"],
        "strict": report["round16"]["strict"],
        "labels": report["round16"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND16)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round17(report: dict) -> str:
    block = report["round17"]
    texts = dict(ROUND17)
    lines_out = ["## Round 17", ""]
    lines_out.append(
        "Appended on 11 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "These are the division sides that were still open. "
        "The Atlantic home side, the Metropolitan home side, and the Pacific visitor were different bets. "
        "Central here is both the home club and, separately, the visitor's club. "
        "Pacific here is the home club. "
        "The Atlantic and the Metropolitan here are the visitor's club. "
        "East is the Atlantic and the Metropolitan. West is the Central and the Pacific, with Utah in the Central. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND17:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 17")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-17 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        lines_out.append(
            "The clock was inside 08:00 to 20:00 UTC on 11 December 2026, and no NHL game was in progress, "
            "so a pass here is frozen as a live paper row."
        )
        lines_out.append("")
        lines_out.append(f"{len(ranked)} round-17 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round17(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round17(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 17"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round17"] = {
        "in": report["round17"]["in"],
        "out": report["round17"]["out"],
        "nominated": report["round17"]["nominated"],
        "kept": report["round17"]["kept"],
        "strict": report["round17"]["strict"],
        "labels": report["round17"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND17)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round18(report: dict) -> str:
    block = report["round18"]
    texts = dict(ROUND18)
    lines_out = ["## Round 18", ""]
    lines_out.append(
        "Appended on 11 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "The pregame row buys the home team in every game. Every earlier home row had a day, a month, a division, a rest gap, or a price band. "
        "The second horn here buys the home team, with no score filter. The visitor at that horn was a different bet. The first horn was a different horn. "
        "A two-goal lead at the first horn buys the leader. The two-goal leader at the second horn was a different horn, and the one-goal leader at the first horn was a different margin. "
        "The third horn here buys the visitor, with no score filter. A tie at that horn bought the home team. "
        "10:00 of the first period here buys the visitor. The home side of that clock was a different bet. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND18:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 18")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-18 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        lines_out.append(
            "The clock was inside 08:00 to 20:00 UTC on 11 December 2026, and no NHL game was in progress, "
            "so a pass here is frozen as a live paper row."
        )
        lines_out.append("")
        lines_out.append(f"{len(ranked)} round-18 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round18(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round18(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 18"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round18"] = {
        "in": report["round18"]["in"],
        "out": report["round18"]["out"],
        "nominated": report["round18"]["nominated"],
        "kept": report["round18"]["kept"],
        "strict": report["round18"]["strict"],
        "labels": report["round18"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND18)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round19(report: dict) -> str:
    block = report["round19"]
    texts = dict(ROUND19)
    lines_out = ["## Round 19", ""]
    lines_out.append(
        "Appended on 11 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "Late is a scheduled faceoff at or after 02:00 UTC and before 17:00 UTC. That is 9:00 PM Eastern or later. "
        "Early is a scheduled faceoff at or after 17:00 UTC and before 23:00 UTC. That is noon Eastern through 6:00 PM Eastern. "
        "The 7:00 PM Eastern slate sits between those windows and is not in these rows. "
        "Each window is scored on the home side and, separately, on the visitor. "
        "10:00 of the second period here buys the visitor. The home side of that clock was a different bet. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND19:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 19")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-19 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        lines_out.append(
            "The clock was inside 08:00 to 20:00 UTC on 11 December 2026, and no NHL game was in progress, "
            "so a pass here is frozen as a live paper row."
        )
        lines_out.append("")
        lines_out.append(f"{len(ranked)} round-19 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round19(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round19(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 19"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round19"] = {
        "in": report["round19"]["in"],
        "out": report["round19"]["out"],
        "nominated": report["round19"]["nominated"],
        "kept": report["round19"]["kept"],
        "strict": report["round19"]["strict"],
        "labels": report["round19"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND19)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round20(report: dict) -> str:
    block = report["round20"]
    texts = dict(ROUND20)
    lines_out = ["## Round 20", ""]
    lines_out.append(
        "Appended on 11 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "The faceoff window is at or after 00:00 UTC and before 02:00 UTC. That is the 7:00 PM Eastern slate. "
        "Late and early faceoffs were different windows. This one is scored on the home side and, separately, on the visitor. "
        "A tie at the first horn buys the visitor. The home side of that tie was a different bet. "
        "A tie at the second horn buys the visitor. The home side of that tie was a different bet. "
        "10:00 of the third period here buys the visitor. The home side of that clock was a different bet. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND20:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 20")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-20 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        lines_out.append(
            "The clock was inside 08:00 to 20:00 UTC on 11 December 2026, and no NHL game was in progress, "
            "so a pass here is frozen as a live paper row."
        )
        lines_out.append("")
        lines_out.append(f"{len(ranked)} round-20 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round20(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round20(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 20"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round20"] = {
        "in": report["round20"]["in"],
        "out": report["round20"]["out"],
        "nominated": report["round20"]["nominated"],
        "kept": report["round20"]["kept"],
        "strict": report["round20"]["strict"],
        "labels": report["round20"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND20)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round21(report: dict) -> str:
    block = report["round21"]
    texts = dict(ROUND21)
    lines_out = ["## Round 21", ""]
    lines_out.append(
        "Appended on 11 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "The pregame row buys the visitor in every game. The home side of every game was a different bet. "
        "It is not the 7:00 PM Eastern slate. "
        "Both announced starters being the usual starters here buys the visitor, and there is no stale-price gate. "
        "The earlier usual-starter row bought the home side and required the home price to have moved 2 cents or less. "
        "A two-goal lead at the first horn buys the trailer. The two-goal leader at that horn was a different bet. "
        "A tie at the third horn buys the visitor. The home side of that tie was a different bet. "
        "A scoreless first period buys the over. The earlier total at a horn required a model gap, or at least two goals in the period. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND21:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 21")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-21 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        lines_out.append(
            "The clock was inside 08:00 to 20:00 UTC on 11 December 2026, and no NHL game was in progress. "
            "The pass is waiting to freeze. The replay reads each starter from the first shot in that game's play-by-play. "
            "That goalie is not known at the 15-minute mark, so a live row at that mark would look ahead. It is not wired."
        )
        lines_out.append("")
        lines_out.append(f"{len(ranked)} round-21 rule(s) cleared the looser bar. This pass is not a live paper row.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round21(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round21(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 21"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round21"] = {
        "in": report["round21"]["in"],
        "out": report["round21"]["out"],
        "nominated": report["round21"]["nominated"],
        "kept": report["round21"]["kept"],
        "strict": report["round21"]["strict"],
        "labels": report["round21"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND21)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round44(report: dict) -> str:
    block = report["round44"]
    texts = dict(ROUND44)
    now = datetime.now(timezone.utc)
    clock = now.strftime("%H:%M")
    day = f"{now.day} December {now.year}"
    inside = 8 <= now.hour < 20
    lines_out = ["## Round 44", ""]
    lines_out.append(
        "Appended on 14 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "The total price is the over's ask at the same 15-minute mark. The bet is the moneyline, not the total. "
        "The earlier over and under rows bought the total. These rows do not. "
        "A game with no fresh total quote is not in the four price rows. "
        "Fifty cents is the coarse cut. At 50 cents or higher, the over is the favored side. Under 50 cents, it is not. "
        "One club in Canada means Montreal, Toronto, Ottawa, Winnipeg, Calgary, Edmonton, or Vancouver, and the other club is not one of those. "
        "The Canadian-rink row was the building. This row is the two clubs' home countries. Utah is not a Canadian club. "
        "The next game on the schedule is not in these rules. "
        "A previous game's score, margin, rest, and weekday are not in them. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND44:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 44")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-44 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        quiet = inside and _board_is_pre(now.strftime("%Y%m%d"))
        if quiet:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and no NHL game was in progress, "
                "so a pass here is frozen as a live paper row."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-44 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        elif inside:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and an NHL game was in progress, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-44 rule(s) cleared the looser bar. This pass is not a live paper row.")
        else:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, outside 08:00 to 20:00, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-44 rule(s) cleared the looser bar. This pass is not a live paper row.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round44(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round44(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 44"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round44"] = {
        "in": report["round44"]["in"],
        "out": report["round44"]["out"],
        "nominated": report["round44"]["nominated"],
        "kept": report["round44"]["kept"],
        "strict": report["round44"]["strict"],
        "labels": report["round44"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND44)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round43(report: dict) -> str:
    block = report["round43"]
    texts = dict(ROUND43)
    now = datetime.now(timezone.utc)
    clock = now.strftime("%H:%M")
    day = f"{now.day} December {now.year}"
    inside = 8 <= now.hour < 20
    lines_out = ["## Round 43", ""]
    lines_out.append(
        "Appended on 14 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "The next game is the club's next regular-season game on the schedule. "
        "Tonight's score is not in it. The rink of the previous game is not in it. "
        "The earlier rows used where the club played last. These rows use where it is scheduled to play next. "
        "A season finale has no next game and is not a bet. "
        "One pair buys a side when the home team's next game is also at home. "
        "The other pair buys a side when that next game is on the road. "
        "The fifth row buys the visitor when the visitor's next game is at home. "
        "The hours between the two home rinks are not in these rules. An original-six club is not in them. "
        "A previous game's score, margin, rest, and weekday are not in them. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND43:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 43")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-43 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        quiet = inside and _board_is_pre(now.strftime("%Y%m%d"))
        if quiet:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and no NHL game was in progress, "
                "so a pass here is frozen as a live paper row."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-43 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        elif inside:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and an NHL game was in progress, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-43 rule(s) cleared the looser bar. This pass is not a live paper row.")
        else:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, outside 08:00 to 20:00, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-43 rule(s) cleared the looser bar. This pass is not a live paper row.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round43(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round43(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 43"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round43"] = {
        "in": report["round43"]["in"],
        "out": report["round43"]["out"],
        "nominated": report["round43"]["nominated"],
        "kept": report["round43"]["kept"],
        "strict": report["round43"]["strict"],
        "labels": report["round43"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND43)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round42(report: dict) -> str:
    block = report["round42"]
    texts = dict(ROUND42)
    now = datetime.now(timezone.utc)
    clock = now.strftime("%H:%M")
    day = f"{now.day} December {now.year}"
    inside = 8 <= now.hour < 20
    lines_out = ["## Round 42", ""]
    lines_out.append(
        "Appended on 14 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "The distance is the hours between the two clubs' own home rinks. "
        "It is not the rink where the visitor played its previous game. "
        "There is no stale-price gate, and the visitor does not have to have played yesterday. "
        "A long trip is at least two hours. A short trip is under two hours. "
        "The earlier travel rows required that previous game and a price that had barely moved. These rows do not. "
        "An original-six visitor is Boston, Chicago, Detroit, Montreal, the Rangers, or Toronto. "
        "The Islanders are not in that list. "
        "A meeting count and a Canadian rink are not in these rules. "
        "A previous game's score, margin, rest, and weekday are not in them. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND42:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 42")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-42 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        quiet = inside and _board_is_pre(now.strftime("%Y%m%d"))
        if quiet:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and no NHL game was in progress, "
                "so a pass here is frozen as a live paper row."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-42 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        elif inside:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and an NHL game was in progress, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-42 rule(s) cleared the looser bar. This pass is not a live paper row.")
        else:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, outside 08:00 to 20:00, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-42 rule(s) cleared the looser bar. This pass is not a live paper row.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round42(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round42(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 42"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round42"] = {
        "in": report["round42"]["in"],
        "out": report["round42"]["out"],
        "nominated": report["round42"]["nominated"],
        "kept": report["round42"]["kept"],
        "strict": report["round42"]["strict"],
        "labels": report["round42"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND42)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round41(report: dict) -> str:
    block = report["round41"]
    texts = dict(ROUND41)
    now = datetime.now(timezone.utc)
    clock = now.strftime("%H:%M")
    day = f"{now.day} December {now.year}"
    inside = 8 <= now.hour < 20
    lines_out = ["## Round 41", ""]
    lines_out.append(
        "Appended on 14 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "A meeting count is how many regular-season games these two clubs have already played this season. "
        "The winner of an earlier meeting is not in it. Tonight's score is not in it. "
        "A first meeting has a count of zero. A later meeting has a count of at least one. "
        "The earlier meeting rows bought the club that won or lost that game. These rows do not. "
        "A Canadian rink is the home building of Montreal, Toronto, Ottawa, Winnipeg, Calgary, Edmonton, or Vancouver. "
        "Utah is not in that list. The slate size and a national broadcast are not in these rules. "
        "A previous game's score, margin, rest, and weekday are not in them. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND41:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 41")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-41 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        quiet = inside and _board_is_pre(now.strftime("%Y%m%d"))
        if quiet:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and no NHL game was in progress, "
                "so a pass here is frozen as a live paper row."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-41 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        elif inside:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and an NHL game was in progress, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-41 rule(s) cleared the looser bar. This pass is not a live paper row.")
        else:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, outside 08:00 to 20:00, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-41 rule(s) cleared the looser bar. This pass is not a live paper row.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round41(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round41(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 41"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round41"] = {
        "in": report["round41"]["in"],
        "out": report["round41"]["out"],
        "nominated": report["round41"]["nominated"],
        "kept": report["round41"]["kept"],
        "strict": report["round41"]["strict"],
        "labels": report["round41"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND41)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round40(report: dict) -> str:
    block = report["round40"]
    texts = dict(ROUND40)
    now = datetime.now(timezone.utc)
    clock = now.strftime("%H:%M")
    day = f"{now.day} December {now.year}"
    inside = 8 <= now.hour < 20
    lines_out = ["## Round 40", ""]
    lines_out.append(
        "Appended on 14 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "The slate is the number of regular-season games on that date. Tonight's score is not in it. "
        "A busy night has at least eight games. A quiet night has seven or fewer. "
        "The national row buys the home team when the schedule lists a United States national broadcast. "
        "A local broadcast is not that row. "
        "A previous game's score, margin, rest, and weekday are not in these rules. "
        "A goal and a power play are not in them. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND40:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 40")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-40 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        quiet = inside and _board_is_pre(now.strftime("%Y%m%d"))
        if quiet:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and no NHL game was in progress, "
                "so a pass here is frozen as a live paper row."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-40 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        elif inside:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and an NHL game was in progress, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-40 rule(s) cleared the looser bar. This pass is not a live paper row.")
        else:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, outside 08:00 to 20:00, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-40 rule(s) cleared the looser bar. This pass is not a live paper row.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round40(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round40(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 40"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round40"] = {
        "in": report["round40"]["in"],
        "out": report["round40"]["out"],
        "nominated": report["round40"]["nominated"],
        "kept": report["round40"]["kept"],
        "strict": report["round40"]["strict"],
        "labels": report["round40"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND40)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round39(report: dict) -> str:
    block = report["round39"]
    texts = dict(ROUND39)
    now = datetime.now(timezone.utc)
    clock = now.strftime("%H:%M")
    day = f"{now.day} December {now.year}"
    inside = 8 <= now.hour < 20
    lines_out = ["## Round 39", ""]
    lines_out.append(
        "Appended on 14 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "Each one is a moment in tonight's game. A previous game's score, margin, rest, and weekday are not in it. "
        "The first goal is the first regulation goal. Overtime is left out. "
        "The team that scored and the team that was scored on are the two sides of that goal. "
        "A tying goal is a later regulation goal that levels the score. The opening goal is not a tie. "
        "A second regulation goal whose clock falls before the detection delay has elapsed is not a bet. "
        "The power-play row buys the team that just gained the extra skater. "
        "It has no model gap and no band around the pre-whistle trade. "
        "A goal in the previous two minutes is skipped, the same way the other whistle rows are skipped. "
        "The earlier power-play row required the rates to add at least 4 cents and the ask to sit within 2 cents of the pre-whistle trade. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND39:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 39")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-39 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        quiet = inside and _board_is_pre(now.strftime("%Y%m%d"))
        if quiet:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and no NHL game was in progress, "
                "so a pass here is frozen as a live paper row."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-39 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        elif inside:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and an NHL game was in progress, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-39 rule(s) cleared the looser bar. This pass is not a live paper row.")
        else:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, outside 08:00 to 20:00, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-39 rule(s) cleared the looser bar. This pass is not a live paper row.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round39(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round39(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 39"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round39"] = {
        "in": report["round39"]["in"],
        "out": report["round39"]["out"],
        "nominated": report["round39"]["nominated"],
        "kept": report["round39"]["kept"],
        "strict": report["round39"]["strict"],
        "labels": report["round39"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND39)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round38(report: dict) -> str:
    block = report["round38"]
    texts = dict(ROUND38)
    now = datetime.now(timezone.utc)
    clock = now.strftime("%H:%M")
    day = f"{now.day} December {now.year}"
    inside = 8 <= now.hour < 20
    lines_out = ["## Round 38", ""]
    lines_out.append(
        "Appended on 14 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "A previous game is one already played this season. Tonight's score is not in it. "
        "A season opener has no previous game. "
        "Two or more goals is not a one-goal game. A one-goal game is not a two-goal game. A win is not a loss. "
        "The visitor bet when the home club won by two or more is the other side of the earlier home bet on that same win. "
        "The visitor bet when the home club won by one is the other side of the earlier home bet on that one-goal win. "
        "The home bet when the visitor won by two or more is the other side of the earlier visitor bet on that win. "
        "The visitor bet when the home club lost by two or more is the other side of the earlier home bet on that loss. "
        "The visitor bet when the home club lost by one is the other side of the earlier home bet on that one-goal loss. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND38:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 38")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-38 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        quiet = inside and _board_is_pre(now.strftime("%Y%m%d"))
        if quiet:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and no NHL game was in progress, "
                "so a pass here is frozen as a live paper row."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-38 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        elif inside:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and an NHL game was in progress, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-38 rule(s) cleared the looser bar. This pass is not a live paper row.")
        else:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, outside 08:00 to 20:00, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-38 rule(s) cleared the looser bar. This pass is not a live paper row.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round38(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round38(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 38"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round38"] = {
        "in": report["round38"]["in"],
        "out": report["round38"]["out"],
        "nominated": report["round38"]["nominated"],
        "kept": report["round38"]["kept"],
        "strict": report["round38"]["strict"],
        "labels": report["round38"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND38)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round37(report: dict) -> str:
    block = report["round37"]
    texts = dict(ROUND37)
    now = datetime.now(timezone.utc)
    clock = now.strftime("%H:%M")
    day = f"{now.day} December {now.year}"
    inside = 8 <= now.hour < 20
    lines_out = ["## Round 37", ""]
    lines_out.append(
        "Appended on 13 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "A previous game is one already played this season. Tonight's score is not in it. "
        "A season opener has no previous game. "
        "Five or six combined goals is the middle. At most four and at least seven were different rows. "
        "The visitor bet on the home club's five-or-six game is the other side of the home bet. "
        "The visitor bet on a home club's game of four or fewer is the other side of the earlier home bet. "
        "The home bet on the visitor's seven-goal game is the other side of the earlier visitor bet. "
        "The visitor's own five-or-six game is a different previous game from the home club's. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND37:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 37")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-37 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        quiet = inside and _board_is_pre(now.strftime("%Y%m%d"))
        if quiet:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and no NHL game was in progress, "
                "so a pass here is frozen as a live paper row."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-37 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        elif inside:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and an NHL game was in progress, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-37 rule(s) cleared the looser bar. This pass is not a live paper row.")
        else:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, outside 08:00 to 20:00, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-37 rule(s) cleared the looser bar. This pass is not a live paper row.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round37(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round37(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 37"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round37"] = {
        "in": report["round37"]["in"],
        "out": report["round37"]["out"],
        "nominated": report["round37"]["nominated"],
        "kept": report["round37"]["kept"],
        "strict": report["round37"]["strict"],
        "labels": report["round37"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND37)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round36(report: dict) -> str:
    block = report["round36"]
    texts = dict(ROUND36)
    now = datetime.now(timezone.utc)
    clock = now.strftime("%H:%M")
    day = f"{now.day} December {now.year}"
    inside = 8 <= now.hour < 20
    lines_out = ["## Round 36", ""]
    lines_out.append(
        "Appended on 13 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "A previous game is one already played this season. Tonight's score is not in it. "
        "A season opener has no previous game. "
        "Combined goals are the two scores in that previous game added together. "
        "Seven is not four goals by one club. A four-goal game can still fall short of seven. "
        "At most four combined is the low game. It is not four goals by one club. "
        "The visitor bet on a home club's seven-goal game is the other side of the home bet. "
        "The visitor's own previous total is a different game from the home club's. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND36:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 36")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-36 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        quiet = inside and _board_is_pre(now.strftime("%Y%m%d"))
        if quiet:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and no NHL game was in progress, "
                "so a pass here is frozen as a live paper row."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-36 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        elif inside:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and an NHL game was in progress, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-36 rule(s) cleared the looser bar. This pass is not a live paper row.")
        else:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, outside 08:00 to 20:00, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-36 rule(s) cleared the looser bar. This pass is not a live paper row.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round36(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round36(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 36"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round36"] = {
        "in": report["round36"]["in"],
        "out": report["round36"]["out"],
        "nominated": report["round36"]["nominated"],
        "kept": report["round36"]["kept"],
        "strict": report["round36"]["strict"],
        "labels": report["round36"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND36)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round35(report: dict) -> str:
    block = report["round35"]
    texts = dict(ROUND35)
    now = datetime.now(timezone.utc)
    clock = now.strftime("%H:%M")
    day = f"{now.day} December {now.year}"
    inside = 8 <= now.hour < 20
    lines_out = ["## Round 35", ""]
    lines_out.append(
        "Appended on 13 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "A previous game is one already played this season. Tonight's score is not in it. "
        "A season opener has no previous game. "
        "Four goals scored by the home club, and the bet is the visitor. The earlier row bought the home team. "
        "Four goals scored by the visitor, and the bet is the home team. The earlier row bought the visitor. "
        "Four goals allowed is how many the other club scored. It is not how many this club scored. "
        "The visitor's own goals allowed, and the bet is the visitor. "
        "The home club's goals allowed, and the bet is the visitor. The home bet on that same count is a different row. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND35:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 35")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-35 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        quiet = inside and _board_is_pre(now.strftime("%Y%m%d"))
        if quiet:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and no NHL game was in progress, "
                "so a pass here is frozen as a live paper row."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-35 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        elif inside:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and an NHL game was in progress, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-35 rule(s) cleared the looser bar. This pass is not a live paper row.")
        else:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, outside 08:00 to 20:00, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-35 rule(s) cleared the looser bar. This pass is not a live paper row.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round35(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round35(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 35"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round35"] = {
        "in": report["round35"]["in"],
        "out": report["round35"]["out"],
        "nominated": report["round35"]["nominated"],
        "kept": report["round35"]["kept"],
        "strict": report["round35"]["strict"],
        "labels": report["round35"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND35)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round34(report: dict) -> str:
    block = report["round34"]
    texts = dict(ROUND34)
    now = datetime.now(timezone.utc)
    clock = now.strftime("%H:%M")
    day = f"{now.day} December {now.year}"
    inside = 8 <= now.hour < 20
    lines_out = ["## Round 34", ""]
    lines_out.append(
        "Appended on 13 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "A previous game is one already played this season. Tonight's score is not in it. "
        "A season opener has no previous game. "
        "The same number of days off, at least two, is both clubs together. "
        "A larger rest on one side was a different rule. One club's exact two days, with the other club free, was a different rule. "
        "The visitor bet on that equal rest is the other side. "
        "The home bet when the visitor has had more days off is the other side of the earlier visitor bet on that comparison. "
        "Four goals is how many the club scored in its previous game. It is not a winning margin. A four-goal loss counts. "
        "The visitor's four goals are the visitor's own previous game, not the home club's. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND34:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 34")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-34 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        quiet = inside and _board_is_pre(now.strftime("%Y%m%d"))
        if quiet:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and no NHL game was in progress, "
                "so a pass here is frozen as a live paper row."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-34 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        elif inside:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and an NHL game was in progress, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-34 rule(s) cleared the looser bar. This pass is not a live paper row.")
        else:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, outside 08:00 to 20:00, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-34 rule(s) cleared the looser bar. This pass is not a live paper row.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round34(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round34(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 34"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round34"] = {
        "in": report["round34"]["in"],
        "out": report["round34"]["out"],
        "nominated": report["round34"]["nominated"],
        "kept": report["round34"]["kept"],
        "strict": report["round34"]["strict"],
        "labels": report["round34"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND34)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round33(report: dict) -> str:
    block = report["round33"]
    texts = dict(ROUND33)
    now = datetime.now(timezone.utc)
    clock = now.strftime("%H:%M")
    day = f"{now.day} December {now.year}"
    inside = 8 <= now.hour < 20
    lines_out = ["## Round 33", ""]
    lines_out.append(
        "Appended on 13 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "A previous game is one already played this season. Tonight's score is not in it. "
        "A season opener has no previous game. "
        "More days off is a comparison of the two clubs since each one's own previous game. "
        "An exact two-day rest and a rest of at least three days were each one club alone. "
        "The visitor bet when the home club has had more days off is the other side of the home bet on that same comparison. "
        "The visitor bet when the visitor has had more days off is the other comparison. "
        "One goal here is a loss. The earlier one-goal rows were wins. A loss by two or more goals was a different row. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND33:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 33")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-33 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        quiet = inside and _board_is_pre(now.strftime("%Y%m%d"))
        if quiet:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and no NHL game was in progress, "
                "so a pass here is frozen as a live paper row."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-33 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        elif inside:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and an NHL game was in progress, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-33 rule(s) cleared the looser bar. This pass is not a live paper row.")
        else:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, outside 08:00 to 20:00, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-33 rule(s) cleared the looser bar. This pass is not a live paper row.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round33(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round33(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 33"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round33"] = {
        "in": report["round33"]["in"],
        "out": report["round33"]["out"],
        "nominated": report["round33"]["nominated"],
        "kept": report["round33"]["kept"],
        "strict": report["round33"]["strict"],
        "labels": report["round33"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND33)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round32(report: dict) -> str:
    block = report["round32"]
    texts = dict(ROUND32)
    now = datetime.now(timezone.utc)
    clock = now.strftime("%H:%M")
    day = f"{now.day} December {now.year}"
    inside = 8 <= now.hour < 20
    lines_out = ["## Round 32", ""]
    lines_out.append(
        "Appended on 13 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "A previous game is one already played this season. Tonight's score is not in it. "
        "A season opener has no previous game. "
        "One goal here is the visitor's previous winning margin. The earlier one-goal row bought the home team. "
        "Three losses here are the visitor's previous three games. The earlier three-loss row bought the home team. "
        "Three wins here are the visitor's own previous three games. The earlier three-win rows used the home club's streak. "
        "Two or more goals here is a home loss. The earlier two-goal home row was a win. "
        "Two or more goals for the visitor here is a loss. The earlier visitor two-goal row was a win. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND32:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 32")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-32 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        quiet = inside and _board_is_pre(now.strftime("%Y%m%d"))
        if quiet:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and no NHL game was in progress, "
                "so a pass here is frozen as a live paper row."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-32 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        elif inside:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and an NHL game was in progress, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-32 rule(s) cleared the looser bar. This pass is not a live paper row.")
        else:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, outside 08:00 to 20:00, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-32 rule(s) cleared the looser bar. This pass is not a live paper row.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round32(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round32(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 32"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round32"] = {
        "in": report["round32"]["in"],
        "out": report["round32"]["out"],
        "nominated": report["round32"]["nominated"],
        "kept": report["round32"]["kept"],
        "strict": report["round32"]["strict"],
        "labels": report["round32"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND32)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round31(report: dict) -> str:
    block = report["round31"]
    texts = dict(ROUND31)
    now = datetime.now(timezone.utc)
    clock = now.strftime("%H:%M")
    day = f"{now.day} December {now.year}"
    inside = 8 <= now.hour < 20
    lines_out = ["## Round 31", ""]
    lines_out.append(
        "Appended on 13 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "A previous game is one already played this season. Tonight's score is not in it. "
        "A season opener has no previous game. "
        "Three wins are the home club's previous three games, and the bet is the visitor. The earlier row bought the home team. "
        "Three losses are the home club's previous three games, not two. "
        "Two or more goals is the home club's previous winning margin, not any win. "
        "One goal is that same previous game won by a single goal. It is not the two-goal win. "
        "Two or more goals for the visitor is the visitor's own previous winning margin, not the home club's. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND31:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 31")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-31 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        quiet = inside and _board_is_pre(now.strftime("%Y%m%d"))
        if quiet:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and no NHL game was in progress, "
                "so a pass here is frozen as a live paper row."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-31 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        elif inside:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and an NHL game was in progress, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-31 rule(s) cleared the looser bar. This pass is not a live paper row.")
        else:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, outside 08:00 to 20:00, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-31 rule(s) cleared the looser bar. This pass is not a live paper row.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round31(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round31(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 31"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round31"] = {
        "in": report["round31"]["in"],
        "out": report["round31"]["out"],
        "nominated": report["round31"]["nominated"],
        "kept": report["round31"]["kept"],
        "strict": report["round31"]["strict"],
        "labels": report["round31"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND31)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round30(report: dict) -> str:
    block = report["round30"]
    texts = dict(ROUND30)
    now = datetime.now(timezone.utc)
    clock = now.strftime("%H:%M")
    day = f"{now.day} December {now.year}"
    inside = 8 <= now.hour < 20
    lines_out = ["## Round 30", ""]
    lines_out.append(
        "Appended on 12 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "A previous game is one already played this season. Tonight's score is not in it. "
        "A season opener has no previous game. "
        "Both lost means each club lost its own previous game, and the bet is the visitor. The earlier row bought the home team. "
        "Both won means each club won its own previous game, and the bet is the home team. The earlier row bought the visitor. "
        "Above zero is the home club's own goal differential, and the bet is the visitor. The earlier row bought the home team. "
        "Below zero is the visitor's own goal differential, and the bet is the home team. The earlier row bought the visitor. "
        "Three wins are the home club's previous three games, not two. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND30:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 30")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-30 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        quiet = inside and _board_is_pre(now.strftime("%Y%m%d"))
        if quiet:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and no NHL game was in progress, "
                "so a pass here is frozen as a live paper row."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-30 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        elif inside:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and an NHL game was in progress, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-30 rule(s) cleared the looser bar. This pass is not a live paper row.")
        else:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, outside 08:00 to 20:00, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-30 rule(s) cleared the looser bar. This pass is not a live paper row.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round30(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round30(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 30"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round30"] = {
        "in": report["round30"]["in"],
        "out": report["round30"]["out"],
        "nominated": report["round30"]["nominated"],
        "kept": report["round30"]["kept"],
        "strict": report["round30"]["strict"],
        "labels": report["round30"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND30)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round29(report: dict) -> str:
    block = report["round29"]
    texts = dict(ROUND29)
    now = datetime.now(timezone.utc)
    clock = now.strftime("%H:%M")
    day = f"{now.day} December {now.year}"
    inside = 8 <= now.hour < 20
    lines_out = ["## Round 29", ""]
    lines_out.append(
        "Appended on 12 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "A previous game is one already played this season. Tonight's score is not in it. "
        "A season opener has no previous game. "
        "Both lost means each club lost its own previous game. One club's loss was a different bet, and both won was a different bet. "
        "Two wins are the home club's previous two games, and the bet is the visitor. The earlier row bought the home team. "
        "Two losses are the visitor's previous two games, and the bet is the home team. The earlier row bought the visitor. "
        "Above zero is the visitor's own goal differential, and the bet is the home team. The earlier row bought the visitor. "
        "Below zero is the home club's own goal differential, and the bet is the visitor. The earlier row bought the home team. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND29:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 29")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-29 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        quiet = inside and _board_is_pre(now.strftime("%Y%m%d"))
        if quiet:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and no NHL game was in progress, "
                "so a pass here is frozen as a live paper row."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-29 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        elif inside:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and an NHL game was in progress, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-29 rule(s) cleared the looser bar. This pass is not a live paper row.")
        else:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, outside 08:00 to 20:00, "
                "so a pass here is waiting to freeze."
            )
            lines_out.append("")
            lines_out.append(f"{len(ranked)} round-29 rule(s) cleared the looser bar. This pass is not a live paper row.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round29(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round29(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 29"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round29"] = {
        "in": report["round29"]["in"],
        "out": report["round29"]["out"],
        "nominated": report["round29"]["nominated"],
        "kept": report["round29"]["kept"],
        "strict": report["round29"]["strict"],
        "labels": report["round29"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND29)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def _board_is_pre(day: str) -> bool:
    """True when every NHL game on that YYYYMMDD scoreboard is still pregame."""
    import urllib.request
    url = "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard?dates=" + day
    try:
        with urllib.request.urlopen(url, timeout=20) as response:
            payload = json.loads(response.read().decode())
    except Exception:
        return False
    events = payload.get("events") or []
    if not events:
        return False
    for event in events:
        competitions = event.get("competitions") or [{}]
        state = ((competitions[0].get("status") or {}).get("type") or {}).get("state")
        if state != "pre":
            return False
    return True


def render_round28(report: dict) -> str:
    block = report["round28"]
    texts = dict(ROUND28)
    now = datetime.now(timezone.utc)
    clock = now.strftime("%H:%M")
    day = f"{now.day} December {now.year}"
    inside = 8 <= now.hour < 20
    lines_out = ["## Round 28", ""]
    lines_out.append(
        "Appended on 12 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "A previous game is one already played this season. Tonight's score is not in it. "
        "A season opener has no previous game. "
        "A win in the previous meeting is the visitor beating this home club earlier this season. The home club's win in that meeting was a different bet, and a loss by the visitor was a different bet. "
        "Two wins are the visitor's previous two games, and the bet is the home team. The earlier row bought the visitor. "
        "Two losses are the home club's previous two games, and the bet is the visitor. The earlier row bought the home team. "
        "Above zero and below zero together means the home differential is positive and the visitor differential is negative. Either sign alone was a different rule, and a comparison of the two numbers was a different rule. "
        "Both won means each club won its own previous game. One club's win was a different bet. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND28:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 28")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-28 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        quiet = inside and _board_is_pre(now.strftime("%Y%m%d"))
        if quiet:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and no NHL game was in progress, "
                "so a pass here is frozen as a live paper row."
            )
        elif inside:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and an NHL game was in progress, "
                "so a pass here is waiting to freeze."
            )
        else:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, outside 08:00 to 20:00, "
                "so a pass here is waiting to freeze."
            )
        lines_out.append("")
        lines_out.append(f"{len(ranked)} round-28 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round28(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round28(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 28"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round28"] = {
        "in": report["round28"]["in"],
        "out": report["round28"]["out"],
        "nominated": report["round28"]["nominated"],
        "kept": report["round28"]["kept"],
        "strict": report["round28"]["strict"],
        "labels": report["round28"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND28)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round27(report: dict) -> str:
    block = report["round27"]
    texts = dict(ROUND27)
    now = datetime.now(timezone.utc)
    clock = now.strftime("%H:%M")
    day = f"{now.day} December {now.year}"
    inside = 8 <= now.hour < 20
    lines_out = ["## Round 27", ""]
    lines_out.append(
        "Appended on 12 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "A previous game is one already played this season. Tonight's score is not in it. "
        "A season opener has no previous game. "
        "At home here is the visitor's last game, and the bet is the visitor. The earlier row in that spot bought the home team. "
        "On the road here is the home club's last game, and the bet is the visitor. The earlier row bought the home team. "
        "At home for the home club buys the visitor. The earlier row bought the home team. "
        "Below zero is the visitor's own goal differential. Above zero was a different rule, and the home club's own differential was a different rule. "
        "A win in the previous meeting is the home club beating this visitor earlier this season. A loss in that meeting was a different bet. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND27:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 27")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-27 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        if inside:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and no NHL game was in progress, "
                "so a pass here is frozen as a live paper row."
            )
        else:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, outside 08:00 to 20:00, "
                "so a pass here is waiting to freeze."
            )
        lines_out.append("")
        lines_out.append(f"{len(ranked)} round-27 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round27(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round27(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 27"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round27"] = {
        "in": report["round27"]["in"],
        "out": report["round27"]["out"],
        "nominated": report["round27"]["nominated"],
        "kept": report["round27"]["kept"],
        "strict": report["round27"]["strict"],
        "labels": report["round27"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND27)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round26(report: dict) -> str:
    block = report["round26"]
    texts = dict(ROUND26)
    now = datetime.now(timezone.utc)
    clock = now.strftime("%H:%M")
    day = f"{now.day} December {now.year}"
    inside = 8 <= now.hour < 20
    lines_out = ["## Round 26", ""]
    lines_out.append(
        "Appended on 12 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "A previous game is one already played this season. Tonight's score is not in it. "
        "A season opener has no previous game. "
        "On the road here buys the visitor. The earlier row in that spot bought the home team. "
        "A loss is the visitor's previous game. The earlier row bought the home team, and one loss is not two. "
        "Two losses are the visitor's previous two games, not the home club's. "
        "Above zero is the visitor's own goal differential, not the home club's, and not a comparison of the two clubs. "
        "Below zero is the home club's own goal differential. Above zero was a different rule. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND26:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 26")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-26 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        if inside:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and no NHL game was in progress, "
                "so a pass here is frozen as a live paper row."
            )
        else:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, outside 08:00 to 20:00, "
                "so a pass here is waiting to freeze."
            )
        lines_out.append("")
        lines_out.append(f"{len(ranked)} round-26 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round26(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round26(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 26"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round26"] = {
        "in": report["round26"]["in"],
        "out": report["round26"]["out"],
        "nominated": report["round26"]["nominated"],
        "kept": report["round26"]["kept"],
        "strict": report["round26"]["strict"],
        "labels": report["round26"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND26)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round25(report: dict) -> str:
    block = report["round25"]
    texts = dict(ROUND25)
    now = datetime.now(timezone.utc)
    clock = now.strftime("%H:%M")
    day = f"{now.day} December {now.year}"
    inside = 8 <= now.hour < 20
    lines_out = ["## Round 25", ""]
    lines_out.append(
        "Appended on 12 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "A previous game is one already played this season. Tonight's score is not in it. "
        "A season opener has no previous game. "
        "On the road here is the visitor's last game, not the home club's. "
        "At home here is the visitor's last game, not the home club's. "
        "Two wins are the visitor's previous two games, not the home club's. "
        "Two losses are the home club's previous two games, not one loss. "
        "Above zero is the home club's own goal differential. An equal differential with the visitor can still be a bet, and a comparison of the two clubs is not this rule. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND25:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 25")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-25 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        if inside:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and no NHL game was in progress, "
                "so a pass here is frozen as a live paper row."
            )
        else:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, outside 08:00 to 20:00, "
                "so a pass here is waiting to freeze."
            )
        lines_out.append("")
        lines_out.append(f"{len(ranked)} round-25 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round25(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round25(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 25"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round25"] = {
        "in": report["round25"]["in"],
        "out": report["round25"]["out"],
        "nominated": report["round25"]["nominated"],
        "kept": report["round25"]["kept"],
        "strict": report["round25"]["strict"],
        "labels": report["round25"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND25)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round24(report: dict) -> str:
    block = report["round24"]
    texts = dict(ROUND24)
    now = datetime.now(timezone.utc)
    clock = now.strftime("%H:%M")
    day = f"{now.day} December {now.year}"
    inside = 8 <= now.hour < 20
    lines_out = ["## Round 24", ""]
    lines_out.append(
        "Appended on 12 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "A previous game is one already played this season. Tonight's score is not in it. "
        "A season opener has no previous game. "
        "On the road means the home club's last game was away. At home means that last game was at home. "
        "A meeting is the last game between these two clubs this season, not last night's opponent. "
        "The visitor's loss is the visitor's previous game, not the home club's. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND24:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 24")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-24 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        if inside:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00 UTC, and no NHL game was in progress, "
                "so a pass here is frozen as a live paper row."
            )
        else:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, outside 08:00 to 20:00, "
                "so a pass here is waiting to freeze."
            )
        lines_out.append("")
        lines_out.append(f"{len(ranked)} round-24 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round24(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round24(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 24"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round24"] = {
        "in": report["round24"]["in"],
        "out": report["round24"]["out"],
        "nominated": report["round24"]["nominated"],
        "kept": report["round24"]["kept"],
        "strict": report["round24"]["strict"],
        "labels": report["round24"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND24)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round23(report: dict) -> str:
    block = report["round23"]
    texts = dict(ROUND23)
    now = datetime.now(timezone.utc)
    clock = now.strftime("%H:%M")
    day = f"{now.day} December {now.year}"
    inside = 8 <= now.hour < 20
    lines_out = ["## Round 23", ""]
    lines_out.append(
        "Appended on 11 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "A previous game is one already played this season. Tonight's score is not in it. "
        "A season opener has no previous game. "
        "The visitor after a win is not the home team after a win. "
        "The home team after a loss is not the home team after a win. "
        "Two wins means the previous two games, not one. "
        "The pregame under has no 40 to 60 cent band. The earlier under required that band. "
        "Exactly one goal at the first horn is one goal in the game, not a one-goal lead and not a two-goal period. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND23:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 23")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-23 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        if inside:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00. "
                "A pass stays waiting to freeze until the scoreboard shows no game in progress."
            )
        else:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, outside 08:00 to 20:00, "
                "so a pass here is waiting to freeze."
            )
        lines_out.append("")
        lines_out.append(f"{len(ranked)} round-23 rule(s) cleared the looser bar. This pass is not wired in this file.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round23(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round23(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 23"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round23"] = {
        "in": report["round23"]["in"],
        "out": report["round23"]["out"],
        "nominated": report["round23"]["nominated"],
        "kept": report["round23"]["kept"],
        "strict": report["round23"]["strict"],
        "labels": report["round23"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND23)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def render_round22(report: dict) -> str:
    block = report["round22"]
    texts = dict(ROUND22)
    now = datetime.now(timezone.utc)
    clock = now.strftime("%H:%M")
    day = f"{now.day} December {now.year}"
    inside = 8 <= now.hour < 20
    lines_out = ["## Round 22", ""]
    lines_out.append(
        "Appended on 11 December 2026. These five rules were fixed before this 2026/27 column was used. "
        "None of them is a rule already in the tables above. "
        "Goal differential is goals for minus goals against in games already played this season. "
        "Tonight's score is not in it. A season opener has no differential. An equal differential is not a bet. "
        "The home side and the visitor side are separate rules. "
        "The pregame over has no 40 to 60 cent band. The earlier over required that band. "
        "The second-horn over has no model and no goal-count filter. "
        "The earlier total at a horn required a model gap, or at least two goals and the under. "
        "The home team won its previous game this season. That is not a rest-day rule and not a back-to-back. "
        "The fill, the fee, the delay draw, and the as-of prices are unchanged. "
        "A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, "
        "and 2026/27 was scored and that return is positive or zero. "
        "A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. "
        "Any other pass is labeled watching. "
        "A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored."
    )
    lines_out.append("")
    lines_out.append(SHARED)
    lines_out.append("")
    header = "| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |"
    lines_out.append(header)
    lines_out.append("| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
    strict = set(block["strict"])
    for rule_id, text in ROUND22:
        inn = block["in"][rule_id]
        out = block["out"][rule_id]
        label = block["labels"].get(rule_id) or ""
        if rule_id in strict and label:
            label = label + ", old"
        elif rule_id in strict:
            label = "old"
        lines_out.append(
            "| {rule} | {inn_night} | {inn_rec} | {inn_roi} | {inn_band} | {inn_clv} | {out_night} | {out_rec} | {out_roi} | {out_band} | {out_clv} | {needed} | {label} |".format(
                rule=text,
                inn_night=_night(inn, report["nights"]["20252026"]),
                inn_rec=_record(inn),
                inn_roi=_pct(inn["roi"]),
                inn_band=_band(inn["roi_low"], inn["roi_high"]),
                inn_clv=_cents(inn["mean_clv"]),
                out_night=_night(out, report["nights"]["20262027"]),
                out_rec=_record(out),
                out_roi=_pct(out["roi"]),
                out_band=_band(out["roi_low"], out["roi_high"]),
                out_clv=_cents(out["mean_clv"]),
                needed="" if inn["needed"] is None else str(inn["needed"]),
                label=label,
            )
        )
    lines_out.append("")
    lines_out.append("## What to freeze after round 22")
    lines_out.append("")
    dropped = [rule_id for rule_id in block["nominated"] if rule_id not in block["kept"]]
    if dropped:
        lines_out.append(
            "Nominated on 2025/26 and then dropped, because 2026/27 was negative: "
            + "; ".join(texts[rule_id] for rule_id in dropped)
        )
        lines_out.append("")
    ranked = sorted(block["kept"], key=lambda rule_id: block["in"][rule_id]["roi"], reverse=True)
    if not ranked:
        lines_out.append("No round-22 rule cleared the looser bar. Nothing further should be frozen from this round.")
    else:
        if inside:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, inside 08:00 to 20:00. "
                "A pass stays waiting to freeze until the scoreboard shows no game in progress."
            )
        else:
            lines_out.append(
                f"The clock was {clock} UTC on {day}, outside 08:00 to 20:00, "
                "so a pass here is waiting to freeze."
            )
        lines_out.append("")
        lines_out.append(f"{len(ranked)} round-22 rule(s) cleared the looser bar. This pass is not wired in this file.")
        for rule_id in ranked:
            label = block["labels"].get(rule_id) or "watching"
            mark = " It would also have cleared the old bar." if rule_id in strict else " It would not have cleared the old bar."
            lines_out.append("")
            lines_out.append(
                f"{label}. 2025/26 return {_pct(block['in'][rule_id]['roi'])} on {block['in'][rule_id]['bets']} bets. "
                f"2026/27 return {_pct(block['out'][rule_id]['roi'])} on {block['out'][rule_id]['bets']} bets.{mark}"
            )
            lines_out.append("")
            lines_out.append(texts[rule_id])
        lines_out.append("")
        lines_out.append(SHARED)
    lines_out.append("")
    return "\n".join(lines_out)


def _write_round22(report: dict) -> None:
    published = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    section = render_round22(report)
    current = OUT_MD.read_text(encoding="utf-8")
    marker = "## Round 22"
    if marker in current:
        current = current[:current.index(marker)].rstrip() + "\n\n"
    elif not current.endswith("\n"):
        current += "\n"
    OUT_MD.write_text(current.rstrip() + "\n\n" + section, encoding="utf-8")
    published["round22"] = {
        "in": report["round22"]["in"],
        "out": report["round22"]["out"],
        "nominated": report["round22"]["nominated"],
        "kept": report["round22"]["kept"],
        "strict": report["round22"]["strict"],
        "labels": report["round22"]["labels"],
        "bets": [
            {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
            for bet in report["bets"]
            if bet["id"] in dict(ROUND22)
        ],
    }
    OUT_JSON.write_text(json.dumps(published, indent=2), encoding="utf-8")
    print(OUT_MD)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--round2", action="store_true")
    parser.add_argument("--round3", action="store_true")
    parser.add_argument("--round4", action="store_true")
    parser.add_argument("--round5", action="store_true")
    parser.add_argument("--round6", action="store_true")
    parser.add_argument("--round7", action="store_true")
    parser.add_argument("--round8", action="store_true")
    parser.add_argument("--round9", action="store_true")
    parser.add_argument("--round10", action="store_true")
    parser.add_argument("--round11", action="store_true")
    parser.add_argument("--round12", action="store_true")
    parser.add_argument("--round13", action="store_true")
    parser.add_argument("--round14", action="store_true")
    parser.add_argument("--round15", action="store_true")
    parser.add_argument("--round16", action="store_true")
    parser.add_argument("--round17", action="store_true")
    parser.add_argument("--round18", action="store_true")
    parser.add_argument("--round19", action="store_true")
    parser.add_argument("--round20", action="store_true")
    parser.add_argument("--round21", action="store_true")
    parser.add_argument("--round22", action="store_true")
    parser.add_argument("--round23", action="store_true")
    parser.add_argument("--round24", action="store_true")
    parser.add_argument("--round25", action="store_true")
    parser.add_argument("--round26", action="store_true")
    parser.add_argument("--round27", action="store_true")
    parser.add_argument("--round28", action="store_true")
    parser.add_argument("--round29", action="store_true")
    parser.add_argument("--round30", action="store_true")
    parser.add_argument("--round31", action="store_true")
    parser.add_argument("--round32", action="store_true")
    parser.add_argument("--round33", action="store_true")
    parser.add_argument("--round34", action="store_true")
    parser.add_argument("--round35", action="store_true")
    parser.add_argument("--round36", action="store_true")
    parser.add_argument("--round37", action="store_true")
    parser.add_argument("--round38", action="store_true")
    parser.add_argument("--round39", action="store_true")
    parser.add_argument("--round40", action="store_true")
    parser.add_argument("--round41", action="store_true")
    parser.add_argument("--round42", action="store_true")
    parser.add_argument("--round43", action="store_true")
    parser.add_argument("--round44", action="store_true")
    args = parser.parse_args()
    report = run(
        args.limit, round2=args.round2, round3=args.round3, round4=args.round4,
        round5=args.round5, round6=args.round6, round7=args.round7, round8=args.round8,
        round9=args.round9, round10=args.round10, round11=args.round11, round12=args.round12,
        round13=args.round13, round14=args.round14, round15=args.round15, round16=args.round16,
        round17=args.round17, round18=args.round18, round19=args.round19, round20=args.round20,
        round21=args.round21, round22=args.round22, round23=args.round23, round24=args.round24,
        round25=args.round25, round26=args.round26, round27=args.round27, round28=args.round28,
        round29=args.round29, round30=args.round30, round31=args.round31, round32=args.round32,
        round33=args.round33, round34=args.round34, round35=args.round35, round36=args.round36,
        round37=args.round37, round38=args.round38, round39=args.round39,
        round40=args.round40, round41=args.round41, round42=args.round42,
        round43=args.round43, round44=args.round44,
    )
    if args.round44 and not args.limit:
        _write_round44(report)
        return
    if args.round43 and not args.limit:
        _write_round43(report)
        return
    if args.round42 and not args.limit:
        _write_round42(report)
        return
    if args.round41 and not args.limit:
        _write_round41(report)
        return
    if args.round40 and not args.limit:
        _write_round40(report)
        return
    if args.round39 and not args.limit:
        _write_round39(report)
        return
    if args.round38 and not args.limit:
        _write_round38(report)
        return
    if args.round37 and not args.limit:
        _write_round37(report)
        return
    if args.round36 and not args.limit:
        _write_round36(report)
        return
    if args.round35 and not args.limit:
        _write_round35(report)
        return
    if args.round34 and not args.limit:
        _write_round34(report)
        return
    if args.round33 and not args.limit:
        _write_round33(report)
        return
    if args.round32 and not args.limit:
        _write_round32(report)
        return
    if args.round31 and not args.limit:
        _write_round31(report)
        return
    if args.round30 and not args.limit:
        _write_round30(report)
        return
    if args.round29 and not args.limit:
        _write_round29(report)
        return
    if args.round28 and not args.limit:
        _write_round28(report)
        return
    if args.round27 and not args.limit:
        _write_round27(report)
        return
    if args.round26 and not args.limit:
        _write_round26(report)
        return
    if args.round25 and not args.limit:
        _write_round25(report)
        return
    if args.round24 and not args.limit:
        _write_round24(report)
        return
    if args.round23 and not args.limit:
        _write_round23(report)
        return
    if args.round22 and not args.limit:
        _write_round22(report)
        return
    if args.round21 and not args.limit:
        _write_round21(report)
        return
    if args.round20 and not args.limit:
        _write_round20(report)
        return
    if args.round19 and not args.limit:
        _write_round19(report)
        return
    if args.round18 and not args.limit:
        _write_round18(report)
        return
    if args.round17 and not args.limit:
        _write_round17(report)
        return
    if args.round16 and not args.limit:
        _write_round16(report)
        return
    if args.round15 and not args.limit:
        _write_round15(report)
        return
    if args.round14 and not args.limit:
        _write_round14(report)
        return
    if args.round13 and not args.limit:
        _write_round13(report)
        return
    if args.round12 and not args.limit:
        _write_round12(report)
        return
    if args.round11 and not args.limit:
        _write_round11(report)
        return
    if args.round10 and not args.limit:
        _write_round10(report)
        return
    if args.round9 and not args.limit:
        _write_round9(report)
        return
    if args.round8 and not args.limit:
        _write_round8(report)
        return
    if args.round7 and not args.limit:
        _write_round7(report)
        return
    if args.round6 and not args.limit:
        _write_round6(report)
        return
    if args.round5 and not args.limit:
        _write_round5(report)
        return
    if args.round4 and not args.limit:
        _write_round4(report)
        return
    if args.round3 and not args.limit:
        _write_round3(report)
        return
    if args.round2 and not args.limit:
        _write_round2(report)
        return
    text = render(report)
    if args.limit:
        path = cache.REPO_ROOT / "studies" / "new-strategies-smoke.md"
        path.write_text(text, encoding="utf-8")
        print(path)
        return
    slim = dict(report)
    slim["bets"] = [
        {key: bet[key] for key in ("id", "game_id", "season", "date", "price", "won", "profit", "fee", "clv")}
        for bet in report["bets"]
    ]
    OUT_JSON.write_text(json.dumps(slim, indent=2), encoding="utf-8")
    OUT_MD.write_text(text, encoding="utf-8")
    print(OUT_MD)


if __name__ == "__main__":
    main()
