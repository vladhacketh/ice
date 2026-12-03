# ICE

ICE is an NHL analytics project. For each game we estimate the chance a team wins **before puck drop**, then compare that number with the price on Polymarket and Kalshi. The gap between the two is the edge. We explain the gap in plain language.

ICE does not take bets and does not hold anyone's money. It sells analysis, later, only if the backtest shows the number is worth publishing.

The backtest comes first. We replay the 2025/26 regular season using only facts that were known before each game. The site in `web/` shows that result.

## What is in this repo

```
README.md                         this page
AGENTS.md                         rules for coding tools
docs/ROADMAP.md                   phases; the backtest is the gate
docs/research/nhl-edge-inputs.md  which stats are safe to use
backtest/                         Python for the season replay
web/                              results page (plain HTML)
data/                             cached API replies (not in git)
```

`backtest/run_backtest.py` replays the season. `backtest/smoke_test.py` only checks that the NHL and Polymarket are talking about the same game.

## How to rerun the backtest

You need Python 3.11 or newer, and numpy.

From the repo folder:

```bash
python3 backtest/run_backtest.py
```

If Python says numpy is missing, install it once with `pip install numpy` and run the command again.

The first run downloads the 2024/25 and 2025/26 seasons from the NHL, and the Polymarket prices. That takes a while. It saves the raw replies under `data/raw/`. That folder stays on your machine. It is listed in `.gitignore`, so it is not committed. The next run reuses those files and only downloads what is missing.

A good run prints whether our number beat Polymarket's, which factors helped, and the pretend-bet result. It also prints a timing study: the market's score at each hour before puck drop, whether unexpected goalies move the price, and pretend bets placed early. Then it prints three strategy tests: the Kalshi price against Polymarket, fading a win streak, and betting only in the quietest third of markets. It writes `web/results.json`. No bets are placed.

The Kalshi test uses Kalshi's public price history, with no key. The quiet-market split uses dollars traded before puck drop. The lifetime total on the market page includes the game itself, so it is not used. The streak uses only games already played. The cutoffs (5 cents, 3 wins, 3 goals, the thinnest third) were set before looking at the results.

The same command also checks the other 2025/26 prices (totals at 6.5 and 5.5, the -1.5 puck line, and Kalshi anytime goals when the public history covers enough games), which first-half team stats still show up in the second half, and a Stanley Cup simulation from the stats that held up. The 2026/27 Cup table on the page is a preview, not a bet. Player props and period markets are counted, and a type with fewer than 200 games is stopped.

The follow-up at the top of the page asks whether two leads survive a second look. The puck line uses a wider margin model whose three settings were taken from 2023/24 final scores, then fades the -1.5 side at the 24-hour price. Anytime goals use Kalshi's public trades. The scoring rate is fit on games before 1 February 2026 and tested after. A lead is real only when the out-of-sample money and the closing line both clear the noise.

## Frozen puck-line paper log

These rules were copied on 2 December 2026 from the confirmation study. Do not change them because a later week looks good or bad.

- One market per game: the home team's −1.5 if it is listed, otherwise the away team's. Do not switch to whichever side is priced higher that day.
- Flat $1 on No, so the listed team does not win by 2 or more. The final score includes overtime and the shootout.
- The entry is the last trade at or before 24 hours before the scheduled puck drop. Polymarket and Kalshi are logged separately.
- A price outside 5 to 95 cents is not a bet. The published taker fee is charged. Maker rebates are ignored.
- Log the bet only while the game has not started. Do not backfill a game that is already live or final.
- The close is the last trade before puck drop. It is filled in later, and it is only used for closing-line value.
- The first 24-hour moment is 2 December 2026. Nothing earlier is added.

The log is `web/paper.json`. A GitHub Actions job (`.github/workflows/paper-fade.yml`) runs it every day at 16:15 UTC and commits that file. GitHub only runs a schedule from the default branch, so until this branch is that branch the job is started by hand with "workflow_dispatch". It does not merge and it does not deploy production.

```bash
python3 backtest/paper.py
```

## In-game prices

`backtest/live.py` asks whether the 2025/26 in-game price lags a goal. The NHL play-by-play has no wall clock, so the clock is ESPN's public feed. The model starts from the last price before the opening faceoff and then uses only the score, the clock, and the manpower. The pretend bet was fixed first: flat $1 when that model and the Polymarket price differ by more than 8 cents, on the last trade in the 2 minutes after a regulation goal. NHL EDGE has no free live game feed, and a date on the season page does not turn it into one.

```bash
python3 backtest/live.py
python3 backtest/execute.py
```

`execute.py` asks whether that goal bet could have been filled. The rules were set before the trades were read. The fill is the first taker buy of the token in the 30 seconds after a delay of 0, 15, 30, 60, or 120 seconds. 60 seconds is the one that is judged. One bet per game, the earliest goal whose fill covers the stake. A $50 bet and a $500 bet count only when that many dollars traded at or below the ask in the next minute. The historical Polymarket fee is charged, which is zero on these moneylines. A later 5 cent fee is shown beside it and is not the verdict. Real needs at least 100 games, a 90% range above zero, and a profit that remains after the best 10 games are removed. The edge dies at the first delay where that stops being true.

## Paper goal alerts

These rules were frozen on 2 December 2026, before the runner watched a live game. Do not change them because a week looks good or bad. This is paper only. No order is sent. The runner watches for two to three weeks and then stops being the question.

- Regular-season games from 2 December 2026. A game that is already final is not backfilled. Goals already on the board the first time we see a live game are not alerts.
- The NHL play-by-play has no wall clock. The goal time is the ESPN wall clock for that same goal. Detect time is when the job first sees the goal on the NHL feed. Detection delay is detect time minus goal time.
- Regulation goals only. One alert per game.
- The fair price is the frozen live win model after the goal: the pre-game close, then the score, the clock, and the manpower on that play.
- We act 30 seconds after we detect the goal. That is the delay that still cleared the fill study. The 60-second row is not used.
- The price is the first taker buy of that token in the 30 seconds after we can act. A last print is not a fill. A sale is not a buy.
- Buy home when the model is more than 8 cents above that ask. Buy away when the away chance is more than 8 cents above that ask. If both clear, take the wider gap. Prices outside 5 to 95 cents are skipped.
- The alert is logged only when at least $50 traded at or below that ask from the moment we can act through the next 60 seconds.
- If another regulation goal appears before the alert is logged, and it is within 2 minutes of this goal, this goal is not an alert. An alert already in the log stays there.
- Polymarket is the alert. Kalshi is the same moment, written beside it, not a second alert. The published fee is charged.
- Grade at the final, overtime and shootout included. Profit is on $1 at the filled price. The $50 is the size we required, not a different payout.
- `deliver()` is the hook for a later message. It sends nothing. No email, no Telegram, no secret in the repo.

```bash
python3 backtest/alert.py
```

A GitHub Actions job (`.github/workflows/goal-alert.yml`) runs that through each night's games from `main`. Crons from 22:00 to 07:00 UTC, on odd minutes about twenty minutes apart, each start a window only when one is not already running. A window that starts a few hours before puck drop waits for the games. One job stays under six hours. If games are still on, it starts the next job. The log is committed to the `ice-paper` branch, as `paper/alerts.json`, not to `main` and not under `web/`. The job does not deploy the site.

Goalie form uses every start since 2024/25 and is pulled toward a league-average goalie by 800 shots, so a short hot streak cannot swing it. The goalie weight itself stays the published number. A bet placed hours before the game uses the usual goalie, not tonight's starter. The NHL feed does not say what time a starter was announced.

What the replay refuses to do:

- It does not use a game's own shots or score to predict that game. Ratings update after the day is scored.
- The first three weeks (before 28 October 2025) train the ratings and are not graded.
- Home ice (54%), the back-to-back penalty (about 4 points), and the goalie weight are published numbers. They are not adjusted to fit this season.
- Expected goals are fit from shot distance, angle, and type, using only games already played.
- NHL EDGE tracking is not used. MoneyPuck files are not used.

Open the results on your own computer:

```bash
python3 -m http.server 8000 --directory web
```

Then visit `http://localhost:8000`. Stop the server with Ctrl+C.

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

Then visit `http://localhost:8000`. Stop the server with Ctrl+C.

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
