# Live paper against the backtest

The puck-line fade tally and the two-night gap are read from `paper/log.json` and `paper/alerts.json` on `ice-paper` at commit `b0daaff` (4 Dec 2026, 08:14 UTC). The backtest counts are the published ones: Polymarket resting bid and price jump in `studies/edge-hunt-live.md`, Polymarket puck line in `studies/edge-hunt-live-wave2.md` (1,757 games scored), and the goal-alert delay rows in `web/execute.json` (1,311 games). Nothing here was resimulated, and the runner was not changed.

## The $1 puck-line fade

Flat $1 on No, the last trade 24 hours before puck drop, Polymarket and Kalshi logged separately. Settled tickets are 2 and 3 Dec. The six 4 Dec tickets are still open, so they are not in the record. Profit is the `profit` field on each ticket. A win is profit above zero. There were no pushes. The log's own summary matches these counts and rounds the return to the same figures. It also says there are too few bets to separate from luck, so there is no range.

| Book | Settled | W-L | Profit on $1 | Return |
| --- | ---: | ---: | ---: | ---: |
| Both | 23 | 16-7 | -$0.0398 | -0.17% |
| Polymarket | 15 | 11-4 | +$0.5180 | +3.45% |
| Kalshi | 8 | 5-3 | -$0.5578 | -6.97% |

By night: 2 Dec was 5 tickets, all wins, +$2.2997. 3 Dec was 18 tickets, 11-7, -$2.3395. The six open 4 Dec tickets are four Polymarket and two Kalshi. Seven Kalshi games are in `missed` because the game had already started, so that 24-hour bet was not backfilled. Their Polymarket twins are in the settled tickets. That is why Kalshi has 8 settled tickets and Polymarket has 15.

## What the two nights actually did

The watcher joined 15 games: 3 on the 2 Dec slate (Tampa Bay at Montreal, Pittsburgh at St. Louis, Winnipeg at Utah) and 12 on the 3 Dec slate. It logged 95 goals. The four strategies in the question filled none of them.

The 3 Dec skip counts in the log are the ones in the question, exactly.

| Strategy | 2 Dec | 3 Dec |
| --- | --- | --- |
| Goal alert | 20 goals: 17 no fill at the ask, 2 another goal within 2 minutes, 1 not regulation | 75 goals: 72 no fill at the ask, 3 another goal within 2 minutes |
| Resting bid | 19 decisions, 0 fills: 9 not 8 cents under the model, 6 another goal within 2 minutes, 3 less than $50, 1 no trade in the previous 3 minutes | 75 decisions, 0 fills: 26 not 8 cents under the model, 23 another goal within 2 minutes, 10 no trade in the previous 3 minutes, 9 less than $50, 7 no wall clock |
| Price jump | 39 decisions, 0 fills: 35 a goal within 2 minutes, 3 no ask after we could act, 1 not 8 cents under the model | 20 decisions, 0 fills: 18 a goal within 2 minutes, 1 no ask after we could act, 1 not 8 cents under the model |
| In-game puck line | 19 decisions, 0 fills: 8 no trade in the previous 3 minutes, 6 another goal within 2 minutes, 3 not 8 cents under the model, 2 less than $50 | 75 decisions, 0 fills: 32 no trade in the previous 3 minutes, 23 another goal within 2 minutes, 9 not 8 cents under the model, 7 no wall clock, 3 less than $50, 1 already decided |

The same file shows the watcher can fill. Period winner filled 4 times (3 bets, the one-per-game rule), period total filled 4 bets, and the Kalshi moneyline filled twice (1 bet). Those rows use the same trade pull. The four zeros are not a dead feed or a blank market id. All 15 games have a Polymarket condition, both tokens, a Kalshi ticker, and an ESPN id.

## Is zero what the backtest expected?

The backtest allows one bet per game, so the chance of a bet is bets divided by games scored, and the chance of none over N games is (1 - that rate) to the power N. The two nights are N = 15. A 12-game night is the 3 Dec slate on its own.

| Strategy | Backtest | Expected on 15 games | Chance of zero | Expected on a 12-game night | Chance of zero that night | Live bets |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Polymarket resting bid | 220 bets in 1,757 games | 1.88 | 13.4% | 1.50 | 20.1% | 0 |
| Polymarket price jump | 49 bets in that same 1,757-game book | 0.42 | 65.4% | 0.33 | 71.2% | 0 |
| Polymarket puck line -1.5 | 44 bets in 1,757 games | 0.38 | 68.4% | 0.30 | 73.8% | 0 |
| Goal alert, 30s after the goal | 119 bets in 1,311 games | 1.36 | 24.0% | 1.09 | 31.9% | 0 |
| Goal alert, 60s after the goal | 69 bets in 1,311 games | 0.79 | 44.4% | 0.63 | 52.3% | 0 |
| Goal alert, 120s after the goal | 34 bets in 1,311 games | 0.39 | 67.4% | 0.31 | 73.0% | 0 |

Zero price-jump bets and zero puck-line bets over these two nights are what that rate looks like. A 12-game night was only ever expected to fill about a third of a price-jump bet and about a third of a puck-line bet. The 3 Dec price-jump skips (18 of 20 "a goal within 2 minutes") are the filter doing what the backtest does: of the jumps the study kept, 677 reached the price test and 49 filled. Live, 53 of 59 jumps were within 2 minutes of a goal, 4 had no ask, and 2 were not 8 cents under. None reached a cheap-enough ask. That is a small sample of a rare bet, not a sign the jump rule is wired to the wrong market.

Zero resting-bid bets is low, not impossible. About one night in seven of this size would be blank (13.4%). The fill step itself agrees. The backtest filled 220 of the 1,720 moments that were already 8 cents cheap. Live, 12 moments were 8 cents cheap and then had less than $50 traded at the bid. At the backtest fill rate those 12 moments expect 1.53 fills, and the chance of zero is 19.4%. So the resting bid is quiet, and the size check is not obviously broken.

The goal alert is on a different clock from the row people remember. The fill study's 30-second row (119 bets) starts at the goal. Live, the average detection delay in the log is 51.5 seconds (87 goals that have both clocks; the median delay is 47 seconds). The alert then waits another 30 seconds, so the buy is a median of 77 seconds after the goal, and 76 of those 87 buys are more than 60 seconds after the goal. The nearest published row is 60 seconds: 0.79 expected bets on these 15 games, and a 44% chance of zero. Zero alerts is ordinary at that delay. It would also not have been shocking at a true 30 seconds after the goal (24% chance of zero).

## The bug that is real

The 2-minute filter on the resting bid, the Kalshi moneyline, and the puck line counts one goal twice.

The backtest keeps a single ESPN wall clock per scoring play. A goal is skipped only when a different goal's clock is 1 to 120 seconds later. The live runner builds that list by merging two clocks: the wall clock it stored when it first matched the goal, and the scoring-play clocks it reads from ESPN on a later pass (`paper_edges._one` and `paper_lines._one`, both call `later_goal` on the merged list).

Those two clocks for the same goal differ by 1 to 3 seconds. Tampa Bay at Montreal is the clean example. The stored goal is period 2, clock 15:13, wall clock 02:16:28Z. ESPN now shows that same goal at clock 15:15, wall clock 02:16:30Z. The next real goal in that game is 29 minutes later. `later_goal` still returns true, because 02:16:30 is 2 seconds after 02:16:28 and the test is "any later timestamp within 120 seconds."

Across both nights, 29 resting-bid rows say "another goal within 2 minutes." On the goal list itself, 24 of those 29 have no other goal within 2 minutes. Each of the 24 has an ESPN scoring play 1, 2, or 3 seconds later (14 by 1 second, 8 by 2, 2 by 3). The other 5 are a real second goal. The closest real pair in these two nights is 9 seconds (Pittsburgh at St. Louis), so a few seconds of slack does not swallow a real pair. The puck line and the Kalshi moneyline use the same merged list and the same 29 rows.

The price jump uses that merged list too, but only as a 120-second pad around the jump. A twin 3 seconds away lengthens the pad by at most 3 seconds. It does not explain 53 of 59 jumps being blocked. The goal alert does not merge the ESPN list. It compares goal records, and its 5 "another goal" skips line up with the real pairs.

A second face of the same clock mismatch never stores a wall clock at all. `match_wallclock` in `alert.py` requires the ESPN clock and the NHL clock to be the same second. Seven regulation goals on 3 Dec never matched, and the resting bid, the moneyline, and the puck line logged them as "no wall clock." The ESPN play is there, 1 to 3 seconds off: Columbus at Carolina is NHL 1:29 against ESPN 1:31, Washington at Edmonton is 4:58 against 4:59, Dallas at Seattle is 3:30 against 3:32, and the other four are the same kind of 1-second or 3-second gap.

The 45-second entry is not being eaten by the detection delay. On every resting-bid and puck-line row that has both times, the action time is exactly 45 seconds after the stored goal time. The delay would matter for the goal alert, because that one waits 30 seconds after detection rather than 30 seconds after the goal.

The fair price on the resting bid and the puck line reads the manpower code the way the backtest does: 1541 is a home penalty kill. The goal alert does not. `_model_for` calls `live._state_probability`, and `live.situation_multipliers` reads the first digit as the home goalie, so 1541 becomes a home power play. Of 94 regulation goals, 73 are 1551 (even strength either way) and 21 are special teams, where the two readings disagree. That can move the goal-alert fair price on those 21 goals. It does not account for 72 of 75 alerts saying "no fill at the ask," because most of those goals are even strength.

## The fix, not applied

1. In `paper_edges._one` and `paper_lines._one`, build the "another goal" list from one time per NHL goal, the stored `goal_time`. Do not also insert the ESPN scoring-play clock. If an ESPN time is kept so a goal the NHL feed missed can still block a price jump, drop any ESPN time within 5 seconds of a stored goal time. Five seconds sits between the 3-second twins and the 9-second real pair from these two nights.
2. In `alert.match_wallclock`, accept the ESPN scoring play with the same period and the same score whose clock is within 5 seconds of the NHL clock, and store that one wall clock. When a later refresh moves the wall clock by a few seconds, replace the stored time. Do not keep both.
3. Leave the price-jump 120-second pad as it is once the twin clocks are collapsed. The pad is the published rule, and the live block rate matches a rare bet.
4. The goal-alert clock is a rule choice, not a one-line defect. The written rule says 30 seconds after we detect the goal. The fill study's 30 seconds start at the goal's wall clock, and stacking them on a 51-second detection lag is why the live buy sits near the 60-second row. Matching the study means setting the action time to the goal's wall clock plus 30 seconds, and taking no trade if we only learn the goal after that second. That would rewrite the frozen sentence, so it is recorded here and not changed.
5. The goal-alert fair price should use the same manpower reading as `paper_edges.multipliers` (away goalie, away skaters, home skaters, home goalie). `live.situation_multipliers` is the reversed one. This matters on the 21 special-teams goals, not on 1551.
