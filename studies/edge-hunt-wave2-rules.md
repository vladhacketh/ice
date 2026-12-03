# Wave 2 rules

These bets were written down before any of them were scored. The thresholds do not move after the results are in. The six bets in `studies/edge-hunt-rules.md` stay as they were scored. This file does not change them.

The same price, fee, band, bootstrap, and verdict rules apply. Last trade at or before the clock, strictly before puck drop, and no more than 3 hours old. The close, used only for closing-line value, is the last trade before puck drop with no age limit. If that trade is the entry, closing-line value is zero. Flat $1. The side we buy has to be priced from 5 to 95 cents. Profit is the contract payoff minus the Kalshi quadratic taker fee for that series. Liquidity is the contracts traded in the entry minute. The range is the existing 1,000-draw bootstrap. Real means at least 100 bets, the 90% range above zero, and a positive average closing-line value. Otherwise noise. Fewer than 100 bets is not enough data.

Seeds, in order: 8201, 8202, 8203, 8204, 8205, 8206.

## What the books actually list

Counted from the market lists only. No price was joined to a result for this section.

Kalshi, settled markets, quadratic fee, multiplier 1:

| Series | What it is | Games | Markets | When | Median contracts |
| --- | --- | ---: | ---: | --- | ---: |
| KXNHL1P | 1st period winner, including the tie | 447 | 1,341 | 30 Sep 2026 – 2 Dec 2026 | 1,252 |
| KXNHL2P | 2nd period winner, including the tie | 447 | 1,341 | same | 513 |
| KXNHL3P | 3rd period winner, including the tie | 447 | 1,341 | same | 654 |
| KXNHL1PTOTAL | 1st period total. 0.5, 1.5, and 2.5 are on all 447 | 447 | 2,213 | same | 1,882 |
| KXNHL2PTOTAL | 2nd period total | 447 | 2,406 | same | 785 |
| KXNHL3PTOTAL | 3rd period total | 447 | 2,398 | same | 409 |
| KXNHL1PSPREAD | 1st period win by over 1.5, both teams | 447 | 1,115 | same | 393 |
| KXNHL2PSPREAD | 2nd period spread | 447 | 1,182 | same | 136 |
| KXNHL3PSPREAD | 3rd period spread | 447 | 1,278 | same | 112 |
| KXNHLTEAMTOTAL | Team goals. 1.5 through 5.5 are on both teams | 447 | 4,470 | same | 429 |
| KXNHLGOAL | Anytime goals, mostly 1+ | 1,436 | 65,523 | Dec 2025 – 2 Dec 2026 | 39 |
| KXNHLFIRSTGOAL | First goalscorer, one contract per player | 1,436 | 40,380 | same | 19 |
| KXNHLPTS | Player points. 1+, 2+, and 3+ | 1,417 | 62,380 | same | 0 (34,540 of the listed markets never traded; median among those that did is 227) |
| KXNHLSAVE | Goalie saves. The line changes by goalie | 445 | 970 | 30 Sep 2026 – 2 Dec 2026 | 633 |

No Kalshi shots series turned up under the names that match shots on goal. Saves are the shot-style prop that exists. Stanley Cup, conference, division, Presidents' Trophy, playoffs, and the award series (Hart, Vezina, Calder, Norris, Richard, Ross, Adams) are listed for 2026/27 and have zero settled markets. Season win totals (`KXNHLWINS`) have none either.

Polymarket's NHL game series is still only 10346: moneyline, totals, and spreads. It has no period market and no player prop. A search for first-period winners, anytime goals, shots, and points does not return a game-level history. Cup, conference, and division futures exist as a few season-long markets, on the order of 8 to 38 outcomes each, not a hundred separate bets.

## The number the win model is turned into

The usual-goalie walk-forward win probability is the existing model (Elo, expected goals, special teams, usual goalie, home, rest). It is the chance the home team wins the game, overtime and shootout included. A period price is not that number. Ties are common in a period.

The conversion is frozen from 2024/25 scores only, before any 2025/26 or 2026/27 period price is read:

- 7,707 regulation goals in 1,312 games. Overtime and the shootout are not in that total.
- Of those goals, 2,274 were in the first period, 2,623 in the second, and 2,810 in the third.
- Split a Poisson pair so the two rates add to 7,707/1,312 and P(home scores more) + half of P(tie) equals the model's game-win probability. Overtime is the coin flip in that half. Home ice is already inside the model, so it is not added again.
- A period uses that pair times the 2024/25 share of goals in that period. The periods are not equal, so one third is not the rule.

Nothing in the split is fit on 2025/26 or 2026/27.

## Clock

Try 12 hours first. A game counts when the markets named in that bet each have a trade no more than 3 hours old at that clock. If that count is under 100 games, use 6 hours the same way. If 6 hours is also under 100, the bet is not enough data and no later clock is tried. The count is games, and it is made before any profit is computed.

## Settlement

A period contract counts only goals in that period. Grade it from the play-by-play. A team total includes overtime, and a shootout win counts as one goal, which is the contract and the published final score. A point is a goal or an assist in regulation or overtime, not the shootout.

If Kalshi posts a firm yes or no and it disagrees with that count, drop the bet. A missing period or team-total result uses the count. A player prop with no firm yes or no is dropped, because a player who dresses and never plays can be voided at the last price.

## 1. First-period winner

One bet per game. At the chosen clock, look at the home market, the away market, and the tie. Drop a side with no fresh trade or a price outside 5 to 95 cents. Bet the remaining side where the model's probability and the price differ by the most, and only if that gap is at least 5 cents. Buy yes when the model is higher. Buy no when the price is higher. Seed 8201.

## 2. Second-period winner

The same bet on the second period, with the second-period goal share. The first period has not been played at a 12-hour or 6-hour clock, so the rate is not updated for what happened in the first. Seed 8202.

The third period is listed and is not a bet. The score changes how teams play, and this split does not know the score.

## 3. First-period total, over 1.5

The 1.5 is the middle line that is listed on every one of the 447 games. Over means 2 or more goals in the first period, from the same Poisson pair. Buy yes or no, whichever the model beats by at least 5 cents. One bet per game. Seed 8203.

## 4. Team total, over 3.5

3.5 is the listed team line closest to half of the 6.5 game total already used in this repo (half of 6.5 is 3.25). The rate is that team's full-game Poisson rate from the split above, not the period share. Look at both teams. Bet the one with the larger gap, if that gap is at least 5 cents. One bet per game. Seed 8204.

## 5. One points prop per game

Anytime goals were already scored, and this does not score them again. First-goal prices need a full roster model, which is not what was frozen here. Shots are not listed. Saves are listed, but the line is a different number for each goalie, so there is no one line to bet.

The prop is 1+ points on Kalshi. The player is chosen before the price is read. He is the dressed skater, not a goalie, with at least one prior game, whose shrunk points rate is the highest on the game among players with a listed 1+ market. A tie goes to the smaller player id. The rate is (points + 8 × 21,189/47,225) / (games + 8). The 21,189 points and 47,225 skater-games are every 2024/25 dressed skater. The 8 games of shrinkage are the length the anytime-goal study already published. The chance of a point is 1 minus e to the minus that rate. Same 5-cent gap, same clock rule, one bet per game. Seed 8205.

## 6. First-period spread, over 1.5

The chance a team wins the first period by 2 or more, from the same period rates. Both teams' 1.5 markets. Bet the larger gap if it is at least 5 cents. One bet per game. Seed 8206.

## What was not taken

Third-period winner and third-period totals, because the score state is not in the model. Second-period totals and spreads, because they are the same conversion as the first period and the six bets are already full. Goalie saves, because the strike is not one number. Anytime goals and first goalscorer, because the anytime study already priced that family and a first-goal model was not frozen here. Futures and awards, because nothing in those series has settled, and a division or a Cup is one race, not 100 bets. Polymarket, because it has no period market and no player prop to bet.
