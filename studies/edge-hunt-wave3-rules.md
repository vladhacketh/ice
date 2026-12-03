# Wave 3 rules

These bets were written down before any of them were scored. The thresholds do not move after the results are in. The six bets in `studies/edge-hunt-rules.md` and the six in `studies/edge-hunt-wave2-rules.md` stay as they were scored. This file does not change their clocks, their gaps, or their numbers.

A 1-hour or 15-minute entry is a new bet, not a fallback for a clock that already failed. Wave 2 counted how many games had a fresh trade at 1 hour and did not bet that clock. Those counts are not a result, and they are not reused here to pick a winner.

The same band, bootstrap, and verdict apply. The side we buy has to be priced from 5 to 95 cents. The range is the existing 1,000-draw bootstrap. Real means at least 100 bets, the 90% range above zero, and a positive average closing-line value. Otherwise noise. Fewer than 100 bets is not enough data. Several bets can fall in one game. The bootstrap redraws bets, the same way the earlier waves did.

Seeds, in order: 8301 through 8315.

## Price and fee

A pregame bet takes the last trade at or before the clock, strictly before puck drop, and no more than 3 hours old. One hour before puck drop therefore needs a trade between 4 hours and 1 hour before the drop. Fifteen minutes needs a trade between 3 hours 15 minutes and 15 minutes before the drop. The close, used only for closing-line value, is the last trade before puck drop with no age limit. If that trade is the entry, closing-line value is zero. Flat $1. Profit is the contract payoff minus the Kalshi quadratic taker fee. Every series in this file is `quadratic` with multiplier 1, which charges the taker and not the maker. Liquidity is the contracts traded in the entry minute.

An in-game bet does not take that trade. It rests a bid at the model's probability minus 8 cents, and it leaves the bid up for 60 seconds. The bid itself has to sit between 5 and 95 cents, or there is no order. The bet exists only when later trades, after the event and at or before 60 seconds, print that side at or below the bid and the dollars on those prints add up to at least $50. Dollars are contracts times that side's trade price. The fill price is the posted bid, not a better print. The maker fee is zero. Closing-line value is the side's last trade after the fill and at or before the earlier of these: 5 minutes after the event, the next regulation goal, and the end of the period for a period contract or the end of regulation for a team total. If there is no such trade, closing-line value is zero. Flat $1 at the bid.

Both directions are posted. Buying yes bids the model's yes probability minus 8 cents. Buying no bids one minus that probability, minus 8 cents. A single print cannot fill both, because the two bids sum to 84 cents and the two trade prices sum to a dollar. When two different markets both fill, the earlier fill is the bet. A tie on the clock goes to the home side, then the away side, then the tie, and yes before no.

## The model

The pregame rates are the wave 2 split, unchanged. The usual-goalie walk-forward win probability is turned into a home rate and an away rate that add to 7,707/1,312. A period uses that pair times the 2024/25 share of regulation goals: 2,274, 2,623, and 2,810 out of 7,707. Nothing in the split is fit on 2025/26 or 2026/27.

After a regulation goal, only the score and the clock change those rates. Manpower does not. The goal that just happened is included in the score. Time left comes from the ESPN clock, which runs from 0:00 at the start of a period to 20:00 at the end. The remaining period rate is the full period rate times the minutes left in that period, divided by 20. Goals still to come are Poisson with that remaining rate, and the mean is allowed to be zero. The period winner is who has more goals once those are added to the goals already scored in that period. The period total is the chance the period ends at 2 or more, which is the frozen 1.5 line. A team total uses the full-game rate times the minutes left in regulation, divided by 60, plus the goals that team has already scored in regulation. Overtime and the shootout are not added. The arrival rate is uniform. It is not fit on the games being scored.

The pulled-goalie bet is the exception that uses manpower. For the next 2 minutes, or until regulation ends if that is sooner, the team that pulled its goalie scores at 1.6 times its base rate and the other team scores at 3.0 times its base rate. Those two numbers are the published empty-net rates in the in-game study. They are not refit here. The rest of the remaining regulation time uses the base rate. Two Poisson stretches add, so the total is one Poisson with the summed mean.

A pregame third-period winner is still not a bet. The score is not known before the drop, and the split does not know it. An in-game third period is a bet, because the score and the clock are known when the goal happens.

## Settlement

A period contract counts only goals in that period. Grade it from the play-by-play. A team total includes overtime, and a shootout win counts as one goal, which is the published final score. The model for that total still stops at the end of regulation, as written above. A save is a shot on goal faced minus a goal allowed, in regulation or overtime, not the shootout. The Kalshi rule for the sample save market is the named goalie's saves, and a goalie who is active but never enters is voided at the last price. An anytime goal is a goal in regulation or overtime, not the shootout.

If Kalshi posts a firm yes or no and it disagrees with that count, drop the bet. A missing period or team-total result uses the count. A player or goalie market with no firm yes or no is dropped.

## Which games

Period markets, team totals, and goalie saves exist for the 447 finished 2026/27 games. The in-game bets are those games. Anytime goals exist from December 2025, so that bet uses 2025/26 and 2026/27. The NHL feed has no wall clock. The in-game bets use the ESPN public summary, joined on the date and the two teams. A game with no ESPN wall clock is skipped.

## 1 and 2. First-period winner, at two clocks

One bet per game. Home and away both need a fresh trade, or the game is not a candidate. The tie is a candidate only when it also has one. Bet the side where the model's probability and the price differ by the most, and only if that gap is at least 5 cents. Buy the side the model has higher. Seed 8301 is 1 hour. Seed 8302 is 15 minutes. These are not the wave 2 bet, which required the tie and stopped at 6 hours.

## 3 and 4. First-period total, over 1.5, at two clocks

The same 1.5 line as wave 2. Over means 2 or more goals in the first period. Buy yes or no, whichever the model beats by at least 5 cents. One bet per game. Seed 8303 is 1 hour. Seed 8304 is 15 minutes.

## 5 and 6. Team total, over 3.5, at two clocks

The same 3.5 line and the same full-game rate as wave 2. Both teams need a fresh trade. Bet the one with the larger gap, if that gap is at least 5 cents. One bet per game. Seed 8305 is 1 hour. Seed 8306 is 15 minutes.

## 7 and 8. Goalie saves, at two clocks

The usual starter is the goalie who started the most of his team's recent games, the same definition the win model already uses: last 15 starts, at least 3 on record, ties to the goalie who started more recently. Tonight's starter is not in that list. He is matched to a Kalshi market by team code and sweater on the dressed list. Two players with the same sweater on that team are skipped.

A start is a game in which he faced his team's first shot. Saves on that start are the shots on goal he faced minus the goals he allowed, regulation and overtime. The 2024/25 prior, counted before any save price was read, is 64,746 saves in 2,624 starter-games. The shrunk mean is that rate times 8 games, added to his own saves, divided by his starts plus 8. Eight games is the same length as the published goal prior. It is not fit on a price.

The line is the listed strike closest to that mean. A tie takes the lower strike. The line is not chosen by volume. Over is a Poisson probability of more saves than the strike, and the mean is not floored at 0.05. One bet per game: the usual starter, home or away, with the larger gap of at least 5 cents. A game with only one of those goalies priced can still be that bet. Seed 8307 is 1 hour. Seed 8308 is 15 minutes.

## 9. Anytime goal, 1 hour

The published shrinkage is 0.10 goals per game and 8 games. The chance of a goal is one minus e to the minus that mean. It is not refit. One dressed skater per game: the highest shrunk rate among skaters who have a listed 1+ market and at least one prior dressed game. A tie goes to the smaller player id. The price is not used to pick him. Then buy yes or no at the 1-hour trade when the gap is at least 5 cents. This is the only clock for this bet. Seed 8309.

## 10. Period winner after a regulation goal

The period is the one the goal was scored in, including the third. One bet per goal. Skip the goal when another regulation goal lands inside the 60 seconds, or when under a minute is left in the period, so the bid would still be up after the period. The Poisson is the remaining-time update above. The fill is the resting bid. Seed 8310.

## 11. Period total after a regulation goal

The same goals and the same skip. The market is that period's over 1.5, the line already frozen. A period that already has 2 goals has probability 1 of staying over, and the bid is 92 cents when that sits in the band. Seed 8311.

## 12. Team total after a regulation goal

The same goals and the same skip, except the minute left is a minute left in regulation. Both teams' over 3.5 markets are posted. The earlier fill is the bet. Seed 8312.

## 13. Team total when a goalie is pulled

The first time in the third period that the NHL situation code says a team has pulled its goalie for an extra attacker. The code is the one the in-game study already uses: the pulling side has no goalie and at least five skaters, and the other goalie is still in. The wall clock is the ESPN play at that elapsed time. One bet per game. Skip it when under a minute is left in regulation, or when a regulation goal lands inside the 60 seconds. The rate is the empty-net stretch above, then the base rate. Both teams' over 3.5 markets are posted. Seed 8313.

## What this file does not bet

Second-period and third-period totals before the drop are not separate rows. The in-game total covers the period the goal was scored in. A pregame second-period winner is not a new row either. Wave 2 already scored it at 12 and 6 hours, and this wave's new winner rows are the first period, which is the market the late clock can actually fill. Futures, awards, and shots stay unscored. The home minus-1.5 fade and the goal alert stay on their own logs.
