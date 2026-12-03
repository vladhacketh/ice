# Second wave, frozen before these bets were scored

These rules were written on 3 December 2026, before this wave counted a bet. The numbers below are not moved after the returns come back. Scoring code is `backtest/edge_hunt_wave2.py`. A bug fix may change how a file is read. It may not change a cutoff, a fee, a line, or the verdict rule.

This is research only. Nothing here is sent as an order. `web/` and the workflows are not edited. The goal alert, the puck-line paper log, and the two paper strategies already on the nightly watcher stay as they were. The first study's cutoffs in `studies/edge-hunt-live-rules.md` stay as they were.

## The entry

This is the resting bid from the first study, the one that filled on the Polymarket game winner. The parenthetical "bid fair minus 8 cents for 60 seconds" is that bid. The 45 second wait is the same wait: it is how long the public feed takes before we are allowed to act. It is not swept.

- Regulation goals only, on the ESPN wall clock.
- If another regulation goal lands within 120 seconds, this goal is not an order.
- We act 45 seconds after the goal. The bid is the fair price minus 8 cents. It lives 60 seconds and it dies at the end-of-game wall clock.
- A side is posted only when the last trade of that side in the previous 180 seconds is more than 8 cents under the fair price, and the bid is between 5 and 95 cents. If both sides qualify, post the wider gap.
- A fill is later trades of that side at or below the bid, buys and sells, adding up to at least $50. The price is the average paid on the first $50 of those trades. The fill price has to sit between 5 and 95 cents.
- One bet per game: the earliest fill. A goal that does not fill does not block a later goal.
- The closing line is the last trade of our side five minutes after the fill, or the last trade before the horn if the game ends first, minus the fill price. A bet with no such trade has no closing line. Closing line is not used to choose the bet.
- Median size at the bid is the median, across fills, of the dollars that printed at or below the bid inside the window. It is not capped at $50.

## Already decided

Do not post a side whose fair price, from the model below, is 0 or 1. The other side of that same contract is then 1 or 0, so it is not posted either. This is the whole of the rule. A side that is merely likely is still allowed.

That drops a full-game over once the score has already locked it. A 3-3 game locks over 6.5, because every path ends at 7 or more: a further regulation goal adds at least one, and a game that stays tied gets exactly one goal in overtime or the shootout. A team over 3.5 is locked once that team already has 4 goals. A moneyline is locked when the model says the game is already over. A puck line of -1.5 is not locked by a lead, because the other team can still score.

## Lines

These lines were already frozen before this wave, and they are not picked from this wave's profit.

- Full-game total: over 6.5. That is the headline total in `backtest/lines.py`. The 5.5 line is not this bet.
- Puck line: -1.5. One market per game, the home team's if that market exists, otherwise the away team's. A +1.5 market is not this bet.
- Team total: over 3.5, the line the earlier team-total test already used. Both teams are posted. The earlier fill is the one bet for the game. If both fill on the same second, the home team comes first.

Kalshi's ticker suffix is not the line. On 1 December 2025 the total ticker ending in `-6` is over 6.5, and on 2 December 2026 the total ticker ending in `-7` is over 6.5. The market is the one whose published strike is the line above. The same is true of the spread and the team total: take the strike, not the suffix.

## Where the markets are

Checked on the public files before any bet was counted, on 3 December 2026:

- Kalshi full-game winner: `KXNHLGAME`. Both seasons. The trade tape from the first study is reused.
- Kalshi full-game total: `KXNHLTOTAL`. Present by 1 December 2025. Not present for the 15 October 2025 Chicago at St. Louis game, so early-season games may have no total. A missing market is not a loss.
- Kalshi puck line: `KXNHLSPREAD`. Same coverage note as the total.
- Kalshi team total: `KXNHLTEAMTOTAL`. The public event list on this date is the 2026/27 games, starting 29 September 2026, 447 events. There is no 2025/26 team-total event. That is a fact about the files, not a result.
- Polymarket full-game total and puck line: the event's `totals` market at 6.5, and the `spreads` market whose question says -1.5. The numeric line field is not used for the puck line, because one game lists it as 1.5 and another as -1.5 for the same -1.5 question.

An incomplete trade tape is dropped. It is not counted as a loss. The tape window is the same one the first study used: six hours before the opening faceoff to six hours after.

## Fair price

The fair price is the live model already frozen in `backtest/live.py`, with the manpower read in the order the 13 December 2025 sample confirmed (`1541` is the away team on the power play). `live.py` itself is not edited. Strength is the number that makes a 0-0 game, 60 minutes out, match the last home price before the opening faceoff. Rates stay at 2.9, 1.8, 0.55, 1.6, 3.0, and the two-minute special stretch.

Remaining regulation goals are the Poisson pair that model already uses. Overtime and the shootout are not a second Poisson. The published contracts say a shootout adds one goal to the winner, and overtime is sudden death, so a game that is tied at the end of regulation gets exactly one extra goal.

- Moneyline fair is that model's win probability.
- Over 6.5 fair is the chance the final total is 7 or more. The final total is the regulation goals, plus one when regulation ends tied.
- Home -1.5 fair is the chance the regulation margin is 2 or more. A regulation tie ends with a one-goal final margin, so it does not cover. Away -1.5 is the mirror.
- A team's over 3.5 fair is the chance that team's final goals reach 4. The extra goal, when regulation ends tied, goes to the overtime winner from the frozen overtime model.

Settlement uses the final score on the NHL game, which includes overtime and counts a shootout as one goal. Over 6.5 wins when the two scores sum to 7 or more. A -1.5 side wins when that team wins by 2 or more. A team over 3.5 wins when that team's score is 4 or more. Polymarket's own text for the 30 November 2026 Flyers at Toronto game says the same thing, including the shootout goal. Kalshi's text for the 2 December 2026 Winnipeg at Utah game says the same thing.

## Fees

Real fees, read from the file before the bet is scored.

Polymarket: the maker fee on that market's own schedule, the formula already in the backtest, `rate × (1 − price)` on a $1 stake. Zero when fees are off. Zero when the schedule says taker only. The 15 October 2025 Chicago at St. Louis total and spread have fees off. The 30 November 2026 Flyers at Toronto total and spread have rate 0.05 and taker only, so a resting bid pays nothing. Rebates are ignored.

Kalshi, from the series file on 3 December 2026:

- `KXNHLGAME` is `quadratic_with_maker_fees`, multiplier 1. A resting bid pays `round up to the next cent of 0.0175 × (1 − price)` on a $1 stake. That is the published maker schedule: a quarter of the 0.07 taker rate. The first study charged this series the taker fee on a resting bid. This wave does not. The series file is why.
- `KXNHLTOTAL`, `KXNHLSPREAD`, and `KXNHLTEAMTOTAL` are `quadratic`, multiplier 1. A resting bid pays nothing. A taker would pay the 0.07 rate. This wave is a resting bid, so the fee is 0.

If a series file disagrees with those four sentences, the file wins and the bet is not retuned. The report says what the file said.

## What is scored

Each row is its own bet. They are not netted.

1. Kalshi full-game moneyline after a goal.
2. Polymarket full-game total, over or under 6.5, after a goal.
3. Kalshi full-game total, over or under 6.5, after a goal.
4. Polymarket puck line -1.5 after a goal.
5. Kalshi puck line -1.5 after a goal.
6. Kalshi team total over or under 3.5 after a goal.

The earlier team-total test is not this row. Its taker bets and its 63 resting bets used a different model, a different clock, and a different fill price. Those numbers are not copied in and they are not retuned.

## Sensitivity

Reported, and not used to change a frozen rule. Not a candidate for the nightly test, whatever it shows.

The row that is re-scored is the Polymarket game-winner resting bid from the first study. One number moves at a time, off the frozen 8 cents and 60 seconds: the gap to 6 cents, the gap to 10 cents, the window to 30 seconds, and the window to 120 seconds. The 45 second wait, the 120 second second-goal skip, the 180 second quote, the fee, and the fill price stay put. The frozen 8 cent, 60 second row is reprinted beside them so a hill can be told from a spike.

The Kalshi period winner and the Kalshi period total also cleared their own bar, on the other study. Their tapes and their walk-forward rates are not in this checkout. A different model would be a different bet, so they are not re-scored here. The report says that in one sentence rather than filling the gap with a substitute.

## How a result is judged

The same bar as the first study. Pool the bets. ROI is the average profit on a $1 stake. The range is the 90% band from redrawing those bets 1,000 times. Under 20 bets that redraw is not run, and the verdict is not enough data. Real means the range sits entirely above zero. Otherwise the verdict is noise.

Seeds, one block, not reused by the earlier studies: 8401 for the Kalshi moneyline, 8402 for the Polymarket total, 8403 for the Kalshi total, 8404 for the Polymarket puck line, 8405 for the Kalshi puck line, 8406 for the team total, then 8411 through 8415 for the frozen reprint and the four sensitivity rows.

If both seasons have their own range and the ranges disagree about the sign, the sentence says so. The verdict stays on the pooled bets.

A row joins the nightly paper test only when its verdict is real, its average closing-line value is positive, and, where both seasons have a range, both of those ranges sit above zero. A sensitivity row does not join. A market that exists in only one season is judged on that season.

Nothing in this file is a suggestion to bet real money.
