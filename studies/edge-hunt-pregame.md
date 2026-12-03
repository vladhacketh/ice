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
