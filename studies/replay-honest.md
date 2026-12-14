# Honest season replay

Scored by `python studies/replay_honest.py`. A re-run keeps cached tapes and adds games that have gone final, through the latest finished date. Run it again on the morning of 19 December 2026 so the 20 December verdict includes games through 18 December.

The live rules are not edited. `paper/log.json` is not written.

## Clock

Each regulation goal from the opening faceoff gets one delay drawn from the live watcher's regulation delays on `ice-paper` (`paper/alerts.json`). This run used 291 delays, median 51 seconds, from 11 to 932. The draw is seeded with 9100 and the goal's own id, so adding a later game does not move an old delay.

The action time is the later of the rule's clock and the moment that delay says the goal was detected. A fill printed earlier is ignored. Where the rule's own minute is anchored on the wall clock (resting bid, Kalshi moneyline, puck line, third-period winner, period winner after a goal in periods 1-2, the frozen fast goal), that minute does not restart when detection is late. The part before detection is simply gone. Where the rule starts at detection (goal alert, period winner, period total, fast goal at confirm, the P1-2 detection row), the minute starts then. Fast goal at confirm and the detection row also drop a print on the open second.

A later goal cancels only if its wall clock is inside the rule's window and its own detection is already in before we would act. A goal we have not been shown yet does not cancel. The side is the model at that moment. The final score is used only to grade.

The Poisson split for period winner and period total is the walk-forward usual-goalie win probability as of that morning. Rows already in `period_prior.json` stay as stored. Games after the file's through-date are snapshotted before that day's results are folded, and their shots use the December coefficients, which the file says were fit on shots from before December. Period 1 total, the third-period winner, the P1-2 rows, and fast-goal period bids split on the last Polymarket home price before the faceoff, which is what those live rules use. The 2024/25 goal counts (7,707 in 1,312 games, and 2,274, 2,623, 2,810 by period) stay fixed.

Fades are the frozen 24-hour No on the home -1.5, or the away -1.5 when the home is not listed. Polymarket and Kalshi are separate. The live job refuses to backfill a started game. This replay still applies that price to every finished game.

## What the columns mean

ROI is profit per $1 after the published fee. The 90% band is 1,000 redraws of that mean. Under 20 bets the band is blank. CLV is the price 5 minutes after the fill, or at the horn, minus the fill. For a fade it is the 24-hour yes price minus the last yes price before puck drop, the same sign the live log uses. Bets for +10% is the sample size of a two-sided 5% test with 80% power against a 10 point ROI, using the observed standard deviation of profit.

Proven: the band is above 0 and the bet count reaches that +10% test. Disproven: the band is below 0, or the band stays under +10% once the test has enough bets, or the slice filled nothing and had at least as many moments as the season needs to expect 10 bets at its fill rate. A shorter empty slice is not enough data. A season with no tape is not enough data, not a failed fill.

2025/26 is in-sample for any rule whose selection note names that season. A proven line there does not confirm the rule. Games after 6 December 2026 are the out-of-sample slice for the rules frozen on 6 December.

Games with a usable moneyline tape: 1805 of 1807 finished regular-season games. 2025/26 scored 1310. 2026/27 scored 495. Latest finished date in the schedule: 2026-12-08.

## 2025/26

| Rule | Moments | Bets | Record | ROI | 90% band | CLV | Bets for +10% | Verdict |
| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| goal alert | 7862 | 108 | 71-37 | +14.4% | -1.2% to +30.3% | +4.3c | 764 | not enough data |
| resting bid | 7824 | 164 | 123-41 | +35.2% | +20.6% to +51.1% | +8.7c | 1213 | not enough data |
| price jump | 30547 | 94 | 66-28 | +44.4% | +24.0% to +65.1% | +8.6c | 1271 | not enough data |
| period winner | 0 | 0 | 0-0 |  |  |  |  | not enough data |
| period total | 0 | 0 | 0-0 |  |  |  |  | not enough data |
| kalshi moneyline | 7824 | 209 | 144-65 | +24.5% | +7.7% to +45.0% | +10.1c | 2085 | not enough data |
| puck line | 7386 | 32 | 28-4 | +40.7% | +19.6% to +63.1% | +6.7c | 408 | not enough data |
| polymarket fade | 1192 | 1192 | 805-387 | +9.3% | +5.5% to +13.2% | +1.9c | 475 | proven |
| kalshi fade | 0 | 0 | 0-0 |  |  |  |  | not enough data |
| fast goal moneyline | 4709 | 94 | 73-21 | +25.8% | +14.1% to +38.1% | +8.8c | 443 | not enough data |
| fast goal period | 0 | 0 | 0-0 |  |  |  |  | not enough data |
| resting bid 6c | 7824 | 376 | 273-103 | +22.6% | +13.2% to +33.4% | +6.7c | 1103 | not enough data |
| Period 1 total at the start | 0 | 0 | 0-0 |  |  |  |  | not enough data |
| Third-period winner after a goal | 0 | 0 | 0-0 |  |  |  |  | not enough data |
| Period winner after a goal in periods 1-2 | 0 | 0 | 0-0 |  |  |  |  | not enough data |
| price jump 4c | 30547 | 273 | 185-88 | +18.8% | +9.1% to +28.9% | +4.0c | 875 | not enough data |
| goal alert 6c | 7862 | 208 | 135-73 | +2.7% | -7.0% to +12.5% | +3.4c | 560 | not enough data |
| fast goal at confirm moneyline | 4709 | 130 | 100-30 | +25.2% | +13.5% to +36.5% | +8.7c | 474 | not enough data |
| fast goal at confirm period | 0 | 0 | 0-0 |  |  |  |  | not enough data |
| Period winner after a goal P1-2 at detection | 0 | 0 | 0-0 |  |  |  |  | not enough data |

## 2026/27

| Rule | Moments | Bets | Record | ROI | 90% band | CLV | Bets for +10% | Verdict |
| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| goal alert | 3054 | 24 | 14-10 | +2.6% | -31.9% to +40.2% | +2.5c | 905 | not enough data |
| resting bid | 3038 | 28 | 18-10 | +13.3% | -16.6% to +47.2% | +6.1c | 939 | not enough data |
| price jump | 3258 | 14 | 7-7 | -16.4% |  | +5.1c | 668 | not enough data |
| period winner | 3054 | 82 | 65-17 | +28.3% | +14.4% to +44.0% | +5.5c | 531 | not enough data |
| period total | 3054 | 27 | 13-14 | -5.2% | -38.6% to +25.9% | +10.7c | 890 | not enough data |
| kalshi moneyline | 3038 | 31 | 22-9 | +36.9% | -2.8% to +88.5% | +11.7c | 1849 | not enough data |
| puck line | 2942 | 11 | 6-5 | -19.6% |  | -0.9c | 565 | not enough data |
| polymarket fade | 475 | 475 | 326-149 | +0.1% | -4.9% to +5.4% | -0.2c | 392 | disproven |
| kalshi fade | 324 | 324 | 217-107 | +0.8% | -5.8% to +7.4% | +0.7c | 445 | not enough data |
| fast goal moneyline | 1951 | 17 | 11-6 | +17.6% |  | +10.2c | 1055 | not enough data |
| fast goal period | 1951 | 9 | 7-2 | +9.7% |  | -5.9c | 416 | not enough data |
| resting bid 6c | 3038 | 63 | 42-21 | +14.5% | -5.3% to +32.4% | +6.1c | 725 | not enough data |
| Period 1 total at the start | 495 | 55 | 27-28 | +35.4% | +3.4% to +67.3% | +4.2c | 1579 | not enough data |
| Third-period winner after a goal | 1063 | 9 | 4-5 | -18.4% |  | +0.0c | 851 | not enough data |
| Period winner after a goal in periods 1-2 | 1991 | 13 | 11-2 | +24.6% |  | -1.5c | 365 | not enough data |
| price jump 4c | 3258 | 64 | 40-24 | -0.7% | -18.3% to +16.5% | +3.4c | 605 | not enough data |
| goal alert 6c | 3054 | 48 | 32-16 | +21.0% | -7.2% to +49.7% | +2.1c | 1154 | not enough data |
| fast goal at confirm moneyline | 1951 | 30 | 19-11 | +11.6% | -21.6% to +44.9% | +7.6c | 925 | not enough data |
| fast goal at confirm period | 1951 | 47 | 37-10 | +28.1% | +7.6% to +49.4% | +7.0c | 564 | not enough data |
| Period winner after a goal P1-2 at detection | 1991 | 42 | 35-7 | +25.3% | +8.5% to +41.7% | +8.3c | 371 | not enough data |

## Both seasons

| Rule | Moments | Bets | Record | ROI | 90% band | CLV | Bets for +10% | Verdict |
| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| goal alert | 10916 | 132 | 85-47 | +12.3% | -1.8% to +26.8% | +4.0c | 784 | not enough data |
| resting bid | 10862 | 192 | 141-51 | +32.0% | +18.8% to +47.5% | +8.3c | 1173 | not enough data |
| price jump | 33805 | 108 | 73-35 | +36.5% | +17.8% to +57.5% | +8.2c | 1219 | not enough data |
| period winner | 3054 | 82 | 65-17 | +28.3% | +13.2% to +43.7% | +5.5c | 531 | not enough data |
| period total | 3054 | 27 | 13-14 | -5.2% | -39.4% to +26.6% | +10.7c | 890 | not enough data |
| kalshi moneyline | 10862 | 240 | 166-74 | +26.1% | +8.5% to +42.8% | +10.3c | 2048 | not enough data |
| puck line | 10328 | 43 | 34-9 | +25.2% | +6.1% to +44.7% | +4.7c | 491 | not enough data |
| polymarket fade | 1667 | 1667 | 1131-536 | +6.7% | +3.8% to +9.9% | +1.3c | 452 | disproven |
| kalshi fade | 324 | 324 | 217-107 | +0.8% | -6.1% to +7.8% | +0.7c | 445 | not enough data |
| fast goal moneyline | 6660 | 111 | 84-27 | +24.5% | +11.7% to +38.3% | +9.0c | 529 | not enough data |
| fast goal period | 1951 | 9 | 7-2 | +9.7% |  | -5.9c | 416 | not enough data |
| resting bid 6c | 10862 | 439 | 315-124 | +21.4% | +13.4% to +30.9% | +6.6c | 1047 | not enough data |
| Period 1 total at the start | 495 | 55 | 27-28 | +35.4% | +4.8% to +65.9% | +4.2c | 1579 | not enough data |
| Third-period winner after a goal | 1063 | 9 | 4-5 | -18.4% |  | +0.0c | 851 | not enough data |
| Period winner after a goal in periods 1-2 | 1991 | 13 | 11-2 | +24.6% |  | -1.5c | 365 | not enough data |
| price jump 4c | 33805 | 337 | 225-112 | +15.1% | +6.2% to +24.8% | +3.9c | 827 | not enough data |
| goal alert 6c | 10916 | 256 | 167-89 | +6.2% | -3.2% to +16.0% | +3.1c | 671 | not enough data |
| fast goal at confirm moneyline | 6660 | 160 | 119-41 | +22.6% | +11.8% to +33.2% | +8.5c | 556 | not enough data |
| fast goal at confirm period | 1951 | 47 | 37-10 | +28.1% | +9.0% to +49.4% | +7.0c | 564 | not enough data |
| Period winner after a goal P1-2 at detection | 1991 | 42 | 35-7 | +25.3% | +7.7% to +41.7% | +8.3c | 371 | not enough data |

## 2026/27 after 6 December

Out of sample for the rules frozen on 6 December. Earlier games in 2026/27 were already in the wave 10 count.

| Rule | Moments | Bets | Record | ROI | 90% band | CLV | Bets for +10% | Verdict |
| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| goal alert | 101 | 0 | 0-0 |  |  |  |  | not enough data |
| resting bid | 100 | 0 | 0-0 |  |  |  |  | not enough data |
| price jump | 99 | 0 | 0-0 |  |  |  |  | not enough data |
| period winner | 101 | 2 | 2-0 | +67.7% |  | +16.0c | 3 | not enough data |
| period total | 101 | 1 | 0-1 | -100.0% |  |  |  | not enough data |
| kalshi moneyline | 100 | 0 | 0-0 |  |  |  |  | not enough data |
| puck line | 99 | 1 | 0-1 | -100.0% |  | -2.5c |  | not enough data |
| polymarket fade | 14 | 14 | 9-5 | -11.0% |  | -0.1c | 399 | not enough data |
| kalshi fade | 9 | 9 | 4-5 | -36.5% |  | +0.7c | 504 | not enough data |
| fast goal moneyline | 64 | 0 | 0-0 |  |  |  |  | not enough data |
| fast goal period | 64 | 0 | 0-0 |  |  |  |  | not enough data |
| resting bid 6c | 100 | 0 | 0-0 |  |  |  |  | not enough data |
| Period 1 total at the start | 14 | 0 | 0-0 |  |  |  |  | not enough data |
| Third-period winner after a goal | 33 | 1 | 0-1 | -100.0% |  |  |  | not enough data |
| Period winner after a goal in periods 1-2 | 68 | 0 | 0-0 |  |  |  |  | not enough data |
| price jump 4c | 99 | 0 | 0-0 |  |  |  |  | not enough data |
| goal alert 6c | 101 | 0 | 0-0 |  |  |  |  | not enough data |
| fast goal at confirm moneyline | 64 | 0 | 0-0 |  |  |  |  | not enough data |
| fast goal at confirm period | 64 | 2 | 2-0 | +174.2% |  | +6.0c | 1910 | not enough data |
| Period winner after a goal P1-2 at detection | 68 | 1 | 1-0 | +63.9% |  | +16.0c |  | not enough data |

## Which season chose the rule

- **goal alert.** 2025/26 fill study.
- **resting bid.** 2025/26 edge study.
- **price jump.** 2025/26 edge study.
- **period winner.** not a 2025/26 fill study.
- **period total.** not a 2025/26 fill study.
- **kalshi moneyline.** 2025/26 edge study.
- **puck line.** 2025/26 edge study.
- **polymarket fade.** 2025/26 confirmation study.
- **kalshi fade.** 2025/26 confirmation study.
- **fast goal moneyline.** neither season; frozen 8 Dec before a live bet.
- **fast goal period.** neither season; frozen 8 Dec before a live bet.
- **resting bid 6c.** 2025/26 veto, and 2026/27 through 6 Dec.
- **Period 1 total at the start.** not a 2025/26 fill study.
- **Third-period winner after a goal.** not a 2025/26 fill study.
- **Period winner after a goal in periods 1-2.** 2026/27 through 6 Dec, not 2025/26.
- **price jump 4c.** 2025/26 veto, and 2026/27 through 6 Dec.
- **goal alert 6c.** 2025/26 veto, and 2026/27 through 6 Dec.
- **fast goal at confirm moneyline.** neither season; frozen 9 Dec before this replay.
- **fast goal at confirm period.** neither season; frozen 9 Dec before this replay.
- **Period winner after a goal P1-2 at detection.** 2026/27 study, not 2025/26.

## Biases that remain

- The delay is the live watcher's distribution, sampled onto old games. It is not that night's actual feed lag. One live delay is several minutes. That draw makes the wall-clock minute expire.
- A second goal detected after we would have sent the order does not void the fill. The goal-alert rule keeps an alert that is already logged. The resting-bid logger waits the full two minutes and would void it. A real working order cannot.
- A price jump is cancelled only by a goal we have already detected. A goal that caused the jump but is still unseen at 45 seconds can leave a fill. The frozen logger waits two minutes and then looks back.
- The frozen fast goal and the wall-clock period winner in periods 1-2 are marked not tradable in docs/paper-rules.md because they act before detection. This replay keeps only the part of their minute that is still open after detection. Fast goal at confirm and the detection row are the versions that open then.
- A resting fill still needs later prints at or below the bid, buys and sells, up to $50. The recorded price is our bid. 2026-12-14: fills at our bid, owner-approved. The returns in this file were scored at the print average, before that change. It is not proof our order would have been the one matched.
- Closing-line value for a fade uses the public price history. Polymarket's history is about one point a minute. Kalshi's is the minute's close.
- A trade list that did not finish downloading is skipped. It is not scored as a miss. Period markets that do not exist, which wave 10 already noted for 2025/26, add no moments.
- The walk-forward features through the prior file's through-date are the stored morning rows. Their shot inputs were fit by month on earlier shots. They are not refit here on later games.

