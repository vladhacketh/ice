# ice

ICE keeps a paper-betting record for NHL games. Each night it watches the slate, writes down what a frozen set of rules would have bet on Polymarket and Kalshi, and does not send an order.

## Folders

- `watcher/` — the live job: decide if a game is due, follow it, post a short status note, and merge the log.
- `scoring/` — the frozen paper rules, and the morning job that settles the puck-line bets.
- `model/` — the win model, the price tapes, and the Polymarket and Kalshi clients.
- `search/` — scripts that try new rules. They do not change the bets the live jobs record.
- `studies/` — one-off backtests and the write-ups of what they found.
- `docs/` — the frozen rule text, in `docs/paper-rules.md`, written down before each rule went on the watcher.
- `paper/` — the result files. The live copy is on the `ice-paper` branch.
- `tests/` — checks that the frozen rules and the two jobs still match.
- `bot/` — the trading bot. It follows the paper bets. Live orders are Polymarket only and run on the Mac runner, not a GitHub-hosted runner. Mode is live. Orders stay off until the secret `BOT_ENABLED` is `true`. See `bot/README.md`.
- `.github/workflows/` — the two GitHub jobs the timers start.

## How the night runs

A Cloudflare timer named `ice-watcher-timer` runs every five minutes. From 16:00 through 08:59 UTC it starts the GitHub workflow `goal-alert.yml` on `main`. That job checks whether a game is live or starts within twenty minutes. If one is, and a watcher is not already running, it runs `watcher/alert.py` and appends the paper rows. When that night's games are finished, the same job starts `paper-fade.yml`, which runs `scoring/paper.py` and settles the puck-line bets. At 08:20 UTC the timer starts `paper-fade.yml` again, as a backup. GitHub's own schedule on both workflows is a second backup. If both stay quiet, an empty commit on `watch-kick` starts the goal watcher, and an empty commit on `fade-kick` starts the puck-line job.

A goal is not acted on until the next play-by-play, a few seconds later, still shows that event and the same score. If the event then disappears, or the score goes back down, the goal is marked retracted and the paper and dry-run bets from it are void, so they are not graded.

## Where the paper results are

The live results are committed to the `ice-paper` branch. Goal-watcher rows are in `paper/alerts.json`. The puck-line log and the pregame rows are in `paper/log.json`.
