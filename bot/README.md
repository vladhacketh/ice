# Trading bot

The bot places the same bets the paper rules already log. It does not decide the bet. When a paper row has `bet` set, the watcher hands that row to the bot.

`mode` in `config.json` is `live`. The watcher still writes a dry-run and does not send an order until the GitHub secret `BOT_ENABLED` is the word `true`.

Live orders are Polymarket only. A Kalshi row can still be written in dry-run. A live run skips it and does not call Kalshi.

## What it will trade

Each allowed strategy bets a fixed stake, $5 unless `config.json` says otherwise. The order is a limit at the paper price, rounded down to the next cent, so it never pays more than the paper bet.

- A resting bid is posted at our bid. It does not cross the spread.
- A rule that takes the ask will pay up to that ask and no more.

The order buys as many contracts as that stake covers, and it never spends more than the stake.

The bot stops for the rest of the UTC day when settled bets are down $20. A settled paper row is copied onto the bot's stake, so a $1 paper loss is a $5 bot loss. It will not hold more than $50 of open bets. It sends one order per game per strategy. Fast goal's moneyline and its period bet are two markets, so both can be sent.

The live allowlist is resting bid 6c, price jump 4c, meeting visitor, and resting bid.

## How to turn it on

All of these have to be true:

1. The strategy name is in `allowlist` in `bot/config.json`. The name has to match the paper row.
2. `"mode"` is `live` in that file.
3. Set the repository secret `BOT_ENABLED` to the word `true`. A repository variable does not count. Until that secret is exactly `true`, nothing is sent.
4. Add the account secrets below.
5. Make sure `bot/KILL` is not on the `ice-paper` branch.
6. The order path is not geoblocked. Before every order the bot calls `https://polymarket.com/api/geoblock` from that same path. When `blocked` is true it skips the bet and sends an error webhook. The log line names the country, region, and IP.

The $5 stake, the $20 daily loss, and the $50 open exposure are checked again in code immediately before that order.

## Account

The account is a Polymarket Deposit Wallet, the kind created with email login after 4 May 2026. The signer is `POLYMARKET_PRIVATE_KEY`. The deposit wallet is `POLYMARKET_FUNDER` (`0xaa77b24f7734d89f237edd7d23689aeb873617e2`). The client is `polymarket-client` 0.24.0. It derives the CLOB API credentials from the private key when a live call starts. Orders use signature type 3. A relayer key is not used.

The watcher that can send an order runs on the Mac, which is the order path. GitHub-hosted runners are in the United States, and the watch job does not fall back to one. Leave the two relay secrets unset unless a relay's own geoblock check returns `blocked: false`.

## Secrets

The bot reads these from the environment. GitHub Actions should store them as secrets. Nothing here is written in the repo, and the bot does not print them.

| Secret | What it is |
| --- | --- |
| `BOT_ENABLED` | The word `true` when real orders are allowed. Anything else is a dry-run. |
| `POLYMARKET_PRIVATE_KEY` | The signer private key for `0x918C09C9DD6Aea110D0A34BB8189F20297A38943`. |
| `POLYMARKET_FUNDER` | The deposit wallet `0xaa77b24f7734d89f237edd7d23689aeb873617e2`. |
| `POLYMARKET_RELAY_URL` | Optional. The base URL of a relay whose geoblock check is clear. Leave unset. |
| `POLYMARKET_RELAY_TOKEN` | Optional. Sent as `X-Ice-Relay`. Required when the URL is set, and unused when it is not. |

The proof job installs the client. A watch run installs it only when `BOT_ENABLED` is `true`. Dry-run does not need it.

## Proof

`Polymarket account proof` is a `workflow_dispatch` job. It does not post an order and it does not turn live mode on. The runner choice defaults to `ice-mac`. `github` runs the same checks on a GitHub-hosted machine. The Python step is the watch job's `bash watcher/job_python.sh client`. It checks that `model/polymarket.py` does not shadow the client, prints the geoblock result, checks the signer and the funder, reads the collateral balance, reads Data API v2 positions, and reads the latest open or matched order in `bot/log.json` on `ice-paper` (the settlement fallback included), and checks that a cancelled order comes back with no fill. It signs a $1 limit order. It also checks that the NHL API, the CLOB, and Kalshi answer. ESPN HTTP 403 is a warning, because that is what the Mac's VPN sees. Exit 2 means `POLYMARKET_PRIVATE_KEY` or `POLYMARKET_FUNDER` is missing. Exit 3 means those checks passed and the order path is geoblocked, so live orders would be refused.

## Mac runner

Live orders run on the MacBook Air. The self-hosted runner is named `vlad-macbook-air`. Its labels are `self-hosted`, `macOS`, `ARM64`, and `ice-mac`. The watch job asks for `self-hosted` and `ice-mac`.

Keep the Mac awake, plugged in, and on the VPN. Sleep or a VPN that leaves Ukraine makes the geoblock check fail, and the bot skips the order.

From the runner's folder, `./run.sh` starts it in the foreground and Ctrl-C stops it. If it was installed as a service, `./svc.sh start` starts it and `./svc.sh stop` stops it.

When a game is due and the Mac does not pick up the watcher, the run sends an error webhook and leaves the job queued. It does not move the job to a GitHub-hosted runner. At the start of the watcher, a blocked geoblock sends an error webhook as well. Each order checks geoblock again, skips when `blocked` is true, and sends an error webhook.

## How to stop it

Turn live off by setting the secret `BOT_ENABLED` to `false`, or by putting an empty file named `KILL` in `bot/` on the `ice-paper` branch and pushing that branch. Either one stops the next order. The `KILL` file also stops the dry-run write. Deleting `KILL` does not by itself start live orders again.

On your own machine, `bot/KILL` is the same stop. Removing that file leaves the secret in charge.

## Shadow

In dry-run the bot writes every paper strategy, including names that are not on the allowlist. The allowlist still decides what can be sent live.

Each of those rows is marked `shadow`. Next to the order is the public book at that moment: the best bid, the best ask, and how many contracts are offered at our price or better. `likely_fill` is true when that size is above zero and the order is allowed to trade there. A maker order is post-only. If its limit is at or above the best ask, that crosses, the exchange would reject it, and the row is a skip with reason `would cross` and `likely_fill` false. It is not sent. A book with an empty side, or a best ask at 2 cents or below or at 98 cents or above, is a decided market. That row is a skip with reason `decided market`, and it is not sent either.

The book read uses the public price only, gives up after three seconds, and a failure is just a short name on the row. The paper log still saves.

A strategy that is not on the allowlist is written down and does not count toward the $50 or the daily loss. Those rows are the evidence for this week. A strategy that is on the allowlist still counts, the same way it will when the bot is live.

## Where the log goes

Every bet the bot sees, every dry-run order, and later every real fill, is appended to `bot/log.json`. The goal watcher commits that file on the `ice-paper` branch, the same way it commits the paper log. It is not committed on `main`.
