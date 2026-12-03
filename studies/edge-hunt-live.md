# In-game edges

Six in-game moments on the 2025/26 season and the finished 2026/27 games, scored only after the rules in `studies/edge-hunt-live-rules.md` were written down. We act 45 seconds after the event. A bet needs $50 traded at or below our price within 60 seconds, and it pays the fee on that market's own file (1310 games at rate 0, 447 games at rate 0.05). The range is 1,000 redraws of the bets. Real means that 90% range is above zero. The goal alert and the puck-line log were not touched.

| Idea | 2025/26 bets | 2026/27 bets | ROI | 90% range | CLV | Verdict |
| --- | ---: | ---: | ---: | --- | ---: | --- |
| Power play starts or ends | 21 | 10 | -22.5% | -45.1% to +3.1% | +9.5c | noise |
| Pulled goalie, last five minutes | 7 | 3 | +28.9% | n/a | +9.6c | not enough data |
| Goal under review | 20 | 2 | +17.3% | -31.3% to +74.8% | +19.3c | noise |
| Price jump, no goal | 41 | 8 | +38.6% | +5.0% to +72.4% | +14.7c | real |
| Polymarket versus Kalshi | 312 | 55 | -3.0% | -3.4% to -2.6% | -0.5c | noise |
| Resting bid after a goal | 190 | 30 | +25.4% | +12.2% to +40.4% | +9.6c | real |

## What each row means

Buying the 8-cent gap 45 seconds after a power play started or ended produced 31 bets (21 in 2025/26 and 10 in 2026/27) out of 103 moments that reached the price test, for a return of -22.5% (90% range -45.1% to +3.1%) and a closing line of +9.5c, so this is noise, while Kalshi at the same moments (not the verdict) had 61 bets and returned +18.3%.

Buying the 8-cent gap 45 seconds after a goalie was pulled or came back in the last five minutes produced 10 bets (7 in 2025/26 and 3 in 2026/27) out of 37 moments that reached the price test, which is not enough data, and the return on those bets was +28.9%, while Kalshi at the same moments (not the verdict) had 28 bets and returned +7.0%.

Buying the 8-cent gap 45 seconds after a coach's challenge or a video review produced 22 bets (20 in 2025/26 and 2 in 2026/27) out of 112 moments that reached the price test, for a return of +17.3% (90% range -31.3% to +74.8%) and a closing line of +19.3c, so this is noise, while Kalshi at the same moments (not the verdict) had 58 bets and returned +76.9%.

Buying the 8-cent gap 45 seconds after the home price jumped at least 10 cents with no goal nearby produced 49 bets (41 in 2025/26 and 8 in 2026/27) out of 677 moments that reached the price test, for a return of +38.6% (90% range +5.0% to +72.4%) and a closing line of +14.7c, so this is real, while Kalshi at the same moments (not the verdict) had 92 bets and returned +75.2%.

Buying the cheap Polymarket and Kalshi pair when the two asks summed to 92 cents or less produced 367 bets (312 in 2025/26 and 55 in 2026/27) out of 2114 moments that reached the price test, for a return of -3.0% (90% range -3.4% to -2.6%) and a closing line of -0.5c, so this is noise.

Resting a post-goal bid at the model minus 8 cents, and counting a fill only when later trades crossed it produced 220 bets (190 in 2025/26 and 30 in 2026/27) out of 1720 moments that reached the price test, for a return of +25.4% (90% range +12.2% to +40.4%) and a closing line of +9.6c, so this is real, though the two seasons do not agree and the verdict stays on the pooled bets, while Kalshi at the same moments (not the verdict) had 296 bets and returned +19.2%.

## Paper test

The one worth adding to the nightly paper test is Resting bid after a goal. It is the real result with the most bets. Also above zero: Price jump, no goal. The goal alert's rules were not changed by this study.
