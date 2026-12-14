# Resting bids at our price

2026-12-14: fills at our bid, owner-approved. Live paper and the search scoring that uses `vwap_through` now record a maker fill at our bid. The tables below are the study that compared the old print average with that bid. They are not rewritten.

A resting bid filled by `vwap_through` was scored at the average of prints at or below the bid. A bid we posted at `our_price` trades at `our_price` when a sweep goes through that level. The size test is unchanged: the same dollars still have to print at or below the bid. Profit is still on a $1 stake. The fee is the same rule, evaluated at the price we use. A series that charges takers only still pays nothing on the bid.

An inflated fill is a counted bet whose recorded price is more than 1 cent under our bid.

This file is the study. The live rule changed after it was written.

## Who uses this fill

The shared helper is `paper_edges.vwap_through`. It used to average the first stake dollars printed at or below the bid, buys and sells both. It now returns our bid once that size prints. `edge_hunt.vwap_through` calls the same helper. `wave10.rest_fill` and `replay_honest` score through it too.

Live paper, in-game, this fill:

- `paper_edges.decide_rest` — resting bid. `paper_lines.offer` calls it for the Kalshi moneyline and the puck line.
- `paper_periods.decide` — period winner and period total.
- `paper_wave8.offer` — Period 1 total at the start, and third-period winner after a goal.
- `paper_wave10.decide_bid` — resting bid 6c. `paper_fast._moneyline` calls the same bid for fast goal and fast goal at confirm.
- `paper_wave8.offer` again — Period winner after a goal in periods 1-2 (`paper_wave10`).
- `paper_periods.decide` again — the fast-goal period bid (`paper_fast._period_fill`), frozen and at confirm.
- `paper_wave10.at_detection_offer` — Period winner after a goal P1-2 at detection, which drops the open second and then calls `paper_wave8.offer`.

Season backtest, same fill, scored here again:

- `replay_honest.score_resting` calls `paper_wave10.decide_bid` for the resting bid, resting bid 6c, the Kalshi moneyline, and the puck line.
- `replay_honest.score_periods` calls `paper_wave8.offer` for the period winner, the period total, Period 1 total at the start, the third-period winner, the period-1-and-2 winner, and that winner at detection.
- `replay_honest.score_fast` calls `decide_bid` for the fast-goal moneylines and `_post_winner` (which calls `paper_wave8.offer`) for the fast-goal period bids.

Same average, not re-scored here. The frozen rules' 2025/26 and 2026/27 numbers are the honest replay, not these earlier grids:

- `wave10.rest_fill` — the wave 10 gap-and-size grid.
- `edge_hunt._rest` — the edge study, through its own copy of the helper.

Not this fill. The price is the ask, or a print within a cent of the ask:

- Goal alert, goal alert 6c, price jump, and price jump 4c take the first ask (`decide_buy` / `first_buy`).
- Intermission and power play use `paper_collect.taker_fill`. The 2025/26 and 2026/27 runs of those rules use `new_strategies.taker_fill`. Prints count only within a cent of the ask, and not above it.
- The pregame rows (stale travel, road back-to-back, home dog, and the weekday rows) use that same taker fill. They are not in the in-game table.

## Live paper

Counted bets are settled, filled, and the one bet the nightly tally keeps (`bet` is true). Replays dated before a rule went live are left out. Pregame rows are left out. The log is `ice-paper` at `6519056c9438570de899a513b28dee981dd381f3`.

| Rule | Fill | Bets | Recorded ROI | ROI at our bid | Inflated fills |
| --- | --- | ---: | ---: | ---: | ---: |
| period winner | bid VWAP | 17 | +43.2% | +24.8% | 17 |
| period total | bid VWAP | 14 | +9.3% | -16.1% | 14 |
| kalshi moneyline | bid VWAP | 4 | -59.2% | -69.6% | 3 |
| puck line | bid VWAP | 1 | +117.4% | +108.2% | 1 |
| resting bid 6c | bid VWAP | 5 | -71.0% | -71.9% | 4 |
| Period 1 total at the start | bid VWAP | 4 | +26.0% | +24.1% | 1 |
| Third-period winner after a goal | bid VWAP | 8 | +25.1% | +8.1% | 8 |
| Period winner after a goal in periods 1-2 | bid VWAP | 7 | +29.9% | +15.0% | 6 |
| Period winner after a goal P1-2 at detection | bid VWAP | 4 | +18.8% | -4.4% | 4 |
| fast goal moneyline | bid VWAP | 9 | -3.6% | -14.2% | 9 |
| fast goal period | bid VWAP | 6 | +26.3% | +12.6% | 6 |
| fast goal at confirm moneyline | bid VWAP | 1 | -100.0% | -100.0% | 0 |
| fast goal at confirm period | bid VWAP | 6 | +13.7% | -3.7% | 6 |
| intermission | taker | 1 | +39.9% | +39.9% | 0 |
| Total |  | 87 | +13.0% | -2.5% | 79 |

In-game VWAP rules whose live point estimate is still above zero at our bid: period winner (+24.8%, 17 bets); puck line (+108.2%, 1 bet); Period 1 total at the start (+24.1%, 4 bets); Third-period winner after a goal (+8.1%, 8 bets); Period winner after a goal in periods 1-2 (+15.0%, 7 bets); fast goal period (+12.6%, 6 bets).

The total is 87 counted in-game bets, taker fills included. A taker row moves only when the recorded price is not the posted ask. Resting bid, price jump, the goal alert, and power play had no counted settled fill in this log. The ANA@TOR print at 2026-12-14T00:08:22Z is later than this ice-paper commit, so it is not in these 87.

## 2025/26 and 2026/27

Same games and the same clocks as `backtest/replay_honest.py`, run again on the current ice-paper delay list. That list is longer than the one behind `studies/replay-honest.md`, so the recorded column is not a copy of that file. The two columns here share one draw. The first pass is the print average. The second pass fills at the bid once that average would have filled, and it also keeps a fill the average had thrown out for printing under 5 cents while the bid itself was inside 5 to 95. Delays: 475, median 49 seconds. Games scored 1837 of 1839. 2025/26 scored 1310. 2026/27 scored 527. Latest finished date 2026-12-13. Tape failures 0. The total adds the rows. One game can sit in more than one rule. A blank 2025/26 period row is a season with no Kalshi period tape.

### 2025/26

| Rule | Bets | Recorded ROI | Bets at our bid | ROI at our bid |
| --- | ---: | ---: | ---: | ---: |
| resting bid | 162 | +42.8% | 162 | +24.5% |
| resting bid 6c | 386 | +25.3% | 386 | +12.6% |
| kalshi moneyline | 216 | +25.0% | 217 | +6.1% |
| puck line | 31 | +34.2% | 31 | +23.4% |
| period winner | 0 |  | 0 |  |
| period total | 0 |  | 0 |  |
| Period 1 total at the start | 0 |  | 0 |  |
| Third-period winner after a goal | 0 |  | 0 |  |
| Period winner after a goal in periods 1-2 | 0 |  | 0 |  |
| Period winner after a goal P1-2 at detection | 0 |  | 0 |  |
| fast goal moneyline | 103 | +36.4% | 103 | +25.6% |
| fast goal period | 0 |  | 0 |  |
| fast goal at confirm moneyline | 132 | +31.1% | 132 | +19.3% |
| fast goal at confirm period | 0 |  | 0 |  |
| Total | 1030 | +30.1% | 1031 | +15.6% |

Point estimate still above zero at our bid: resting bid (+24.5%, 162 bets); resting bid 6c (+12.6%, 386 bets); kalshi moneyline (+6.1%, 217 bets); puck line (+23.4%, 31 bets); fast goal moneyline (+25.6%, 103 bets); fast goal at confirm moneyline (+19.3%, 132 bets).

### 2026/27

| Rule | Bets | Recorded ROI | Bets at our bid | ROI at our bid |
| --- | ---: | ---: | ---: | ---: |
| resting bid | 26 | +29.1% | 26 | +10.4% |
| resting bid 6c | 62 | +15.7% | 62 | +2.4% |
| kalshi moneyline | 35 | +33.7% | 35 | +9.6% |
| puck line | 11 | +2.6% | 11 | -2.9% |
| period winner | 77 | +25.3% | 77 | +2.5% |
| period total | 33 | +17.0% | 33 | -1.0% |
| Period 1 total at the start | 57 | +39.6% | 57 | +26.2% |
| Third-period winner after a goal | 8 | +27.5% | 8 | +4.2% |
| Period winner after a goal in periods 1-2 | 11 | +23.5% | 11 | +1.9% |
| Period winner after a goal P1-2 at detection | 42 | +37.0% | 42 | +10.1% |
| fast goal moneyline | 14 | +31.6% | 14 | +10.4% |
| fast goal period | 10 | +18.7% | 10 | -1.5% |
| fast goal at confirm moneyline | 25 | +29.4% | 25 | +10.1% |
| fast goal at confirm period | 49 | +41.7% | 49 | +16.1% |
| Total | 460 | +28.6% | 460 | +8.8% |

Point estimate still above zero at our bid: resting bid (+10.4%, 26 bets); resting bid 6c (+2.4%, 62 bets); kalshi moneyline (+9.6%, 35 bets); period winner (+2.5%, 77 bets); Period 1 total at the start (+26.2%, 57 bets); Third-period winner after a goal (+4.2%, 8 bets); Period winner after a goal in periods 1-2 (+1.9%, 11 bets); Period winner after a goal P1-2 at detection (+10.1%, 42 bets); fast goal moneyline (+10.4%, 14 bets); fast goal at confirm moneyline (+10.1%, 25 bets); fast goal at confirm period (+16.1%, 49 bets).

Above zero at our bid in both seasons: resting bid, resting bid 6c, kalshi moneyline, fast goal moneyline, fast goal at confirm moneyline. A positive point estimate on a short sample is not a proven edge.

## Read

On the live log, 87 counted in-game bets make +13.0% at the recorded prices and -2.5% at the posted bid. 79 of them filled more than a cent under the bid. A losing bet is still about a full loss when the fee is zero, so that drop is winners scored at the sweep's cheaper prints. On the season replay the same price change cuts every rule that uses this fill. Above zero at the bid in both seasons: resting bid (+24.5% on 162, +10.4% on 26); resting bid 6c (+12.6% on 386, +2.4% on 62); kalshi moneyline (+6.1% on 217, +9.6% on 35); fast goal moneyline (+25.6% on 103, +10.4% on 14); fast goal at confirm moneyline (+19.3% on 132, +10.1% on 25). Period 1 total at the start is +26.2% on 57 bets in 2026/27 and has no 2025/26 tape. A positive point estimate on these counts is not a proven edge.
