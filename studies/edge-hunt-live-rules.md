# In-game edge rules, frozen before the trades were scored

These rules were written on 3 December 2026, before this study counted a bet. The numbers below are not to be moved after the returns come back. Scoring code lives in `backtest/edge_hunt.py` and uses these same numbers. A bug fix may change how a file is read. It may not change a cutoff.

The live goal alert and the puck-line paper log are not part of this study. Their rules stay as they were.

## What is reused

The win model is the one already frozen in `backtest/live.py`: the last home price before the opening faceoff, then the score, the game clock, and the manpower. Scoring rates stay at 2.9 goals per team per 60 minutes, 1.8 on the power play, 0.55 killing a penalty, 1.6 for the team that pulled its goalie and 3.0 for the team shooting at the empty net, for two minutes, then even strength. Overtime is not bet. The 8 cent gap and the 5 to 95 cent band are the same ones.

The NHL play-by-play has no wall clock. The clock is the ESPN wall clock for the same period and the same game clock, which is the join the goal study already uses. We act 45 seconds after that wall clock. Forty-five is the middle of the 30 to 60 seconds a public feed actually takes. It is the only delay. It is not swept.

The manpower code is four digits: away goalie, away skaters, home skaters, home goalie. On the 13 December 2025 Oilers at Toronto game (`2025020499`), Toronto's penalty is followed by `1541`, which is Edmonton with five skaters and Toronto with four. `live.py` reads that code the other way around. This study does not change `live.py`. It reads the code in the order the sample confirmed, and then uses the frozen rates.

Utah's NHL name in the feed is Mammoth. The Polymarket page says Utah, and the slug uses `utah`. The home token is the outcome that names the home club, including Utah or Mammoth for UTA. If the names still do not match, the home token is the second one, which is the order these moneylines use. After the run, the average home price has to be higher in games the home team won. If it is not, the tokens are flipped and the bets are thrown out rather than retuned.

## Fee

Each Polymarket bet pays that market's own published fee. The formula is the one already in the backtest: on a $1 stake the fee is `rate × (1 − price)`. The 13 December 2025 Oilers-Maple Leafs moneyline has fees turned off, so its rate is 0. The 30 November 2026 Flyers-Maple Leafs moneyline has fees on, rate 0.05, and the fee applies to takers only. A market with fees off is charged 0, because that is what its file says. A market with a published rate is charged that rate. Maker rebates are ignored.

A resting bid is a maker order. When the schedule says the fee is taker-only, the resting bid pays 0. When the schedule charges everyone, it pays the taker formula.

Kalshi pays its published taker fee on every Kalshi fill, including a resting bid, because this study does not have a separate Kalshi maker schedule.

The verdict uses the fee above. It does not switch to a flat 5 cent charge on a market whose file says the fee is off.

## Fill

We buy only at a price that printed at or after the second we can act, and not after the end-of-game wall clock. The price has to sit between 5 and 95 cents.

For a taker bet, the price is the first buy of that token in the 60 seconds after we can act. The bet counts only when at least $50 of buys printed at or below that price in those 60 seconds. A sale is not a buy. This is the same fill as the goal-execution study, with the delay fixed at 45 seconds.

One bet per game per idea: the earliest moment that fills. A game can still show up in two ideas. Ideas are not netted against each other.

The closing line is the last trade of our side five minutes after the fill, or the last trade before the horn if the game ends first. It is the fill price subtracted from that later price. It is not used to choose the bet.

Polymarket is the book in the verdict, except for the two-book idea, which needs both. Kalshi is scored at the same moments and reported beside the verdict. It does not change the verdict.

## Six ideas

Period starts and intermissions are not one of the six. A period start does not change the score or the manpower, and six was the cap. That choice was made before any return was counted.

### 1. Power play starts or ends

Regulation only. A power play is both goalies in net and one team with more skaters. The moment is the first play that shows the power play, or the first play that shows it is over. If that play is itself a goal, skip it. If any regulation goal falls between that play and 60 seconds after we can act, skip it. The goal study already owns goals.

The model uses the manpower after the change. Buy when the model and the ask differ by more than 8 cents, using the taker fill above.

### 2. Pulled goalie in the last five minutes

Regulation, third period, five minutes or less on the clock. The moment is the first play with one goalie out, the other in, and the team that pulled him sending at least five skaters, or the first play after that with both goalies back. Same goal filter as the power play. Same 8 cent taker fill. The empty-net rates run for two minutes in the model, which is the rate already frozen.

### 3. Goal under review

A review is an NHL stoppage whose reason or second reason contains `chlg` or `video-review`. Those are the reason strings on the public play-by-play (coach's challenges and video reviews). Regulation only. The clock is the ESPN play at that period and that game clock, or the next ESPN play in that period if the clocks miss by a second. Same goal filter, so a review that is really just the goal is left to the goal study. Same 8 cent taker fill. The model uses the score on that play, which is the score the feed was showing, not a guess about how the review ends.

### 4. Price jump with no goal

On the Polymarket home token, a jump is a trade at least 10 cents away from the previous home trade that is between 30 and 90 seconds older. The jump has to land during regulation. No regulation goal within 120 seconds before the jump or 120 seconds after it. We act 45 seconds after the jump. The model is the score, the clock, and the manpower on the last play at or before the jump. If that play is more than 180 seconds old, skip the jump. Same 8 cent taker fill.

### 5. Polymarket versus Kalshi

Once a minute from one minute after the opening faceoff through the end of regulation, compare the two books. Each side of a pair needs its own trade in the previous 60 seconds. Buy the Polymarket home token and the Kalshi away token when those two asks sum to 92 cents or less. Buy the Kalshi home token and the Polymarket away token when those two sum to 92 cents or less. Ninety-two cents is one minus the same 8 cent gap. If both pairs qualify, take the cheaper sum.

We act 45 seconds later. Both legs have to fill, each with the taker rule and each with $50 at or below its own price. The profit is on $1 spent across the pair: the same number of contracts on each leg, so one side pays $1 a contract and the other pays nothing. The fee is the Polymarket fee on the dollars spent there plus the Kalshi taker fee on the dollars spent there.

### 6. Resting bid after a goal

This is the looser goal entry. Regulation goals only. If another regulation goal lands within 120 seconds, this goal is not an order, matching the goal study.

We act 45 seconds after the goal. The limit is the model minus 8 cents on the side we want (the away limit uses one minus the model). We post a side only when the last trade of that token in the previous 180 seconds is more than 8 cents under the model, and the limit is between 5 and 95 cents. If both sides qualify, post the wider gap.

The order is a bid at that limit, not a lift of the ask. It lives 60 seconds, and it dies at the horn. A fill is any later trade of that token at or below the limit, buy or sell, summing to at least $50. The price is the average paid on the first $50 of those trades. That is looser than the taker rule because every print that still clears 8 cents counts toward the $50, not only the size sitting on the first ask.

The Polymarket fee on this idea is the maker fee from the fee section. Kalshi, if it fills the same way, pays the taker fee.

## How a result is judged

Pool every Polymarket bet for the idea (both legs, for the two-book idea). Report how many of those bets fall in 2025/26 and how many fall in 2026/27.

ROI is the average profit on a $1 stake. The range is the 90% band from redrawing those bets 1,000 times, the same redraw already in `backtest/timing.py`. Under 20 bets that redraw is not run.

- **Real** only when that 90% range sits entirely above zero.
- **Noise** when the range exists and includes zero or is below zero.
- **Not enough data** when there are fewer than 20 bets, so there is no range.

The two seasons do not get a second cutoff. If both seasons have their own range and the ranges disagree about the sign, the write-up says so. The verdict stays on the pooled bets.

Nothing in this file is a suggestion to bet real money.
