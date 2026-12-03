# Wave 6

Research only. No order is sent. `web/` is not edited, and nothing is merged. The rules in this file were committed before any wave 6 bet was counted. A later edit may fix a bad read of a file. It may not move a cutoff, a fee, or which row can qualify.

The two strategies that were held off the paper test are scored again, on the same frozen entry, with the 2026/27 games that have finished since the last study. The new rows are live-market slices the earlier studies did not score. They were checked against `studies/edge-hunt-live.md`, `studies/edge-hunt-live-wave2.md`, and `studies/edge-hunt-pregame.md` before this file was written.

## What was already scored, and is not repeated

- Polymarket power play, pulled goalie in the last five minutes, goal under review, Polymarket price jump, the two-book gap, and the Polymarket game-winner resting bid.
- Kalshi and Polymarket full-game totals, the Polymarket −1.5, the Kalshi team total, and the gap and window checks on the Polymarket game winner.
- Pregame road −1.5, the book gap, back-to-back, road trip, late moneyline fade, period prices before the drop, points, saves, and anytime goals.
- The period winner and the period total after any regulation goal, and the team total after a goal or a pulled goalie.
- Kalshi game winner after a power play starts, after a penalty shot, at a period start, and when a goalie is pulled.
- Kalshi game winner split by period, and split by the side we bought (down, tied, up 1, up 2 or more). That score split is not run again.

## Refresh

2025/26 is a finished season. Its schedule is not fetched again once it is on disk. 2026/27 team schedules are fetched again at the start of the run, even if a copy is already saved, so a game that has since ended is included. A game that is not final is not graded. There is no hand-picked end date. The last game is the latest finished regular-season game the NHL feed lists when the run starts.

A trade tape that is already complete for its window is reused. A game that was not in the previous cache is downloaded. An incomplete tape is dropped. It is not a loss.

## The two strategies, unchanged

Both use the live win model already frozen: the last home price before the opening faceoff, then the score, the clock, and the manpower. The manpower code is read as away goalie, away skaters, home skaters, home goalie. Rates stay at 2.9, 1.8, 0.55, 1.6, and 3.0. A side priced outside 5 to 95 cents is not a bet. One bet per game, the earliest fill. Closing line is the last trade of our side five minutes after the fill, or the last trade before the horn if the game ends first, minus the fill price. It is not used to choose the bet. The bootstrap redraws the bets 1,000 times and reports the 90% band, the same one as the earlier studies.

### Kalshi price jump

This is the price-jump row from the wave 4 rules, pointed at the Kalshi game winner. It is a taker bet.

A jump is a Kalshi home-price trade at least 10 cents away from the previous home trade, when that previous trade is between 30 and 90 seconds older. The jump has to land during regulation. No regulation goal within 120 seconds before it or 120 seconds after it. We act 45 seconds later. The model is the score, the clock, and the manpower on the last play at or before the jump. If that play is more than 180 seconds old, the jump is skipped. Buy the first ask that is more than 8 cents under the model, and only when $50 of buys printed at or below that ask in the next 60 seconds. The fee is the Kalshi taker fee on the game-winner series. The seed stays 8507 for the pooled bets, 8527 for 2025/26, and 8528 for 2026/27, so the closed season is the same redraw as before.

### Kalshi −1.5 puck line

This is the resting bid from the second live study. Regulation goals only. A goal with another regulation goal inside 120 seconds is not an order. We act 45 seconds after the goal. The bid is the fair chance of covering −1.5, minus 8 cents. It lives 60 seconds and it dies at the end-of-game wall clock. A side is posted only when the last trade of that side in the previous 180 seconds is more than 8 cents under the fair price, and the bid is between 5 and 95 cents. If both sides qualify, post the wider gap. Do not post a side whose fair price is 0 or 1. A fill is later trades of that side at or below the bid, buys and sells, adding up to at least $50. The price is the average paid on the first $50. The market is the home team's −1.5 when that market exists, otherwise the away team's. The strike is the listed 1.5, not the ticker suffix. The fee is the maker fee on `KXNHLSPREAD`. The series file said that series is quadratic, which charges a resting bid nothing. If the file says otherwise, the file wins. The seed stays 8405 for the pooled bets, 8425 for 2025/26, and 8426 for 2026/27.

A strategy qualifies only when the 2026/27 book has at least 20 bets and that book's own 90% range sits entirely above zero. That is the bar that kept both of these off the paper test. The pooled range and the closing line are reported beside it. They do not move this bar.

## New rows

Each new row uses the same 1,000-draw band. Under 20 bets, the redraw is not run, and the verdict is not enough data. Real means the pooled 90% range sits entirely above zero. Otherwise the verdict is noise. The closing line is reported and does not change the word. A new row does not join the paper test, and it does not change the frozen 8 cent bid. The seeds below are the pooled redraw. 2025/26 uses that seed plus 100. 2026/27 uses that seed plus 200.

### First goal of the game, and later goals

The book is the Kalshi game-winner resting bid from the second live study: the same 45 second wait, the same bid at fair minus 8 cents for 60 seconds, the same $50 fill, the same maker fee, and the same skip when the fair price is already 0 or 1. The bets are not re-picked. After that book is scored, each bet is labelled by the goal it filled on.

The first regulation goal is the earliest regulation scoring play on the ESPN clock, whether or not that goal was itself an order. A bet is "first goal" when its goal is that play. Every other bet is "later goals". A goal whose score cannot be lined up with the previous goal is in neither row.

Seeds: 8611 for the first goal, 8612 for later goals.

### Score of the game, on the Kalshi −1.5

The Kalshi game-winner score split is the one already published. It is not run again. This split is the refreshed Kalshi −1.5 book, labelled by the score after the goal we filled on. The lead is the gap between the two scores, not the side we bought.

- Tied: the scores are equal.
- Lead of 1: one team leads by exactly 1.
- Lead of 2 or more: one team leads by 2 or more.

Seeds: 8621, 8622, 8623.

### Time left, on the Kalshi −1.5

The same −1.5 bets, labelled by the minutes left in regulation when the goal was scored. The cuts are not the period cuts at 40 and 20 minutes. Those period cells were already published for the game winner.

- 45 minutes or more left.
- 30 minutes up to 45.
- 15 minutes up to 30.
- Under 15 minutes.

A goal on a boundary goes in the higher bucket. 45 minutes is "45 or more". 30 minutes is "30 to 45". 15 minutes is "15 to 30".

Seeds: 8631, 8632, 8633, 8634.

### Home scorer and road scorer

The same Kalshi game-winner bets, labelled by who scored the goal, not by the side we bought. Compare the score on that goal with the previous regulation goal, or with 0-0 when it is the first goal. The home team scored when the home score went up by 1 and the away score did not. The road team scored when the away score went up by 1 and the home score did not. Any other change is in neither row.

Seeds: 8641 for the home scorer, 8642 for the road scorer.

### Favourite scorer and underdog scorer

The favourite is known before the opening faceoff. It is the home team when the last Polymarket home price before the faceoff is above 50 cents, and the road team when that price is below 50 cents. A missing price, or a price of exactly 50 cents, has no favourite, and the bet is in neither row. The scorer is the team from the row above. "Favourite scorer" means that team scored the goal. "Underdog scorer" means the other team did.

Seeds: 8651 for the favourite, 8652 for the underdog.

### Kalshi period winner after a second-period goal

The entry is the period-winner resting bid from the wave 3 rules, unchanged: the Poisson rates frozen from 2024/25, shrunk by the time left in the period, bid at that price minus 8 cents for 60 seconds from the goal, fill at the bid once $50 prints at or below it, maker fee zero. A goal with another regulation goal inside 60 seconds is not an order. A goal with under a minute left in the period is not an order. This row keeps only the fills whose goal was in the second period. First-period and third-period fills are not separate rows. The series exists for 2026/27. A 2025/26 game has no period-winner tape and is absent, not a loss. The seed is 8661.

## Results

Scored once, under the rules above. The feed has 1,312 finished games in 2025/26 and 447 in 2026/27. The latest finished 2026/27 game is 2 December 2026. The 3 December games are still listed as not started, so this refresh added no game. The closed season reprinted on the old seeds: the price jump is 137 bets at +58.0%, and the puck line is 161 bets at +17.3%. Both match the published rows. The series files still say the game winner is `quadratic_with_maker_fees` at multiplier 1, and the puck line is `quadratic` at multiplier 1, so a resting puck-line bid pays no fee.

Neither held-off strategy qualifies. Both are still real on the pooled seasons, and both 2026/27 ranges still include zero. The books are the same 183 and 220 bets as before.

| Idea | Verdict |
| --- | --- |
| Kalshi price jump | real |
| Kalshi -1.5 puck line | real |
| First goal of the game | noise |
| Later goals | real |
| Puck line, game tied | real |
| Puck line, lead of 1 | noise |
| Puck line, lead of 2 or more | real |
| Puck line, 45 minutes or more left | noise |
| Puck line, 30 to 45 minutes left | real |
| Puck line, 15 to 30 minutes left | noise |
| Puck line, under 15 minutes left | noise |
| Home team scored | real |
| Road team scored | real |
| Favourite scored | real |
| Underdog scored | noise |
| Period winner after a 2nd-period goal | noise |

One line each:

- Kalshi price jump: real. 2026/27 range -7.2% to +44.4%, so it does not qualify.
- Kalshi -1.5 puck line: real. 2026/27 range -14.0% to +21.3%, so it does not qualify.
- First goal of the game: noise. 84 bets, +18.6%, range -13.3% to +60.8%.
- Later goals: real. 211 bets, +22.4%, range +11.9% to +34.8%.
- Puck line, game tied: real. 52 bets, +21.7%, range +9.6% to +33.0%.
- Puck line, lead of 1: noise. 129 bets, +8.0%, range -3.9% to +20.2%.
- Puck line, lead of 2 or more: real. 39 bets, +21.5%, range +9.1% to +33.2%.
- Puck line, 45 minutes or more left: noise. 31 bets, +12.7%, range -11.0% to +36.9%.
- Puck line, 30 to 45 minutes left: real. 36 bets, +24.0%, range +4.3% to +42.9%.
- Puck line, 15 to 30 minutes left: noise. 42 bets, +18.7%, range -1.5% to +36.7%.
- Puck line, under 15 minutes left: noise. 111 bets, +8.6%, range -2.6% to +20.2%.
- Home team scored: real. 154 bets, +23.3%, range +4.9% to +46.4%.
- Road team scored: real. 141 bets, +19.2%, range +4.4% to +34.2%.
- Favourite scored: real. 133 bets, +32.8%, range +9.3% to +62.3%.
- Underdog scored: noise. 155 bets, +10.3%, range -0.8% to +23.0%.
- Period winner after a 2nd-period goal: noise. 45 bets, +12.8%, range -0.2% to +24.8%.

| Idea | Bets | ROI | 90% range | CLV | 2025/26 | 2026/27 | 2026/27 qualifies |
| --- | ---: | ---: | --- | ---: | --- | --- | --- |
| Kalshi price jump | 183 | +48.0% | +26.5% to +69.9% | +11.2c | 137 bets, +58.0%, +33.3% to +90.6% | 46 bets, +18.2%, -7.2% to +44.4% | no |
| Kalshi -1.5 puck line | 220 | +13.7% | +5.1% to +21.2% | +8.9c | 161 bets, +17.3%, +8.5% to +26.6% | 59 bets, +3.7%, -14.0% to +21.3% | no |
| First goal of the game | 84 | +18.6% | -13.3% to +60.8% | +9.9c | 76 bets, +20.2%, -14.6% to +70.0% | 8 bets, +3.0%, n/a | not a candidate |
| Later goals | 211 | +22.4% | +11.9% to +34.8% | +10.1c | 184 bets, +20.1%, +8.1% to +32.1% | 27 bets, +38.4%, +5.9% to +72.0% | not a candidate |
| Puck line, game tied | 52 | +21.7% | +9.6% to +33.0% | +9.3c | 38 bets, +31.6%, +21.3% to +41.6% | 14 bets, -5.2%, n/a | not a candidate |
| Puck line, lead of 1 | 129 | +8.0% | -3.9% to +20.2% | +7.4c | 85 bets, +9.1%, -6.8% to +25.6% | 44 bets, +6.0%, -15.6% to +26.9% | not a candidate |
| Puck line, lead of 2 or more | 39 | +21.5% | +9.1% to +33.2% | +13.5c | 38 bets, +21.4%, +7.2% to +33.3% | 1 bet, +25.3%, n/a | not a candidate |
| Puck line, 45 minutes or more left | 31 | +12.7% | -11.0% to +36.9% | +10.8c | 30 bets, +8.0%, -14.4% to +31.5% | 1 bet, +156.4%, n/a | not a candidate |
| Puck line, 30 to 45 minutes left | 36 | +24.0% | +4.3% to +42.9% | +9.4c | 30 bets, +39.5%, +20.8% to +57.0% | 6 bets, -53.7%, n/a | not a candidate |
| Puck line, 15 to 30 minutes left | 42 | +18.7% | -1.5% to +36.7% | +10.6c | 34 bets, +23.6%, +2.4% to +45.0% | 8 bets, -2.0%, n/a | not a candidate |
| Puck line, under 15 minutes left | 111 | +8.6% | -2.6% to +20.2% | +7.7c | 67 bets, +8.4%, -5.5% to +22.1% | 44 bets, +9.1%, -11.8% to +28.6% | not a candidate |
| Home team scored | 154 | +23.3% | +4.9% to +46.4% | +9.2c | 141 bets, +22.7%, +2.4% to +48.4% | 13 bets, +30.5%, n/a | not a candidate |
| Road team scored | 141 | +19.2% | +4.4% to +34.2% | +11.0c | 119 bets, +17.1%, +1.0% to +34.1% | 22 bets, +30.2%, -9.7% to +71.0% | not a candidate |
| Favourite scored | 133 | +32.8% | +9.3% to +62.3% | +10.0c | 122 bets, +36.3%, +11.2% to +66.9% | 11 bets, -5.6%, n/a | not a candidate |
| Underdog scored | 155 | +10.3% | -0.8% to +23.0% | +9.9c | 134 bets, +5.9%, -6.3% to +18.8% | 21 bets, +38.1%, +4.6% to +77.6% | not a candidate |
| Period winner after a 2nd-period goal | 45 | +12.8% | -0.2% to +24.8% | +7.8c | 0 bets, n/a, n/a | 45 bets, +12.8%, -0.0% to +25.1% | not a candidate |

Kalshi price jump. 2025/26: 137 bets, +58.0%, range +33.3% to +90.6%, close +12.0c; 2026/27: 46 bets, +18.2%, range -7.2% to +44.4%, close +8.9c Verdict: real.

Kalshi -1.5 puck line. 2025/26: 161 bets, +17.3%, range +8.5% to +26.6%, close +10.2c; 2026/27: 59 bets, +3.7%, range -14.0% to +21.3%, close +5.6c Verdict: real.

First goal of the game. 2025/26: 76 bets, +20.2%, range -14.6% to +70.0%, close +10.1c; 2026/27: 8 bets, +3.0%, range n/a, close +8.4c Verdict: noise.

Later goals. 2025/26: 184 bets, +20.1%, range +8.1% to +32.1%, close +10.1c; 2026/27: 27 bets, +38.4%, range +5.9% to +72.0%, close +9.7c Verdict: real.

Puck line, game tied. 2025/26: 38 bets, +31.6%, range +21.3% to +41.6%, close +9.7c; 2026/27: 14 bets, -5.2%, range n/a, close +8.5c Verdict: real.

Puck line, lead of 1. 2025/26: 85 bets, +9.1%, range -6.8% to +25.6%, close +9.1c; 2026/27: 44 bets, +6.0%, range -15.6% to +26.9%, close +4.4c Verdict: noise.

Puck line, lead of 2 or more. 2025/26: 38 bets, +21.4%, range +7.2% to +33.3%, close +13.4c; 2026/27: 1 bet, +25.3%, range n/a, close +18.2c. Verdict: real.

Puck line, 45 minutes or more left. 2025/26: 30 bets, +8.0%, range -14.4% to +31.5%, close +10.8c; 2026/27: 1 bet, +156.4%, range n/a, close +10.0c. Verdict: noise.

Puck line, 30 to 45 minutes left. 2025/26: 30 bets, +39.5%, range +20.8% to +57.0%, close +9.7c; 2026/27: 6 bets, -53.7%, range n/a, close +7.9c Verdict: real.

Puck line, 15 to 30 minutes left. 2025/26: 34 bets, +23.6%, range +2.4% to +45.0%, close +10.1c; 2026/27: 8 bets, -2.0%, range n/a, close +12.6c Verdict: noise.

Puck line, under 15 minutes left. 2025/26: 67 bets, +8.4%, range -5.5% to +22.1%, close +10.3c; 2026/27: 44 bets, +9.1%, range -11.8% to +28.6%, close +3.9c Verdict: noise.

Home team scored. 2025/26: 141 bets, +22.7%, range +2.4% to +48.4%, close +9.3c; 2026/27: 13 bets, +30.5%, range n/a, close +7.5c Verdict: real.

Road team scored. 2025/26: 119 bets, +17.1%, range +1.0% to +34.1%, close +11.1c; 2026/27: 22 bets, +30.2%, range -9.7% to +71.0%, close +10.5c Verdict: real.

Favourite scored. 2025/26: 122 bets, +36.3%, range +11.2% to +66.9%, close +10.0c; 2026/27: 11 bets, -5.6%, range n/a, close +9.7c Verdict: real.

Underdog scored. 2025/26: 134 bets, +5.9%, range -6.3% to +18.8%, close +10.2c; 2026/27: 21 bets, +38.1%, range +4.6% to +77.6%, close +7.9c Verdict: noise.

Period winner after a 2nd-period goal. 2025/26: no bets; 2026/27: 45 bets, +12.8%, range -0.0% to +25.1%, close +7.8c Verdict: noise.

The game-winner labels are a report on the same Kalshi game-winner resting bid as the second live study: 296 bets, one per game. Home and road add to 295. One bet had a score that did not move by exactly one goal, so it is in neither row. Favourite and underdog add to 288. The other seven had no pre-faceoff price, or a price of exactly 50 cents. The score rows and the clock rows each add up to all 220 puck-line bets. A context row that says real does not join the paper test, and it does not change the frozen 8 cent bid. The second-period row is 2026/27 only. Its low end rounds to zero, so it is noise.
