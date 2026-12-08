# Market making on NHL moneylines

Written on 8 December 2026 from the tapes already stored in this repo. No new prices were bought. Nothing here changes a frozen rule, and nothing is sent to an exchange.

The question was whether quoting both sides of a game, a few cents around our own fair price, earns the spread. The public reward programs were checked the same day, from the pages and the public APIs, and they are not what pays this book.

## The quote

Each side is $25. The bid is our fair price minus X, and the ask is our fair price plus X. X is 2, 3, or 5 cents. A quote is filled only when a later real trade crosses it, and the fill is at our quote. A trade that prints through the quote does not give us a better price than the quote we were resting. Buys and sells both count. The same trade cannot fill both sides. When fair moves by a cent, the old quote comes off and a fresh $25 is posted if the cap still allows it.

Before the game, fair is the previous home trade. There is no model in that book, so a profit there is the spread. During the game, fair is the same win model the other paper rows use, from the last score, clock, and manpower we would have known at that second. The two books do not share a position.

Quotes come off for N seconds after a goal, and after a print that is 10 cents away from the last print at least 5 seconds older. N is 0 (leave them up) or 60 seconds. That pair was fixed before the results were read.

The inventory cap is the most the open position can still lose: the premium of a long, or the unpaid part of a short. The caps are $25, $50, and $100. Hold keeps the shares to the final score. Flatten crosses out at the last trade in that window and pays the taker fee. Fees are the ones stored on each old game. Today's sports fee is not pasted onto old games. On Kalshi, a maker pays a quarter of the taker fee.

The 90% range is 1,000 redraws of the game-nights, the same bootstrap the other studies use. Under 20 nights there is no range. The price check, called CLV below, is the home price 300 seconds after the fill. It is not the final score.

## What was measured

1,787 finished regular-season games are on the cached schedules. 1,715 had a Polymarket tape and an opening price we could use. 1,687 of those also had a Kalshi tape. Two games had no ESPN clock, 69 had no tape, and one had no usable open.

| Book | Season | Games | Nights |
| --- | --- | --- | --- |
| Polymarket | 2025/26 | 1,240 | 160 |
| Polymarket | 2026/27 | 475 | 66 |
| Kalshi | 2025/26 | 1,240 | 160 |
| Kalshi, in the game | 2026/27 | 442 | 63 |

The full grid is in `studies/market-maker.json`. The rows below are the ones that decide the question. Money is dollars. A range in parentheses is the 90% band.

| Quote | 2025/26 hold | 2025/26 ROI | 2026/27 hold | 2026/27 ROI |
| --- | --- | --- | --- | --- |
| Polymarket, before the game, 2c, no pull, $25 | +909.86 | +10.75% (+1.06% to +17.54%) | +33.40 | +6.28% (−24.43% to +39.33%) |
| Polymarket, in the game, 5c, no pull, $25 | +7,144.30 | +23.26% (+22.16% to +32.91%) | −1,088.54 | −9.69% (−14.90% to −3.52%) |
| Kalshi, in the game, 5c, no pull, $25 | +8,893.41 | +28.88% (+27.04% to +43.50%) | −2,051.11 | −18.91% (−21.83% to −7.04%) |
| Kalshi, in the game, 5c, pull 60s, $25 | +2,354.83 | +8.04% (+6.44% to +16.44%) | −1,826.07 | −17.59% (−23.26% to −7.47%) |
| Kalshi, in the game, 2c, no pull, $25 | −2,931.35 | −9.49% (−11.98% to +2.95%) | −5,660.95 | −51.57% (−53.64% to −35.89%) |

The 5 cent Kalshi row with no pull and a $25 cap is the one 2025/26 picked. It had the highest 2025/26 band that sat fully above zero. Its 2026/27 numbers are the only holdout that cell gets. They were not used to pick a different width.

## The cell 2025/26 picked

Kalshi, during the game, 5 cents either side, quotes left up through goals, $25 of risk.

| | 2025/26 | 2026/27 |
| --- | --- | --- |
| Nights | 160 | 63 |
| Fills | 19,643 (8,920 buys, 10,723 sells) | 17,718 (8,412 buys, 9,306 sells) |
| Fill rate | 16.23% of the dollars we posted | 19.40% |
| Hold to the final score | +$8,893.41 | −$2,051.11 |
| Flatten at the last trade | +$9,615.06 | −$2,057.45 |
| Per game / per night | +$7.17 / +$55.58 | −$4.64 / −$32.56 |
| ROI on capital at risk | +28.88% | −18.91% |
| 90% ROI range | +27.04% to +43.50% | −21.83% to −7.04% |
| 90% dollar range, per night | +$44.55 to +$66.36 | −$46.43 to −$19.66 |
| Price 5 minutes later | +6.23c (+5.45c to +6.94c) | +1.17c (+0.32c to +2.32c) |
| P&L in the 60s after a goal | +$7,180.74 on 10,613 fills | +$2,284.00 on 6,691 fills |
| P&L on the other fills | +$1,712.68 on 9,030 fills | −$4,335.12 on 11,027 fills |
| Spread dollars | +$24,452.91 | +$10,245.31 |
| Model dollars | −$10,668.91 | −$10,247.36 |
| Most one game could still lose | $25.00 | $25.00 |
| Worst game path / portfolio drawdown | $745.85 / $198.85 | $479.30 / $2,223.11 |

The spread dollars are exactly the 5 cents we quoted, times the shares. The model dollars are the final score against that same fair price. They add up to the result before fees.

In 2025/26 the quoted 5 cents was larger than the model's mistake, so the book made money. In 2026/27 the model was wrong by the whole 5 cents. The quote and the model cancelled, and the book lost $2,051. The loss is not a few unlucky games: the 90% range sits entirely below zero.

The 60 seconds after a goal were the good fills in both seasons. In 2026/27 those fills made $2,284 and every other fill lost $4,335. Pulling the quotes for 60 seconds after a goal or a 10 cent jump cut the 2025/26 profit from $8,893 to $2,355, and the 2026/27 book still lost $1,826. Leaving the quotes up through a goal is where the old season made its money. It does not survive this season.

Flattening at the last trade does not save it. The 2026/27 flatten is −$2,057, and that range is −22.45% to −7.23%.

## What drives the result

Before the game, fair is the last trade, so there is no model to be right or wrong. The 2 cent Polymarket quote made $909.86 in 2025/26, $0.73 a game, and the range sat above zero. This season it has 38 fills and has made $33.40. The range runs from −24.43% to +39.33%, and flattening those fills loses $19.44. The spread is real and small. It is not a book.

During the game the quote is around the model, not around the market. Both sides do fill, so this is not a one-way bet, but the model is what sets the price. When the model is 5 cents too high, the 5 cent quote gives the edge back. That is what 2026/27 did. The spread is not a separate profit sitting on top of a good model. The model has to be closer to the final score than the width of the quote, and this season it was not.

A tighter quote is worse. The 2 cent Kalshi quote lost money in both seasons. The 2026/27 loss is $5,660.95, and the range is −53.64% to −35.89%.

## Rewards

These quotes would not have been paid by either public program.

Polymarket liquidity rewards, read on 8 December 2026 from `GET https://clob.polymarket.com/rewards/markets/current` with the query NHL. The formula and the rules are at <https://docs.polymarket.com/programs/liquidity-rewards>. An order scores `((max spread − your spread) / max spread)²`, times an in-game multiplier the page names and does not give a number for. Two-sided quotes are preferred. The book is sampled once a minute. Your payout is your share of that market's daily pool. The docs say an empty configuration is not a reward.

The pull returned 1,667 NHL markets. The 41 game moneylines (8 to 12 December) all have an empty reward configuration, a minimum size of 50 shares, and a maximum spread of 4.5 cents. Their daily pools add up to $0. A 5 cent quote is outside 4.5 cents, so it would not score even if a pool existed. A $25 quote is 50 shares only at 50 cents. Above that price it is under the 50-share minimum.

The markets that do have a pool are futures and awards, not games. 192 of them pay $277.68 a day in total. The median daily pool is $0.85. The largest single line in the pull was $11 a day on a Vezina market, minimum 20 shares. We did not quote those.

Polymarket's maker rebate is a separate program: <https://docs.polymarket.com/programs/maker-rebates>. Sports taker fee 0.05, maker fee 0. The rebate is 0% until 30-day weighted maker volume reaches $200,000. Weighted volume is shares times price times one minus price, which is smaller than the dollars filled. The busiest 30 calendar days in any cell of this grid filled $99,471.37. That is under $200,000 before the weight, so the rebate on these quotes is $0.

Kalshi's public liquidity program is `GET https://external-api.kalshi.com/trade-api/v2/incentive_programs`, described at <https://docs.kalshi.com/api-reference/incentive-programs/get-incentives> and <https://help.kalshi.com/en/articles/13823851-liquidity-incentive-program>. `period_reward` is in centi-cents. On 8 December 2026 the active list had 5,401 liquidity programs. NHL game moneylines, series `KXNHLGAME`, had zero. The only NHL programs were season props: 41 markets of 40-goal scorers, $100 each, $4,100 in total, and 30 markets of 90-point scorers, $100 each, $3,000 in total. Every one of them asks for 1,000 contracts on a side before a snapshot counts. A $25 quote is about 50 contracts at 50 cents. It does not turn a snapshot on, and there is no game-moneyline pool to share.

The designated market-maker program is an approval, not a posted pool: <https://help.kalshi.com/en/articles/13823819-how-to-become-a-market-maker-on-kalshi>. `KXNHLGAME` is on the covered list, with a quoting presence described as 98% of each hour. Reduced fees and position limits are conditional on a review. The page does not publish a fee cut or a dollar reward for NHL games.

## Why this is not a frozen rule

A new paper rule needed 2026/27 to have at least 20 nights, and the profit range or the 5-minute price range to sit fully above zero, on the cell 2025/26 had already picked.

That cell has 63 nights. The profit range sits fully below zero, for holding and for flattening. The 5-minute price range sits above zero, at +0.32 cents to +2.32 cents. That does not pay a book that is still holding the shares at the end of the game and has lost $2,051.11, with every redraw of those nights still a loss.

One other 2026/27 cell, Polymarket in the game at 3 cents with a 60 second pull and a $100 cap, has a night-by-night ROI range of +0.26% to +11.05%. It made $88.78. Its dollar range is −$26.71 to +$27.21 a night, its 5-minute price range includes a loss, and flattening it loses $786.84. It was not the cell 2025/26 picked. It is not a rule.

No `market maker` row was added to the README. No runner was added.
