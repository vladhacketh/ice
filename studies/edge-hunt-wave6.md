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

Not scored in this commit.
