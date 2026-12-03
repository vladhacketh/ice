# Pregame edge hunt

Six bets, scored once, under the rules in `studies/edge-hunt-rules.md`. That file was committed before these numbers were computed. The games are the finished regular-season games in 2025/26 and 2026/27 through 2 December 2026. Flat $1, at the last trade before the clock, with the fee in the rules. A bet is real only when it has at least 100 bets, the 90% range from 1,000 bootstrap draws sits above zero, and the average closing-line value is positive.

Polymarket's saved history is a price about every two minutes, and it has no trade size. A median of 30 prints means the hour before the bet is filled in by that grid, not that 30 separate trades happened, and it does not say how many dollars were available. Kalshi liquidity is contracts traded in the minute of the entry.

| Idea | Bets | ROI | 90% range | CLV | Liquidity | Verdict |
| --- | ---: | ---: | --- | ---: | --- | --- |
| Road −1.5 fade, Polymarket | 473 | -1.5% | -6.8% to +3.7% | +1.2¢ | median 30 prints in the hour before the bet, and the feed has no dollar size | noise |
| Road −1.5 fade, Kalshi | 212 | +8.2% | -4.8% to +23.8% | +0.5¢ | median 15 contracts traded in the entry minute | noise |
| Over 6.5 book gap | 19 | -44.4% | — | -0.4¢ | Polymarket median 30 prints in the hour before the bet, and that feed has no dollar size; Kalshi median 99 contracts in the entry minute | not enough data |
| One-sided back-to-back | 344 | +3.3% | -5.7% to +12.1% | +0.9¢ | median 30 prints in the hour before the bet, and the feed has no dollar size | noise |
| Road trip, home moneyline | 673 | -8.4% | -14.8% to -2.3% | -0.4¢ | median 30 prints in the hour before the bet, and the feed has no dollar size | noise |
| Fade a late moneyline move | 8 | +29.8% | — | +5.2¢ | median 30 prints in the hour before the bet, and the feed has no dollar size | not enough data |

Buying No on the road −1.5 at Polymarket's 24-hour trade, only when both teams were listed, lost 1.5% on 473 bets, the 90% range runs from -6.8% to +3.7%, and the close moved our way by 1.2 cents, so it is noise.

The same No on Kalshi, at a 24-hour trade no more than 3 hours old, made 8.2% on 212 bets, but the 90% range runs from -4.8% to +23.8% and the entry minute traded a median of 15 contracts, so it is noise.

Buying the cheaper over 6.5 when the other book was at least 5 cents higher happened 19 times, under the 100-bet line, so there is not enough data.

Betting the rested team at the 24-hour moneyline when only one side played yesterday made 3.3% on 344 bets, the 90% range runs from -5.7% to +12.1%, and the close moved our way by 0.9 cents, so it is noise.

Buying the home team when the visitor was on a 2- or 3-day road trip lost 8.4% on 673 bets, the 90% range sits entirely below zero at -14.8% to -2.3%, and the close moved against the bet by 0.4 cents, so the rule loses money and is not an edge.

Fading a moneyline move of 4 cents or more between 6 hours and 1 hour happened 8 times, because that window almost never moves 4 cents, so there is not enough data.

Worth a paper test: none. No bet cleared both the 90% range and a positive closing line.

Not scored, on purpose: Polymarket lists no +1.5. Kalshi's first-period winner was listed on 447 of these games, and it is not one of the six. First-goal props and goalie changes were already studied. The home −1.5 fade and the goal alert stay on their own logs and were not touched.

## Wave 2

Six more bets, scored once, under `studies/edge-hunt-wave2-rules.md`. That file was committed before these numbers were computed. The same fee, the same 5-to-95-cent band, and the same 1,000-draw bootstrap apply. The clock is 12 hours when at least 100 games have a fresh trade on every market the bet looks at, and 6 hours otherwise. The price is the public trade. The candlestick route is empty for most of these 2026/27 markets, so an empty candle is not treated as a missing fill.

Kalshi is the book with the history. Period markets, period totals, period spreads, and team totals cover the 447 finished 2026/27 games from 30 September through 2 December 2026. Anytime goals and first-goalscorer markets cover 1,436 games from December 2025, and points markets cover 1,417. Median lifetime volume is about 1,252 contracts on a first-period winner, 1,882 on a first-period total, 429 on a team total, 39 on an anytime goal, 19 on a first goal, and 0 on a points contract because 34,540 of the 62,380 listed points markets never traded. There is no shots series. Goalie saves exist for 445 games, with a different line for each goalie. Cup, conference, division, playoff, and award markets are listed for 2026/27 and none of them have settled. Polymarket's NHL series is still moneyline, totals, and spreads only. It has no period market and no player prop.

| Idea | Bets | ROI | 90% range | CLV | Liquidity | Verdict |
| --- | ---: | ---: | --- | ---: | --- | --- |
| First-period winner vs the win model | 0 | — | — | — | no liquidity figure | not enough data |
| Second-period winner vs the win model | 0 | — | — | — | no liquidity figure | not enough data |
| First-period over 1.5 vs the win model | 52 | +6.8% | -21.0% to +35.3% | -2.1¢ | median 48 contracts traded in the entry minute | not enough data |
| Team total over 3.5 vs the win model | 0 | — | — | — | no liquidity figure | not enough data |
| 1+ points, highest shrunk rate | 70 | -26.0% | -47.1% to -3.9% | +0.6¢ | median 10 contracts traded in the entry minute | not enough data |
| First-period −1.5 vs the win model | 0 | — | — | — | no liquidity figure | not enough data |

Buy the first-period side, home, away, or tie, where the win model disagrees with Kalshi by at least 5 cents. Fresh trades covered 2 games at 12 hours and 15 games at 6 hours, so neither clock reached 100 games. A 1-hour clock would have covered 73 games, and the rule does not use it. It produced 0 bets, under the 100-bet line, so there is not enough data.

The same bet on the second period, using that period's share of 2024/25 goals. Fresh trades covered 0 games at 12 hours and 8 games at 6 hours, so neither clock reached 100 games. A 1-hour clock would have covered 4 games, and the rule does not use it. It produced 0 bets, under the 100-bet line, so there is not enough data.

Buy the first-period over 1.5 or the under, whichever the same model beats by at least 5 cents. Fresh trades covered 126 games at 12 hours and 360 games at 6 hours, so the bet uses the 12-hour trade. Of 447 listed games, 321 had no fresh trade at that clock and 0 were dropped because the exchange disagreed. A 1-hour clock would have covered 438 games, and the rule does not use it. It produced 52 bets, under the 100-bet line, so there is not enough data. On the bets it did make, ROI was +6.8% with a 90% range of -21.0% to +35.3% and closing-line value of -2.1 cents.

Buy the team over 3.5 or the under with the larger gap, when that gap is at least 5 cents. Fresh trades covered 7 games at 12 hours and 46 games at 6 hours, so neither clock reached 100 games. A 1-hour clock would have covered 136 games, and the rule does not use it. It produced 0 bets, under the 100-bet line, so there is not enough data.

Buy 1+ points on the dressed skater with the highest shrunk points rate, when the rate and the price differ by at least 5 cents. Fresh trades covered 0 games at 12 hours and 249 games at 6 hours, so the bet uses the 6-hour trade. Of 1335 listed games, 1086 had no fresh trade at that clock and 0 were dropped because the exchange disagreed. A 1-hour clock would have covered 473 games, and the rule does not use it. It produced 70 bets, under the 100-bet line, so there is not enough data. On the bets it did make, ROI was -26.0% with a 90% range of -47.1% to -3.9% and closing-line value of +0.6 cents.

Buy the first-period win-by-over-1.5 with the larger gap, when that gap is at least 5 cents. Fresh trades covered 7 games at 12 hours and 51 games at 6 hours, so neither clock reached 100 games. A 1-hour clock would have covered 208 games, and the rule does not use it. It produced 0 bets, under the 100-bet line, so there is not enough data.

The first-period winner required a fresh trade on the home, the away, and the tie at the same clock. The tie is the thin market. Home and away together, ignoring the tie, were fresh on 6 games at 12 hours and 53 at 6 hours, still under 100. At 1 hour both teams were fresh on 198 games, and the rule does not move to that clock. The team total and the first-period spread have the same shape: one side is often priced (269 team-total games and 149 spread games at 6 hours) and both sides together are not (46 and 51).

Worth a paper test from wave 2: none. No new bet cleared both the 90% range and a positive closing line.

## Wave 3

Thirteen bets, scored once, under `studies/edge-hunt-wave3-rules.md`. That file was committed before these numbers were computed. The 1-hour and 15-minute clocks are fixed. They are not a fallback from the 12-hour and 6-hour bets already scored. A pregame bet still takes the last trade and pays the taker fee. An in-game bet rests a bid 8 cents under the model for 60 seconds, fills only when later trades at or below that bid add up to $50, and pays no maker fee. The Poisson rates are the wave 2 split. After a goal they shrink with the time left. A pulled goalie uses the published 1.6 and 3.0 empty-net rates for two minutes.

| Idea | Bets | ROI | 90% range | CLV | Liquidity | Verdict |
| --- | ---: | ---: | --- | ---: | --- | --- |
| First-period winner, 1 hour | 41 | +21.0% | +3.0% to +39.4% | +0.1¢ | median 14 contracts traded in the entry minute | not enough data |
| First-period winner, 15 minutes | 58 | +19.0% | +1.7% to +36.4% | +0.1¢ | median 67 contracts traded in the entry minute | not enough data |
| First-period over 1.5, 1 hour | 221 | -9.7% | -24.5% to +3.1% | -0.8¢ | median 43 contracts traded in the entry minute | noise |
| First-period over 1.5, 15 minutes | 240 | -12.5% | -23.9% to +1.1% | -0.4¢ | median 124 contracts traded in the entry minute | noise |
| Team total over 3.5, 1 hour | 125 | -2.6% | -15.3% to +10.4% | -0.0¢ | median 22 contracts traded in the entry minute | noise |
| Team total over 3.5, 15 minutes | 166 | -5.1% | -15.8% to +6.0% | -0.1¢ | median 22 contracts traded in the entry minute | noise |
| Goalie saves, 1 hour | 209 | +7.7% | -3.5% to +19.3% | +0.9¢ | median 18 contracts traded in the entry minute | noise |
| Goalie saves, 15 minutes | 231 | +8.2% | -3.4% to +20.7% | +0.8¢ | median 20 contracts traded in the entry minute | noise |
| Anytime goal, 1 hour | 266 | -11.1% | -22.2% to +0.4% | +0.5¢ | median 22 contracts traded in the entry minute | noise |
| Period winner after a goal | 320 | +8.1% | +2.1% to +13.5% | +0.4¢ | median liquidity 70 (dollars at or below the bid) | real |
| Period total after a goal | 284 | +14.6% | +9.0% to +20.0% | +6.8¢ | median liquidity 65 (dollars at or below the bid) | real |
| Period total after a goal, locked overs removed | 131 | +21.6% | +10.5% to +33.7% | +7.3¢ | median liquidity 65 (dollars at or below the bid) | real |
| Team total after a goal | 63 | +7.0% | -9.6% to +23.9% | -3.9¢ | median liquidity 62 (dollars at or below the bid) | not enough data |
| Team total when a goalie is pulled | 7 | -18.6% | — | -26.4¢ | median liquidity 57 (dollars at or below the bid) | not enough data |

Buy the first-period side the win model beats by at least 5 cents, at 1 hour, with the tie optional. The clock is 1 hour. Of 447 listed games, 249 had no fresh trade and 0 were dropped because the exchange disagreed. It produced 41 bets, under the 100-bet line, so there is not enough data. ROI was +21.0%, the 90% range was +3.0% to +39.4%, and closing-line value was +0.1 cents. Median 14 contracts traded in the entry minute.

The same first-period winner bet at 15 minutes. The clock is 15 minutes. Of 447 listed games, 164 had no fresh trade and 0 were dropped because the exchange disagreed. It produced 58 bets, under the 100-bet line, so there is not enough data. ROI was +19.0%, the 90% range was +1.7% to +36.4%, and closing-line value was +0.1 cents. Median 67 contracts traded in the entry minute.

Buy the first-period over 1.5 or the under at 1 hour, when the model is ahead by at least 5 cents. The clock is 1 hour. Of 447 listed games, 9 had no fresh trade and 0 were dropped because the exchange disagreed. That was 221 bets. ROI was -9.7%, the 90% range was -24.5% to +3.1%, and closing-line value was -0.8 cents. Median 43 contracts traded in the entry minute. Verdict: noise.

The same first-period total at 15 minutes. The clock is 15 minutes. Of 447 listed games, 0 had no fresh trade and 0 were dropped because the exchange disagreed. That was 240 bets. ROI was -12.5%, the 90% range was -23.9% to +1.1%, and closing-line value was -0.4 cents. Median 124 contracts traded in the entry minute. Verdict: noise.

Buy the team over 3.5 or the under with the larger gap at 1 hour, when that gap is at least 5 cents. The clock is 1 hour. Of 447 listed games, 311 had no fresh trade and 0 were dropped because the exchange disagreed. That was 125 bets. ROI was -2.6%, the 90% range was -15.3% to +10.4%, and closing-line value was -0.0 cents. Median 22 contracts traded in the entry minute. Verdict: noise.

The same team total at 15 minutes. The clock is 15 minutes. Of 447 listed games, 264 had no fresh trade and 0 were dropped because the exchange disagreed. That was 166 bets. ROI was -5.1%, the 90% range was -15.8% to +6.0%, and closing-line value was -0.1 cents. Median 22 contracts traded in the entry minute. Verdict: noise.

Buy the usual starter's closest save line at 1 hour, when the shrunk Poisson rate disagrees by at least 5 cents. The clock is 1 hour. Of 349 listed games, 72 had no fresh trade and 3 were dropped because the exchange disagreed. That was 209 bets. ROI was +7.7%, the 90% range was -3.5% to +19.3%, and closing-line value was +0.9 cents. Median 18 contracts traded in the entry minute. Verdict: noise.

The same save bet at 15 minutes. The clock is 15 minutes. Of 349 listed games, 48 had no fresh trade and 5 were dropped because the exchange disagreed. That was 231 bets. ROI was +8.2%, the 90% range was -3.4% to +20.7%, and closing-line value was +0.8 cents. Median 20 contracts traded in the entry minute. Verdict: noise.

Buy 1+ goals on the dressed skater with the highest shrunk goal rate, at 1 hour, when the gap is at least 5 cents. The clock is 1 hour. Of 837 listed games, 95 had no fresh trade and 0 were dropped because the exchange disagreed. That was 266 bets. ROI was -11.1%, the 90% range was -22.2% to +0.4%, and closing-line value was +0.5 cents. Median 22 contracts traded in the entry minute. Verdict: noise.

After a regulation goal, rest a bid 8 cents under the remaining-time period-winner price for 60 seconds. Of 2525 chances, 2205 never got a $50 print at or below the bid and 0 were dropped because the exchange disagreed. That was 320 bets. ROI was +8.1%, the 90% range was +2.1% to +13.5%, and closing-line value was +0.4 cents. Median liquidity 70 (dollars at or below the bid). Verdict: real.

After a regulation goal, rest the same bid on that period's over 1.5. Of 2525 chances, 2241 never got a $50 print at or below the bid and 0 were dropped because the exchange disagreed. That was 284 bets. ROI was +14.6%, the 90% range was +9.0% to +20.0%, and closing-line value was +6.8 cents. Median liquidity 65 (dollars at or below the bid). Verdict: real.

The same period-total fills, with the 153 already-decided overs removed. Once a period has 2 goals the over cannot lose, and those 153 fills were all at 92 cents. Leaving them out is the same rule, not a new cutoff. That was 131 bets. ROI was +21.6%, the 90% range was +10.5% to +33.7%, and closing-line value was +7.3 cents. Median liquidity 65 (dollars at or below the bid). Verdict: real.

After a regulation goal, rest the same bid on a team over 3.5. Of 2622 chances, 2559 never got a $50 print at or below the bid and 0 were dropped because the exchange disagreed. It produced 63 bets, under the 100-bet line, so there is not enough data. ROI was +7.0%, the 90% range was -9.6% to +23.9%, and closing-line value was -3.9 cents. Median liquidity 62 (dollars at or below the bid).

When a goalie is pulled in the third, rest the same bid on a team over 3.5 using the empty-net rates. Of 252 chances, 245 never got a $50 print at or below the bid and 0 were dropped because the exchange disagreed. It produced 7 bets, under the 100-bet line, so there is not enough data. Median liquidity 57 (dollars at or below the bid).

Of the 284 period-total fills, 153 were the 92-cent bid after the period already had 2 goals, and all 153 won. Those 153 are a guaranteed win if the score was already real, so they read as trades stamped before the feed saw the goal. The row above scores the other 131, the fills placed while the total was still open. The 320 period-winner fills are spread across 206 games, and the 284 period-total fills across 198.

No period-winner fill was on a result that was already fixed. Every one of the 320 still had at least a minute left, and another goal could have changed the winner. Four of them were 92-cent bids because the model put that side at 99.9% or higher, with a multi-goal lead and about a minute left. Those four can still lose, so they stay in the 320.

Worth adding to the nightly paper test: the period winner after a goal, and the period total after a goal, without betting a total once that period already has 2 goals. The 131 open period-total fills still clear the bar on their own. The fill counts a trade at or below the bid as our order, so the paper test is the check that a resting order actually gets it. The other eleven bets did not clear the bar.

## Wave 4

Scored once, under `studies/edge-hunt-wave4-rules.md`. That file was committed before these numbers were computed. The five published books were reprinted and matched before the overlap was scored. A new row uses the live-study bar: at least 20 bets, the 90% range above zero, and a positive closing line. It joins the paper test only when that is true in each season that has 20 bets. The overlap books and the time split do not join.

The five published books reprinted at the published counts before any new row was scored: Polymarket game winner 220, Kalshi game winner 296, period winner 320, open period total 131, Polymarket −1.5 44.

These are several edges. The two game-winner books are the same one. They share a game on 125 of the 220 Polymarket bets (57%) and the same goal on 96 of those 220 (44%). On the 125 games where both have a bet, the profit correlation is +0.83. Taking both is counting that goal twice.

The other three fire on different goals. The period winner shares a goal with the Polymarket game winner 7 times and with the Kalshi game winner 8 times. The open period total shares a goal with them 1 time and 2 times. The −1.5 shares a goal with them 4 times and 2 times. Where a period book and a game winner both bet, the samples are 10 to 23 games and the correlations sit between −0.05 and +0.22. The period winner and the period total share a game on 73 of 206 period-winner games, and the same goal on 34 of 320. Their correlation on those 73 games is +0.14, so they are related and still mostly different bets. The −1.5 shares a goal with either period book once, or not at all.

Keeping every bet is 1,011 bets at +18.4%, range +13.2% to +24.1%, close +6.3¢. One bet per goal, keeping the largest gap, is 863 bets at +18.5%, range +12.8% to +25.3%, close +6.3¢. The return does not move. The bets that drop out are the second copy of the game-winner edge, and that copy earned about the same as the one that was kept. Both seasons stay above zero either way: the stacked book is 486 bets at +23.7% in 2025/26 and 525 at +13.5% in 2026/27, and the one-bet book is 399 at +26.2% and 464 at +11.9%. Neither book is a new strategy. The five published rows stay as they are.

| Idea | Bets | ROI | 90% range | CLV | Liquidity | Verdict | Note |
| --- | ---: | ---: | --- | ---: | --- | --- | --- |
| All five books, every bet kept | 1011 | +18.4% | +13.2% to +24.1% | +6.3¢ | median 118 dollars | real | description only, does not join the paper test |
| One bet per goal, largest gap | 863 | +18.5% | +12.8% to +25.3% | +6.3¢ | median 114 dollars | real | description only, does not join the paper test |
| Kalshi game winner after a power play starts | 41 | +13.8% | -10.8% to +40.1% | +5.4¢ | median 486 dollars | noise | new rule |
| Kalshi game winner after a penalty shot | 1 | +156.1% | n/a | +16.2¢ | median 592 dollars | not enough data | new rule |
| Kalshi game winner at a period start | 4 | +140.2% | n/a | +5.9¢ | median 439 dollars | not enough data | new rule |
| Kalshi game winner when a goalie is pulled | 34 | +16.1% | -22.3% to +57.6% | +3.7¢ | median 618 dollars | noise | new rule |
| Kalshi game winner after a price jump | 183 | +48.0% | +26.5% to +69.9% | +11.2¢ | the fill is $50 of buys at the ask | real | pooled seasons clear; 2026/27 includes zero, so it stays off |
| Kalshi game winner, period 1 | 108 | +26.4% | +1.2% to +59.2% | +9.5¢ | median 347 dollars | real | report only, the rule is not changed |
| Kalshi game winner, period 2 | 105 | +13.1% | -1.5% to +27.2% | +9.1¢ | median 315 dollars | noise | report only, the rule is not changed |
| Kalshi game winner, period 3 | 83 | +25.1% | +5.5% to +46.6% | +11.9¢ | median 623 dollars | real | report only, the rule is not changed |
| Kalshi game winner, down | 3 | +17.1% | n/a | +12.9¢ | median 59 dollars | not enough data | report only, the rule is not changed |
| Kalshi game winner, tied | 37 | +36.0% | -14.8% to +89.3% | +16.4¢ | median 418 dollars | noise | report only, the rule is not changed |
| Kalshi game winner, up 1 | 176 | +22.1% | +6.4% to +43.7% | +9.4¢ | median 434 dollars | real | report only, the rule is not changed |
| Kalshi game winner, up 2+ | 80 | +12.9% | +1.5% to +23.3% | +8.2¢ | median 294 dollars | real | report only, the rule is not changed |

A power play start on the Kalshi game winner made +13.8% on 41 bets. The range is −10.8% to +40.1% and the close is +5.4¢, so it is noise. 2025/26 was 32 of those bets.

A penalty shot produced 1 bet. A period start produced 4. Both are under the 20-bet line.

A pulled goalie, at any point in the game rather than only the last five minutes, made +16.1% on 34 bets. The range is −22.3% to +57.6% and the close is +3.7¢, so it is noise.

The price jump on the Kalshi tape, taken at the ask, made +48.0% on 183 bets. The pooled range is +26.5% to +69.9% and the close is +11.2¢, so the pooled book is real. 2025/26 was 137 bets at +58.0%, range +33.3% to +90.6%. 2026/27 was 46 bets at +18.2%, range −7.2% to +44.4%. The later season includes zero, so the pre-registered bar keeps it off the paper test.

The time split is a report on the same 296 Kalshi game-winner bets. They add up: 108 in the first period, 105 in the second, 83 in the third, and by the side we bought, 3 trailing, 37 tied, 176 up one, 80 up two or more. The second period's range includes zero. A one-goal lead is most of the book. A cell that clears the range does not change the frozen 8-cent bid, and none of these cells joins the paper test.

Worth adding to the paper test: none. The two game-winner books are one edge, and the period winner, the open period total, and the −1.5 are separate edges that are already on the paper test. The price jump is the only new row that is real on the pooled seasons, and 2026/27 still includes zero.
