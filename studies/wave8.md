# Wave 8 rules

Written down before any of these bets were scored. The thresholds below do not move after the results come back. Nothing here changes the goal alert, the resting bid, the price jump, the puck line, or the period markets already on the paper watcher.

Checked before scoring, on 5 December 2026: Polymarket's NHL game series starts 2 October 2025, and a Kalshi `KXNHLGAME` ticker for 8 October 2024 does not exist. There is no 2024/25 tape to train on. Train is the finished 2025/26 season. Holdout is 2026/27. Kalshi period winner lists already saved, and a fresh historical page, are only September to December 2026. Period rows have no 2025/26 season.

## Shared fill

A resting bid. The bid is the fair price minus 8 cents, left up for 60 seconds, and it dies at the horn named below. It has to sit between 5 and 95 cents. We post a side only when the last trade of that side in the previous 3 minutes is more than 8 cents under the fair price. If two sides qualify, the earlier fill is the bet, and the wider gap breaks a tie. A fill is later trades at or below the bid, buys and sells, adding up to at least $50. The price is the average paid on the first $50. One bet per game per row. A moment that does not fill does not block a later moment of the same row.

The closing line is that side's last trade five minutes after the fill, or before the horn if that comes first, minus the fill price. It is not used to choose the bet. Under 20 bets, the 1,000-draw band is not run.

Polymarket charges that market's own maker fee, which is zero when the file says takers only. Kalshi game-winner resting bids pay the published maker fee, rounded up to the next cent of `0.0175 × (1 − price)` on $1. Kalshi totals and period markets are `quadratic`, so a resting bid pays nothing. A series file that disagrees wins, and the bet is not retuned.

## How a row qualifies

A row is frozen as a new paper strategy only when 2025/26 has at least 20 bets and 2026/27 has at least 20 bets and the 2026/27 band sits entirely above zero. A row with no 2025/26 market does not qualify, whatever 2026/27 does. The word on a season is the old one: real when its band is above zero, noise when the band includes zero, not enough data under 20 bets.

The live fill rate is not the return. It is, among moments that reached a tape, how often a side was already 8 cents under the model, and how often that bid then filled for $50.

## 1. Empty net, trailing by 1 or 2

Third period, five minutes or less on the clock. The first play where the trailing team has pulled its goalie: no goalie, at least five skaters, the other goalie still in, and that team is behind by 1 or 2. The code is read as away goalie, away skaters, home skaters, home goalie, so `1560` is the home goalie pulled. A goal within the next 2 minutes cancels this moment.

We act 45 seconds after that play's ESPN wall clock. The fair price is the live win model, with the empty-net rates already frozen (1.6 for the team that pulled, 3.0 against, for two minutes). The full-game total uses the same rates. Over 6.5 is the chance the final total, including the one overtime or shootout goal when regulation ends tied, is 7 or more. The horn is the end of the game. Rows: Polymarket moneyline, Kalshi moneyline, Polymarket total, Kalshi total.

## 2. Third period after a goal

The period winner and the period total, only after a third-period goal. Same Poisson as the period paper: 2024/25 regulation goals, 7,707 in 1,312 games, and the third period's 2,810 of them. The home and away split is the last Polymarket home price before faceoff, not a refit. Remaining goals shrink with the minutes left. Goals already scored in the period count. The bid opens at the goal's wall clock, not 45 seconds later, matching the period paper. Another goal within 60 seconds cancels it. A winner with under a minute left is not a bet. A total is not a bet once the period already has 2 goals. The horn is the end of the period. Home, away, and tie are posted on the winner. Over 1.5 and under are posted on the total.

## 3. Period start, no goal

The same Poisson at 0-0 with 20 minutes left in that period, at the ESPN period-start clock. No goal is required. The bid opens at that clock for 60 seconds. The horn is the end of that period. One row each for the winner and the total, in each of the three periods.

## 4. Power-play goal, fade the rich side

A regulation goal where the team with more skaters scored, both goalies in. The penalty ends with the goal, so the fair price is even strength at the new score and the clock. We act 45 seconds later. This is a bet only when the scoring side's last trade is more than 8 cents above that fair price. We then bid the other side at its fair price minus 8 cents. A goal within the next 2 minutes cancels it. The horn is the end of the game. Rows: Polymarket and Kalshi.

Seeds, in row order: 8701 through 8714.

## Results

Scored once, on 1,757 games (1,309 in 2025/26, 447 in 2026/27). Period rows use those 447 games. Kalshi period series are `quadratic`, so the resting bid paid no fee. No row qualifies. The bar written above needs 20 bets in 2025/26 and 20 in 2026/27, with the 2026/27 band above zero. Period markets were not listed in 2025/26, so those eight rows cannot qualify.

"8 cents off" is how often a moment had a side already 8 cents under the model. "Filled" is how often that bid then traded $50. A 12-game night uses the 2026/27 bet count divided by the 447 holdout games.

| Idea | 2025/26 | 2026/27 | 2026/27 range | Close | 8 cents off | Filled | Night |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Empty net, Polymarket moneyline | 3, −11.7% | 3, −13.6% | n/a | +2.8c | 3% (23/690) | 1% (6/690) | 0.08 |
| Empty net, Kalshi moneyline | 5, +1.8% | 2, −44.2% | n/a | −2.3c | 2% (13/690) | 1% (7/690) | 0.05 |
| Empty net, Polymarket total 6.5 | 2, −100% | 4, +8.6% | n/a | +20.2c | 11% (68/633) | 1% (6/633) | 0.11 |
| Empty net, Kalshi total 6.5 | 27, +3.2% | 23, +4.0% | −40.6% to +51.2% | +2.7c | 15% (95/639) | 8% (50/639) | 0.62 |
| Third-period winner after a goal | no market | 99, +13.6% | −3.7% to +29.8% | +2.1c | 71% (608/852) | 15% (127/852) | 2.66 |
| Third-period total after a goal | no market | 7, +34.6% | n/a | −1.8c | 40% (163/409) | 2% (7/409) | 0.19 |
| Period 1 winner at the start | no market | 2, +129% | n/a | −14.5c | 6% (27/447) | 2/447 | 0.05 |
| Period 2 winner at the start | no market | 1, −100% | n/a | −10.2c | 5% (22/447) | 1/447 | 0.03 |
| Period 3 winner at the start | no market | 4, +53.0% | n/a | −3.0c | 14% (64/447) | 4/447 | 0.11 |
| Period 1 total at the start | no market | 51, +40.9% | +8.5% to +73.4% | +4.3c | 32% (142/447) | 11% (51/447) | 1.37 |
| Period 2 total at the start | no market | 5, +55.8% | n/a | −4.8c | 15% (65/447) | 5/447 | 0.13 |
| Period 3 total at the start | no market | 0 | n/a | n/a | 8% (36/447) | 0/447 | 0 |
| Power-play goal, Polymarket fade | 2, +140% | 0 | n/a | n/a | 1% (10/1773) | 2/1773 | 0 |
| Power-play goal, Kalshi fade | 2, −17.2% | 0 | n/a | n/a | 0% (6/1773) | 2/1773 | 0 |

The 2025/26 range on the Kalshi empty-net total is −38.0% to +45.4%. Its closing line was +7.6 cents in 2025/26 and +2.7 cents in 2026/27, and both of those bands include zero. Under 20 bets, no band is shown.

**None qualify to freeze.** Ranked by what the holdout actually says:

1. **First-period total at the start** is the only row whose 2026/27 band sits above zero: 51 bets, 26 wins, +40.9%, close +4.3 cents (that drift is +1.4 to +7.0 cents). Every one of those 51 bets was the under, bought around 35 cents when the model said the under was about 48 cents, and Kalshi's own result matches the grade. A 12-game night would expect about 1.4 bets, because the price was 8 cents off on 32% of period opens and $50 filled on 11%. It still does not qualify. There is no 2025/26 listing of this market, and the rule above refuses a row that has only the holdout.

2. **Third-period winner after a goal** has the most bets: 99, 60 wins, +13.6%, but the band is −3.7% to +29.8% and the +2.1 cent close also includes zero. The price is often that far off (71% of moments) and a fill is common (15%), so a 12-game night expects about 2.7 bets. Same problem as the row above, plus the band includes zero.

3. **Empty-net Kalshi total 6.5** is the only row that had a prior season and 20 bets on both sides. Both bands include zero. The moneyline versions of the empty net were 8 cents off on 2–3% of pulls and filled about 1 in 100, which is well under one bet a night. That matches the live nights where the ask almost never sits 8 cents under the model.

4. **Power-play fade and the other period rows** never get to 20 bets. The fade was available on 10 of 1,773 Polymarket power-play goals and 6 of 1,773 Kalshi ones, and 2026/27 filled none. Period-start winners filled 2, 1, and 4 times. The third-period total after a goal was 8 cents off on 40% of moments but $50 printed only 7 times.

