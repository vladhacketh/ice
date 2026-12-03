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
