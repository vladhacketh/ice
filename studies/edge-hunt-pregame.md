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
