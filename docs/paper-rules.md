# ice

If the GitHub cron is silent, start the goal watcher with an empty commit pushed to `watch-kick`. When that window finishes, it pushes `fade-kick`, which settles finished puck-line tickets. If that push does not happen, settle them in the morning with an empty commit on `fade-kick`:

```bash
git fetch origin
git checkout -B fade-kick origin/fade-kick
git commit --allow-empty -m "Kick the puck-line log."
git push origin fade-kick
```

## Two more paper strategies

Frozen on 3 December 2026, before that night's first game. These rows are paper only. They do not change the goal alert, the puck-line fade, the schedule, or the kick branches. Nothing is sent and no order is placed.

Both use the live win model: the last home price before the opening faceoff, then the score, the clock, and the manpower. The manpower code is read as away goalie, away skaters, home skaters, home goalie. We act 45 seconds after the event's ESPN wall clock. A fill has to be a real trade after that second. The price has to be between 5 and 95 cents, and at least $50 has to trade at or below our price. One bet per game per strategy, the earliest moment that fills. Polymarket is the bet. Kalshi is written beside it and does not change the bet. The fee is the one that market publishes. A resting bid pays nothing when the market charges takers only. Taking the ask pays the taker fee.

The goal alert is still its own rule: 30 seconds after we detect the goal, the first ask, and only a fill is logged. These two also log a no-fill and the reason.

### Resting bid

A regulation goal we see arrive while watching. If another regulation goal lands within 2 minutes, this goal is not an order. The bid is the model minus 8 cents. We post a side only when the last trade of that token in the previous 3 minutes is more than 8 cents under the model. If both sides qualify, we post the wider gap. The bid lasts 60 seconds and dies at the horn. It fills when later trades, buys or sells, print at or below the bid and add up to $50. Our price on a fill is our bid. 2026-12-14: fills at our bid, owner-approved.

### Price jump

A Polymarket home-token trade at least 10 cents away from the previous home trade, when that previous trade is between 30 and 90 seconds older. It has to land during regulation. A regulation goal within 2 minutes before or after the jump means no bet. We act 45 seconds later. The model is the score, the clock, and the manpower on the last play at or before the jump. If that play is more than 3 minutes old, we skip the jump. Then we take the first ask that is more than 8 cents under the model, and only when $50 traded at or below that ask in the next 60 seconds.

Each row is in `paper/alerts.json` on the `ice-paper` branch, in the `edges` list, with `strategy` set to `resting bid` or `price jump`. The row has the event time, the time we would have acted, the fill time, our price, the fair price, whether it filled, and the reason. `bet` is true only on the one fill that counts for that game. The goal alert's own rows and its summary are unchanged.

## Period winner and period total

Frozen on 3 December 2026, before that night's first game. These rows are paper only. They do not change the goal alert, the resting bid, the price jump, the puck-line fade, the schedule, or the kick branches. Nothing is sent and no order is placed.

Both are Kalshi. After a regulation goal this watcher sees arrive, the bid is the Poisson price minus 8 cents, left up for 60 seconds. The Poisson rates come from the usual-goalie walk-forward win probability, split with the 2024/25 regulation goal rates (7,707 goals in 1,312 games, and 2,274, 2,623, and 2,810 by period). After the goal, the rate shrinks with the minutes left in that period, and the goals already scored in the period are included. That win probability is the morning state through 2 December 2026, in `scoring/period_prior.json`. When a game goes final, that one game is folded in, so the next night is not still sitting on 2 December. The December shot model stays frozen. This is not the live moneyline model.

We act when we see the goal. A trade stamped earlier does not count. The bid fills when later trades, buys or sells, print at or below it and add up to $50. Our price on a fill is our bid. 2026-12-14: fills at our bid, owner-approved. The price has to be between 5 and 95 cents. Home, away, and tie are all posted, yes and no, at each side's own model minus 8 cents. The period total posts the over 1.5 and the under the same way. If two of those fill, the earlier print is the one we take. One bet per game per strategy, the earliest fill. A goal that does not fill is still logged, with the reason.

A period total is not a bet once that period already has 2 goals. The over is already won. A period winner is not a bet with under a minute left, because the period would end while the bid was still up. A winner can still change until the clock hits zero, so a lead with time left is not treated as decided. If another regulation goal lands within 60 seconds, this goal is not an order.

The fee is the Kalshi maker fee on these series. They charge takers only, so a resting bid pays nothing. If a series starts charging makers, the published fee is used. Profit is on $1 at the filled price. The $50 is the size we required. The bet is graded on that period's goals, not on who won the game.

Each row is in the same `edges` list, with `strategy` set to `period winner` or `period total`. `bet` is true only on the one fill that counts for that game.

## Kalshi moneyline and Polymarket puck line

Frozen on 3 December 2026, before that night's first game. These rows are paper only. They do not change the goal alert, the resting bid, the price jump, the period winner, the period total, the puck-line fade, the schedule, or the kick branches. Nothing is sent and no order is placed.

Both are the resting bid from the second edge study. A regulation goal this watcher sees arrive. We act 45 seconds after that goal's ESPN wall clock. The bid is the fair price minus 8 cents. It lasts 60 seconds and dies at the horn. We post a side only when the last trade of that side in the previous 3 minutes is more than 8 cents under the fair price, and the bid is between 5 and 95 cents. If both sides qualify, we post the wider gap. The bid fills when later trades, buys or sells, print at or below it and add up to $50. Our price on a fill is our bid. 2026-12-14: fills at our bid, owner-approved. If another regulation goal lands within 2 minutes, this goal is not an order. One bet per game per strategy, the earliest fill. A goal that does not fill is still logged, with the reason.

A side is not posted when its fair price is already 0 or 1. The other side of that contract is 1 or 0, so it is not posted either. A lead that can still be caught is still a bet.

The Kalshi row is the full-game moneyline. The fair price is the live win model: the last home price before the opening faceoff, then the score, the clock, and the manpower. The manpower code is read as away goalie, away skaters, home skaters, home goalie. The fee is the published maker fee on `KXNHLGAME`. That series charges makers a quarter of the taker rate, `0.0175 × (1 − price)` on a $1 stake, rounded up to the next cent. If the series file says makers pay nothing, the fee is nothing.

The Polymarket row is the puck line -1.5. The market is the home team's -1.5 when that market exists, and the away team's otherwise. The fair price is the chance that team wins by 2 or more. Remaining goals use the same live model. A game that is tied at the end of regulation ends with a one-goal margin, so it does not cover. The fee is that market's own maker fee. A market that charges takers only, or has fees off, pays nothing on the resting bid.

The final score grades both. It includes overtime, and a shootout counts as one goal. The moneyline wins when that side wins the game. The puck line wins when the chosen team wins by 2 or more. Betting the other side wins when they do not.

Each row is in the same `edges` list, with `strategy` set to `kalshi moneyline` or `puck line`. `bet` is true only on the one fill that counts for that game. The goal alert's own rows and its summary are unchanged.

## Period 1 total at the start, and third-period winner after a goal

Frozen on 5 December 2026, before that night's first game. These rows are paper only. They do not change the goal alert, the resting bid, the price jump, the period winner, the period total, the Kalshi moneyline, the puck line, the puck-line fade, the schedule, or the kick branches. Nothing is sent and no order is placed.

Both are Kalshi resting bids, taken from the wave 8 study and written down before any live score. The bid is the model minus 8 cents. It stays up for 60 seconds and dies at the horn. We post a side only when the last trade of that side in the previous 3 minutes is more than 8 cents under the model, and the bid is between 5 and 95 cents. The bid fills when later trades, buys or sells, print at or below it and add up to $50. Our price on a fill is our bid. 2026-12-14: fills at our bid, owner-approved. If two sides fill, the earlier print is the bet, and the wider gap breaks a tie. One bet per game per strategy. A moment that does not fill does not block a later moment of the same strategy.

The fee is that series' published maker fee. These period and total series are quadratic and charge takers only, so a resting bid pays nothing. If the series file says makers pay, the published fee is used. The file wins.

Period 1 total at the start. No goal is required. At the ESPN clock for the start of period 1, the model is the Poisson chance of over 1.5 with the score 0-0 and 20 minutes left in period 1. The rates are the 2024/25 regulation goals, 7,707 in 1,312 games, and period 1's 2,274 of them. The home and away split is the last Polymarket home price before the opening faceoff. We post the over and the under. The horn is the end of period 1. The over wins when period 1 has 2 or more goals.

Third-period winner after a goal. Only a third-period goal. The bid opens at that goal's ESPN wall clock. A trade on that same second does not count. The model is the same Poisson: period 3's 2,810 of the 7,707 goals, shrinking with the minutes left, and the goals already scored in the period count. The split is the same pregame home price. We post home, away, and tie, yes and no. Another goal within 60 seconds cancels the moment. A winner with under a minute left is not a bet. The horn is the end of period 3. The period's final score grades it.

Each row is in the same `edges` list, with `strategy` set to `Period 1 total at the start` or `Third-period winner after a goal`. `bet` is true only on the one fill that counts for that game. The nightly tally prints both.

## Wave 10 variants

Frozen on 6 December 2026, after the backtest in `studies/wave10.md` and before any of these names had a live bet. These rows are paper only. They do not change the goal alert, the resting bid, the price jump, the period winner, the period total, the Kalshi moneyline, the puck line, the puck-line fade, the period 1 total, the third-period winner, the schedule, or the kick branches. Nothing is sent and no order is placed. The tally for each new name starts at zero.

Goal alert 6c. Same buy as the goal alert, with two changes. The gap is 6 cents, and $25 must trade at or below our ask. We act at the later of 80 seconds after the goal's wall clock and 30 seconds after we detect the goal, so a fast detection does not turn this into the 30-second clock. The first taker buy in the next 30 seconds is the price. A sale is not a fill. The $25 is counted over the 60 seconds after we act. A second goal within 2 minutes cancels the moment.

Resting bid 6c. Forty-five seconds after the goal, bid the model minus 6 cents for 60 seconds. The last trade in the previous 3 minutes has to be more than 6 cents under the model. The fill is the first $25 printed at or below that bid, buys or sells. The recorded price is our bid. 2026-12-14: fills at our bid, owner-approved. A second goal within 2 minutes cancels the moment.

Price jump 4c. The jump itself is unchanged: 10 cents, previous trade 30 to 90 seconds old, and a goal within 2 minutes of the jump cancels it. Forty-five seconds later, buy when the ask is more than 4 cents under the model and $25 trades at or below that ask within 60 seconds.

Period winner after a goal in periods 1-2. The same bid as the third-period winner, but only a goal in period 1 or period 2. Eight cents, $50, 60 seconds. The bid opens one second after the goal. Home, away, and tie, yes and no. Another goal within 60 seconds cancels the moment. Under a minute left is not a bet. The horn is the end of that period. The period's own score grades it. not tradable live: acts before detection.

Each row is in the same `edges` list. The strategy names are `goal alert 6c`, `resting bid 6c`, `price jump 4c`, and `Period winner after a goal in periods 1-2`. `bet` is true only on the one fill that counts for that game. A moment that does not fill does not block a later moment of the same strategy. Dates before 6 December 2026 are not part of the live tally.

## Fast goal

not tradable: fills before detection.

Frozen on 8 December 2026, before that night's first puck drop, and before this name had a live bet. This row is paper only. It does not change the goal alert, the resting bid, the price jump, the period winner, the period total, the Kalshi moneyline, the puck line, the puck-line fade, the period 1 total, the third-period winner, or the wave 10 rows. Nothing is sent and no order is placed. The tally starts at zero. Dates before 8 December 2026 are not part of it.

The signal is a jump in the home moneyline, on Polymarket or on Kalshi, whichever prints first. An away-token print counts as one minus its price. The jump is 8 cents against the last quote that is at least 5 seconds older and no more than 60 seconds older. A 15-second lookback was checked and dropped: the previous trade is often older than that, so it missed most goals. One jump per burst. Another jump inside 45 seconds is the same moment.

The jump is not a bet by itself. A regulation goal has to show up on the NHL play-by-play within 120 seconds after the jump, and the score has to move the way the price moved: home price up means the home team scored, home price down means the away team scored. The goal's own clock has to sit in the 45 seconds before the jump, or up to 5 seconds after it. If the feed does not confirm that, the moment is dropped.

The bets are placed on the jump's clock, not on the later NHL detection. Both use the same 8 cent, $50, 60 second resting bid as the frozen period winner and the frozen resting bid. The model is the score and the clock of the confirmed goal.

The moneyline bid is the live win model minus 8 cents, home or away. The fill is the first $50 printed at or below that bid in the 60 seconds after the jump. The recorded price is our bid. 2026-12-14: fills at our bid, owner-approved. A second regulation goal within 2 minutes of the confirmed goal cancels it.

The period bid is home, away, and tie, yes and no, for the period the goal was scored in. The rates are the same Poisson split the other period rows use. The fill is the first $50 printed at or below the bid in the 60 seconds after the jump, or until that period ends. The recorded price is our bid. Another goal within 60 seconds cancels it. Under a minute left is not a bet. The period's own score grades it.

One bet per game on the moneyline, and one bet per game on the period. A moment that does not fill does not block a later moment. A jump that was already on the tape when we first joined the game is not a bet.

The strategy name is `fast goal`. Rows carry `market` of `moneyline` or `period`. `bet` is true only on the fill that counts.

## Fast goal at confirm

Frozen on 9 December 2026, before any of these rows are scored, and before this name had a live bet. This row is paper only. It does not change the fast goal row above. Nothing is sent and no order is placed. The tally starts at zero.

Same rule as fast goal, with one change. Both bids open at the moment the feed confirms the goal, not on the price jump. The moneyline bid and the period bid use that detection time as the clock. A print on the detection second does not count. The fill window is the next 60 seconds.

Eight cents under the model, $50, and a 60-second window. The recorded price is our bid. 2026-12-14: fills at our bid, owner-approved. The moneyline bid is the live win model minus 8 cents. A second regulation goal within 2 minutes of the confirmed goal cancels the moneyline. The period bid is home, away, and tie, yes and no, for the period the goal was scored in. Another goal within 60 seconds cancels the period bid. Under a minute left is not a bet. The horn is the end of that period. The period's own score grades it.

One bet per game on the moneyline, and one bet per game on the period. A moment that does not fill does not block a later moment.

The strategy name is `fast goal at confirm`. Rows are in the edges list of the alert log, and the nightly tally prints this name on its own. The action time is the detection time, so it is never earlier than the moment the feed confirmed the goal.

## Intermission moneyline

Frozen on 9 December 2026, before that night's games, and before this name had a live bet. This row is paper only. It is not a claim that the backtest was proven. It collects live fills. It does not change the goal alert, the resting bid, the price jump, the period winner, the period total, the Kalshi moneyline, the puck line, the puck-line fade, the period 1 total, the third-period winner, the wave 10 rows, the fast goal, or the fast goal at confirm. Nothing is sent and no order is placed. The tally starts at zero. Dates before 9 December 2026 are not part of it.

At the end of the first or second period, plus the detection delay, buy the Kalshi moneyline when the live win model is at least 4 cents above the ask. Skip the horn when a goal was scored in the last 90 seconds of the period. The action time is the second this watcher first sees that horn, and it is never earlier than that second. A print at or before it does not count. The ask has to be between 5 and 95 cents and no more than 6 cents above the last trade. A quote older than 3 minutes is skipped. The fill is a later taker buy within a cent of that ask, not above it, with $25 trading there inside 120 seconds. The fee is the published taker fee. One filled bet a game, the earliest one.

The model is the same live win model, at even strength, with 40 minutes left after the first period and 20 minutes left after the second. The pregame price is the Kalshi home trade at or before the scheduled puck drop. A horn first seen more than 120 seconds after its wall clock was not watched live, and it is not a bet.

The strategy name is `intermission`. Rows are in the edges list of the alert log, and the same rows are copied into `paper/log.json` under `intermission`. The nightly tally prints this name on its own.

## Stale travel

Frozen on 9 December 2026, before that night's games, and before this name had a live bet. This row is paper only. It is not a claim that the backtest was proven. It collects live fills. It does not change the puck-line fade or any rule above. Nothing is sent and no order is placed. The tally starts at zero. Dates before 9 December 2026 are not part of it.

Buy the home team at the 15-minute Kalshi ask when the visitor's previous rink was at least two time zones away, that game was one or two days earlier, and the home price has moved 2 cents or less since the 24-hour trade. The ask has to be between 5 and 95 cents and no more than 6 cents above the last trade. A quote older than 15 minutes is skipped. The fill is a later taker buy within a cent of that ask, not above it, with $25 trading there inside 120 seconds. The fee is the published taker fee. A game that has already started is not backfilled. One bet a game.

The action time is 15 minutes before the scheduled puck drop. The watcher writes the row when it is awake in that window, because the fade job is often asleep then. The fade job writes the same row when it runs inside the window. A second pass does not add a second row.

The strategy name is `stale travel`. Rows are in `paper/log.json` under `travel`. The nightly tally prints this name on its own.

## Road back-to-back

Frozen on 9 December 2026, before that night's games, and before this name had a live bet. This row is paper only. It is not a claim that the backtest was proven. It collects live fills. It does not change the puck-line fade, the intermission moneyline, the stale travel row, or the power play. Nothing is sent and no order is placed. The tally starts at zero. Dates before 9 December 2026 are not part of it.

When the visitor played yesterday and the home team did not, buy the home team at the 15-minute Kalshi ask, and only when the home price has moved 2 cents or less since the 24-hour trade. The ask has to be between 5 and 95 cents and no more than 6 cents above the last trade. A quote older than 15 minutes is skipped. The fill is a later taker buy within a cent of that ask, not above it, with $25 trading there inside 120 seconds. The fee is the published taker fee. A game that has already started is not backfilled. One bet a game.

The action time is 15 minutes before the scheduled puck drop. The watcher writes the row when it is awake in that window, because the fade job is often asleep then. The fade job writes the same row when it runs inside the window. A second pass does not add a second row.

A game that is also a stale travel row is logged under both names. Each row says the other rule fired on that game. The two rows are the same home bet seen twice, and the nightly tally says how many games are in both.

The strategy name is `road b2b`. Rows are in `paper/log.json` under `road_b2b`. The nightly tally prints this name on its own.

## Home dog

Frozen on 9 December 2026, before the evening games, and before this name had a live bet. This row is paper only. It is not a claim that the backtest was proven. It collects live fills. It does not change the puck-line fade, the intermission moneyline, the stale travel row, the road back-to-back, or the power play. Nothing is sent and no order is placed. The tally starts at zero. Dates before 9 December 2026 are not part of it.

Buy the home team at the 15-minute Kalshi ask when that ask is between 20 and 40 cents and the home price has moved 2 cents or less since the 24-hour trade. The ask has to be between 5 and 95 cents and no more than 6 cents above the last trade. A quote older than 15 minutes is skipped. The fill is a later taker buy within a cent of that ask, not above it, with $25 trading there inside 120 seconds. The fee is the published taker fee. A game that has already started is not backfilled. One bet a game.

The action time is 15 minutes before the scheduled puck drop. The watcher writes the row when it is awake in that window, because the fade job is often asleep then. The fade job writes the same row when it runs inside the window. A second pass does not add a second row.

A game that is also a stale travel row or a road back-to-back is logged under each name. Each row says the other rule fired on that game. The nightly tally says how many games are in more than one of these rows.

The strategy name is `home dog`. Rows are in `paper/log.json` under `home_dog`. The nightly tally prints this name on its own.

## Rested visitor

Frozen on 10 December 2026, before that night's games, and before this name had a live bet. This row is paper only. It is not a claim that the backtest was proven. It collects live fills. It does not change the puck-line fade, the intermission moneyline, the stale travel row, the road back-to-back, the power play, or the home dog. Nothing is sent and no order is placed. The tally starts at zero. Dates before 10 December 2026 are not part of it.

Buy the visitor at the 15-minute Kalshi ask when the visitor last played at least three days earlier. The ask has to be between 5 and 95 cents and no more than 6 cents above the last trade. A quote older than 15 minutes is skipped. The fill is a later taker buy within a cent of that ask, not above it, with $25 trading there inside 120 seconds. The fee is the published taker fee. A game that has already started is not backfilled. One bet a game.

The action time is 15 minutes before the scheduled puck drop. The watcher writes the row when it is awake in that window, because the fade job is often asleep then. The fade job writes the same row when it runs inside the window. A second pass does not add a second row. An opener, and a visitor who played one or two days earlier, is not a bet. There is no stale-price gate on this row.

The strategy name is `rested visitor`. Rows are in `paper/log.json` under `rested_visitor`. The nightly tally prints this name on its own.

## Sunday home

Frozen on 10 December 2026, before that night's games, and before this name had a live bet. This row is paper only. It is not a claim that the backtest was proven. It collects live fills. It does not change the puck-line fade, the intermission moneyline, the stale travel row, the road back-to-back, the power play, the home dog, or the rested visitor. Nothing is sent and no order is placed. The tally starts at zero. Dates before 10 December 2026 are not part of it.

On Sunday, buy the home team at the 15-minute Kalshi ask. The ask has to be between 5 and 95 cents and no more than 6 cents above the last trade. A quote older than 15 minutes is skipped. The fill is a later taker buy within a cent of that ask, not above it, with $25 trading there inside 120 seconds. The fee is the published taker fee. A game that has already started is not backfilled. One bet a game.

The action time is 15 minutes before the scheduled puck drop. The watcher writes the row when it is awake in that window, because the fade job is often asleep then. The fade job writes the same row when it runs inside the window. A second pass does not add a second row. Monday through Saturday is not a bet. There is no stale-price gate on this row.

A game that is also a stale travel row, a road back-to-back, or a home dog is logged under each name. Each row says the other rule fired on that game. Those rows buy the home side too, so the nightly tally says how many games are in more than one of them. The rested visitor buys the other side and is not named on this row.

The strategy name is `sunday home`. Rows are in `paper/log.json` under `sunday_home`. The nightly tally prints this name on its own.

## Wednesday visitor

Frozen on 10 December 2026, before that night's games, and before this name had a live bet. This row is paper only. It is not a claim that the backtest was proven. It collects live fills. It does not change the puck-line fade, the intermission moneyline, the stale travel row, the road back-to-back, the power play, the home dog, the rested visitor, or the Sunday home. Nothing is sent and no order is placed. The tally starts at zero. Dates before 10 December 2026 are not part of it.

On Wednesday, buy the visitor at the 15-minute Kalshi ask. The ask has to be between 5 and 95 cents and no more than 6 cents above the last trade. A quote older than 15 minutes is skipped. The fill is a later taker buy within a cent of that ask, not above it, with $25 trading there inside 120 seconds. The fee is the published taker fee. A game that has already started is not backfilled. One bet a game.

The action time is 15 minutes before the scheduled puck drop. The watcher writes the row when it is awake in that window, because the fade job is often asleep then. The fade job writes the same row when it runs inside the window. A second pass does not add a second row. Any day but Wednesday is not a bet. There is no stale-price gate on this row.

A game that is also a rested visitor is logged under both names. Each row says the other rule fired on that game. Both buy the visitor, so the nightly tally says how many games are in both. The home-side rows are not named on this row.

The strategy name is `wednesday visitor`. Rows are in `paper/log.json` under `wednesday_visitor`. The nightly tally prints this name on its own.

## Friday visitor

Frozen on 10 December 2026, before that night's games, and before this name had a live bet. This row is paper only. It is not a claim that the backtest was proven. It collects live fills. It does not change the puck-line fade, the intermission moneyline, the stale travel row, the road back-to-back, the power play, the home dog, the rested visitor, the Sunday home, or the Wednesday visitor. Nothing is sent and no order is placed. The tally starts at zero. Dates before 10 December 2026 are not part of it.

On Friday, buy the visitor at the 15-minute Kalshi ask. The ask has to be between 5 and 95 cents and no more than 6 cents above the last trade. A quote older than 15 minutes is skipped. The fill is a later taker buy within a cent of that ask, not above it, with $25 trading there inside 120 seconds. The fee is the published taker fee. A game that has already started is not backfilled. One bet a game.

The action time is 15 minutes before the scheduled puck drop. The watcher writes the row when it is awake in that window, because the fade job is often asleep then. The fade job writes the same row when it runs inside the window. A second pass does not add a second row. Any day but Friday is not a bet. There is no stale-price gate on this row.

A game that is also a rested visitor is logged under both names. Each row says the other rule fired on that game. Both buy the visitor, so the nightly tally says how many games are in both. The home-side rows are not named on this row. Wednesday is a different day, so this row is not that bet.

The strategy name is `friday visitor`. Rows are in `paper/log.json` under `friday_visitor`. The nightly tally prints this name on its own.

## Slate visitor

Frozen on 11 December 2026, before that night's games, and before this name had a live bet. This row is paper only. It is not a claim that the backtest was proven. It collects live fills. It does not change the puck-line fade, the intermission moneyline, the stale travel row, the road back-to-back, the power play, the home dog, the rested visitor, the Sunday home, the Wednesday visitor, or the Friday visitor. Nothing is sent and no order is placed. The tally starts at zero. Dates before 11 December 2026 are not part of it.

Buy the visitor at the 15-minute Kalshi ask when the scheduled faceoff is at or after 00:00 UTC and before 02:00 UTC. That is the 7:00 PM Eastern slate. A 9:00 PM Eastern faceoff is not this row. The ask has to be between 5 and 95 cents and no more than 6 cents above the last trade. A quote older than 15 minutes is skipped. The fill is a later taker buy within a cent of that ask, not above it, with $25 trading there inside 120 seconds. The fee is the published taker fee. A game that has already started is not backfilled. One bet a game.

The action time is 15 minutes before the scheduled puck drop. The watcher writes the row when it is awake in that window, because the fade job is often asleep then. The fade job writes the same row when it runs inside the window. A second pass does not add a second row. There is no stale-price gate on this row.

A game that is also a rested visitor, a Wednesday visitor, or a Friday visitor is logged under each name. Each row says the other rule fired on that game. Those rows buy the visitor too, so the nightly tally says how many games are in more than one of them. The home-side rows are not named on this row. Friday is a day. This row is a start time. A Friday game at 7:00 PM Eastern is both.

The strategy name is `slate visitor`. Rows are in `paper/log.json` under `slate_visitor`. The nightly tally prints this name on its own.

## Meeting visitor

Frozen on 12 December 2026, before that day's games, and before this name had a live bet. This row is paper only. It is not a claim that the backtest was proven. It collects live fills. It does not change the puck-line fade, the intermission moneyline, the stale travel row, the road back-to-back, the power play, the home dog, the rested visitor, the Sunday home, the Wednesday visitor, the Friday visitor, or the slate visitor. Nothing is sent and no order is placed. The tally starts at zero. Dates before 12 December 2026 are not part of it.

Buy the visitor at the 15-minute Kalshi ask when the visitor lost its previous meeting with this home team this season. The previous meeting is the last finished regular-season game between these two clubs. Tonight's score is not in it. A first meeting is not a bet. The ask has to be between 5 and 95 cents and no more than 6 cents above the last trade. A quote older than 15 minutes is skipped. The fill is a later taker buy within a cent of that ask, not above it, with $25 trading there inside 120 seconds. The fee is the published taker fee. A game that has already started is not backfilled. One bet a game.

The action time is 15 minutes before the scheduled puck drop. The watcher writes the row when it is awake in that window, because the fade job is often asleep then. The fade job writes the same row when it runs inside the window. A second pass does not add a second row. There is no stale-price gate on this row.

A game that is also a rested visitor, a Wednesday visitor, a Friday visitor, or a slate visitor is logged under each name. Each row says the other rule fired on that game. Those rows buy the visitor too, so the nightly tally says how many games are in more than one of them. The home-side rows are not named on this row.

The strategy name is `meeting visitor`. Rows are in `paper/log.json` under `meeting_visitor`. The nightly tally prints this name on its own.

## Even visitor

Frozen on 13 December 2026, before that day's games, and before this name had a live bet. This row is paper only. It is not a claim that the backtest was proven. It collects live fills. It does not change the puck-line fade, the intermission moneyline, the stale travel row, the road back-to-back, the power play, the home dog, the rested visitor, the Sunday home, the Wednesday visitor, the Friday visitor, the slate visitor, or the meeting visitor. Nothing is sent and no order is placed. The tally starts at zero. Dates before 13 December 2026 are not part of it.

Buy the visitor at the 15-minute Kalshi ask when both clubs have had the same number of days off since their previous game this season, and that number is at least two. Each previous game is one already finished this season. Tonight's score is not in it. A season opener is not a bet. One day off is not this row. The ask has to be between 5 and 95 cents and no more than 6 cents above the last trade. A quote older than 15 minutes is skipped. The fill is a later taker buy within a cent of that ask, not above it, with $25 trading there inside 120 seconds. The fee is the published taker fee. A game that has already started is not backfilled. One bet a game.

The action time is 15 minutes before the scheduled puck drop. The watcher writes the row when it is awake in that window, because the fade job is often asleep then. The fade job writes the same row when it runs inside the window. A second pass does not add a second row. There is no stale-price gate on this row.

A game that is also a rested visitor, a Wednesday visitor, a Friday visitor, a slate visitor, or a meeting visitor is logged under each name. Each row says the other rule fired on that game. Those rows buy the visitor too, so the nightly tally says how many games are in more than one of them. The home-side rows are not named on this row.

The strategy name is `even visitor`. Rows are in `paper/log.json` under `even_visitor`. The nightly tally prints this name on its own.

## Middle visitor

Frozen on 14 December 2026, before that day's games, and before this name had a live bet. This row is paper only. It is not a claim that the backtest was proven. It collects live fills. It does not change the puck-line fade, the intermission moneyline, the stale travel row, the road back-to-back, the power play, the home dog, the rested visitor, the Sunday home, the Wednesday visitor, the Friday visitor, the slate visitor, the meeting visitor, or the even visitor. Nothing is sent and no order is placed. The tally starts at zero. Dates before 14 December 2026 are not part of it.

Buy the visitor at the 15-minute Kalshi ask when the visitor's previous game this season had five or six combined goals. Combined goals are the two scores in that previous game added together. Tonight's score is not in it. A season opener is not a bet. Four combined goals is not this row. Seven combined goals is not this row. The ask has to be between 5 and 95 cents and no more than 6 cents above the last trade. A quote older than 15 minutes is skipped. The fill is a later taker buy within a cent of that ask, not above it, with $25 trading there inside 120 seconds. The fee is the published taker fee. A game that has already started is not backfilled. One bet a game.

The action time is 15 minutes before the scheduled puck drop. The watcher writes the row when it is awake in that window, because the fade job is often asleep then. The fade job writes the same row when it runs inside the window. A second pass does not add a second row. There is no stale-price gate on this row.

A game that is also a rested visitor, a Wednesday visitor, a Friday visitor, a slate visitor, a meeting visitor, or an even visitor is logged under each name. Each row says the other rule fired on that game. Those rows buy the visitor too, so the nightly tally says how many games are in more than one of them. The home-side rows are not named on this row.

The strategy name is `middle visitor`. Rows are in `paper/log.json` under `middle_visitor`. The nightly tally prints this name on its own.

## Power play

Frozen on 9 December 2026, before that night's games, and before this name had a live bet. This row is paper only. It is not a claim that the backtest was proven. It collects live fills. It does not change the goal alert, the resting bid, the price jump, the period winner, the period total, the Kalshi moneyline, the puck line, the puck-line fade, the period 1 total, the third-period winner, the wave 10 rows, the fast goal, the fast goal at confirm, the intermission moneyline, or the stale travel row. Nothing is sent and no order is placed. The tally starts at zero. Dates before 9 December 2026 are not part of it.

When a power play starts, plus the detection delay, buy that team's Kalshi moneyline if the power-play rates add at least 4 cents and the ask is within 2 cents of the pre-whistle trade. Skip it when a goal was scored in the previous two minutes. The action time is the second this watcher first sees that whistle, and it is never earlier than that second. A print at or before it does not count. The ask has to be between 5 and 95 cents and no more than 6 cents above the last trade. A quote older than 3 minutes is skipped. The fill is a later taker buy within a cent of that ask, not above it, with $25 trading there inside 120 seconds. The fee is the published taker fee. One filled bet a game, the earliest one.

The rates are the frozen ones: 1.8 for the team on the power play and 0.55 for the team killing it, applied for two minutes and then even strength for the rest of regulation. The pregame price is the Kalshi home trade at or before the scheduled puck drop. A whistle first seen more than 120 seconds after its wall clock was not watched live, and it is not a bet.

The strategy name is `power play`. Rows are in the edges list of the alert log, and the same rows are copied into `paper/log.json` under `power_play`. The nightly tally prints this name on its own.

## Period winner after a goal P1-2 at detection

Frozen on 6 December 2026, after the wave 10 audit and before this name had a live bet. These rows are paper only. They do not change the goal alert, the resting bid, the price jump, the period winner, the period total, the Kalshi moneyline, the puck line, the puck-line fade, the period 1 total, the third-period winner, the goal alert 6c, the resting bid 6c, the price jump 4c, the period winner after a goal in periods 1-2, the schedule, or the kick branches. Nothing is sent and no order is placed.

Same bid as the period winner after a goal in periods 1 and 2: 8 cents under the model, $50, 60 seconds. The recorded price is our bid. 2026-12-14: fills at our bid, owner-approved. Home, away, and tie, yes and no. Another goal within 60 seconds cancels the moment. Under a minute left is not a bet. The horn is the end of that period. The period's own score grades it. One bet per game. A moment that does not fill does not block a later moment.

The bid opens when this watcher detects the goal. A print on that second does not count. This detection row is the counted one. The study that put this name on the list opened the same bid 50 seconds after the goal and counted 33 bets, up 33 percent, with a range from up 11.3 percent to up 54.4 percent. The live row uses the detection time this watcher actually logged. It does not use a fixed 50 second delay. The live tally starts at zero. A game that is already over when the row is written, and any game dated before 7 December 2026, is a replay and stays out of that tally.

## Live webhook

The watcher and the puck-line job post small JSON events when `ICE_WEBHOOK_SECRET` is set. The address is `ICE_WEBHOOK_URL`. The header is `Authorization: Bearer` plus that secret. A post waits at most 5 seconds. A failure is written in the job log and the watcher keeps going. If the secret is missing, nothing is posted. The events are watcher start, watcher stop, a goal about 120 seconds after the NHL feed sees it, a paper bet, an error, and the fade run's opened and settled counts. The paper rules are unchanged. Nothing is ordered.
