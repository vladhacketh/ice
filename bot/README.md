# Trading bot

The bot places the same bets the paper rules already log. It does not decide the bet. When a paper row has `bet` set, the watcher hands that row to the bot.

Until 22 December 2026 the bot cannot send a real order. That is the day after the account is funded. Before then it only writes down the order it would have sent.

The live allowlist in `config.json` is empty. No strategy is turned on. The Sunday check is what fills that list.

## What it will trade

Each allowed strategy bets a fixed stake, $5 unless `config.json` says otherwise. The order is a limit at the paper price, rounded down to the next cent, so it never pays more than the paper bet.

- A resting bid is posted at our bid. It does not cross the spread.
- A rule that takes the ask will pay up to that ask and no more.

The order buys as many contracts as that stake covers, and it never spends more than the stake.

The bot stops for the rest of the UTC day when settled bets are down $20. A settled paper row is copied onto the bot's stake, so a $1 paper loss is a $5 bot loss. It will not hold more than $50 of open bets. It sends one order per game per strategy. Fast goal's moneyline and its period bet are two markets, so both can be sent.

## How to turn it on

Not before 22 December 2026. Then, all of these have to be true:

1. Add the strategy names to `allowlist` in `bot/config.json`. The names have to match the paper rows.
2. Set `"mode"` to `live` in that same file.
3. Set the GitHub secret `BOT_ENABLED` to the word `true`.
4. Add the account secrets below.
5. Make sure `bot/KILL` is not on the `ice-paper` branch.

Leave mode as `dry-run` until you mean to send orders. `dry-run` writes the order and reads the public price. It does not use the account.

## Secrets

The bot reads these from the environment. GitHub Actions should store them as secrets. Nothing here is written in the repo, and the bot does not print them.

| Secret | What it is |
| --- | --- |
| `BOT_ENABLED` | The word `true` when real orders are allowed. Anything else is a dry-run. |
| `POLYMARKET_PRIVATE_KEY` | The MetaMask private key. |
| `POLYMARKET_FUNDER` | The Polymarket profile address, if the funds are not in the MetaMask address itself. Leave it unset for a plain wallet. |
| `POLYMARKET_SIGNATURE_TYPE` | `0` for a plain wallet. `2` for MetaMask connected through Polymarket's proxy. `1` for an email login. |
| `KALSHI_API_KEY_ID` | The Kalshi API key id. |
| `KALSHI_PRIVATE_KEY` | The Kalshi RSA private key, the whole PEM block. |

Before the first live order, install the two libraries on the machine that sends it: `pip install py-clob-client cryptography`. The dry-run does not need them. The nightly watcher does not install them.

## How to stop it

Put an empty file named `KILL` in `bot/` on the `ice-paper` branch and push that branch. The next watcher run sees it and stops. No dry-run order is written after that, and no real order is sent.

On your own machine, the same file at `bot/KILL` stops it. Deleting the file turns that switch off. `BOT_ENABLED` and `mode` still have to be set before a real order can go out.

## Shadow

In dry-run the bot writes every paper strategy, including names that are not on the allowlist. The allowlist still decides what can be sent live.

Each of those rows is marked `shadow`. Next to the order is the public book at that moment: the best bid, the best ask, and how many contracts are offered at our price or better. `likely_fill` is true when that size is above zero and the order is allowed to trade there. A maker order is post-only. If its limit is at or above the best ask, that crosses, the exchange would reject it, and the row is a skip with reason `would cross` and `likely_fill` false. It is not sent. A book with an empty side, or a best ask at 2 cents or below or at 98 cents or above, is a decided market. That row is a skip with reason `decided market`, and it is not sent either.

The book read uses the public price only, gives up after three seconds, and a failure is just a short name on the row. The paper log still saves.

A strategy that is not on the allowlist is written down and does not count toward the $50 or the daily loss. Those rows are the evidence for this week. A strategy that is on the allowlist still counts, the same way it will when the bot is live.

## Where the log goes

Every bet the bot sees, every dry-run order, and later every real fill, is appended to `bot/log.json`. The goal watcher commits that file on the `ice-paper` branch, the same way it commits the paper log. It is not committed on `main`.
