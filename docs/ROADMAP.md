# ICE roadmap

The backtest gates everything after it. Brand and design can run beside the backtest. The product is built only after the backtest gives its answer.

The picture in the plan is six phases and one gate. This file is that picture, written out. Owners are not assigned yet; Vlad assigns them.

Where we are: phase 0 is done. Phase 1 is the backtest in `backtest/run_backtest.py`. The results page is `web/`. The smoke test still checks that the data sources connect.

## Phase 0 — Access

Status in the plan: data access done.

NHL and Polymarket are reachable without a key. Polymarket listed about 1,320 NHL game markets for the 2025/26 regular season. API keys for The Odds API and for Jev wait until a later step needs them, and only after Vlad says yes to a paid service.

## Phase 1 — Backtest on 2025/26

Status in the plan: next.

Replay the regular season (about 1,300 games).

1. Collect schedule, results, goalies, and play-by-play from the NHL, and pre-game prices from Polymarket.
2. Compute our own expected goals from shot location and type.
3. Run the v1 formula. The inputs are listed in `docs/research/nhl-edge-inputs.md`: team strength from earlier games, rolling 5-on-5 score-adjusted xG share, shrunk power play and penalty kill plus penalty rate, starting goalie GSAx, home ice, and rest.
4. The plan also compares a simple formula with Jev, and compares both with Polymarket, Kalshi (if history is available), and Pinnacle. Jev and Pinnacle are paid. They stay out until Vlad says yes.
5. Report accuracy, hypothetical profit when the edge is above 5 points, and closing-line value.

Rules for the test: each game uses only what was known before it started; the first two to three weeks are a warm-up and are not scored; adjustments use published values rather than values fit to this season.

## Phase 2 — Brand and design

Status in the plan: in parallel with phase 1.

Name, logo, colours, mock-ups of the four screens (tonight's games, match card, player card, fan mode), and a design system. The look is a calm dark financial tool: big numbers, the record in plain sight, a methodology page, and a clear disclaimer (18+, analysis not a bet). Mobile first.

## Gate

An edge means build the product in full.

No edge means we refocus on what usually works without a better model: reacting to lineup and goalie news faster than the market, and flagging games where Polymarket and Pinnacle disagree.

## Phase 3 — Repository and MVP

Plan label: about one week, after the gate.

The product itself: data jobs, a page per game, the public scorecard, alerts, and three payment rails (crypto, Stripe after written approval, and a high-risk card processor still to be confirmed). GitHub, Cursor, and Codex are how the code is written. This GitHub repo already exists so phase 1 has a place to live. That does not start phase 3.

## Phase 4 — Launch and traffic

Plan label: ads only after two to three weeks of public results.

X and Telegram, nightly expert takes, daily recaps, user referrals, and a focus on the US, where the target markets are allowed. An automatic page per game is for search. We do not run paid ads before there is a public record.

## Phase 5 — Month 2 and beyond

Plan label: after launch.

Team strength built from players (so a scratch moves the number), season simulation, fan mode, and a Kalshi price-gap signal. Smart wallets, if ever, need a legal review. We never hold user funds.
