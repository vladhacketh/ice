# ICE

ICE is an NHL analytics project. For each game we estimate the chance a team wins **before puck drop**, then compare that number with the price on Polymarket (and later Kalshi). The gap between the two is the edge. We explain the gap in plain language.

ICE does not take bets and does not hold anyone's money. It sells analysis, later, only if the backtest shows the number is worth publishing.

The backtest comes first. We replay the 2025/26 regular season using only facts that were known before each game. The website below is a placeholder until that test has a result.

## What is in this repo

```
README.md                         this page
AGENTS.md                         rules for coding tools
docs/ROADMAP.md                   phases; the backtest is the gate
docs/research/nhl-edge-inputs.md  which stats are safe to use
backtest/                         Python for the season replay
web/                              results site (one placeholder page)
data/                             cached API replies (not in git)
```

`backtest/` today only checks that we can read one real 2025/26 game from the NHL and the matching Polymarket market. There is no win-probability model yet.

## How to run the data check

You need Python 3.11 or newer. Nothing to install.

From the repo folder:

```bash
python3 backtest/smoke_test.py
```

A good run names the game, names the Polymarket market, and says they are the same game. It saves the raw replies under `data/raw/`. That folder stays on your machine. It is listed in `.gitignore`, so it is not committed.

Open the site on your own computer:

```bash
python3 -m http.server 8000 --directory web
```

Then visit `http://localhost:8000`. The page says results are coming soon. Stop the server with Ctrl+C.

## How deploys work

The site is plain HTML in `web/`. Vercel's free tier serves it with no build step and no framework.

One-time setup, when Vlad wants previews:

1. In Vercel, import the GitHub repo `vladhacketh/ice`.
2. Set the root directory to `web`.
3. Framework preset: Other. There is no build step. Leave the build command empty, and leave the output directory empty, so Vercel serves the HTML in `web` as it is.
4. Production branch: `main`.

After that:

- Every other branch, and every pull request, gets a **preview** link. A preview is a temporary copy of the site. It is not the public site.
- The public site updates only when `main` changes. Merging into `main` is the deploy.
- Do not merge to `main` until Vlad says to deploy. Opening this pull request does not publish anything.

## How we change the code

A pull request is a proposal to change the shared code. We read it before it lands on `main`. Keep each one small: one task, one branch.

Keys, if we ever need one, go in environment variables on the machine or in Vercel. They never go in a file that git tracks.
