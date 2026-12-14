# Wave 10 rules

Written on 6 December 2026, before any of these bets were counted. The cutoffs below do not move after the results are in.

Vlad wants a go or close call by 13 December. A new strategy has to be frozen before the 7 December slate. This file only loosens two numbers on strategies that have not been filling, and it tries three more period-market windows. It does not change a rule that is already frozen.

## What stays put

These do not change:

- The goal alert still buys the first taker ask. A sale is not a fill. The ask has to be a real buy, and the dollars have to print at or below that ask. We still wait 30 seconds for that first buy and count size for 60 seconds.
- The resting bid, the price jump, and the puck line still act 45 seconds after the event and still give the bid 60 seconds. The price jump still needs a 10 cent move, the previous trade still has to be 30 to 90 seconds old, and a goal within 2 minutes of the jump still cancels it.
- A second goal within 2 minutes still cancels the goal alert, the resting bid, and the puck line. The period rows still cancel on a second goal within 60 seconds.
- Prices outside 5 to 95 cents are still skipped. One bet per game. The earliest fill is the bet. A moment that does not fill does not block a later moment in that same game.
- The model, the fees, and the Poisson period split stay the ones already frozen. No constant in the live runners is edited to produce these numbers.

## The four grids

Each of the four strategies is scored at two gaps and two sizes. That is 16 rows.

| Gap under the model | Dollars that must print at or below our price |
| --- | --- |
| 6 cents | $25 |
| 6 cents | $10 |
| 4 cents | $25 |
| 4 cents | $10 |

The published 8 cent and $50 rules are not in this grid. They already failed to fill live, and they are not retuned here.

The books:

- Goal alert, resting bid, and price jump are the Polymarket moneyline.
- The puck line is the Polymarket -1.5 the frozen rule already picks: home -1.5 when that market exists, otherwise the away -1.5. The fair price is the chance that side wins by 2 or more. Yes is that side. No is the other side.

The goal alert has two clocks, because the live watcher sees the goal about 50 seconds late and then waits 30 seconds:

- 30 seconds after the goal wall clock. This is the old study clock. It is reported. It cannot put a variant live by itself.
- 80 seconds after the goal wall clock. This is the decision clock. It is about when the live watcher can actually act.

The resting bid, the price jump, and the puck line stay at 45 seconds. Their live entry does not move when detection is late.

## Period rows

These use the period rule that is already live, not the looser grid. Gap 8 cents. Size $50. Bid up for 60 seconds. The quote is the last trade in the previous 3 minutes. The fill is later trades at or below the bid. Maker fee from the series file. One bet per game.

There is no 2025/26 tape for these markets. They are judged on 2026/27 only. That is written down now, before the count.

The three rows:

1. Period 2 winner at the period 2 start. Score 0-0, 20 minutes left, period 2's share of the 7,707 regulation goals. Home, away, and tie, yes and no.
2. Period 2 total at the period 2 start. Over 1.5 and under 1.5. The Kalshi line is the 1.5 (ticker ending in -2).
3. Period winner after a goal in period 1 or period 2. Same shape as the third-period winner that is already frozen, but only periods 1 and 2. The bid opens one second after the goal. Under 1 minute left is not a bet. A goal that already makes 2 in the period does not matter here, because this row is the winner, not the total.

The opening price that splits the goal rates is the last Polymarket home price before the first faceoff. If Kalshi's own result disagrees with the NHL count, that bet is dropped.

Period 1 total at the start, and third-period winner after a goal, are already frozen. They are not scored again and their names are not reused.

## What can go live

A variant goes forward only when the 2026/27 season has at least 20 bets and either its return's 90% range is above zero or its closing-line range is above zero. The range is 1,000 redraws. The bottom of the band is redraw number 50 and the top is redraw number 950, counting from 1. Under 20 bets there is no range, and the row cannot go live.

"Clearly positive" closing line means that bottom number is above zero. A positive average with a band that includes zero is not enough.

If 2025/26 also has at least 20 bets, and that season's return band and closing-line band both fail to clear zero, the variant does not go live. The two seasons disagree. Period rows have no 2025/26 tape, so this check does not apply to them.

At most one variant of each of the four strategies. If more than one clears, take the wider gap, and if the gap is the same take the larger size. That is the smallest step away from the frozen 8 cent and $50 rule.

The goal alert uses the 80-second clock for that decision. The 30-second clock is not a way through.

A period row that clears goes live on its own. It is not a variant of the four.

Anything that does not clear stays off. No row is added because the slate is tomorrow.

## How a night is counted

Fills per night means 12 times the 2026/27 bets, divided by the 2026/27 games that could be scored. Twelve is one night of games.

Closing line is a trade 5 minutes after the fill, or at the horn if that comes first, minus the fill price. The horn is the end of the game for the moneyline and the puck line, and the end of the period for the period rows.

## Seeds

The redraws use these seeds. They were chosen before the run.

- Goal alert, 80 seconds: 8801, 8802, 8803, 8804 in the order 6 cents/$25, 6 cents/$10, 4 cents/$25, 4 cents/$10.
- Goal alert, 30 seconds, report only: 8811 through 8814, same order.
- Resting bid: 8821 through 8824.
- Price jump: 8831 through 8834.
- Puck line: 8841 through 8844.
- Period 2 winner at the start: 8851. Period 2 total at the start: 8852. Period winner after a goal in periods 1-2: 8853.

The 2025/26 cell of a row uses that seed plus 100.

## Results

Scored on 6 December 2026 after the rules above were committed. The refresh added the finished 2026/27 games through that morning: 1,310 games in 2025/26 and 475 in 2026/27. A fill is a real trade at our price. Under 20 bets, the range is blank. Fills per night are 12 times the 2026/27 bets, divided by those 475 games.

The return and the closing line below are the 2026/27 season. The 2025/26 count is there so a variant that already failed last season could not sneak through. None of the four that went live failed that check.

| Row | 2025/26 bets | 2026/27 bets | Return | 90% range | Closing line | Closing-line range | Fills per night | Live |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | --- |
| Goal alert 6c, $25, 80 seconds | 151 | 26 | +22.9% | -8.6% to +56.1% | +5.1c | +1.4c to +8.2c | 0.66 | yes |
| Goal alert 6c, $10, 80 seconds | 183 | 38 | +10.8% | -16.4% to +39.4% | +4.6c | +1.8c to +7.0c | 0.96 | |
| Goal alert 4c, $25, 80 seconds | 396 | 73 | +13.7% | -1.5% to +31.1% | +4.2c | +2.7c to +5.8c | 1.84 | |
| Goal alert 4c, $10, 80 seconds | 452 | 96 | +9.2% | -4.8% to +22.9% | +3.5c | +2.2c to +4.9c | 2.43 | |
| Goal alert 6c, $25, 30 seconds | 332 | 70 | +0.6% | -16.7% to +17.0% | +6.0c | +4.8c to +7.2c | 1.77 | |
| Goal alert 6c, $10, 30 seconds | 397 | 95 | +10.5% | -5.6% to +25.8% | +7.2c | +6.1c to +8.4c | 2.40 | |
| Goal alert 4c, $25, 30 seconds | 572 | 135 | +0.2% | -11.0% to +12.7% | +4.5c | +3.4c to +5.5c | 3.41 | |
| Goal alert 4c, $10, 30 seconds | 670 | 174 | +10.9% | -0.4% to +21.8% | +5.3c | +4.5c to +6.3c | 4.40 | |
| Resting bid 6c, $25 | 424 | 74 | +16.6% | +0.1% to +35.4% | +7.2c | +5.8c to +8.6c | 1.87 | yes |
| Resting bid 6c, $10 | 473 | 82 | +8.8% | -7.2% to +25.7% | +7.0c | +5.7c to +8.2c | 2.07 | |
| Resting bid 4c, $25 | 778 | 153 | +4.6% | -6.1% to +15.2% | +4.9c | +3.9c to +5.9c | 3.87 | |
| Resting bid 4c, $10 | 836 | 176 | +2.5% | -7.2% to +12.7% | +5.0c | +4.0c to +5.8c | 4.45 | |
| Price jump 6c, $25 | 68 | 15 | +9.0% | | +11.8c | | 0.38 | |
| Price jump 6c, $10 | 93 | 19 | +26.4% | | +14.6c | | 0.48 | |
| Price jump 4c, $25 | 114 | 22 | +7.8% | -25.3% to +41.2% | +9.7c | +3.9c to +15.6c | 0.56 | yes |
| Price jump 4c, $10 | 139 | 27 | +24.6% | -6.0% to +57.2% | +11.8c | +6.6c to +16.9c | 0.68 | |
| Puck line 6c, $25 | 57 | 22 | +0.0% | -24.1% to +24.0% | +1.7c | | 0.56 | |
| Puck line 6c, $10 | 95 | 29 | -3.5% | -25.5% to +18.4% | +1.6c | | 0.73 | |
| Puck line 4c, $25 | 61 | 28 | -5.8% | -27.7% to +14.7% | +1.4c | | 0.71 | |
| Puck line 4c, $10 | 102 | 42 | -1.1% | -19.9% to +15.9% | +1.3c | -0.3c to +2.8c | 1.06 | |
| Period 2 winner at the start | 0 | 1 | -100% | | -10.2c | | 0.03 | |
| Period 2 total at the start | 0 | 5 | +55.8% | | -4.8c | | 0.13 | |
| Period winner after a goal in periods 1-2 | 0 | 113 | +36.2% | +26.6% to +45.7% | +15.0c | +11.6c to +18.1c | 2.85 | yes |

The 30-second goal alert is the old study clock. Its closing line is positive, and its return range still includes zero. It was not allowed to put a row live. The live watcher cannot act that fast.

Where more than one gap cleared, the wider gap won, and the larger size won a tie. That is why the goal alert is 6 cents and $25, not the 4 cent rows that also have a positive closing line, and why the price jump is $25 rather than $10.

The puck line did not clear. Its return ranges include zero. The one closing-line range with enough bets also includes zero. It stays off.

Period 2 at the start did not have enough bets. One winner bet and five total bets. Those stay off. There is still no 2025/26 tape for period markets.

The period winner after a goal in periods 1 and 2 is the strong row. 113 bets, 100 wins, return +36.2%, and the whole range is above zero. The average fill was 66 cents against a model price of 84 cents, and no fill was above the bid. The period series charge takers only, so the resting bid paid no fee.

## What went live

Four new names, each starting at zero. The old frozen rules are unchanged.

Goal alert 6c. Act at the later of 80 seconds after the goal and 30 seconds after we detect it. Buy the first taker ask in the next 30 seconds when it is more than 6 cents under the model, and only when $25 traded at or below that ask in the 60 seconds after we act. A second goal within 2 minutes cancels it. About 0.7 fills a night.

Resting bid 6c. Forty-five seconds after the goal, bid the model minus 6 cents for 60 seconds. The fill is the first $25 printed at or below the bid. 2026-12-14: fills at our bid, owner-approved. The returns in this file were scored at the print average, before that change. A second goal within 2 minutes cancels it. The 2026/27 return range clears zero by a tenth of a percent, from +0.1% to +35.4%. The closing line is +7.2 cents, and that range is +5.8 to +8.6 cents. About 1.9 fills a night.

Price jump 4c. The 10 cent jump is unchanged. Forty-five seconds later, buy when the ask is more than 4 cents under the model and $25 trades at or below it within 60 seconds. The return range includes zero. It goes live because the closing-line range is +3.9 to +15.6 cents, on 22 bets. About 0.6 fills a night.

Period winner after a goal in periods 1-2. The same 8 cent, $50 bid as the third-period winner, only for a goal in period 1 or period 2. About 2.9 fills a night.

The strategy names in the log are `goal alert 6c`, `resting bid 6c`, `price jump 4c`, and `Period winner after a goal in periods 1-2`.
