# Honest season replay

Scored by `python backtest/replay_honest.py`.

The tables are not in this file yet. Running that command replaces this page with bets, record, ROI after fees, the 90% band, closing-line value, the bets needed for a +10% test, and a verdict, for 2025/26, 2026/27, both seasons together, and 2026/27 after 6 December. A re-run keeps cached tapes and adds games that have gone final, through the latest finished date. Run it again on the morning of 19 December 2026 so the 20 December verdict includes games through 18 December.

The live rules are not edited. `paper/log.json` is not written.

## Clock

Each regulation goal from the opening faceoff gets one delay drawn from the live watcher's regulation delays on `ice-paper` (`paper/alerts.json`). The draw is seeded with 9100 and the goal's own id, so adding a later game does not move an old delay. The sample includes the long tail. It is not a fixed 51 second delay.

The action time is the later of the rule's clock and the moment that delay says the goal was detected. A fill printed earlier is ignored. Where the rule's own minute is anchored on the wall clock (resting bid, Kalshi moneyline, puck line, third-period winner, period winner after a goal in periods 1-2, the frozen fast goal), that minute does not restart when detection is late. The part before detection is simply gone. Where the rule starts at detection (goal alert, period winner, period total, fast goal at confirm, the P1-2 detection row), the minute starts then. Fast goal at confirm and the detection row also drop a print on the open second.

A later goal cancels only if its wall clock is inside the rule's window and its own detection is already in before we would act. A goal we have not been shown yet does not cancel. The side is the model at that moment. The final score is used only to grade.

The Poisson split for period winner and period total is the walk-forward usual-goalie win probability as of that morning. Rows already in `period_prior.json` stay as stored. Games after the file's through-date are snapshotted before that day's results are folded, and their shots use the December coefficients, which the file says were fit on shots from before December. Period 1 total, the third-period winner, the P1-2 rows, and fast-goal period bids split on the last Polymarket home price before the faceoff, which is what those live rules use. The 2024/25 goal counts (7,707 in 1,312 games, and 2,274, 2,623, 2,810 by period) stay fixed.

Fades are the frozen 24-hour No on the home -1.5, or the away -1.5 when the home is not listed. Polymarket and Kalshi are separate. The live job refuses to backfill a started game. This replay still applies that price to every finished game.

## What the columns mean

ROI is profit per $1 after the published fee. The 90% band is 1,000 redraws of that mean. Under 20 bets the band is blank. CLV is the price 5 minutes after the fill, or at the horn, minus the fill. For a fade it is the 24-hour yes price minus the last yes price before puck drop, the same sign the live log uses. Bets for +10% is the sample size of a two-sided 5% test with 80% power against a 10 point ROI, using the observed standard deviation of profit.

Proven: the band is above 0 and the bet count reaches that +10% test. Disproven: the band is below 0, or the band stays under +10% once the test has enough bets, or the rule saw the tape and never filled. Otherwise not enough data. A season with no tape is not enough data, not a failed fill. If a run scores under 80% of a season's finished games, every verdict is marked incomplete.

2025/26 is in-sample for any rule whose selection note names that season. A proven line there does not confirm the rule. Games after 6 December 2026 are the out-of-sample slice for the rules frozen on 6 December.

Fast goal at confirm is one frozen rule. It is reported as two rows, moneyline and period, because those are different markets. The same split is used for the frozen fast goal.

## Which season chose the rule

- **goal alert.** 2025/26 fill study.
- **resting bid.** 2025/26 edge study.
- **price jump.** 2025/26 edge study.
- **period winner.** Not a 2025/26 fill study.
- **period total.** Not a 2025/26 fill study.
- **kalshi moneyline.** 2025/26 edge study.
- **puck line.** 2025/26 edge study.
- **polymarket fade.** 2025/26 confirmation study.
- **kalshi fade.** 2025/26 confirmation study.
- **fast goal moneyline.** Neither season; frozen 8 Dec before a live bet.
- **fast goal period.** Neither season; frozen 8 Dec before a live bet.
- **resting bid 6c.** 2025/26 veto, and 2026/27 through 6 Dec.
- **Period 1 total at the start.** Not a 2025/26 fill study.
- **Third-period winner after a goal.** Not a 2025/26 fill study.
- **Period winner after a goal in periods 1-2.** 2026/27 through 6 Dec, not 2025/26.
- **price jump 4c.** 2025/26 veto, and 2026/27 through 6 Dec.
- **goal alert 6c.** 2025/26 veto, and 2026/27 through 6 Dec.
- **fast goal at confirm moneyline.** Neither season; frozen 9 Dec before this replay.
- **fast goal at confirm period.** Neither season; frozen 9 Dec before this replay.
- **Period winner after a goal P1-2 at detection.** 2026/27 study, not 2025/26.

The first 17 rows are the audited live rules. The last three are the confirm rule's two markets and the detection variant.

## Biases that remain

- The delay is the live watcher's distribution, sampled onto old games. It is not that night's actual feed lag. One live delay is several minutes. That draw makes the wall-clock minute expire.
- A second goal detected after we would have sent the order does not void the fill. The goal-alert rule keeps an alert that is already logged. The resting-bid logger waits the full two minutes and would void it. A real working order cannot.
- A price jump is cancelled only by a goal we have already detected. A goal that caused the jump but is still unseen at 45 seconds can leave a fill. The frozen logger waits two minutes and then looks back.
- The frozen fast goal and the wall-clock period winner in periods 1-2 are marked not tradable in the README because they act before detection. This replay keeps only the part of their minute that is still open after detection. Fast goal at confirm and the detection row are the versions that open then.
- A resting fill is every later print at or below the bid, buys and sells, up to $50. That is the frozen definition. It is not proof our order would have been the one matched.
- Closing-line value for a fade uses the public price history. Polymarket's history is about one point a minute. Kalshi's is the minute's close.
- A trade list that did not finish downloading is skipped. It is not scored as a miss. Period markets that do not exist, which wave 10 already noted for 2025/26, add no moments.
- The walk-forward features through the prior file's through-date are the stored morning rows. Their shot inputs were fit by month on earlier shots. They are not refit here on later games.
