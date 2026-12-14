# New paper rules

Written as a study only. The ten rules below were fixed before the 2026/27 column was used to keep or drop one. 2025/26 is the season that can put a rule on the short list. 2026/27 is scored once. A short list needs at least 40 bets, a 90 percent return band above zero, and a positive close, with a close on at least 80 percent of the bets. At most three rules, the ones with the highest lower bound. A rule is recommended for the live paper log only when 2026/27 then has at least 20 bets and clears that same bar. Nothing in this file changes a frozen live rule.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

The delay draws are the 297 goal delays on `paper/alerts.json` in `ice-paper` between 1 and 599 seconds. The median is 51 seconds and the mean is 55.5.

Coverage: 1807 finished regular-season games in the two seasons, 1806 with a Polymarket moneyline, 1807 with a Kalshi home candle, 1807 with an ESPN wall clock, 1696 with a Kalshi total. 0 total bets were dropped because the exchange and the NHL score disagreed.

Already retired, and not in this table: the goal-alert taker after a goal, the price jump after a goal, the in-game -1.5 puck line, market making, and an EPL book. The unconditional back-to-back, the road-trip moneyline, and the in-game two-book pair that summed to 92 cents were already noise. The back-to-back and the trip here are the stale-line versions, and the two-book bet is a pregame lock that needs both tapes.

## Results

In-sample is 2025/26. Out-of-sample is 2026/27. Return is after the published fee, on a $1 stake. The close is the trade five minutes after an in-game fill, or the last trade before faceoff for a pregame fill, minus the price we paid. Bets per night divides by the number of dates with a finished game. Bets for a +10 percent test is how many bets the in-sample noise would need before a true +10 percent return had its 90 percent band above zero. Under 20 bets, the band is blank.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| Fifteen minutes before the opening faceoff, buy the Kalshi moneyline whose ask plus the published taker fee is at least 4 cents under that same side's last Polymarket trade plus that market's fee. The away trade is the away token, not one minus the home token. Pay that ask only when a later taker buy prints within a cent of it and $25 trades there inside 120 seconds. | 0 / 0.00 | 0-0 |  |  |  | 0 / 0.00 | 0-0 |  |  |  |  |
| At that same minute, buy one Kalshi side at its ask and the other side on Polymarket when that ask plus the other side's own last Polymarket trade, with both published fees, is 99 cents or less. Both legs need $25 of later taker buys inside 120 seconds, and the Polymarket prints have to stay at or under the price that keeps the pair under 99 cents. A fill on only one book is not a bet. | 0 / 0.00 | 0-0 |  |  |  | 0 / 0.00 | 0-0 |  |  |  |  |
| When exactly one team played yesterday, buy the other team at the 15-minute Kalshi ask, and only when the home price has moved 2 cents or less since the 24-hour trade. | 74 / 0.44 | 45-29 | +3.7% | -12.3% to +20.4% | +0.1c | 31 / 0.45 | 19-12 | -1.6% | -26.3% to +23.9% | -0.2c | 215 |
| Buy the home team at the 15-minute Kalshi ask when the visitor's previous rink was at least two time zones away, that game was one or two days earlier, and the home price has moved 2 cents or less since the 24-hour trade. | 23 / 0.14 | 16-7 | +29.5% | -3.2% to +59.7% | -0.2c | 9 / 0.13 | 6-3 | +14.7% |  | +0.0c | 245 |
| Fifteen minutes before faceoff, if exactly one announced starter is not that team's usual starter from earlier games, buy the opponent, and only when the home price has moved 1 cent or less since three hours out. | 187 / 1.12 | 98-89 | -4.7% | -16.4% to +7.1% | +0.1c | 107 / 1.55 | 45-62 | -27.3% | -42.0% to -13.6% | +0.2c | 257 |
| Twenty-four hours out, buy the side the close has been drifting toward. The drift is the mean move from the 24-hour trade to the last trade before faceoff on games that had already ended, and only after 80 such games. Bet only when that mean is at least 1 cent and its 90 percent band does not touch zero. | 0 / 0.00 | 0-0 |  |  |  | 0 / 0.00 | 0-0 |  |  |  |  |
| In the last five minutes, when a team trails by one or two and pulls the goalie, buy the Kalshi over (6.5 when that market is listed, otherwise 5.5) if the empty-net rates add at least 4 cents to the over and the ask is within 2 cents of the pre-pull trade. Act at the ESPN clock plus a draw from the goal-delay distribution. | 1 / 0.01 | 1-0 | +6.5% |  | +6.0c | 1 / 0.01 | 0-1 | -102.0% |  | -65.0c |  |
| At the end of the first or second period, plus that same detection delay, buy the Kalshi moneyline when the live win model is at least 4 cents above the ask. Skip the horn when a goal was scored in the last 90 seconds of the period. | 106 / 0.63 | 76-30 | +10.5% | -2.2% to +24.9% | +0.7c | 56 / 0.81 | 39-17 | +7.6% | -12.7% to +25.7% | +0.1c | 190 |
| At that same horn, when the period that just ended had no goals or at least four, buy the total side the memoryless Poisson price beats by 4 cents. The mean is the pregame total price, not a number fit to the scores. | 3 / 0.02 | 2-1 | -16.2% |  | -0.0c | 5 / 0.07 | 4-1 | +226.8% |  | +0.8c | 164 |
| When a power play starts, plus the detection delay, buy that team's Kalshi moneyline if the two-minute power-play rates add at least 4 cents and the ask is within 2 cents of the pre-whistle trade. Skip it when a goal was scored in the previous two minutes. | 40 / 0.24 | 21-19 | +9.9% | -22.2% to +45.2% | +2.5c | 7 / 0.10 | 5-2 | +27.4% |  | +2.3c | 453 |

## What the tape did

The 4 cent venue gap never showed up. Across 2925 quoted sides the widest Kalshi discount, after both fees, was 1.0 cents. The pooled move from the 24-hour trade to the last trade before faceoff was -0.53 cents on 1662 games, and the walk-forward mean never cleared the 1 cent floor. Kalshi listed a 6.5 or 5.5 total for 1696 of the 1807 games. The settled total history on the public API begins 22 October 2025.

## What to freeze

2025/26 did not put any rule on the short list. Nothing here should be frozen.

A parallel honest-replay harness was not on this branch, so the delay, the fill, the fee, and the as-of prices are applied in `search/new_strategies.py`.

## Round 2

Appended on 9 December 2026. The seven rules below were fixed before this 2026/27 column was used to keep or drop one. The fill, the fee, the delay draw, and the as-of prices are the same as the table above. A rule is nominated from 2025/26 when it has at least 20 bets and a positive return after fees. The 90 percent band does not have to sit above zero. It is kept when 2026/27 was scored and that return is positive or zero. At most five are recommended, the ones with the highest 2025/26 return, counting the round-1 rules under this same bar. A rule that would also have cleared the old bar (40 bets, band above zero, positive close on at least 80 percent of bets, and the same out of sample on at least 20 bets) is marked old.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Bars |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| At the end of the first or second period, plus the detection delay, buy the Kalshi total (6.5 when that market is listed, otherwise 5.5) when the 2024/25 shot model is at least 4 cents above the ask. Remaining goals are that season's per-minute rates, split so the pregame price matches the live win model, times the minutes left. Skip the horn when a goal was scored in the last 90 seconds. | 63 / 0.38 | 31-32 | -18.0% | -37.0% to +0.1% | +0.3c | 70 / 1.01 | 35-35 | -5.6% | -29.4% to +22.3% | -0.3c | 223 |  |
| At the end of the second period only, plus the detection delay, buy the Kalshi moneyline when the live win model is at least 4 cents above the ask. Skip the horn when a goal was scored in the last 90 seconds. | 56 / 0.34 | 43-13 | +17.4% | +0.4% to +36.6% | +0.6c | 35 / 0.51 | 22-13 | -10.8% | -30.3% to +9.0% | +0.1c | 198 |  |
| At the end of the first or second period, plus the detection delay, buy the trailing team when the live win model is at least 4 cents above that team's ask. A tied game is not a bet. Skip the horn when a goal was scored in the last 90 seconds. | 1 / 0.01 | 0-1 | -106.0% |  | +11.1c | 1 / 0.01 | 1-0 | +264.4% |  | -1.0c |  |  |
| On the first regulation goal, wait until two minutes after detection and buy the other team if the scoring team's price is up at least 4 cents from the trade before the goal. The fill window runs until five minutes after detection. | 952 / 5.70 | 297-655 | -16.9% | -24.1% to -9.6% | -0.2c | 390 / 5.65 | 134-256 | -5.2% | -17.2% to +7.5% | +0.0c | 514 |  |
| In the last five minutes, when the score is one goal and neither goalie is pulled, buy the trailing team if the live win model is at least 4 cents above the ask. The action time is the detection delay after the first moment the sheet shows that state. A moment with no manpower code is skipped. | 1 / 0.01 | 0-1 | -107.0% |  | -2.4c | 0 / 0.00 | 0-0 |  |  |  |  |  |
| Fifteen minutes before faceoff, when a Kalshi side has no fresh quote or its bid-ask is wider than 6 cents, buy that same side on Polymarket if its last trade, plus the Polymarket fee, is at least 4 cents under the Kalshi trade plus the Kalshi fee. The Polymarket fill is later buy prints within a cent of that last trade, not above it. Polymarket has no posted ask in this history. | 0 / 0.00 | 0-0 |  |  |  | 0 / 0.00 | 0-0 |  |  |  |  |  |
| When exactly one team played yesterday, buy the rested team at the 15-minute Kalshi ask, and only when the home price has moved 2 cents or less since the 24-hour trade and the rested team's announced starter is its usual starter. | 44 / 0.26 | 28-16 | +10.3% | -12.4% to +31.2% | +0.1c | 19 / 0.28 | 12-7 | -3.4% |  | -0.3c | 222 |  |

## What to freeze after round 2

The round-1 table above used the old bar, and under that bar nothing was frozen. The looser bar is applied here to that published table and to round 2. The round-1 numbers were not rescored.

Nominated on 2025/26 and then dropped, because 2026/27 was negative: At the end of the second period only, plus the detection delay, buy the Kalshi moneyline when the live win model is at least 4 cents above the ask. Skip the horn when a goal was scored in the last 90 seconds.; When exactly one team played yesterday, buy the rested team at the 15-minute Kalshi ask, and only when the home price has moved 2 cents or less since the 24-hour trade and the rested team's announced starter is its usual starter.

The second-period moneyline is a slice of the intermission rule already in the live paper log. Its 2025/26 band sits above zero. 2026/27 lost money, so the live rule stays the first and second period together. The slice is not a new cutoff.

3 rule(s) to freeze as live paper rows. They are not claims that the backtest was proven.

From round 1. 2025/26 return +29.5%. It would not have cleared the old bar.

Buy the home team at the 15-minute Kalshi ask when the visitor's previous rink was at least two time zones away, that game was one or two days earlier, and the home price has moved 2 cents or less since the 24-hour trade.

From round 1. 2025/26 return +10.5%. It would not have cleared the old bar.

At the end of the first or second period, plus that same detection delay, buy the Kalshi moneyline when the live win model is at least 4 cents above the ask. Skip the horn when a goal was scored in the last 90 seconds of the period.

From round 1. 2025/26 return +9.9%. It would not have cleared the old bar.

When a power play starts, plus the detection delay, buy that team's Kalshi moneyline if the two-minute power-play rates add at least 4 cents and the ask is within 2 cents of the pre-whistle trade. Skip it when a goal was scored in the previous two minutes.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

## Round 3

Appended on 9 December 2026. These seven rules were fixed before this 2026/27 column was used. They sit next to the rows that cleared the looser bar: rest and travel, special teams, and the intermission on Polymarket. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule is nominated from 2025/26 when it has at least 20 bets and a positive return after fees. It is kept when 2026/27 was scored and that return is positive or zero. At most five are recommended, the highest 2025/26 returns. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Bars |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| When the visitor played yesterday and the home team did not, buy the home team at the 15-minute Kalshi ask, and only when the home price has moved 2 cents or less since the 24-hour trade. | 52 / 0.31 | 33-19 | +4.9% | -13.3% to +24.3% | +0.2c | 25 / 0.36 | 16-9 | +1.8% | -23.9% to +28.1% | -0.2c | 193 | new |
| Buy the home team at the 15-minute Kalshi ask when its previous rink was at least two time zones away, that game was one or two days earlier, and the home price has moved 2 cents or less since the 24-hour trade. | 16 / 0.10 | 9-7 | +7.9% |  | -0.2c | 7 / 0.10 | 3-4 | -20.7% |  | -0.1c | 302 |  |
| Buy the home team at the 15-minute Kalshi ask when the visitor's previous rink was at least one time zone away and less than two, that game was one or two days earlier, and the home price has moved 2 cents or less since the 24-hour trade. | 74 / 0.44 | 35-39 | -18.7% | -35.1% to -0.8% | -0.1c | 28 / 0.41 | 18-10 | +19.9% | -10.1% to +50.0% | -0.3c | 234 |  |
| When a penalty starts, plus the detection delay, buy the killing team if the penalty-kill model is at least 4 cents above that team's ask and the ask is within 2 cents of the pre-whistle trade. Skip it when a goal was scored in the previous two minutes. | 53 / 0.32 | 37-16 | +7.3% | -9.8% to +24.7% | +2.8c | 27 / 0.39 | 17-10 | -15.4% | -37.8% to +5.0% | +3.5c | 167 |  |
| When the manpower becomes five skaters against three, plus the detection delay, buy the five-skater team if the power-play rates add at least 4 cents and the ask is within 2 cents of the pre-whistle trade. Skip it when a goal was scored in the previous two minutes. | 0 / 0.00 | 0-0 |  |  |  | 0 / 0.00 | 0-0 |  |  |  |  |  |
| At the end of the first or second period, plus the detection delay, buy the team that is on the power play if the even-strength live win model is at least 4 cents above its ask. Skip the horn when a goal was scored in the last 90 seconds. | 3 / 0.02 | 2-1 | -16.8% |  | +1.4c | 1 / 0.01 | 0-1 | -102.0% |  | +0.0c | 159 |  |
| At the end of the first or second period, plus the detection delay, buy the Polymarket moneyline when the live win model is at least 4 cents above that side's last trade. Skip the horn when a goal was scored in the last 90 seconds. The fill is later buy prints within a cent of that trade, not above it. Polymarket has no posted ask in this history. | 0 / 0.00 | 0-0 |  |  |  | 0 / 0.00 | 0-0 |  |  |  |  |  |

## What to freeze after round 3

Nominated on 2025/26 and then dropped, because 2026/27 was negative: When a penalty starts, plus the detection delay, buy the killing team if the penalty-kill model is at least 4 cents above that team's ask and the ask is within 2 cents of the pre-whistle trade. Skip it when a goal was scored in the previous two minutes.

1 round-3 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.

2025/26 return +4.9%. It would not have cleared the old bar.

When the visitor played yesterday and the home team did not, buy the home team at the 15-minute Kalshi ask, and only when the home price has moved 2 cents or less since the 24-hour trade.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

## Round 4

Appended on 9 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule is nominated from 2025/26 when it has at least 20 bets and a positive return after fees. It is kept when 2026/27 was scored and that return is positive or zero. At most five are recommended, the highest 2025/26 returns. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Bars |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the home team at the 15-minute Kalshi ask when the visitor flew east across at least two time zones, that game was one or two days earlier, and the home price has moved 2 cents or less since the 24-hour trade. | 11 / 0.07 | 9-2 | +50.2% |  | -0.4c | 6 / 0.09 | 3-3 | -16.7% |  | +0.0c | 193 |  |
| Buy the home team at the 15-minute Kalshi ask when the visitor played at least three games in the previous four days, the home team played at most one, and the home price has moved 2 cents or less since the 24-hour trade. | 0 / 0.00 | 0-0 |  |  |  | 0 / 0.00 | 0-0 |  |  |  |  |  |
| Buy the home team at the 15-minute Kalshi ask when that ask is between 20 and 40 cents and the home price has moved 2 cents or less since the 24-hour trade. | 23 / 0.14 | 10-13 | +8.3% | -36.8% to +52.9% | -0.3c | 6 / 0.09 | 3-3 | +40.8% |  | -0.2c | 475 | new |
| Buy the visitor at the 15-minute Kalshi ask when that ask is between 55 and 70 cents and the home price has moved 2 cents or less since the 24-hour trade. | 99 / 0.59 | 60-39 | -1.1% | -14.7% to +12.6% | +0.0c | 41 / 0.59 | 28-13 | +12.2% | -8.2% to +32.0% | +0.1c | 188 |  |
| At the end of the second period, when the score is tied, plus the detection delay, buy the Kalshi moneyline when the live win model is at least 4 cents above the ask. Skip the horn when a goal was scored in the last 90 seconds. | 6 / 0.04 | 3-3 | +6.8% |  | -0.2c | 6 / 0.09 | 2-4 | -32.4% |  | +0.2c | 407 |  |

No visitor in these two seasons played three games in the previous four days, so the dense-schedule rule had no candidates.

## What to freeze after round 4

1 round-4 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.

2025/26 return +8.3%. It would not have cleared the old bar.

Buy the home team at the 15-minute Kalshi ask when that ask is between 20 and 40 cents and the home price has moved 2 cents or less since the 24-hour trade.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

## Round 5

Appended on 9 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. The bands were chosen because the quote is common, not because a return looked good. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the home team at the 15-minute Kalshi ask when that ask is between 50 and 70 cents and the home price has moved 2 cents or less since the 24-hour trade. | 267 / 1.60 | 142-125 | -12.5% | -21.8% to -4.1% | +0.0c | 126 / 1.83 | 75-51 | -1.4% | -14.4% to +10.7% | -0.1c | 202 |  |
| Buy the home team at the 15-minute Kalshi ask when neither team played yesterday and the home price has moved 2 cents or less since the 24-hour trade. | 303 / 1.81 | 156-147 | -7.6% | -16.5% to +1.8% | -0.1c | 147 / 2.13 | 78-69 | -8.2% | -21.1% to +4.5% | -0.1c | 251 |  |
| Buy the home team at the 15-minute Kalshi ask when both announced starters are their usual starters and the home price has moved 2 cents or less since the 24-hour trade. | 134 / 0.80 | 64-70 | -15.6% | -28.9% to -0.1% | -0.1c | 59 / 0.86 | 33-26 | -5.3% | -26.4% to +14.7% | -0.0c | 243 |  |
| Fifteen minutes before faceoff, buy the Kalshi over (6.5 when that market is listed, otherwise 5.5) when that ask is between 40 and 60 cents. | 141 / 0.84 | 73-68 | -2.3% | -15.4% to +11.6% | -0.3c | 124 / 1.80 | 63-61 | -4.9% | -19.8% to +9.1% | -0.2c | 267 |  |
| Ten minutes into the second period, plus the detection delay, buy the Kalshi moneyline when the live win model is at least 4 cents above the ask. Skip it when a goal was scored in the previous two minutes. | 67 / 0.40 | 44-23 | -4.1% | -19.6% to +10.8% | +2.1c | 27 / 0.39 | 16-11 | -17.9% | -41.6% to +6.4% | +0.7c | 159 |  |

## What to freeze after round 5

No round-5 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 6

Appended on 9 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. The road-dog band stops at 50 cents, below the visitor band already scored at 55 to 70. The home band is above 40 cents and below 50, so it does not sit on the frozen 20-to-40 dog or the 50-to-70 favorite. The under is the no side of the total. The 3 cent dip is a fall, not the 2 cent stale gate. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the visitor at the 15-minute Kalshi ask when that ask is between 30 and 50 cents and the home price has moved 2 cents or less since the 24-hour trade. | 200 / 1.20 | 87-113 | -3.6% | -16.8% to +10.1% | -0.0c | 93 / 1.35 | 37-56 | -13.4% | -33.8% to +4.4% | +0.0c | 367 |  |
| Buy the home team at the 15-minute Kalshi ask when that ask is above 40 cents and below 50 cents and the home price has moved 2 cents or less since the 24-hour trade. | 89 / 0.53 | 49-40 | +15.0% | -4.2% to +34.4% | -0.1c | 40 / 0.58 | 14-26 | -27.7% | -54.1% to +0.2% | -0.1c | 319 |  |
| Fifteen minutes before faceoff, buy the Kalshi under (the no side of 6.5 when that market is listed, otherwise 5.5) when that no-side ask is between 40 and 60 cents. | 109 / 0.65 | 49-60 | -18.7% | -33.0% to -3.9% | -0.7c | 73 / 1.06 | 32-41 | -19.8% | -37.6% to -1.8% | -0.7c | 245 |  |
| Buy the home team at the 15-minute Kalshi ask when the home price is at least 3 cents lower than the 24-hour trade. | 172 / 1.03 | 91-81 | +1.3% | -10.8% to +13.5% | -0.1c | 53 / 0.77 | 27-26 | -8.6% | -30.5% to +12.7% | -0.1c | 285 |  |
| On Saturday, buy the home team at the 15-minute Kalshi ask. | 158 / 0.95 | 70-88 | -22.7% | -34.2% to -10.3% | -0.1c | 83 / 1.20 | 50-33 | +2.3% | -14.3% to +18.8% | -0.0c | 236 |  |

## What to freeze after round 6

Nominated on 2025/26 and then dropped, because 2026/27 was negative: Buy the home team at the 15-minute Kalshi ask when that ask is above 40 cents and below 50 cents and the home price has moved 2 cents or less since the 24-hour trade.; Buy the home team at the 15-minute Kalshi ask when the home price is at least 3 cents lower than the 24-hour trade.

No round-6 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 7

Appended on 9 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. Thursday is not the Saturday home rule. Saturday here buys the visitor. The 3 cent rise buys the visitor. The earlier dip bought the home side after a fall. The under is after a period with at least two goals, with no model cutoff. The third-period clock is not the second-period clock. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| On Thursday, buy the home team at the 15-minute Kalshi ask. | 174 / 1.04 | 95-79 | -5.3% | -17.1% to +5.9% | -0.0c | 63 / 0.91 | 37-26 | +0.3% | -17.7% to +19.2% | +0.1c | 231 |  |
| On Saturday, buy the visitor at the 15-minute Kalshi ask. | 149 / 0.89 | 77-72 | -0.2% | -13.0% to +14.5% | -0.0c | 73 / 1.06 | 37-36 | -8.5% | -27.1% to +10.7% | +0.0c | 289 |  |
| Buy the visitor at the 15-minute Kalshi ask when the home price is at least 3 cents higher than the 24-hour trade. | 72 / 0.43 | 26-46 | -24.3% | -45.6% to -3.0% | +0.0c | 32 / 0.46 | 16-16 | +6.4% | -28.6% to +42.0% | -0.6c | 331 |  |
| At the end of the first or second period, when that period had at least two goals, plus the detection delay, buy the Kalshi under (6.5 when that market is listed, otherwise 5.5). Skip the horn when a goal was scored in the last 90 seconds. | 86 / 0.51 | 42-44 | -4.5% | -27.6% to +20.7% | +0.2c | 65 / 0.94 | 28-37 | -18.7% | -40.3% to +4.9% | -0.4c | 519 |  |
| Ten minutes into the third period, plus the detection delay, buy the Kalshi moneyline when the live win model is at least 4 cents above the ask. Skip it when a goal was scored in the previous two minutes. | 48 / 0.29 | 32-16 | -8.6% | -25.0% to +8.6% | +0.4c | 19 / 0.28 | 14-5 | +80.1% |  | +1.9c | 145 |  |

## What to freeze after round 7

No round-7 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 8

Appended on 9 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. October is not a weekday already scored. Tuesday buys the visitor, not the Thursday or Saturday home side. The first horn buys the home team with no model. A two-goal lead at the second horn buys the leader with no model. A one-goal game at the first horn buys the trailer with no model. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| In October, buy the home team at the 15-minute Kalshi ask. | 99 / 0.59 | 53-46 | -5.1% | -20.4% to +10.5% | -0.1c | 155 / 2.25 | 90-65 | +1.5% | -10.7% to +13.8% | +0.1c | 243 |  |
| On Tuesday, buy the visitor at the 15-minute Kalshi ask. | 154 / 0.92 | 69-85 | -14.5% | -28.0% to -0.1% | +0.1c | 85 / 1.23 | 45-40 | +1.8% | -16.5% to +21.5% | -0.1c | 284 |  |
| At the end of the first period, plus the detection delay, buy the home team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds. | 866 / 5.19 | 446-420 | -3.1% | -9.7% to +3.6% | -0.1c | 366 / 5.30 | 185-181 | -8.9% | -18.2% to +1.4% | -0.2c | 398 |  |
| At the end of the second period, when one team leads by two or more goals, plus the detection delay, buy that team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds. | 194 / 1.16 | 180-14 | +2.8% | -1.5% to +7.7% | -0.0c | 93 / 1.35 | 81-12 | -4.8% | -11.4% to +1.3% | -0.3c | 44 |  |
| At the end of the first period, when one team leads by exactly one goal, plus the detection delay, buy the trailing team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds. | 397 / 2.38 | 138-259 | -1.7% | -14.2% to +10.9% | -0.1c | 163 / 2.36 | 56-107 | -3.9% | -22.4% to +15.7% | -0.1c | 605 |  |

## What to freeze after round 8

Nominated on 2025/26 and then dropped, because 2026/27 was negative: At the end of the second period, when one team leads by two or more goals, plus the detection delay, buy that team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds.

No round-8 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 9

Appended on 9 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. Tuesday here buys the home team. The Tuesday visitor was a different side. A division game uses the 2025/26 alignment, with Utah in the Central, and the same clubs in 2026/27. Three days is the home club only. It is not the rule where neither club played yesterday, and it has no stale-price gate. The one-goal leader is not the trailer. A tie at the end of the third period is the break before overtime, not a tied second period. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| On Tuesday, buy the home team at the 15-minute Kalshi ask. | 149 / 0.89 | 93-56 | +12.3% | -1.2% to +24.2% | -0.1c | 82 / 1.19 | 39-43 | -18.5% | -35.3% to -1.7% | +0.2c | 237 |  |
| Buy the home team at the 15-minute Kalshi ask when the home team and the visitor play in the same division. | 265 / 1.59 | 138-127 | -5.5% | -15.7% to +4.8% | -0.0c | 119 / 1.72 | 61-58 | -13.5% | -26.9% to +0.1% | +0.1c | 259 |  |
| Buy the home team at the 15-minute Kalshi ask when the home team last played at least three days earlier. | 213 / 1.28 | 112-101 | -8.4% | -19.4% to +2.7% | -0.1c | 152 / 2.20 | 74-78 | -16.8% | -30.1% to -4.4% | -0.0c | 235 |  |
| At the end of the first period, when one team leads by exactly one goal, plus the detection delay, buy that team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds. | 331 / 1.98 | 222-109 | -3.3% | -9.7% to +2.7% | -0.0c | 131 / 1.90 | 89-42 | -3.3% | -13.8% to +6.8% | -0.1c | 139 |  |
| At the end of the third period, when the score is tied, plus the detection delay, buy the home team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds. | 265 / 1.59 | 125-140 | -13.0% | -23.1% to -2.9% | +0.8c | 82 / 1.19 | 48-34 | +9.2% | -7.4% to +26.9% | +0.9c | 255 |  |

## What to freeze after round 9

Nominated on 2025/26 and then dropped, because 2026/27 was negative: On Tuesday, buy the home team at the 15-minute Kalshi ask.

No round-9 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 10

Appended on 10 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. Thursday here buys the visitor. The Thursday home side was a different bet. November is not October. Three days is the visitor only. The earlier three-day rule bought the home club, and this one has no stale-price gate. A one-goal lead at the second horn buys the leader. The two-goal lead and the first-period leader are different rules. A tie at the first horn buys the home team with no model. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| On Thursday, buy the visitor at the 15-minute Kalshi ask. | 166 / 0.99 | 80-86 | -1.4% | -15.7% to +13.4% | +0.0c | 67 / 0.97 | 30-37 | -13.1% | -35.4% to +9.4% | +0.1c | 337 |  |
| In November, buy the home team at the 15-minute Kalshi ask. | 104 / 0.62 | 52-52 | -9.3% | -25.8% to +5.8% | -0.1c | 153 / 2.22 | 70-83 | -21.5% | -34.0% to -8.3% | -0.1c | 261 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor last played at least three days earlier. | 167 / 1.00 | 86-81 | +1.8% | -11.7% to +16.2% | +0.0c | 104 / 1.51 | 57-47 | +6.7% | -10.3% to +22.3% | -0.1c | 312 | proven |
| At the end of the second period, when one team leads by exactly one goal, plus the detection delay, buy that team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds. | 291 / 1.74 | 234-57 | +5.6% | +0.1% to +10.5% | -0.1c | 108 / 1.57 | 81-27 | -1.3% | -10.2% to +7.8% | -0.2c | 80 |  |
| At the end of the first period, when the score is tied, plus the detection delay, buy the home team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds. | 315 / 1.89 | 166-149 | -5.1% | -14.0% to +3.6% | +0.0c | 121 / 1.75 | 58-63 | -11.2% | -26.3% to +3.8% | -0.1c | 251 |  |

## What to freeze after round 10

Nominated on 2025/26 and then dropped, because 2026/27 was negative: At the end of the second period, when one team leads by exactly one goal, plus the detection delay, buy that team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds.

The clock was inside 08:00 to 20:00 UTC on 10 December 2026, and no NHL game was in progress, so a pass here is frozen as a live paper row.

1 round-10 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.

proven. 2025/26 return +1.8% on 167 bets. 2026/27 return +6.7% on 104 bets. It would not have cleared the old bar.

Buy the visitor at the 15-minute Kalshi ask when the visitor last played at least three days earlier.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

## Round 11

Appended on 10 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. Wednesday buys the home team. Sunday buys the visitor. December is not October or November. A different conference is not the same-division rule. East is the Atlantic and the Metropolitan. West is the Central and the Pacific, with Utah in the Central. A one-goal game at the second horn buys the trailer. The leader in that spot was a different bet. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| On Wednesday, buy the home team at the 15-minute Kalshi ask. | 94 / 0.56 | 47-47 | -7.1% | -23.2% to +9.9% | +0.0c | 38 / 0.55 | 21-17 | -4.9% | -29.7% to +21.5% | -0.0c | 268 |  |
| On Sunday, buy the visitor at the 15-minute Kalshi ask. | 83 / 0.50 | 32-51 | -25.5% | -43.6% to -5.4% | +0.0c | 33 / 0.48 | 14-19 | -22.9% | -51.4% to +8.2% | +0.2c | 292 |  |
| In December, buy the home team at the 15-minute Kalshi ask. | 122 / 0.73 | 64-58 | -2.2% | -16.9% to +12.5% | -0.0c | 44 / 0.64 | 24-20 | -10.4% | -32.6% to +11.1% | -0.1c | 271 |  |
| Buy the home team at the 15-minute Kalshi ask when the home team and the visitor play in different conferences. | 335 / 2.01 | 175-160 | -8.4% | -17.0% to +0.2% | -0.1c | 161 / 2.33 | 86-75 | -9.6% | -21.6% to +2.2% | -0.1c | 238 |  |
| At the end of the second period, when one team leads by exactly one goal, plus the detection delay, buy the trailing team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds. | 323 / 1.93 | 72-251 | -19.4% | -33.8% to -3.6% | -0.0c | 133 / 1.93 | 31-102 | -16.4% | -40.6% to +8.4% | -0.1c | 743 |  |

## What to freeze after round 11

No round-11 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 12

Appended on 10 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. Monday buys the home team. Sunday here buys the home team. The Sunday visitor was a different bet. The same conference and a different division is not the same-division rule and not the cross-conference rule. East is the Atlantic and the Metropolitan. West is the Central and the Pacific, with Utah in the Central. Exactly two days is the visitor only. It is not the three-day visitor rule and not a back-to-back. A tie at the second horn buys the home team with no model. The first-period tie was a different horn. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| On Monday, buy the home team at the 15-minute Kalshi ask. | 102 / 0.61 | 51-51 | -12.0% | -27.0% to +3.9% | -0.0c | 30 / 0.43 | 12-18 | -31.0% | -59.4% to -4.0% | -0.1c | 245 |  |
| On Sunday, buy the home team at the 15-minute Kalshi ask. | 90 / 0.54 | 54-36 | +9.8% | -7.7% to +26.0% | +0.0c | 34 / 0.49 | 20-14 | +8.6% | -18.4% to +37.6% | -0.3c | 257 | proven |
| Buy the home team at the 15-minute Kalshi ask when the home team and the visitor play in the same conference and in different divisions. | 229 / 1.37 | 123-106 | -3.9% | -13.6% to +6.4% | -0.1c | 80 / 1.16 | 41-39 | -6.5% | -24.1% to +11.7% | -0.0c | 247 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor last played exactly two days earlier. | 460 / 2.75 | 240-220 | +1.7% | -6.0% to +9.6% | +0.0c | 179 / 2.59 | 92-87 | -4.2% | -16.6% to +8.1% | +0.1c | 302 |  |
| At the end of the second period, when the score is tied, plus the detection delay, buy the home team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds. | 222 / 1.33 | 98-124 | -20.8% | -31.0% to -10.0% | -0.0c | 82 / 1.19 | 45-37 | -0.4% | -18.8% to +17.7% | -0.0c | 243 |  |

## What to freeze after round 12

Nominated on 2025/26 and then dropped, because 2026/27 was negative: Buy the visitor at the 15-minute Kalshi ask when the visitor last played exactly two days earlier.

The clock was inside 08:00 to 20:00 UTC on 10 December 2026, and no NHL game was in progress, so a pass here is frozen as a live paper row.

1 round-12 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.

proven. 2025/26 return +9.8% on 90 bets. 2026/27 return +8.6% on 34 bets. It would not have cleared the old bar.

On Sunday, buy the home team at the 15-minute Kalshi ask.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

## Round 13

Appended on 10 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. Monday here buys the visitor. The Monday home side was a different bet. Wednesday here buys the visitor. The Wednesday home side was a different bet. Friday has not been scored before. This one buys the visitor. Exactly two days is the home club. The earlier two-day rule bought the visitor. It is not the three-day home rule and not a back-to-back. November here buys the visitor. The November home side was a different bet. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| On Monday, buy the visitor at the 15-minute Kalshi ask. | 93 / 0.56 | 54-39 | +12.4% | -5.2% to +28.8% | -0.0c | 31 / 0.45 | 16-15 | -1.7% | -33.5% to +31.6% | +0.0c | 284 |  |
| On Wednesday, buy the visitor at the 15-minute Kalshi ask. | 89 / 0.53 | 43-46 | +2.6% | -19.2% to +24.1% | -0.1c | 32 / 0.46 | 16-16 | +1.4% | -31.6% to +31.8% | +0.2c | 379 | proven |
| On Friday, buy the visitor at the 15-minute Kalshi ask. | 60 / 0.36 | 34-26 | +11.5% | -10.6% to +32.6% | +0.1c | 30 / 0.43 | 20-10 | +38.7% | +3.6% to +69.9% | +0.1c | 298 | proven |
| Buy the home team at the 15-minute Kalshi ask when the home team last played exactly two days earlier. | 508 / 3.04 | 263-245 | -7.9% | -15.1% to -0.5% | -0.0c | 182 / 2.64 | 99-83 | -6.1% | -17.0% to +5.9% | +0.0c | 247 |  |
| In November, buy the visitor at the 15-minute Kalshi ask. | 86 / 0.51 | 43-43 | -3.4% | -21.6% to +14.8% | +0.1c | 142 / 2.06 | 79-63 | +9.4% | -5.1% to +24.4% | +0.1c | 292 |  |

## What to freeze after round 13

Nominated on 2025/26 and then dropped, because 2026/27 was negative: On Monday, buy the visitor at the 15-minute Kalshi ask.

The clock was inside 08:00 to 20:00 UTC on 10 December 2026, and no NHL game was in progress, so a pass here is frozen as a live paper row.

2 round-13 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.

proven. 2025/26 return +11.5% on 60 bets. 2026/27 return +38.7% on 30 bets. It would not have cleared the old bar.

On Friday, buy the visitor at the 15-minute Kalshi ask.

proven. 2025/26 return +2.6% on 89 bets. 2026/27 return +1.4% on 32 bets. It would not have cleared the old bar.

On Wednesday, buy the visitor at the 15-minute Kalshi ask.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

## Round 14

Appended on 10 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. Friday here buys the home team. The Friday visitor was a different bet. October here buys the visitor. The October home side was a different bet. December here buys the visitor. The December home side was a different bet. The same division here buys the visitor. The same-division home side was a different bet. At 10:00 of the second period this buys the home team, with no model. The earlier 10:00 rule required the live win model to be at least 4 cents above the ask, and it could buy either side. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| On Friday, buy the home team at the 15-minute Kalshi ask. | 62 / 0.37 | 26-36 | -23.6% | -42.7% to -1.8% | +0.0c | 30 / 0.43 | 9-21 | -51.6% | -74.2% to -25.6% | -0.1c | 258 |  |
| In October, buy the visitor at the 15-minute Kalshi ask. | 91 / 0.54 | 43-48 | -5.7% | -24.9% to +13.5% | +0.1c | 160 / 2.32 | 72-88 | -15.2% | -27.6% to -2.4% | -0.0c | 330 |  |
| In December, buy the visitor at the 15-minute Kalshi ask. | 138 / 0.83 | 71-67 | +3.5% | -11.5% to +19.1% | -0.0c | 42 / 0.61 | 23-19 | -3.3% | -27.0% to +20.9% | +0.2c | 318 |  |
| Buy the visitor at the 15-minute Kalshi ask when the home team and the visitor play in the same division. | 255 / 1.53 | 126-129 | -1.1% | -11.4% to +9.8% | +0.0c | 103 / 1.49 | 50-53 | -5.2% | -22.5% to +13.2% | -0.1c | 313 |  |
| At 10:00 of the second period, plus the detection delay, buy the home team at the Kalshi ask. Skip it when a goal was scored in the previous two minutes. | 709 / 4.25 | 364-345 | -4.8% | -13.5% to +4.1% | +0.1c | 271 / 3.93 | 133-138 | -14.7% | -26.2% to -2.9% | -0.1c | 516 |  |

## What to freeze after round 14

Nominated on 2025/26 and then dropped, because 2026/27 was negative: In December, buy the visitor at the 15-minute Kalshi ask.

No round-14 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 15

Appended on 10 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. The Atlantic is the home club's division. The other three divisions are not this rule. A different conference here buys the visitor. The cross-conference home side was a different bet. East is the Atlantic and the Metropolitan. West is the Central and the Pacific, with Utah in the Central. 10:00 of the first period buys the home team, with no model. The first horn, and 10:00 of the second period, were different moments. 10:00 of the third period buys the home team, with no model. The earlier third-period 10:00 rule required the live win model to be at least 4 cents above the ask. The first horn here buys the visitor. The first-horn home side was a different bet. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the home team at the 15-minute Kalshi ask when the home team plays in the Atlantic. | 219 / 1.31 | 128-91 | +3.3% | -7.4% to +13.5% | -0.1c | 94 / 1.36 | 47-47 | -18.6% | -32.8% to -2.6% | -0.1c | 233 |  |
| Buy the visitor at the 15-minute Kalshi ask when the home team and the visitor play in different conferences. | 293 / 1.75 | 144-149 | -4.6% | -14.6% to +5.7% | -0.0c | 157 / 2.28 | 80-77 | -4.9% | -18.3% to +7.3% | +0.1c | 301 |  |
| At 10:00 of the first period, plus the detection delay, buy the home team at the Kalshi ask. Skip it when a goal was scored in the previous two minutes. | 796 / 4.77 | 417-379 | -8.6% | -14.6% to -3.2% | +0.1c | 328 / 4.75 | 166-162 | -7.0% | -16.8% to +2.0% | +0.1c | 266 |  |
| At 10:00 of the third period, plus the detection delay, buy the home team at the Kalshi ask. Skip it when a goal was scored in the previous two minutes. | 555 / 3.32 | 243-312 | +0.8% | -13.6% to +16.9% | +0.2c | 218 / 3.16 | 100-118 | -21.3% | -34.6% to -8.9% | -0.9c | 1319 |  |
| At the end of the first period, plus the detection delay, buy the visitor at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds. | 872 / 5.22 | 406-466 | -8.6% | -15.5% to -1.1% | -0.1c | 354 / 5.13 | 175-179 | +1.2% | -9.9% to +13.2% | -0.1c | 447 |  |

## What to freeze after round 15

Nominated on 2025/26 and then dropped, because 2026/27 was negative: Buy the home team at the 15-minute Kalshi ask when the home team plays in the Atlantic.; At 10:00 of the third period, plus the detection delay, buy the home team at the Kalshi ask. Skip it when a goal was scored in the previous two minutes.

No round-15 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 16

Appended on 10 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. The Metropolitan is the home club's division. The Atlantic home side was a different division. The Pacific here is the visitor's club. The same conference and a different division here buys the visitor. The home side of that matchup was a different bet. East is the Atlantic and the Metropolitan. West is the Central and the Pacific, with Utah in the Central. The second horn here buys the visitor, with no score filter. A two-goal lead at that horn buys the trailer. The two-goal leader was a different bet. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the home team at the 15-minute Kalshi ask when the home team plays in the Metropolitan. | 219 / 1.31 | 115-104 | -7.8% | -18.5% to +2.8% | -0.0c | 98 / 1.42 | 52-46 | -11.2% | -26.4% to +3.5% | +0.1c | 237 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor plays in the Pacific. | 185 / 1.11 | 80-105 | -8.6% | -22.9% to +5.9% | +0.1c | 87 / 1.26 | 45-42 | +6.9% | -12.4% to +27.4% | +0.0c | 360 |  |
| Buy the visitor at the 15-minute Kalshi ask when the home team and the visitor play in the same conference and in different divisions. | 246 / 1.47 | 119-127 | -3.7% | -14.9% to +7.7% | +0.1c | 91 / 1.32 | 48-43 | +3.9% | -14.0% to +23.0% | +0.1c | 318 |  |
| At the end of the second period, plus the detection delay, buy the visitor at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds. | 714 / 4.28 | 339-375 | -8.4% | -17.4% to +1.8% | -0.1c | 295 / 4.28 | 138-157 | -6.3% | -20.6% to +9.2% | -0.2c | 656 |  |
| At the end of the second period, when one team leads by two or more goals, plus the detection delay, buy the trailing team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds. | 207 / 1.24 | 18-189 | -19.1% | -50.2% to +18.9% | -0.2c | 102 / 1.48 | 11-91 | -19.7% | -60.2% to +22.5% | -0.2c | 2362 |  |

## What to freeze after round 16

No round-16 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 17

Appended on 11 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. These are the division sides that were still open. The Atlantic home side, the Metropolitan home side, and the Pacific visitor were different bets. Central here is both the home club and, separately, the visitor's club. Pacific here is the home club. The Atlantic and the Metropolitan here are the visitor's club. East is the Atlantic and the Metropolitan. West is the Central and the Pacific, with Utah in the Central. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the home team at the 15-minute Kalshi ask when the home team plays in the Central. | 180 / 1.08 | 94-86 | -8.5% | -20.5% to +2.8% | -0.1c | 79 / 1.14 | 46-33 | -0.1% | -17.5% to +17.3% | -0.1c | 244 |  |
| Buy the home team at the 15-minute Kalshi ask when the home team plays in the Pacific. | 211 / 1.26 | 99-112 | -12.5% | -23.9% to -1.4% | +0.0c | 89 / 1.29 | 43-46 | -9.2% | -26.6% to +8.0% | +0.0c | 273 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor plays in the Atlantic. | 202 / 1.21 | 102-100 | -0.5% | -12.2% to +12.5% | +0.0c | 86 / 1.25 | 42-44 | -5.4% | -24.3% to +12.5% | +0.1c | 302 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor plays in the Central. | 211 / 1.26 | 113-98 | +1.3% | -9.9% to +13.2% | -0.1c | 97 / 1.41 | 49-48 | -6.0% | -22.1% to +10.2% | +0.2c | 283 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor plays in the Metropolitan. | 196 / 1.17 | 94-102 | -5.8% | -18.1% to +6.1% | +0.0c | 81 / 1.17 | 42-39 | -6.2% | -24.6% to +12.1% | -0.2c | 303 |  |

## What to freeze after round 17

Nominated on 2025/26 and then dropped, because 2026/27 was negative: Buy the visitor at the 15-minute Kalshi ask when the visitor plays in the Central.

No round-17 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 18

Appended on 11 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. The pregame row buys the home team in every game. Every earlier home row had a day, a month, a division, a rest gap, or a price band. The second horn here buys the home team, with no score filter. The visitor at that horn was a different bet. The first horn was a different horn. A two-goal lead at the first horn buys the leader. The two-goal leader at the second horn was a different horn, and the one-goal leader at the first horn was a different margin. The third horn here buys the visitor, with no score filter. A tie at that horn bought the home team. 10:00 of the first period here buys the visitor. The home side of that clock was a different bet. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the home team at the 15-minute Kalshi ask. | 829 / 4.96 | 436-393 | -6.2% | -11.6% to -0.9% | -0.0c | 360 / 5.22 | 188-172 | -10.2% | -17.7% to -2.1% | -0.0c | 247 |  |
| At the end of the second period, plus the detection delay, buy the home team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds. | 734 / 4.40 | 368-366 | -7.5% | -16.3% to +0.8% | -0.0c | 291 / 4.22 | 140-151 | -11.3% | -24.7% to +3.0% | -0.1c | 584 |  |
| At the end of the first period, when one team leads by two or more goals, plus the detection delay, buy that team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds. | 178 / 1.07 | 139-39 | -8.4% | -14.6% to -2.5% | +0.1c | 89 / 1.29 | 73-16 | -4.3% | -12.5% to +3.4% | -0.2c | 69 |  |
| At the end of the third period, plus the detection delay, buy the visitor at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds. | 258 / 1.54 | 137-121 | +3.2% | -6.8% to +13.4% | -0.1c | 86 / 1.25 | 35-51 | -21.2% | -39.6% to -3.7% | +0.5c | 280 |  |
| At 10:00 of the first period, plus the detection delay, buy the visitor at the Kalshi ask. Skip it when a goal was scored in the previous two minutes. | 775 / 4.64 | 365-410 | -7.0% | -13.9% to +0.4% | +0.4c | 331 / 4.80 | 155-176 | -12.5% | -22.7% to -2.7% | -0.4c | 362 |  |

## What to freeze after round 18

Nominated on 2025/26 and then dropped, because 2026/27 was negative: At the end of the third period, plus the detection delay, buy the visitor at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds.

No round-18 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 19

Appended on 11 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. Late is a scheduled faceoff at or after 02:00 UTC and before 17:00 UTC. That is 9:00 PM Eastern or later. Early is a scheduled faceoff at or after 17:00 UTC and before 23:00 UTC. That is noon Eastern through 6:00 PM Eastern. The 7:00 PM Eastern slate sits between those windows and is not in these rows. Each window is scored on the home side and, separately, on the visitor. 10:00 of the second period here buys the visitor. The home side of that clock was a different bet. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the visitor at the 15-minute Kalshi ask when the scheduled faceoff is at or after 02:00 UTC and before 17:00 UTC. | 197 / 1.18 | 101-96 | +0.4% | -11.1% to +13.2% | +0.0c | 71 / 1.03 | 37-34 | -2.6% | -23.1% to +17.4% | +0.1c | 305 |  |
| Buy the home team at the 15-minute Kalshi ask when the scheduled faceoff is at or after 02:00 UTC and before 17:00 UTC. | 191 / 1.14 | 93-98 | -11.4% | -24.4% to +0.4% | -0.0c | 65 / 0.94 | 33-32 | -10.4% | -30.6% to +7.9% | +0.0c | 261 |  |
| Buy the home team at the 15-minute Kalshi ask when the scheduled faceoff is at or after 17:00 UTC and before 23:00 UTC. | 138 / 0.83 | 76-62 | -1.2% | -14.3% to +12.7% | -0.1c | 48 / 0.70 | 22-26 | -24.2% | -45.9% to -2.6% | -0.3c | 254 |  |
| Buy the visitor at the 15-minute Kalshi ask when the scheduled faceoff is at or after 17:00 UTC and before 23:00 UTC. | 116 / 0.69 | 49-67 | -17.9% | -34.2% to -1.6% | +0.1c | 47 / 0.68 | 27-20 | +9.7% | -14.9% to +33.8% | +0.1c | 302 |  |
| At 10:00 of the second period, plus the detection delay, buy the visitor at the Kalshi ask. Skip it when a goal was scored in the previous two minutes. | 734 / 4.40 | 344-390 | -13.3% | -20.4% to -5.3% | -0.1c | 285 / 4.13 | 142-143 | -3.7% | -18.0% to +9.6% | -0.2c | 439 |  |

## What to freeze after round 19

Nominated on 2025/26 and then dropped, because 2026/27 was negative: Buy the visitor at the 15-minute Kalshi ask when the scheduled faceoff is at or after 02:00 UTC and before 17:00 UTC.

No round-19 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 20

Appended on 11 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. The faceoff window is at or after 00:00 UTC and before 02:00 UTC. That is the 7:00 PM Eastern slate. Late and early faceoffs were different windows. This one is scored on the home side and, separately, on the visitor. A tie at the first horn buys the visitor. The home side of that tie was a different bet. A tie at the second horn buys the visitor. The home side of that tie was a different bet. 10:00 of the third period here buys the visitor. The home side of that clock was a different bet. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the home team at the 15-minute Kalshi ask when the scheduled faceoff is at or after 00:00 UTC and before 02:00 UTC. | 348 / 2.08 | 178-170 | -10.6% | -18.4% to -1.7% | -0.1c | 173 / 2.51 | 88-85 | -13.1% | -24.7% to -2.4% | +0.1c | 236 |  |
| Buy the visitor at the 15-minute Kalshi ask when the scheduled faceoff is at or after 00:00 UTC and before 02:00 UTC. | 330 / 1.98 | 175-155 | +5.5% | -4.7% to +15.0% | +0.0c | 164 / 2.38 | 85-79 | +1.0% | -11.7% to +14.8% | -0.0c | 311 | proven |
| At the end of the first period, when the score is tied, plus the detection delay, buy the visitor at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds. | 313 / 1.87 | 146-167 | -6.7% | -16.1% to +3.5% | -0.1c | 125 / 1.81 | 66-59 | +4.2% | -11.4% to +19.7% | -0.0c | 312 |  |
| At the end of the second period, when the score is tied, plus the detection delay, buy the visitor at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds. | 220 / 1.32 | 122-98 | +12.0% | +0.7% to +24.0% | -0.1c | 78 / 1.13 | 37-41 | -6.1% | -25.1% to +14.1% | -0.2c | 305 |  |
| At 10:00 of the third period, plus the detection delay, buy the visitor at the Kalshi ask. Skip it when a goal was scored in the previous two minutes. | 559 / 3.35 | 264-295 | -12.1% | -21.5% to -3.1% | +0.1c | 207 / 3.00 | 98-109 | +13.8% | -11.9% to +42.2% | +0.5c | 463 |  |

## What to freeze after round 20

Nominated on 2025/26 and then dropped, because 2026/27 was negative: At the end of the second period, when the score is tied, plus the detection delay, buy the visitor at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds.

The clock was inside 08:00 to 20:00 UTC on 11 December 2026, and no NHL game was in progress, so a pass here is frozen as a live paper row.

1 round-20 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.

proven. 2025/26 return +5.5% on 330 bets. 2026/27 return +1.0% on 164 bets. It would not have cleared the old bar.

Buy the visitor at the 15-minute Kalshi ask when the scheduled faceoff is at or after 00:00 UTC and before 02:00 UTC.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

## Round 21

Appended on 11 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. The pregame row buys the visitor in every game. The home side of every game was a different bet. It is not the 7:00 PM Eastern slate. Both announced starters being the usual starters here buys the visitor, and there is no stale-price gate. The earlier usual-starter row bought the home side and required the home price to have moved 2 cents or less. A two-goal lead at the first horn buys the trailer. The two-goal leader at that horn was a different bet. A tie at the third horn buys the visitor. The home side of that tie was a different bet. A scoreless first period buys the over. The earlier total at a horn required a model gap, or at least two goals in the period. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the visitor at the 15-minute Kalshi ask. | 794 / 4.75 | 389-405 | -3.2% | -9.4% to +3.0% | +0.0c | 351 / 5.09 | 178-173 | -2.7% | -11.2% to +6.3% | +0.0c | 310 |  |
| Buy the visitor at the 15-minute Kalshi ask when both announced starters are their usual starters. | 265 / 1.59 | 132-133 | +0.5% | -10.1% to +11.8% | +0.0c | 101 / 1.46 | 53-48 | +0.1% | -17.3% to +17.1% | +0.1c | 328 | proven |
| At the end of the first period, when one team leads by two or more goals, plus the detection delay, buy the trailing team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds. | 200 / 1.20 | 42-158 | +3.7% | -22.0% to +32.2% | -0.4c | 100 / 1.45 | 18-82 | -13.0% | -46.8% to +22.9% | -0.2c | 1470 |  |
| At the end of the third period, when the score is tied, plus the detection delay, buy the visitor at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds. | 254 / 1.52 | 132-122 | +0.5% | -9.7% to +11.1% | -0.0c | 85 / 1.23 | 36-49 | -17.5% | -35.6% to +1.8% | +0.8c | 279 |  |
| At the end of the first period, when neither team has scored, plus the detection delay, buy the Kalshi over (6.5 when that market is listed, otherwise 5.5). Skip the horn when a goal was scored in the last 90 seconds. | 1 / 0.01 | 0-1 | -106.0% |  | -1.0c | 2 / 0.03 | 0-2 | -106.0% |  | -0.5c |  |  |

## What to freeze after round 21

Nominated on 2025/26 and then dropped, because 2026/27 was negative: At the end of the first period, when one team leads by two or more goals, plus the detection delay, buy the trailing team at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds.; At the end of the third period, when the score is tied, plus the detection delay, buy the visitor at the Kalshi ask. Skip the horn when a goal was scored in the last 90 seconds.

The clock was inside 08:00 to 20:00 UTC on 11 December 2026, and no NHL game was in progress. The pass is waiting to freeze. The replay reads each starter from the first shot in that game's play-by-play. That goalie is not known at the 15-minute mark, so a live row at that mark would look ahead. It is not wired.

1 round-21 rule(s) cleared the looser bar. This pass is not a live paper row.

proven. 2025/26 return +0.5% on 265 bets. 2026/27 return +0.1% on 101 bets. It would not have cleared the old bar.

Buy the visitor at the 15-minute Kalshi ask when both announced starters are their usual starters.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

## Round 22

Appended on 11 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. Goal differential is goals for minus goals against in games already played this season. Tonight's score is not in it. A season opener has no differential. An equal differential is not a bet. The home side and the visitor side are separate rules. The pregame over has no 40 to 60 cent band. The earlier over required that band. The second-horn over has no model and no goal-count filter. The earlier total at a horn required a model gap, or at least two goals and the under. The home team won its previous game this season. That is not a rest-day rule and not a back-to-back. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the home team at the 15-minute Kalshi ask when the home team's goal differential from games already played this season is higher than the visitor's. | 444 / 2.66 | 247-197 | -7.7% | -14.8% to -1.1% | -0.1c | 186 / 2.70 | 109-77 | -6.7% | -16.7% to +3.6% | -0.0c | 208 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor's goal differential from games already played this season is higher than the home team's. | 456 / 2.73 | 242-214 | -2.9% | -10.4% to +4.8% | +0.0c | 191 / 2.77 | 105-86 | -3.2% | -14.4% to +7.5% | +0.1c | 257 |  |
| Fifteen minutes before faceoff, buy the Kalshi over (6.5 when that market is listed, otherwise 5.5). | 143 / 0.86 | 75-68 | -1.7% | -14.8% to +11.7% | -0.3c | 125 / 1.81 | 64-61 | -3.6% | -18.5% to +10.5% | -0.2c | 264 |  |
| At the end of the second period, plus the detection delay, buy the Kalshi over (6.5 when that market is listed, otherwise 5.5). Skip the horn when a goal was scored in the last 90 seconds. | 27 / 0.16 | 13-14 | -18.9% | -47.9% to +11.2% | -2.4c | 64 / 0.93 | 32-32 | -16.0% | -36.5% to +3.1% | -0.8c | 241 |  |
| Buy the home team at the 15-minute Kalshi ask when the home team won its previous game this season. | 432 / 2.59 | 234-198 | -3.9% | -11.0% to +3.5% | -0.1c | 183 / 2.65 | 90-93 | -17.2% | -28.7% to -5.8% | +0.0c | 242 |  |

## What to freeze after round 22

No round-22 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 23

Appended on 11 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. A previous game is one already played this season. Tonight's score is not in it. A season opener has no previous game. The visitor after a win is not the home team after a win. The home team after a loss is not the home team after a win. Two wins means the previous two games, not one. The pregame under has no 40 to 60 cent band. The earlier under required that band. Exactly one goal at the first horn is one goal in the game, not a one-goal lead and not a two-goal period. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the visitor at the 15-minute Kalshi ask when the visitor won its previous game this season. | 401 / 2.40 | 205-196 | -1.0% | -9.3% to +7.9% | +0.0c | 195 / 2.83 | 101-94 | -3.9% | -15.7% to +7.5% | -0.0c | 298 |  |
| Buy the home team at the 15-minute Kalshi ask when the home team lost its previous game this season. | 389 / 2.33 | 199-190 | -8.0% | -16.1% to -0.2% | -0.0c | 164 / 2.38 | 92-72 | -1.3% | -13.5% to +10.8% | -0.0c | 253 |  |
| Buy the home team at the 15-minute Kalshi ask when the home team won its previous two games this season. | 217 / 1.30 | 115-102 | -5.8% | -16.4% to +5.5% | -0.1c | 87 / 1.26 | 42-45 | -18.9% | -35.6% to -2.3% | +0.2c | 246 |  |
| Fifteen minutes before faceoff, buy the Kalshi under (the no side of 6.5 when that market is listed, otherwise 5.5). | 110 / 0.66 | 49-61 | -19.5% | -35.0% to -5.2% | -0.7c | 78 / 1.13 | 35-43 | -18.9% | -36.9% to -0.2% | -0.7c | 245 |  |
| At the end of the first period, when exactly one goal has been scored, plus the detection delay, buy the Kalshi under (6.5 when that market is listed, otherwise 5.5). Skip the horn when a goal was scored in the last 90 seconds. | 16 / 0.10 | 10-6 | -14.1% |  | +0.1c | 8 / 0.12 | 7-1 | +26.7% |  | -0.2c | 138 |  |

## What to freeze after round 23

No round-23 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 24

Appended on 12 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. A previous game is one already played this season. Tonight's score is not in it. A season opener has no previous game. On the road means the home club's last game was away. At home means that last game was at home. A meeting is the last game between these two clubs this season, not last night's opponent. The visitor's loss is the visitor's previous game, not the home club's. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the home team at the 15-minute Kalshi ask when the home team's previous game this season was on the road. | 346 / 2.07 | 193-153 | +0.7% | -7.8% to +9.1% | -0.1c | 150 / 2.17 | 84-66 | -1.2% | -14.6% to +12.1% | -0.0c | 250 |  |
| Buy the home team at the 15-minute Kalshi ask when the home team's previous game this season was at home. | 475 / 2.84 | 240-235 | -10.6% | -17.6% to -3.4% | -0.0c | 197 / 2.86 | 98-99 | -16.2% | -26.7% to -4.7% | +0.0c | 244 |  |
| Buy the home team at the 15-minute Kalshi ask when the home team lost its previous meeting with this visitor this season. | 253 / 1.51 | 127-126 | -6.5% | -17.0% to +3.2% | -0.1c | 50 / 0.72 | 27-23 | -5.0% | -27.4% to +17.5% | -0.0c | 271 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor lost its previous meeting with this home team this season. | 238 / 1.43 | 128-110 | +11.2% | -0.9% to +23.3% | +0.0c | 47 / 0.68 | 27-20 | +25.7% | -2.6% to +55.7% | +0.0c | 343 | proven |
| Buy the home team at the 15-minute Kalshi ask when the visitor lost its previous game this season. | 427 / 2.56 | 228-199 | -6.5% | -14.0% to +1.2% | -0.0c | 158 / 2.29 | 88-70 | -8.3% | -19.1% to +4.2% | -0.1c | 236 |  |

## What to freeze after round 24

Nominated on 2025/26 and then dropped, because 2026/27 was negative: Buy the home team at the 15-minute Kalshi ask when the home team's previous game this season was on the road.

The clock was 10:39 UTC on 12 December 2026, inside 08:00 to 20:00 UTC, and no NHL game was in progress, so a pass here is frozen as a live paper row.

1 round-24 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.

proven. 2025/26 return +11.2% on 238 bets. 2026/27 return +25.7% on 47 bets. It would not have cleared the old bar.

Buy the visitor at the 15-minute Kalshi ask when the visitor lost its previous meeting with this home team this season.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

## Round 25

Appended on 12 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. A previous game is one already played this season. Tonight's score is not in it. A season opener has no previous game. On the road here is the visitor's last game, not the home club's. At home here is the visitor's last game, not the home club's. Two wins are the visitor's previous two games, not the home club's. Two losses are the home club's previous two games, not one loss. Above zero is the home club's own goal differential. An equal differential with the visitor can still be a bet, and a comparison of the two clubs is not this rule. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the home team at the 15-minute Kalshi ask when the visitor's previous game this season was on the road. | 476 / 2.85 | 246-230 | -8.6% | -15.4% to -1.5% | -0.0c | 200 / 2.90 | 105-95 | -8.5% | -19.9% to +2.0% | -0.0c | 244 |  |
| Buy the home team at the 15-minute Kalshi ask when the visitor's previous game this season was at home. | 346 / 2.07 | 185-161 | -3.5% | -12.3% to +4.6% | -0.1c | 148 / 2.14 | 78-70 | -11.0% | -23.5% to +0.7% | +0.0c | 251 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor won its previous two games this season. | 230 / 1.38 | 118-112 | -2.4% | -14.0% to +9.7% | +0.0c | 106 / 1.54 | 56-50 | -1.7% | -18.3% to +14.9% | +0.1c | 287 |  |
| Buy the home team at the 15-minute Kalshi ask when the home team lost its previous two games this season. | 188 / 1.13 | 93-95 | -10.4% | -21.8% to +1.2% | -0.0c | 72 / 1.04 | 40-32 | -2.7% | -20.1% to +14.4% | -0.0c | 257 |  |
| Buy the home team at the 15-minute Kalshi ask when the home team's goal differential from games already played this season is above zero. | 436 / 2.61 | 238-198 | -7.0% | -13.6% to -0.5% | -0.1c | 198 / 2.87 | 111-87 | -9.0% | -18.2% to +1.1% | -0.0c | 222 |  |

## What to freeze after round 25

No round-25 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 26

Appended on 12 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. A previous game is one already played this season. Tonight's score is not in it. A season opener has no previous game. On the road here buys the visitor. The earlier row in that spot bought the home team. A loss is the visitor's previous game. The earlier row bought the home team, and one loss is not two. Two losses are the visitor's previous two games, not the home club's. Above zero is the visitor's own goal differential, not the home club's, and not a comparison of the two clubs. Below zero is the home club's own goal differential. Above zero was a different rule. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the visitor at the 15-minute Kalshi ask when the visitor's previous game this season was on the road. | 458 / 2.74 | 220-238 | -4.6% | -12.6% to +3.6% | -0.0c | 187 / 2.71 | 94-93 | -4.4% | -17.1% to +7.8% | +0.1c | 312 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor lost its previous game this season. | 386 / 2.31 | 181-205 | -5.4% | -14.5% to +3.6% | +0.0c | 143 / 2.07 | 69-74 | -5.7% | -20.4% to +8.9% | +0.1c | 322 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor lost its previous two games this season. | 188 / 1.13 | 86-102 | -4.5% | -17.9% to +8.4% | +0.0c | 65 / 0.94 | 28-37 | -14.4% | -35.3% to +7.3% | +0.1c | 351 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor's goal differential from games already played this season is above zero. | 424 / 2.54 | 225-199 | -0.8% | -8.9% to +7.2% | +0.0c | 204 / 2.96 | 109-95 | -3.8% | -15.1% to +7.5% | -0.0c | 272 |  |
| Buy the home team at the 15-minute Kalshi ask when the home team's goal differential from games already played this season is below zero. | 366 / 2.19 | 187-179 | -3.7% | -12.3% to +4.2% | -0.0c | 142 / 2.06 | 67-75 | -11.3% | -25.8% to +3.0% | +0.0c | 276 |  |

## What to freeze after round 26

No round-26 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 27

Appended on 12 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. A previous game is one already played this season. Tonight's score is not in it. A season opener has no previous game. At home here is the visitor's last game, and the bet is the visitor. The earlier row in that spot bought the home team. On the road here is the home club's last game, and the bet is the visitor. The earlier row bought the home team. At home for the home club buys the visitor. The earlier row bought the home team. Below zero is the visitor's own goal differential. Above zero was a different rule, and the home club's own differential was a different rule. A win in the previous meeting is the home club beating this visitor earlier this season. A loss in that meeting was a different bet. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the visitor at the 15-minute Kalshi ask when the visitor's previous game this season was at home. | 329 / 1.97 | 166-163 | -1.2% | -11.8% to +8.3% | +0.1c | 151 / 2.19 | 76-75 | -5.0% | -18.3% to +8.5% | -0.0c | 306 |  |
| Buy the visitor at the 15-minute Kalshi ask when the home team's previous game this season was on the road. | 318 / 1.90 | 152-166 | -5.0% | -14.4% to +4.9% | -0.0c | 138 / 2.00 | 62-76 | -15.3% | -29.6% to -1.3% | +0.1c | 311 |  |
| Buy the visitor at the 15-minute Kalshi ask when the home team's previous game this season was at home. | 466 / 2.79 | 231-235 | -2.4% | -10.6% to +5.6% | +0.0c | 199 / 2.88 | 108-91 | +3.8% | -8.9% to +16.4% | -0.0c | 310 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor's goal differential from games already played this season is below zero. | 341 / 2.04 | 152-189 | -5.3% | -15.2% to +4.1% | +0.0c | 124 / 1.80 | 57-67 | -4.2% | -21.1% to +11.6% | +0.1c | 355 |  |
| Buy the home team at the 15-minute Kalshi ask when the home team won its previous meeting with this visitor this season. | 288 / 1.72 | 151-137 | -8.8% | -17.9% to -0.0% | +0.0c | 60 / 0.87 | 30-30 | -18.9% | -37.1% to -1.8% | -0.0c | 236 |  |

## What to freeze after round 27

No round-27 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 28

Appended on 12 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. A previous game is one already played this season. Tonight's score is not in it. A season opener has no previous game. A win in the previous meeting is the visitor beating this home club earlier this season. The home club's win in that meeting was a different bet, and a loss by the visitor was a different bet. Two wins are the visitor's previous two games, and the bet is the home team. The earlier row bought the visitor. Two losses are the home club's previous two games, and the bet is the visitor. The earlier row bought the home team. Above zero and below zero together means the home differential is positive and the visitor differential is negative. Either sign alone was a different rule, and a comparison of the two numbers was a different rule. Both won means each club won its own previous game. One club's win was a different bet. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the visitor at the 15-minute Kalshi ask when the visitor won its previous meeting with this home team this season. | 302 / 1.81 | 141-161 | -10.7% | -20.8% to -1.3% | +0.0c | 44 / 0.64 | 24-20 | -3.8% | -26.4% to +18.1% | +0.1c | 284 |  |
| Buy the home team at the 15-minute Kalshi ask when the visitor won its previous two games this season. | 214 / 1.28 | 101-113 | -11.4% | -22.6% to +0.4% | -0.0c | 106 / 1.54 | 52-54 | -10.8% | -25.4% to +4.9% | -0.1c | 279 |  |
| Buy the visitor at the 15-minute Kalshi ask when the home team lost its previous two games this season. | 212 / 1.27 | 113-99 | +2.9% | -8.6% to +14.5% | -0.0c | 91 / 1.32 | 46-45 | -7.1% | -24.7% to +10.8% | +0.0c | 293 |  |
| Buy the home team at the 15-minute Kalshi ask when the home team's goal differential from games already played this season is above zero and the visitor's is below zero. | 223 / 1.34 | 125-98 | -9.5% | -18.5% to +0.1% | -0.0c | 93 / 1.35 | 59-34 | -2.7% | -16.8% to +9.6% | -0.1c | 196 |  |
| Buy the visitor at the 15-minute Kalshi ask when both teams won their previous game this season. | 193 / 1.16 | 92-101 | -6.3% | -18.9% to +5.8% | +0.1c | 89 / 1.29 | 45-44 | -4.0% | -22.7% to +12.8% | -0.1c | 309 |  |

## What to freeze after round 28

Nominated on 2025/26 and then dropped, because 2026/27 was negative: Buy the visitor at the 15-minute Kalshi ask when the home team lost its previous two games this season.

No round-28 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 29

Appended on 12 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. A previous game is one already played this season. Tonight's score is not in it. A season opener has no previous game. Both lost means each club lost its own previous game. One club's loss was a different bet, and both won was a different bet. Two wins are the home club's previous two games, and the bet is the visitor. The earlier row bought the home team. Two losses are the visitor's previous two games, and the bet is the home team. The earlier row bought the visitor. Above zero is the visitor's own goal differential, and the bet is the home team. The earlier row bought the visitor. Below zero is the home club's own goal differential, and the bet is the visitor. The earlier row bought the home team. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the home team at the 15-minute Kalshi ask when both teams lost their previous game this season. | 191 / 1.14 | 102-89 | -5.0% | -16.4% to +5.6% | -0.0c | 65 / 0.94 | 38-27 | -2.0% | -19.5% to +15.0% | -0.2c | 245 |  |
| Buy the visitor at the 15-minute Kalshi ask when the home team won its previous two games this season. | 193 / 1.16 | 89-104 | -6.5% | -19.9% to +6.3% | +0.1c | 69 / 1.00 | 36-33 | +7.9% | -14.1% to +28.8% | -0.2c | 323 |  |
| Buy the home team at the 15-minute Kalshi ask when the visitor lost its previous two games this season. | 220 / 1.32 | 119-101 | -7.1% | -17.4% to +3.3% | -0.0c | 80 / 1.16 | 48-32 | -3.7% | -19.4% to +11.2% | -0.0c | 227 |  |
| Buy the home team at the 15-minute Kalshi ask when the visitor's goal differential from games already played this season is above zero. | 359 / 2.15 | 177-182 | -6.6% | -15.4% to +2.5% | -0.1c | 166 / 2.41 | 74-92 | -16.9% | -29.8% to -3.8% | +0.0c | 278 |  |
| Buy the visitor at the 15-minute Kalshi ask when the home team's goal differential from games already played this season is below zero. | 424 / 2.54 | 218-206 | -3.6% | -11.7% to +4.2% | +0.0c | 176 / 2.55 | 93-83 | -2.6% | -15.1% to +10.4% | +0.1c | 273 |  |

## What to freeze after round 29

No round-29 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 30

Appended on 12 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. A previous game is one already played this season. Tonight's score is not in it. A season opener has no previous game. Both lost means each club lost its own previous game, and the bet is the visitor. The earlier row bought the home team. Both won means each club won its own previous game, and the bet is the home team. The earlier row bought the visitor. Above zero is the home club's own goal differential, and the bet is the visitor. The earlier row bought the home team. Below zero is the visitor's own goal differential, and the bet is the home team. The earlier row bought the visitor. Three wins are the home club's previous three games, not two. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the visitor at the 15-minute Kalshi ask when both teams lost their previous game this season. | 187 / 1.12 | 89-98 | -5.3% | -18.6% to +8.1% | +0.0c | 76 / 1.10 | 36-40 | -8.8% | -29.9% to +10.5% | +0.1c | 310 |  |
| Buy the home team at the 15-minute Kalshi ask when both teams won their previous game this season. | 197 / 1.18 | 106-91 | -1.8% | -13.5% to +9.5% | -0.1c | 91 / 1.32 | 42-49 | -19.5% | -34.4% to -3.8% | +0.0c | 258 |  |
| Buy the visitor at the 15-minute Kalshi ask when the home team's goal differential from games already played this season is above zero. | 339 / 2.03 | 151-188 | -5.7% | -15.7% to +4.0% | +0.0c | 148 / 2.14 | 70-78 | -5.0% | -19.1% to +8.8% | -0.0c | 355 |  |
| Buy the home team at the 15-minute Kalshi ask when the visitor's goal differential from games already played this season is below zero. | 436 / 2.61 | 241-195 | -5.9% | -12.9% to +1.4% | -0.0c | 171 / 2.48 | 102-69 | -3.4% | -14.2% to +7.1% | -0.1c | 222 |  |
| Buy the home team at the 15-minute Kalshi ask when the home team won its previous three games this season. | 117 / 0.70 | 62-55 | -7.9% | -21.3% to +7.1% | -0.1c | 43 / 0.62 | 20-23 | -21.8% | -44.5% to -0.7% | +0.3c | 235 |  |

## What to freeze after round 30

No round-30 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 31

Appended on 13 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. A previous game is one already played this season. Tonight's score is not in it. A season opener has no previous game. Three wins are the home club's previous three games, and the bet is the visitor. The earlier row bought the home team. Three losses are the home club's previous three games, not two. Two or more goals is the home club's previous winning margin, not any win. One goal is that same previous game won by a single goal. It is not the two-goal win. Two or more goals for the visitor is the visitor's own previous winning margin, not the home club's. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the visitor at the 15-minute Kalshi ask when the home team won its previous three games this season. | 87 / 0.52 | 39-48 | -9.0% | -29.3% to +10.4% | +0.1c | 33 / 0.48 | 18-15 | +14.7% | -14.9% to +47.2% | -0.5c | 326 |  |
| Buy the home team at the 15-minute Kalshi ask when the home team lost its previous three games this season. | 103 / 0.62 | 54-49 | -4.0% | -20.1% to +12.7% | +0.0c | 31 / 0.45 | 15-16 | -12.1% | -40.7% to +15.3% | +0.0c | 266 |  |
| Buy the home team at the 15-minute Kalshi ask when the home team won its previous game this season by two or more goals. | 236 / 1.41 | 119-117 | -12.3% | -22.0% to -2.0% | +0.0c | 103 / 1.49 | 54-49 | -14.3% | -28.4% to -0.3% | +0.1c | 235 |  |
| Buy the home team at the 15-minute Kalshi ask when the home team won its previous game this season by one goal. | 196 / 1.17 | 115-81 | +6.2% | -5.3% to +17.1% | -0.2c | 80 / 1.16 | 36-44 | -21.0% | -39.2% to -4.1% | -0.1c | 246 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor won its previous game this season by two or more goals. | 245 / 1.47 | 133-112 | +5.5% | -6.4% to +16.1% | -0.0c | 113 / 1.64 | 59-54 | -5.9% | -21.2% to +7.5% | -0.1c | 297 |  |

## What to freeze after round 31

Nominated on 2025/26 and then dropped, because 2026/27 was negative: Buy the home team at the 15-minute Kalshi ask when the home team won its previous game this season by one goal.; Buy the visitor at the 15-minute Kalshi ask when the visitor won its previous game this season by two or more goals.

No round-31 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 32

Appended on 13 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. A previous game is one already played this season. Tonight's score is not in it. A season opener has no previous game. One goal here is the visitor's previous winning margin. The earlier one-goal row bought the home team. Three losses here are the visitor's previous three games. The earlier three-loss row bought the home team. Three wins here are the visitor's own previous three games. The earlier three-win rows used the home club's streak. Two or more goals here is a home loss. The earlier two-goal home row was a win. Two or more goals for the visitor here is a loss. The earlier visitor two-goal row was a win. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the visitor at the 15-minute Kalshi ask when the visitor won its previous game this season by one goal. | 156 / 0.93 | 72-84 | -11.2% | -25.1% to +1.3% | +0.0c | 82 / 1.19 | 42-40 | -1.2% | -20.1% to +17.9% | +0.1c | 295 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor lost its previous three games this season. | 95 / 0.57 | 44-51 | -1.6% | -22.1% to +18.4% | -0.1c | 33 / 0.48 | 15-18 | -9.8% | -39.6% to +20.5% | +0.1c | 372 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor won its previous three games this season. | 131 / 0.78 | 67-64 | -2.7% | -17.9% to +12.1% | +0.0c | 50 / 0.72 | 30-20 | +11.5% | -12.4% to +35.6% | +0.1c | 287 |  |
| Buy the home team at the 15-minute Kalshi ask when the home team lost its previous game this season by two or more goals. | 202 / 1.21 | 106-96 | -3.4% | -15.1% to +7.8% | -0.0c | 93 / 1.35 | 54-39 | +4.4% | -12.1% to +21.7% | -0.1c | 267 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor lost its previous game this season by two or more goals. | 227 / 1.36 | 106-121 | -4.8% | -16.4% to +7.5% | +0.0c | 80 / 1.16 | 37-43 | -5.5% | -24.1% to +12.9% | +0.1c | 331 |  |

## What to freeze after round 32

No round-32 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 33

Appended on 13 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. A previous game is one already played this season. Tonight's score is not in it. A season opener has no previous game. More days off is a comparison of the two clubs since each one's own previous game. An exact two-day rest and a rest of at least three days were each one club alone. The visitor bet when the home club has had more days off is the other side of the home bet on that same comparison. The visitor bet when the visitor has had more days off is the other comparison. One goal here is a loss. The earlier one-goal rows were wins. A loss by two or more goals was a different row. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the home team at the 15-minute Kalshi ask when the home team has had more days off since its previous game this season than the visitor has. | 227 / 1.36 | 128-99 | -3.6% | -13.2% to +5.6% | -0.1c | 125 / 1.81 | 66-59 | -10.5% | -24.3% to +2.6% | -0.1c | 222 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor has had more days off since its previous game this season than the home team has. | 140 / 0.84 | 65-75 | -10.7% | -25.3% to +4.3% | +0.0c | 63 / 0.91 | 33-30 | -1.8% | -22.1% to +17.6% | -0.3c | 298 |  |
| Buy the visitor at the 15-minute Kalshi ask when the home team has had more days off since its previous game this season than the visitor has. | 214 / 1.28 | 95-119 | -9.6% | -22.8% to +2.6% | +0.0c | 118 / 1.71 | 57-61 | -5.0% | -20.9% to +11.0% | +0.1c | 328 |  |
| Buy the home team at the 15-minute Kalshi ask when the home team lost its previous game this season by one goal. | 187 / 1.12 | 93-94 | -13.0% | -24.0% to -2.0% | +0.0c | 71 / 1.03 | 38-33 | -8.6% | -25.9% to +8.6% | +0.1c | 238 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor lost its previous game this season by one goal. | 159 / 0.95 | 75-84 | -6.2% | -20.6% to +8.6% | +0.0c | 63 / 0.91 | 32-31 | -6.1% | -26.4% to +15.5% | +0.1c | 312 |  |

## What to freeze after round 33

No round-33 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 34

Appended on 13 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. A previous game is one already played this season. Tonight's score is not in it. A season opener has no previous game. The same number of days off, at least two, is both clubs together. A larger rest on one side was a different rule. One club's exact two days, with the other club free, was a different rule. The visitor bet on that equal rest is the other side. The home bet when the visitor has had more days off is the other side of the earlier visitor bet on that comparison. Four goals is how many the club scored in its previous game. It is not a winning margin. A four-goal loss counts. The visitor's four goals are the visitor's own previous game, not the home club's. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the home team at the 15-minute Kalshi ask when both clubs have had the same number of days off since their previous game this season, and that number is at least two. | 400 / 2.40 | 197-203 | -12.2% | -19.6% to -3.9% | -0.0c | 163 / 2.36 | 84-79 | -12.3% | -24.4% to -0.3% | -0.0c | 250 |  |
| Buy the visitor at the 15-minute Kalshi ask when both clubs have had the same number of days off since their previous game this season, and that number is at least two. | 396 / 2.37 | 214-182 | +6.2% | -2.3% to +14.9% | +0.0c | 155 / 2.25 | 82-73 | +1.0% | -12.6% to +14.3% | +0.1c | 304 | proven |
| Buy the home team at the 15-minute Kalshi ask when the visitor has had more days off since its previous game this season than the home team has. | 156 / 0.93 | 85-71 | +2.3% | -10.0% to +15.2% | -0.0c | 53 / 0.77 | 27-26 | -5.6% | -28.1% to +16.8% | +0.2c | 270 |  |
| Buy the home team at the 15-minute Kalshi ask when the home team scored at least four goals in its previous game this season. | 340 / 2.04 | 179-161 | -8.4% | -17.1% to -0.6% | -0.0c | 144 / 2.09 | 78-66 | -9.6% | -21.2% to +2.8% | +0.0c | 234 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor scored at least four goals in its previous game this season. | 326 / 1.95 | 161-165 | -6.6% | -15.7% to +3.4% | -0.0c | 145 / 2.10 | 71-74 | -10.6% | -23.7% to +2.4% | +0.0c | 281 |  |

## What to freeze after round 34

Nominated on 2025/26 and then dropped, because 2026/27 was negative: Buy the home team at the 15-minute Kalshi ask when the visitor has had more days off since its previous game this season than the home team has.

The clock was 15:52 UTC on 13 December 2026, inside 08:00 to 20:00 UTC, and no NHL game was in progress, so a pass here is frozen as a live paper row.

1 round-34 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.

proven. 2025/26 return +6.2% on 396 bets. 2026/27 return +1.0% on 155 bets. It would not have cleared the old bar.

Buy the visitor at the 15-minute Kalshi ask when both clubs have had the same number of days off since their previous game this season, and that number is at least two.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

## Round 35

Appended on 13 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. A previous game is one already played this season. Tonight's score is not in it. A season opener has no previous game. Four goals scored by the home club, and the bet is the visitor. The earlier row bought the home team. Four goals scored by the visitor, and the bet is the home team. The earlier row bought the visitor. Four goals allowed is how many the other club scored. It is not how many this club scored. The visitor's own goals allowed, and the bet is the visitor. The home club's goals allowed, and the bet is the visitor. The home bet on that same count is a different row. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the visitor at the 15-minute Kalshi ask when the home team scored at least four goals in its previous game this season. | 308 / 1.84 | 152-156 | -2.3% | -12.5% to +7.8% | +0.0c | 125 / 1.81 | 62-63 | -4.7% | -20.7% to +11.0% | -0.0c | 319 |  |
| Buy the home team at the 15-minute Kalshi ask when the visitor scored at least four goals in its previous game this season. | 317 / 1.90 | 167-150 | -5.3% | -14.4% to +4.6% | -0.1c | 141 / 2.04 | 74-67 | -6.5% | -19.3% to +6.6% | +0.1c | 253 |  |
| Buy the home team at the 15-minute Kalshi ask when the home team allowed at least four goals in its previous game this season. | 303 / 1.81 | 161-142 | -5.2% | -14.0% to +3.6% | -0.0c | 123 / 1.78 | 66-57 | -3.5% | -17.7% to +9.1% | -0.1c | 250 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor allowed at least four goals in its previous game this season. | 313 / 1.87 | 149-164 | -5.3% | -16.2% to +4.4% | +0.0c | 122 / 1.77 | 60-62 | -5.4% | -21.0% to +8.8% | +0.0c | 318 |  |
| Buy the visitor at the 15-minute Kalshi ask when the home team allowed at least four goals in its previous game this season. | 320 / 1.92 | 153-167 | -7.8% | -16.9% to +2.5% | -0.0c | 133 / 1.93 | 65-68 | -9.2% | -23.5% to +5.1% | +0.1c | 290 |  |

## What to freeze after round 35

No round-35 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 36

Appended on 13 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. A previous game is one already played this season. Tonight's score is not in it. A season opener has no previous game. Combined goals are the two scores in that previous game added together. Seven is not four goals by one club. A four-goal game can still fall short of seven. At most four combined is the low game. It is not four goals by one club. The visitor bet on a home club's seven-goal game is the other side of the home bet. The visitor's own previous total is a different game from the home club's. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the home team at the 15-minute Kalshi ask when the home team's previous game this season had at least seven combined goals. | 388 / 2.32 | 207-181 | -5.3% | -13.2% to +2.2% | -0.1c | 150 / 2.17 | 84-66 | -3.1% | -15.3% to +8.9% | -0.1c | 244 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor's previous game this season had at least seven combined goals. | 355 / 2.13 | 166-189 | -9.9% | -18.6% to -0.0% | +0.0c | 164 / 2.38 | 79-85 | -10.9% | -24.0% to +2.4% | +0.1c | 292 |  |
| Buy the home team at the 15-minute Kalshi ask when the home team's previous game this season had at most four combined goals. | 141 / 0.84 | 73-68 | -7.3% | -19.7% to +5.5% | -0.1c | 72 / 1.04 | 38-34 | -8.5% | -28.0% to +9.7% | -0.0c | 250 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor's previous game this season had at most four combined goals. | 142 / 0.85 | 69-73 | -1.3% | -15.8% to +13.5% | +0.1c | 63 / 0.91 | 33-30 | +0.0% | -21.4% to +19.6% | +0.1c | 329 |  |
| Buy the visitor at the 15-minute Kalshi ask when the home team's previous game this season had at least seven combined goals. | 385 / 2.31 | 184-201 | -6.2% | -15.5% to +2.7% | -0.0c | 145 / 2.10 | 68-77 | -12.0% | -26.1% to +2.5% | +0.1c | 311 |  |

## What to freeze after round 36

No round-36 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 37

Appended on 13 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. A previous game is one already played this season. Tonight's score is not in it. A season opener has no previous game. Five or six combined goals is the middle. At most four and at least seven were different rows. The visitor bet on the home club's five-or-six game is the other side of the home bet. The visitor bet on a home club's game of four or fewer is the other side of the earlier home bet. The home bet on the visitor's seven-goal game is the other side of the earlier visitor bet. The visitor's own five-or-six game is a different previous game from the home club's. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the home team at the 15-minute Kalshi ask when the home team's previous game this season had five or six combined goals. | 292 / 1.75 | 153-139 | -5.9% | -15.4% to +3.6% | +0.0c | 125 / 1.81 | 60-65 | -18.3% | -32.5% to -4.6% | +0.1c | 251 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor's previous game this season had five or six combined goals. | 290 / 1.74 | 151-139 | +4.3% | -5.9% to +14.6% | -0.0c | 111 / 1.61 | 58-53 | +1.8% | -14.1% to +18.8% | -0.0c | 320 | proven |
| Buy the visitor at the 15-minute Kalshi ask when the home team's previous game this season had five or six combined goals. | 256 / 1.53 | 122-134 | -6.3% | -16.6% to +4.9% | +0.0c | 117 / 1.70 | 66-51 | +7.1% | -9.3% to +21.9% | -0.1c | 300 |  |
| Buy the visitor at the 15-minute Kalshi ask when the home team's previous game this season had at most four combined goals. | 143 / 0.86 | 77-66 | +8.9% | -6.0% to +23.3% | +0.0c | 75 / 1.09 | 36-39 | -6.2% | -26.6% to +13.3% | +0.1c | 324 |  |
| Buy the home team at the 15-minute Kalshi ask when the visitor's previous game this season had at least seven combined goals. | 365 / 2.19 | 205-160 | -1.0% | -8.8% to +6.7% | -0.0c | 165 / 2.39 | 91-74 | -5.3% | -17.7% to +7.0% | +0.0c | 240 |  |

## What to freeze after round 37

Nominated on 2025/26 and then dropped, because 2026/27 was negative: Buy the visitor at the 15-minute Kalshi ask when the home team's previous game this season had at most four combined goals.

The clock was 21:52 UTC on 13 December 2026, outside 08:00 to 20:00, so a pass here waited overnight.

Frozen on 14 December 2026 at 10:36 UTC, inside 08:00 to 20:00, with no NHL game in progress. It is a live paper row from that date. Dates before 14 December 2026 are not part of the live tally.

1 round-37 rule(s) cleared the looser bar. They are paper rows, not a claim the backtest was proven.

proven. 2025/26 return +4.3% on 290 bets. 2026/27 return +1.8% on 111 bets. It would not have cleared the old bar.

Buy the visitor at the 15-minute Kalshi ask when the visitor's previous game this season had five or six combined goals.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

## Round 38

Appended on 14 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. A previous game is one already played this season. Tonight's score is not in it. A season opener has no previous game. Two or more goals is not a one-goal game. A one-goal game is not a two-goal game. A win is not a loss. The visitor bet when the home club won by two or more is the other side of the earlier home bet on that same win. The visitor bet when the home club won by one is the other side of the earlier home bet on that one-goal win. The home bet when the visitor won by two or more is the other side of the earlier visitor bet on that win. The visitor bet when the home club lost by two or more is the other side of the earlier home bet on that loss. The visitor bet when the home club lost by one is the other side of the earlier home bet on that one-goal loss. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the visitor at the 15-minute Kalshi ask when the home team won its previous game this season by two or more goals. | 226 / 1.35 | 109-117 | -1.9% | -14.1% to +10.1% | +0.1c | 87 / 1.26 | 41-46 | -5.3% | -25.2% to +15.6% | -0.1c | 338 |  |
| Buy the visitor at the 15-minute Kalshi ask when the home team won its previous game this season by one goal. | 164 / 0.98 | 72-92 | -13.6% | -26.9% to +0.8% | +0.0c | 68 / 0.99 | 38-30 | +5.2% | -15.4% to +25.5% | +0.1c | 301 |  |
| Buy the home team at the 15-minute Kalshi ask when the visitor won its previous game this season by two or more goals. | 227 / 1.36 | 109-118 | -12.4% | -23.1% to -1.6% | -0.1c | 108 / 1.57 | 52-56 | -13.0% | -28.9% to +2.9% | +0.1c | 261 |  |
| Buy the visitor at the 15-minute Kalshi ask when the home team lost its previous game this season by two or more goals. | 216 / 1.29 | 105-111 | -7.1% | -18.2% to +4.7% | -0.0c | 104 / 1.51 | 53-51 | -7.4% | -23.5% to +8.3% | +0.1c | 287 |  |
| Buy the visitor at the 15-minute Kalshi ask when the home team lost its previous game this season by one goal. | 178 / 1.07 | 97-81 | +8.2% | -5.8% to +20.8% | -0.0c | 78 / 1.13 | 38-40 | -6.4% | -25.7% to +12.2% | +0.1c | 309 |  |

## What to freeze after round 38

Nominated on 2025/26 and then dropped, because 2026/27 was negative: Buy the visitor at the 15-minute Kalshi ask when the home team lost its previous game this season by one goal.

No round-38 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 39

Appended on 14 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. Each one is a moment in tonight's game. A previous game's score, margin, rest, and weekday are not in it. The first goal is the first regulation goal. Overtime is left out. The team that scored and the team that was scored on are the two sides of that goal. A tying goal is a later regulation goal that levels the score. The opening goal is not a tie. A second regulation goal whose clock falls before the detection delay has elapsed is not a bet. The power-play row buys the team that just gained the extra skater. It has no model gap and no band around the pre-whistle trade. A goal in the previous two minutes is skipped, the same way the other whistle rows are skipped. The earlier power-play row required the rates to add at least 4 cents and the ask to sit within 2 cents of the pre-whistle trade. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| At the first goal of the game, plus the detection delay, buy the team that scored. The goal is a regulation goal. | 498 / 2.98 | 329-169 | -2.3% | -8.0% to +3.6% | +1.9c | 242 / 3.51 | 163-79 | -3.3% | -10.7% to +4.7% | +0.0c | 150 |  |
| At the first goal of the game, plus the detection delay, buy the team that was scored on. The goal is a regulation goal. | 434 / 2.60 | 151-283 | -11.6% | -22.5% to -0.6% | -2.3c | 250 / 3.62 | 81-169 | -12.0% | -26.5% to +2.9% | -0.2c | 509 |  |
| When a regulation goal ties the score, plus the detection delay, buy the home team. The opening goal is not a tie. | 383 / 2.29 | 212-171 | +0.6% | -7.4% to +9.2% | +0.8c | 197 / 2.86 | 102-95 | -5.9% | -16.0% to +4.9% | -0.7c | 252 |  |
| When a regulation goal ties the score, plus the detection delay, buy the visitor. The opening goal is not a tie. | 400 / 2.40 | 196-204 | -1.4% | -10.8% to +8.2% | +0.5c | 203 / 2.94 | 102-101 | +1.9% | -11.7% to +15.7% | +0.7c | 319 |  |
| When a power play starts, plus the detection delay, buy the team on the power play. There is no model gap and no band around the pre-whistle trade. Skip it when a goal was scored in the previous two minutes. | 1157 / 6.93 | 585-572 | -4.8% | -10.7% to +0.9% | +0.3c | 451 / 6.54 | 235-216 | -1.7% | -11.4% to +7.4% | -0.4c | 407 |  |

## What to freeze after round 39

Nominated on 2025/26 and then dropped, because 2026/27 was negative: When a regulation goal ties the score, plus the detection delay, buy the home team. The opening goal is not a tie.

No round-39 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 40

Appended on 14 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. The slate is the number of regular-season games on that date. Tonight's score is not in it. A busy night has at least eight games. A quiet night has seven or fewer. The national row buys the home team when the schedule lists a United States national broadcast. A local broadcast is not that row. A previous game's score, margin, rest, and weekday are not in these rules. A goal and a power play are not in them. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the home team at the 15-minute Kalshi ask when at least eight regular-season games are scheduled that day. | 552 / 3.31 | 287-265 | -8.3% | -15.0% to -1.7% | -0.1c | 237 / 3.43 | 129-108 | -7.2% | -17.0% to +2.4% | +0.1c | 241 |  |
| Buy the visitor at the 15-minute Kalshi ask when at least eight regular-season games are scheduled that day. | 533 / 3.19 | 265-268 | -2.5% | -10.2% to +4.5% | +0.0c | 228 / 3.30 | 113-115 | -6.5% | -18.5% to +5.2% | -0.0c | 305 |  |
| Buy the home team at the 15-minute Kalshi ask when at most seven regular-season games are scheduled that day. | 277 / 1.66 | 149-128 | -2.0% | -12.3% to +7.5% | +0.0c | 123 / 1.78 | 59-64 | -16.1% | -30.3% to -2.4% | -0.1c | 259 |  |
| Buy the visitor at the 15-minute Kalshi ask when at most seven regular-season games are scheduled that day. | 261 / 1.56 | 124-137 | -4.7% | -15.3% to +6.6% | -0.0c | 123 / 1.78 | 65-58 | +4.4% | -13.5% to +20.4% | +0.1c | 321 |  |
| Buy the home team at the 15-minute Kalshi ask when a United States national broadcast is listed for the game. | 196 / 1.17 | 100-96 | -7.3% | -18.8% to +4.3% | +0.0c | 80 / 1.16 | 40-40 | -18.4% | -34.2% to -2.1% | +0.1c | 256 |  |

## What to freeze after round 40

No round-40 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 41

Appended on 14 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. A meeting count is how many regular-season games these two clubs have already played this season. The winner of an earlier meeting is not in it. Tonight's score is not in it. A first meeting has a count of zero. A later meeting has a count of at least one. The earlier meeting rows bought the club that won or lost that game. These rows do not. A Canadian rink is the home building of Montreal, Toronto, Ottawa, Winnipeg, Calgary, Edmonton, or Vancouver. Utah is not in that list. The slate size and a national broadcast are not in these rules. A previous game's score, margin, rest, and weekday are not in them. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the home team at the 15-minute Kalshi ask when these clubs have not played a regular-season game against each other yet this season. | 288 / 1.72 | 158-130 | -3.4% | -12.2% to +5.8% | -0.1c | 250 / 3.62 | 131-119 | -9.2% | -19.4% to +0.4% | +0.0c | 238 |  |
| Buy the visitor at the 15-minute Kalshi ask when these clubs have not played a regular-season game against each other yet this season. | 254 / 1.52 | 120-134 | -7.8% | -18.6% to +2.6% | +0.0c | 260 / 3.77 | 127-133 | -7.6% | -18.4% to +2.5% | +0.0c | 303 |  |
| Buy the home team at the 15-minute Kalshi ask when these clubs have already played a regular-season game against each other this season. | 541 / 3.24 | 278-263 | -7.7% | -14.0% to -1.0% | -0.0c | 110 / 1.59 | 57-53 | -12.6% | -25.9% to +3.3% | -0.0c | 252 |  |
| Buy the visitor at the 15-minute Kalshi ask when these clubs have already played a regular-season game against each other this season. | 540 / 3.23 | 269-271 | -1.1% | -8.9% to +6.8% | +0.0c | 91 / 1.32 | 51-40 | +11.4% | -7.1% to +29.1% | +0.1c | 313 |  |
| Buy the home team at the 15-minute Kalshi ask when the game is in a Canadian rink. | 132 / 0.79 | 63-69 | -17.5% | -31.0% to -4.4% | -0.1c | 68 / 0.99 | 29-39 | -17.4% | -38.3% to +3.6% | -0.1c | 232 |  |

## What to freeze after round 41

No round-41 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 42

Appended on 14 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. The distance is the hours between the two clubs' own home rinks. It is not the rink where the visitor played its previous game. There is no stale-price gate, and the visitor does not have to have played yesterday. A long trip is at least two hours. A short trip is under two hours. The earlier travel rows required that previous game and a price that had barely moved. These rows do not. An original-six visitor is Boston, Chicago, Detroit, Montreal, the Rangers, or Toronto. The Islanders are not in that list. A meeting count and a Canadian rink are not in these rules. A previous game's score, margin, rest, and weekday are not in them. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the home team at the 15-minute Kalshi ask when the visitor's home rink is at least two hours from tonight's rink. | 279 / 1.67 | 149-130 | -5.9% | -15.4% to +3.4% | -0.1c | 118 / 1.71 | 57-61 | -16.1% | -30.8% to -2.0% | -0.0c | 241 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor's home rink is at least two hours from tonight's rink. | 254 / 1.52 | 125-129 | -3.5% | -14.0% to +7.4% | +0.0c | 124 / 1.80 | 68-56 | +4.1% | -11.2% to +18.3% | +0.0c | 306 |  |
| Buy the home team at the 15-minute Kalshi ask when the visitor's home rink is under two hours from tonight's rink. | 550 / 3.29 | 287-263 | -6.4% | -12.8% to +0.9% | -0.0c | 242 / 3.51 | 131-111 | -7.3% | -17.1% to +2.4% | +0.0c | 250 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor's home rink is under two hours from tonight's rink. | 540 / 3.23 | 264-276 | -3.1% | -10.5% to +4.6% | +0.0c | 227 / 3.29 | 110-117 | -6.4% | -17.7% to +5.6% | +0.1c | 312 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor is Boston, Chicago, Detroit, Montreal, the Rangers, or Toronto. | 143 / 0.86 | 64-79 | -3.8% | -19.1% to +11.5% | +0.1c | 56 / 0.81 | 24-32 | -12.3% | -37.9% to +12.7% | +0.1c | 360 |  |

## What to freeze after round 42

No round-42 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 43

Appended on 14 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. The next game is the club's next regular-season game on the schedule. Tonight's score is not in it. The rink of the previous game is not in it. The earlier rows used where the club played last. These rows use where it is scheduled to play next. A season finale has no next game and is not a bet. One pair buys a side when the home team's next game is also at home. The other pair buys a side when that next game is on the road. The fifth row buys the visitor when the visitor's next game is at home. The hours between the two home rinks are not in these rules. An original-six club is not in them. A previous game's score, margin, rest, and weekday are not in them. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the home team at the 15-minute Kalshi ask when the home team's next regular-season game is also at home. | 488 / 2.92 | 267-221 | -2.8% | -9.9% to +4.3% | -0.0c | 197 / 2.86 | 99-98 | -12.1% | -23.3% to -0.8% | -0.1c | 244 |  |
| Buy the visitor at the 15-minute Kalshi ask when the home team's next regular-season game is also at home. | 466 / 2.79 | 217-249 | -8.7% | -16.5% to -0.9% | +0.0c | 195 / 2.83 | 105-90 | +3.4% | -8.6% to +14.9% | +0.2c | 303 |  |
| Buy the home team at the 15-minute Kalshi ask when the home team's next regular-season game is on the road. | 329 / 1.97 | 162-167 | -12.1% | -20.5% to -3.2% | -0.1c | 152 / 2.20 | 82-70 | -8.7% | -20.8% to +4.0% | +0.1c | 247 |  |
| Buy the visitor at the 15-minute Kalshi ask when the home team's next regular-season game is on the road. | 315 / 1.89 | 166-149 | +5.1% | -5.5% to +14.8% | +0.0c | 144 / 2.09 | 69-75 | -7.5% | -22.1% to +6.2% | -0.1c | 317 |  |
| Buy the visitor at the 15-minute Kalshi ask when the visitor's next regular-season game is at home. | 308 / 1.84 | 151-157 | -2.5% | -12.6% to +7.0% | +0.0c | 136 / 1.97 | 65-71 | -7.4% | -23.4% to +7.0% | +0.0c | 311 |  |

## What to freeze after round 43

Nominated on 2025/26 and then dropped, because 2026/27 was negative: Buy the visitor at the 15-minute Kalshi ask when the home team's next regular-season game is on the road.

No round-43 rule cleared the looser bar. Nothing further should be frozen from this round.

## Round 44

Appended on 14 December 2026. These five rules were fixed before this 2026/27 column was used. None of them is a rule already in the tables above. The total price is the over's ask at the same 15-minute mark. The bet is the moneyline, not the total. The earlier over and under rows bought the total. These rows do not. A game with no fresh total quote is not in the four price rows. Fifty cents is the coarse cut. At 50 cents or higher, the over is the favored side. Under 50 cents, it is not. One club in Canada means Montreal, Toronto, Ottawa, Winnipeg, Calgary, Edmonton, or Vancouver, and the other club is not one of those. The Canadian-rink row was the building. This row is the two clubs' home countries. Utah is not a Canadian club. The next game on the schedule is not in these rules. A previous game's score, margin, rest, and weekday are not in them. The fill, the fee, the delay draw, and the as-of prices are unchanged. A rule passes the looser bar when 2025/26 has at least 20 bets and a positive return after fees, and 2026/27 was scored and that return is positive or zero. A pass is labeled proven when 2025/26 has at least 30 bets, 2026/27 has at least 20, and both returns are positive. Any other pass is labeled watching. A rule that would also have cleared the old bar is marked old. The earlier tables were not rescored.

Prices have to be between 5 and 95 cents. The ask cannot sit more than 6 cents above the last trade. A pregame quote older than 15 minutes is skipped, and an in-game quote older than 3 minutes (5 minutes on a total) is skipped. The fee is the published taker fee. One filled bet a game, the earliest one. In-game decisions wait for a draw from the 297 goal-detection delays on the ice-paper log, whose median is 51 seconds. A print at or before that second does not count. On Kalshi a yes buy is the print whose taker is long yes (the book side is labeled bid). That print counts only when its price is within a cent of the ask and not above it.

| Rule | IS bets/night | IS record | IS ROI | IS 90% | IS CLV | OOS bets/night | OOS record | OOS ROI | OOS 90% | OOS CLV | Bets for +10% | Label |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Buy the home team at the 15-minute Kalshi ask when the listed total's over is priced at 50 cents or higher. | 113 / 0.68 | 60-53 | -5.6% | -20.4% to +10.3% | +0.0c | 82 / 1.19 | 39-43 | -17.7% | -33.5% to -1.0% | +0.0c | 247 |  |
| Buy the visitor at the 15-minute Kalshi ask when the listed total's over is priced at 50 cents or higher. | 108 / 0.65 | 55-53 | +3.6% | -14.0% to +20.8% | -0.0c | 78 / 1.13 | 38-40 | -2.9% | -22.9% to +18.7% | -0.0c | 355 |  |
| Buy the home team at the 15-minute Kalshi ask when the listed total's over is priced under 50 cents. | 228 / 1.37 | 113-115 | -11.8% | -21.4% to -1.2% | -0.1c | 111 / 1.61 | 58-53 | -10.2% | -25.2% to +4.5% | -0.0c | 249 |  |
| Buy the visitor at the 15-minute Kalshi ask when the listed total's over is priced under 50 cents. | 217 / 1.30 | 114-103 | +2.2% | -9.1% to +13.1% | +0.0c | 113 / 1.64 | 58-55 | -4.7% | -20.4% to +11.2% | +0.0c | 296 |  |
| Buy the home team at the 15-minute Kalshi ask when one club is based in Canada and the other is not. | 258 / 1.54 | 141-117 | -3.9% | -13.7% to +6.3% | -0.0c | 134 / 1.94 | 67-67 | -11.7% | -25.4% to +1.9% | -0.1c | 237 |  |

## What to freeze after round 44

Nominated on 2025/26 and then dropped, because 2026/27 was negative: Buy the visitor at the 15-minute Kalshi ask when the listed total's over is priced at 50 cents or higher.; Buy the visitor at the 15-minute Kalshi ask when the listed total's over is priced under 50 cents.

No round-44 rule cleared the looser bar. Nothing further should be frozen from this round.
