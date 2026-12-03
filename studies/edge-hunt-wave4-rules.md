# Wave 4 rules, frozen before these bets were scored

These rules were written on 3 December 2026, before this wave counted a bet. The numbers below are not moved after the returns come back. Scoring code is `backtest/edgehunt4.py`. A bug fix may change how a file is read. It may not change a cutoff, a fee, or which row is allowed onto the paper test.

This is research only. Nothing here is sent as an order. `web/` and the workflows are not edited. No branch is merged. The five paper strategies stay as they were.

## The five bets being compared

These are the published backtests, not a new entry. Their cutoffs are not moved, and their rows are not re-tuned.

1. Polymarket game winner after a goal. The resting bid in `studies/edge-hunt-live-rules.md`: act 45 seconds after the goal, bid the live model minus 8 cents, 60 seconds, fill when later trades at or below the bid add up to $50, price is the average of the first $50, one bet per game. A goal with another regulation goal inside 120 seconds is not an order.
2. Kalshi game winner after a goal. The resting bid in `studies/edge-hunt-live-wave2-rules.md`. Same clock and fill as the Polymarket game winner, on the Kalshi moneyline, with that file's maker fee, and no side whose fair price is 0 or 1.
3. Kalshi period winner after a goal. The in-game row in `studies/edge-hunt-wave3-rules.md`. The Poisson model, bid minus 8 cents for 60 seconds from the goal, fill at the bid once $50 prints at or below it, maker fee zero. One fill per goal.
4. Kalshi period total after a goal, with the already-decided overs removed. Same entry as the period winner. A fill is dropped when the period already has 2 goals, because that over cannot lose. The dropped fills stay out. They are not a separate bet.
5. Polymarket puck line -1.5 after a goal. The resting bid in the wave 2 file, on the -1.5 market.

The period markets exist for 2026/27. The other three cover both seasons. A game with no tape is absent, not a loss.

## Overlap

A goal is one regulation goal on one game, joined on the ESPN wall clock. Two bets are on the same goal when that clock matches. They are on the same game when the game matches, even if the goals differ.

The gap on a bet is the fair price of the side we bought minus the price we paid. It is not a new cutoff.

Two books are scored. Neither one replaces the five published rows.

- All of them. Every published bet is kept. A goal that fills two strategies counts as two bets.
- One bet per goal. On a goal that fills more than one strategy, keep the bet with the larger gap. If the gaps tie, the order is Polymarket game winner, then Kalshi game winner, then period winner, then period total, then the puck line. A goal that only one strategy fills is kept as it is.

The correlation is the correlation of the two strategies' profits on the games where both have a bet. A strategy with more than one bet in a game uses the sum. This is a description of the five books. It does not add a sixth strategy to the paper test.

## New bets

The entry, unless a row says otherwise, is the Kalshi game-winner resting bid from the wave 2 file. Act 45 seconds after the event. Bid the live model minus 8 cents. The bid lives 60 seconds and dies at the end-of-game wall clock. Post a side only when the last trade of that side in the previous 180 seconds is more than 8 cents under the model, and the bid is between 5 and 95 cents. If both sides qualify, post the wider gap. Fill on later trades at or below the bid, buys and sells, once they add up to $50. The price is the average of the first $50. One bet per game, the earliest fill. An event that does not fill does not block a later event. Do not post a side whose fair price is 0 or 1.

The model is the live win model, with the manpower code read as away goalie, away skaters, home skaters, home goalie. The fee is the Kalshi game-winner maker fee from the series file. If the file disagrees with the wave 2 note, the file wins.

If the event play is itself a regulation goal, skip it. The goal bets already own goals. If another regulation goal lands within 120 seconds after the event, skip it.

The events:

1. Power play start. Regulation only. The first play that shows a power play: both goalies in, one team with more skaters. The end of a power play is not this bet.
2. Penalty shot. A regulation penalty whose public description starts with `ps-`. That is the penalty-shot label on the NHL feed. The clock is the ESPN play at that period and that game clock, or the next ESPN play in that period if the clocks miss.
3. Start of a period. The ESPN "Period Start" play in the first, second, or third period. All three are one bet, and the earliest fill is the one bet for the game.
4. Goalie pulled. Regulation, any minute, not only the last five. The first play with one goalie out, the other in, and the team that pulled sending at least five skaters. The goalie coming back is not this bet.

## Price jump on the Kalshi game winner

This is the price-jump rule from the first live study, pointed at the Kalshi game winner. It is a taker bet, not the resting bid.

A jump is a Kalshi home-price trade at least 10 cents away from the previous home trade, when that previous trade is between 30 and 90 seconds older. The jump has to land during regulation. No regulation goal within 120 seconds before it or 120 seconds after it. We act 45 seconds later. The model is the score, the clock, and the manpower on the last play at or before the jump. If that play is more than 180 seconds old, skip the jump. Buy the first ask that is more than 8 cents under the model, and only when $50 of buys printed at or below that ask in the next 60 seconds. One bet per game, the earliest fill. The fee is the Kalshi taker fee, because this row takes the ask.

The first study's Kalshi number on the price jump was the Kalshi tape at a Polymarket jump. This row finds the jump on Kalshi. It does not copy that number.

## Time of game

The Kalshi game-winner resting bids are split after they are scored. The split is the period of the goal, and the score from the side we bought: down by any amount, tied, up 1, up 2 or more. The score is the score on the goal, which already includes that goal.

These cells are a report. They are not new rules. A cell that looks good does not join the paper test and does not change the frozen entry.

## How a result is judged

The same bar as the live studies. ROI is the average profit on a $1 stake. The range is the 90% band from redrawing the bets 1,000 times. Under 20 bets that redraw is not run, and the verdict is not enough data. Real means the range sits entirely above zero and the average closing line is positive. Otherwise the verdict is noise.

A new row joins the nightly paper test only when it is real and, where both seasons have at least 20 bets, both of those ranges sit above zero and both closing lines are positive. The overlap books do not join. The time split does not join. The five published rows are not re-opened.

Seeds, not reused by the earlier studies: 8501 for all five bets kept, 8502 for one bet per goal, 8503 for a power play start, 8504 for a penalty shot, 8505 for a period start, 8506 for a pulled goalie, 8507 for the Kalshi price jump. The time split uses 8521 through 8527 and is report only.

Nothing in this file is a suggestion to bet real money.
