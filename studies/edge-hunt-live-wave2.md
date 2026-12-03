# Resting bids on the markets the first two studies did not cover

The resting bid from the first study, scored on the markets it had not touched. The rules in `studies/edge-hunt-live-wave2-rules.md` were committed before these numbers. We act 45 seconds after a regulation goal, bid the fair price minus 8 cents for 60 seconds, and count a fill only when later trades at or below that bid add up to $50. A side whose fair price is already 0 or 1 is not posted. Kalshi game-winner fee file: quadratic_with_maker_fees, multiplier 1.0. Total, spread, and team total: quadratic, quadratic, quadratic. Markets found: Polymarket total 1648, Polymarket puck line 1709, Kalshi total 1647, Kalshi puck line 1647, Kalshi team total 447. Games scored 1757, skipped 0, download failures 0. The frozen reprint matches the published bet count.

| Market | Bets | ROI | 90% range | CLV | Median size at bid | Verdict |
| --- | ---: | ---: | --- | ---: | ---: | --- |
| Kalshi full-game moneyline | 296 | +21.3% | +9.1% to +36.0% | +10.0c | $383 | real |
| Polymarket full-game total 6.5 | 17 | -11.4% | n/a | +5.0c | $166 | not enough data |
| Kalshi full-game total 6.5 | 165 | +16.7% | -1.8% to +34.9% | +7.5c | $322 | noise |
| Polymarket puck line -1.5 | 44 | +29.0% | +7.1% to +52.3% | +4.5c | $142 | real |
| Kalshi puck line -1.5 | 220 | +13.7% | +5.1% to +21.2% | +8.9c | $152 | real |
| Kalshi team total 3.5 | 4 | -67.1% | n/a | +5.3c | $105 | not enough data |
| Polymarket game winner, frozen 8c / 60s (not a rule) | 220 | +25.4% | +12.1% to +39.5% | +9.6c | $240 | report only |
| Polymarket game winner, gap 6c (not a rule) | 447 | +17.6% | +10.8% to +24.8% | +7.0c | $280 | report only |
| Polymarket game winner, gap 10c (not a rule) | 125 | +30.2% | +10.2% to +51.2% | +12.1c | $264 | report only |
| Polymarket game winner, window 30s (not a rule) | 202 | +28.0% | +14.6% to +41.2% | +10.0c | $234 | report only |
| Polymarket game winner, window 120s (not a rule) | 247 | +26.5% | +14.6% to +39.8% | +9.7c | $234 | report only |

## What each row says

- Kalshi full-game moneyline: 296 bets. 261 in 2025/26 at +20.1% (+6.2% to +36.9%); 35 in 2026/27 at +30.3% (+2.3% to +57.8%). Verdict: real.
- Polymarket full-game total 6.5: 17 bets. 12 in 2025/26 at -33.1% (n/a); 5 in 2026/27 at +40.7% (n/a). Verdict: not enough data.
- Kalshi full-game total 6.5: 165 bets. 86 in 2025/26 at +25.6% (-1.1% to +53.9%); 79 in 2026/27 at +7.1% (-17.8% to +31.1%). Verdict: noise.
- Polymarket puck line -1.5: 44 bets. 35 in 2025/26 at +32.8% (+7.1% to +60.2%); 9 in 2026/27 at +14.3% (n/a). Verdict: real.
- Kalshi puck line -1.5: 220 bets. 161 in 2025/26 at +17.3% (+8.5% to +26.6%); 59 in 2026/27 at +3.7% (-14.0% to +21.3%). The two seasons disagree about whether the range is above zero. Verdict: real.
- Kalshi team total 3.5: 4 bets. none in 2025/26; 4 in 2026/27 at -67.1% (n/a). Verdict: not enough data.
- Polymarket game winner, frozen 8c / 60s is a sensitivity check, not a new rule. 220 bets. 190 in 2025/26 at +26.9% (+13.8% to +43.7%); 30 in 2026/27 at +15.6% (-15.9% to +43.9%). The two seasons disagree about whether the range is above zero. The same bar would have said real. It does not change the frozen 8 cents and 60 seconds.
- Polymarket game winner, gap 6c is a sensitivity check, not a new rule. 447 bets. 386 in 2025/26 at +19.5% (+11.6% to +26.3%); 61 in 2026/27 at +5.7% (-13.1% to +24.8%). The two seasons disagree about whether the range is above zero. The same bar would have said real. It does not change the frozen 8 cents and 60 seconds.
- Polymarket game winner, gap 10c is a sensitivity check, not a new rule. 125 bets. 109 in 2025/26 at +27.6% (+7.2% to +50.3%); 16 in 2026/27 at +48.2% (n/a). The same bar would have said real. It does not change the frozen 8 cents and 60 seconds.
- Polymarket game winner, window 30s is a sensitivity check, not a new rule. 202 bets. 178 in 2025/26 at +28.1% (+13.4% to +43.2%); 24 in 2026/27 at +27.1% (-9.0% to +63.2%). The two seasons disagree about whether the range is above zero. The same bar would have said real. It does not change the frozen 8 cents and 60 seconds.
- Polymarket game winner, window 120s is a sensitivity check, not a new rule. 247 bets. 210 in 2025/26 at +27.3% (+14.2% to +42.5%); 37 in 2026/27 at +22.4% (-4.0% to +50.3%). The two seasons disagree about whether the range is above zero. The same bar would have said real. It does not change the frozen 8 cents and 60 seconds.

## Nightly paper test

Add Kalshi full-game moneyline and Polymarket puck line -1.5 to the nightly paper test, on the frozen entry: bid the fair price minus 8 cents, wait 45 seconds, leave the bid up for 60 seconds, fill only when later trades cross it, and do not post a side the score has already decided. Polymarket puck line -1.5 has only 9 bets in 2026/27, so that season has no range of its own. Left off, because one season's range includes zero: Kalshi puck line -1.5. The sensitivity rows stay off the watcher. On the game winner that was already real, a 6 cent gap and a 10 cent gap, and a 30 second window and a 120 second window, each keep the range above zero. The profit is a hill around the frozen 8 cents and 60 seconds, not a single spike. Those four rows do not replace the frozen rule.

The period-winner and period-total edges from the other study were not re-scored. Their trade tapes and their walk-forward rates are not in this checkout, and a different model would be a different bet.
