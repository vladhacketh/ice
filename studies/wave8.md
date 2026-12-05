# Wave 8 rules

Written down before any of these bets were scored. Not scored in this commit. The thresholds below do not move after the results come back. Nothing here changes the goal alert, the resting bid, the price jump, the puck line, or the period markets already on the paper watcher.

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
