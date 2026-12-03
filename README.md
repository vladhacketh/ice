# ice

If the GitHub cron is silent, start the goal watcher with an empty commit pushed to `watch-kick`, and the puck-line log with an empty commit pushed to `fade-kick`.

## Two more paper strategies

Frozen on 3 December 2026, before that night's first game. These rows are paper only. They do not change the goal alert, the puck-line fade, the schedule, or the kick branches. Nothing is sent and no order is placed.

Both use the live win model: the last home price before the opening faceoff, then the score, the clock, and the manpower. The manpower code is read as away goalie, away skaters, home skaters, home goalie. We act 45 seconds after the event's ESPN wall clock. A fill has to be a real trade after that second. The price has to be between 5 and 95 cents, and at least $50 has to trade at or below our price. One bet per game per strategy, the earliest moment that fills. Polymarket is the bet. Kalshi is written beside it and does not change the bet. The fee is the one that market publishes. A resting bid pays nothing when the market charges takers only. Taking the ask pays the taker fee.

The goal alert is still its own rule: 30 seconds after we detect the goal, the first ask, and only a fill is logged. These two also log a no-fill and the reason.

### Resting bid

A regulation goal we see arrive while watching. If another regulation goal lands within 2 minutes, this goal is not an order. The bid is the model minus 8 cents. We post a side only when the last trade of that token in the previous 3 minutes is more than 8 cents under the model. If both sides qualify, we post the wider gap. The bid lasts 60 seconds and dies at the horn. It fills when later trades, buys or sells, print at or below the bid and add up to $50. Our price on a fill is the average paid on the first $50.

### Price jump

A Polymarket home-token trade at least 10 cents away from the previous home trade, when that previous trade is between 30 and 90 seconds older. It has to land during regulation. A regulation goal within 2 minutes before or after the jump means no bet. We act 45 seconds later. The model is the score, the clock, and the manpower on the last play at or before the jump. If that play is more than 3 minutes old, we skip the jump. Then we take the first ask that is more than 8 cents under the model, and only when $50 traded at or below that ask in the next 60 seconds.

Each row is in `paper/alerts.json` on the `ice-paper` branch, in the `edges` list, with `strategy` set to `resting bid` or `price jump`. The row has the event time, the time we would have acted, the fill time, our price, the fair price, whether it filled, and the reason. `bet` is true only on the one fill that counts for that game. The goal alert's own rows and its summary are unchanged.

## Period winner and period total

Frozen on 3 December 2026, before that night's first game. These rows are paper only. They do not change the goal alert, the resting bid, the price jump, the puck-line fade, the schedule, or the kick branches. Nothing is sent and no order is placed.

Both are Kalshi. After a regulation goal this watcher sees arrive, the bid is the Poisson price minus 8 cents, left up for 60 seconds. The Poisson rates come from the usual-goalie walk-forward win probability, split with the 2024/25 regulation goal rates (7,707 goals in 1,312 games, and 2,274, 2,623, and 2,810 by period). After the goal, the rate shrinks with the minutes left in that period, and the goals already scored in the period are included. That win probability is the morning state through 2 December 2026, in `backtest/period_prior.json`. When a game goes final, that one game is folded in, so the next night is not still sitting on 2 December. The December shot model stays frozen. This is not the live moneyline model.

We act when we see the goal. A trade stamped earlier does not count. The bid fills when later trades, buys or sells, print at or below it and add up to $50. Our price on a fill is the average paid on the first $50. The price has to be between 5 and 95 cents. Home, away, and tie are all posted, yes and no, at each side's own model minus 8 cents. The period total posts the over 1.5 and the under the same way. If two of those fill, the earlier print is the one we take. One bet per game per strategy, the earliest fill. A goal that does not fill is still logged, with the reason.

A period total is not a bet once that period already has 2 goals. The over is already won. A period winner is not a bet with under a minute left, because the period would end while the bid was still up. A winner can still change until the clock hits zero, so a lead with time left is not treated as decided. If another regulation goal lands within 60 seconds, this goal is not an order.

The fee is the Kalshi maker fee on these series. They charge takers only, so a resting bid pays nothing. If a series starts charging makers, the published fee is used. Profit is on $1 at the filled price. The $50 is the size we required. The bet is graded on that period's goals, not on who won the game.

Each row is in the same `edges` list, with `strategy` set to `period winner` or `period total`. `bet` is true only on the one fill that counts for that game.
