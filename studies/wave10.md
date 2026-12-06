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

## Not scored in this commit

No bet has been counted yet. The results section is added only after the program finishes, and the program is not allowed to pick a row that fails the rule above.
