# Pregame edge rules

These six bets were written down before any of them were scored. The thresholds below do not move after the results are in. The home −1.5 fade, the totals model, the moneyline model, the goalie-sit fade, and the post-goal bet are already studies. They are not repeated here.

Seasons are the finished regular-season games in 2025/26 and 2026/27. A game that is not final is not graded. 2024/25 is only used to know what a team did before its first 2025/26 game. Nothing from after the bet time is an input.

The price is the last trade at or before the clock, and strictly before puck drop. On Kalshi a candle whose minute ends after the clock is ignored, the same cutoff the rest of this repo uses. The trade has to be no more than 3 hours old at that clock. If it is older, there is no bet. The close, used only for closing-line value, is the last trade before puck drop with no age limit. If that trade is the entry trade, closing-line value is zero.

Grade with the final score, overtime and shootout included. That is the score the NHL publishes, and the contracts describe the final score. If an exchange posts a firm 0 or 1 and it disagrees with that score, drop the game. A 50-50 resolution is dropped too. A missing exchange result is graded from the score.

Flat $1. The side we buy has to be priced from 5 to 95 cents. Profit is the usual contract payoff on a $1 stake, minus the fee. A price outside that band is not a bet.

Polymarket fee: the market's published taker rate when it has one, charged the same way as the rest of this repo (rate times one minus the price, on a $1 stake). A market that says fees are off is charged zero, because that is what the data shows. A market with no fee field at all is charged the 5 cent schedule (rate 0.05). Maker rebates are ignored. Polymarket's saved history has no trade size. Liquidity is the number of saved prints in the 60 minutes up to the entry. Kalshi fee is the published quadratic taker fee for that series. Kalshi liquidity is the contracts traded in the entry minute.

Closing-line value is the close of the side we bought minus the price we paid. Positive means we beat the close.

The range is the existing 1,000-draw bootstrap (the 50th and 950th of the 1,000 means). A verdict needs at least 100 bets. Real means that 90% range sits above zero and the average closing-line value is positive. Otherwise the bet is noise. Fewer than 100 bets is not enough data.

Seeds, in order: 8101, 8102, 8103, 8104, 8105, 8106.

## 1. Road −1.5 fade, Polymarket

Bet only when the event lists a −1.5 for both teams. The old study took the home line whenever it existed, so the road line on these games was never that bet. Buy No on the road team's −1.5 at the 24-hour trade. No means the road team does not win by 2 or more.

## 2. Road −1.5 fade, Kalshi

The same bet on Kalshi's "wins by over 1.5 goals" market for the road team, and only when the home team has that market too. The strike is the listed 1.5, not a guessed ticker suffix, because the suffix changed between seasons. Same 24-hour clock, same No, same settlement rule. The published series fee is charged. One bet per game.

## 3. Book gap on over 6.5

At 24 hours, compare Polymarket's over 6.5 with Kalshi's over 6.5 (listed strike 6.5). Add each book's fee per contract to its price. Buy the over on the cheaper book when the other book's all-in price is at least 5 cents higher. One bet per game. Do not also buy the under. Over means 7 or more goals. If either book posts a firm result that disagrees with the score, drop the game.

## 4. One-sided back-to-back

A back-to-back is a final game on the previous calendar day. When exactly one team played yesterday, buy the other team on the Polymarket moneyline at the 24-hour trade. The away price is one minus the home price, which is how the moneyline study prices the away side. The announced starter is not an input.

## 5. Road trip, not a back-to-back

Buy the home team at the 24-hour moneyline when all three of these are true. The away team's previous game was also on the road. That game was 2 or 3 days earlier, so this is not a back-to-back. The home team did not play yesterday. Same away-price convention as the back-to-back bet.

## 6. Fade a late moneyline move

On the Polymarket home price, subtract the 6-hour trade from the 1-hour trade. If the home price rose by 4 cents or more, buy the away team at the 1-hour price. If it fell by 4 cents or more, buy the home team at the 1-hour price. A smaller move is not a bet. This is the fade, not the steam. It was chosen because the timing study already showed the price is essentially finished a day out, so a late jump is the move we fade. The 4 cents was set before this bet was scored.

## What was not taken

Polymarket does not list a +1.5. First-goal markets are one contract per player, which is the prop family the anytime-goal study already scored, so they are not a seventh bet. The first-period series does exist for 2026/27, and it is not one of these six. Goalie changes were already scored in the timing study.
