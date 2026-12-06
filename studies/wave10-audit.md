# Wave 10 audit: period winner after a goal in periods 1-2

The published row is real as a backtest of a bid that is in the market one second after the goal. It is not what a watcher learns about a minute later can trade.

Checked again, the same way, on the 2026/27 games: 113 bets, 100 wins, +36.2%, range +26.6% to +45.7%, closing line +15.0 cents (range +11.6 to +18.1). Those are the published numbers, not a new sample. The frozen rule was not changed.

## Does it survive a 50 to 80 second delay?

No for the headline, and only at the fast end of that window for a smaller book.

The published fills are early. The $50 is in a median of 9 seconds after the goal. 38 of the 113 are done within 5 seconds, 96 within 30 seconds, and 106 within 50 seconds. Only 7 are still filling after 50 seconds. A watcher that first knows the goal around then has missed almost all of them.

The same rule, with the bid opened later and everything else held fixed (8 cents, $50, 60-second window, a second goal within 60 seconds cancels, under a minute left is skipped, one bet per game):

| Bid opens | Bets | Wins | Return | 90% range | Closing line | Closing range |
| --- | --- | --- | --- | --- | --- | --- |
| 1 second (published) | 113 | 100 | +36.2% | +26.6% to +45.7% | +15.0c | +11.6c to +18.1c |
| 50 seconds | 33 | 28 | +33.0% | +11.3% to +54.4% | +12.4c | +7.1c to +17.8c |
| 80 seconds | 27 | 19 | +13.7% | -11.9% to +38.0% | +2.2c | -5.8c to +9.9c |

At 50 seconds the range is still entirely above zero, and so is the closing line. The average fill is 69 cents against a model of 86 cents, and the bets won 28 of 33, in line with that model. It is a thin book. The five largest wins are $7.31 of the $10.91 profit. One of them, a tie bought at 26 cents, is $2.88 by itself.

At 80 seconds the range includes zero, and the closing line does too. The win rate falls to 19 of 27 while the model is still about 86 cents. The market is no longer leaving the price behind. Dropping the one moment where another goal landed between 60 and 80 seconds leaves 26 bets, +18.1%, range -7.4% to +44.8%. Still noise.

A goal inside 60 seconds already cancels the moment, so requiring "no goal before we could bid" does not change the 50-second book.

## What was wrong, and what was not

**The live program counts trades from one second after the goal, even though it only looks once the minute is over.** It waits until 60 seconds after that open (or until the period ends), then reads the tape back to second 1 and treats those prints as the fill. That matches the frozen rule. It does not match a bid we could only post once the goal is detected, about 50 seconds later. That is why the published +36% is not the live number. The rule was left as it is.

**The fills are not stale pre-goal trades.** None of the $5,650 is from a trade at or before the goal. The window starts at the next second, and that second itself is included: 16 of the 113 use some size there, $568 in total. Every fill is a full $50, every print is at or below the bid, and the median fill is 4 separate prints (the smallest is one print large enough to cover $50, with only the needed part counted). Kalshi is not a minute behind the NHL clock. On the filled moments, the first trade that moved the price by 3 cents arrived a median of 7 seconds after the ESPN goal, and three quarters of them by 12 seconds. Of the 113 kept bets, 102 have none of their $50 before that move. Five are filled entirely before it. One never moved 3 cents in the next three minutes. $280 of the $5,650, about 5%, printed before the move. Three fills are within half a cent of the last price before the goal.

The price the bid is compared with can be a trade from the goal second. The cutoff is one second before the bid opens, which is that second. 33 of the 113 use a trade from it. Both clocks are whole seconds, so that print might be the goal or the instant before. The dollars filled are still the next second or later.

**Settlement matches.** For every 2026/27 game in the sample, the period score from the ESPN feed matches an independent count of regulation goals on the NHL play-by-play. For all 113 bets, that score, the grade, and Kalshi's settled yes or no agree. No market was dropped because Kalshi disagreed. The 357 skipped sides had no ticker. Ties are graded as a tie only when the period ends level: 8 of the 113 are tie bets (6 against the tie, 2 on it) and all 8 won, on both the NHL score and the Kalshi result.

**It is not a few games.** 113 different games across 53 dates. The busiest date is 7 bets. The largest team, Edmonton on the "yes" side, is $5.73 of $40.97, about 14%. The five largest bets are $7.65, about 19%. Taking those ten largest wins out still leaves 103 bets, +26.7%, range +17.5% to +35.6%. The sides are mixed: 44 away-yes, 34 home-yes, 15 home-no, 12 away-no, 6 tie-no, 2 tie-yes. Period 1 is 92 bets, +32.1%, range +21.4% to +41.7%. Period 2 is 21 bets, +54.3%, range +33.1% to +74.7%. Neither period is carrying the other.

The 113 bets average 67 cents against a model of 85 cents. The wave 10 note said 66 and 84. That was a round number from the wider pile of fills before keeping one per game. The return, the range, and the closing line are the published row.

## What to trust

Nothing in the accounting, the scores, or the concentration is broken. The +36% describes a bid that is working one second after the goal, and the tape really is that far under the model for a few seconds after the market has already moved. It does not describe a watcher that bids 80 seconds later: that book is noise. A bid at 50 seconds is still above zero, on 33 bets, with a closing line that is also above zero, and a few cheap wins make up most of the profit.
