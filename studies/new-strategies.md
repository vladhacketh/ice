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

A parallel honest-replay harness was not on this branch, so the delay, the fill, the fee, and the as-of prices are applied in `backtest/new_strategies.py`.
