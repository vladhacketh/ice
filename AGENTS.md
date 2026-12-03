# ICE — context for coding agents

ICE compares our own pre-game NHL win probability with Polymarket and Kalshi prices. The founder, Vlad, is not a programmer. Write plain Python and plain HTML. Short files, normal English names, comments only where a line is not obvious.

Read `docs/ROADMAP.md` and `docs/research/nhl-edge-inputs.md` before adding model code.

## Order of work

The backtest comes first. Replay the 2025/26 regular season and report whether the model beats the market. Product pages, accounts, payments, alerts, and news writing wait until that gate is decided.

`backtest/run_backtest.py` replays 2025/26 and writes `web/results.json`. `smoke_test.py` only proves the NHL API and Polymarket refer to the same game. Do not invent win probabilities to fill a gap.

## Leak-free rule

Every prediction uses only information known before puck drop.

- Build features from games dated **before** the game you are scoring.
- `/v1/standings/{date}` is the table after that night's games. For a game on 13 December, read `/v1/standings/2025-12-12`.
- The first two to three weeks of the season are a warm-up and are not scored.
- Home-ice, goalie, and rest adjustments use published values. Do not tune them on 2025/26 results.
- The official starting goalie and the official scratches are known before the game. That game's shots, goals, and time on ice are not inputs.
- Compare with the market's pre-game price, not the price after the puck drops.
- NHL EDGE season totals and end-of-season "last 10" lists have no as-of date. They include games that had not been played yet. They are not inputs to the 2025/26 backtest. Prior-season EDGE is only a preseason prior, and v1 does not use EDGE tracking (speed, distance, shot MPH, zone time).

## v1 inputs

Keep the formula small. Details and sources are in `docs/research/nhl-edge-inputs.md`.

1. Team strength from earlier games, with a prior from the previous season.
2. Rolling 5-on-5 score-adjusted expected-goal share.
3. Shrunk power-play and penalty-kill rates, plus penalty rate.
4. Starting goalie goals saved above expected (GSAx).
5. Home ice.
6. Rest, including a back-to-back flag.

Compute expected goals from NHL play-by-play. MoneyPuck's files are free for non-commercial use only; do not ship them in a paid product.

## Data we may call

Free sources only:

- `https://api-web.nhle.com`
- `https://api.nhle.com/stats`
- Polymarket Gamma: `https://gamma-api.polymarket.com`
- Polymarket CLOB: `https://clob.polymarket.com`

Send a normal User-Agent and follow redirects. The old host `statsapi.web.nhl.com` is dead.

A paid API needs Vlad's explicit yes before anyone adds it. That includes The Odds API (Pinnacle), Jev, and any other billed service. Kalshi is in the plan and is not a v1 source until we know it is free and Vlad says to use it.

Cache raw responses under `data/`. That directory is gitignored.

## Secrets

API keys and tokens live in environment variables only. Never commit them, and never paste them into source, docs, or fixtures.

## Pull requests

Small pull requests. One task per branch. `main` changes only through a pull request. Do not merge, and do not deploy production, unless Vlad says to deploy.
