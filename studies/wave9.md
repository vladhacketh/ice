# Wave 9: Azuro and Overtime

Pulled on 5 December 2026. Research only. No wallet, no bet, no paid feed. Nothing here changes the paper rules.

**Do not add either venue to the paper test.** There is no rule to freeze. Azuro's public board had one NHL game, and that game is not on the NHL schedule. Overtime lists the real NHL slate, but the prices are behind an approved key, so there is nothing to score. Neither venue has a public price history for 2025/26 or 2026/27, so the post-goal, period-winner, and period-total backtests were not run.

## Azuro

**NHL on the board: a single prematch game, and it is the wrong one.** At 10:01 UTC the Polygon feed (`environment=PolygonUSDT`) had one prematch NHL game and zero live NHL games: Boston Bruins against Nashville Predators, game id `1006000000000092912133`, turnover 0. The listed start slid from 19:42 UTC to 19:44 UTC during the pull. The NHL schedule for 5 December has Detroit at Boston (18:00 UTC) and Columbus at Nashville (19:00 UTC). Boston and Nashville are not playing each other.

The same query on Base (`BaseWETH`), Chiliz (`ChilizWCHZ`), Gnosis (`GnosisXDAI`), and BSC (`BscUSDT`) returned no NHL games. Gnosis is marked discontinued in Azuro toolkit 7.2.0. Ice hockey as a sport did have other leagues on Polygon (16 prematch games: KHL, Liiga, SHL, and one NHL). A search for "Maple Leafs" returned nothing. A search for finished NHL games returned nothing.

**Markets on that one game, 41 conditions.** Moneyline, totals, and first-period markets are listed. Second period and third period are not.

| Market | Quote at 10:01 UTC | Implied prices, summed |
| --- | --- | --- |
| Match winner, including overtime | Bruins 1.58, Nashville 2.27 | 63.3% + 44.1% = 107.3% |
| Regulation result | Bruins 1.96, draw 3.96, Nashville 3.01 | 51.0% + 25.3% + 33.2% = 109.5% |
| First-period result | Bruins 2.59, draw 2.64, Nashville 3.16 | 38.6% + 37.9% + 31.6% = 108.1% |
| First-period total 1.5 | under 1.86, over 1.88 | 53.8% + 53.2% = 107.0% |
| Game total 6.5, including overtime | over 2.09, under 1.65 | 47.8% + 60.6% = 108.5% |

Odds are one decimal number per side. There is no order book. Each condition is flagged prematch and live. The live board itself was empty, so this pull has no in-game price. Buying both sides of the winner costs 107.3 cents per dollar of payout, before any gas. That is the house margin, not an arbitrage.

**How much a bet moves the price.** The public calculation, called with no wallet, returned `maxBet: 0` and `maxPayout: "0"` for this moneyline and for a Premier League market. Azuro's own docs say the real maximum needs the bettor's account address. No wallet was connected, so this study does not have a measured cap, and it does not have a measured move for a $50 or a $500 bet. The quote itself does not change with stake. A bet under the cap would fill at the posted decimal; a bet over the cap would be refused. The cap is unpublished without an account. Recorded turnover on the NHL game is 0.

**Data access.** The documented host `https://api.onchainfeed.org/api/v1/public` returned nginx 404 for the games and the calculation paths. `thegraph.onchainfeed.org` does not resolve. The working pull went through Bookmaker's public proxy of that same feed, `https://bookmaker.xyz/api/feed/`, which their site uses because it rewrites the Azuro host. Sample: `market-manager/games-by-filters?environment=PolygonUSDT&gameState=Prematch&sportSlug=ice-hockey&leagueSlug=nhl`, then `conditions-by-game-ids` for the game id above. The bets subgraph proxy returned an empty schema. There is no public odds history, so 2025/26 and 2026/27 cannot be replayed. No closing line, no goal-lag, no cross-venue check against Kalshi or Polymarket: the listed game is not a real game on those books either.

Sources: [Azuro backend API](https://gem.azuro.org/hub/apps/APIs/backend), [bet calculation](https://gem.azuro.org/hub/apps/toolkit/bet/getBetCalculation), toolkit 7.2.0 on npm (`@azuro-org/toolkit`), NHL schedule `https://api-web.nhle.com/v1/schedule/2026-12-05`.

## Overtime

**NHL is listed. The prices are not public.** `GET https://api.overtime.io/overtime-v2/sports` (no key) returns 672 leagues. NHL is id 6, sport Hockey, label NHL, not hidden, period type `period`, provider `opticOdds`. The payload has no live flag on any league. The market-type list (955 types, also no key) includes winner, spread, total, and first, second, and third period winner and total (`firstPeriodWinner` 10021, `thirdPeriodWinner` 10023, `firstPeriodTotal` 10031, `thirdPeriodTotal` 10033).

Odds, live markets, and liquidity are a different route. On Optimism (10), Arbitrum (42161), and Base (8453):

`GET /overtime-v2/networks/{chain}/markets?leagueId=6` and `GET /overtime-v2/networks/{chain}/live-markets` both returned `401 {"error":"Unauthorized: Invalid API key"}`.

The docs say a key is issued only to an approved organization, and not for a small or personal project. No key was requested and none was used. The old host `overtimemarketsv2.xyz` does not resolve. Their docs also name a 2% protocol fee on top of oracle odds, and say the treasury is now the only liquidity provider ([AMM and liquidity](https://docs.overtime.io/learn-about-overtime/overtime-amm-and-liquidity-mechanics.md)). Without a quote, that fee cannot be turned into a price, a $50 impact, or a $500 impact.

**What is public is the game list, not the odds.** `GET https://api.overtime.io/overtime-v2/games-info` is 13.4 MB and 35,643 games, with scores and no prices. NHL club-against-club games in it: 373. Of those, 309 completed regular-season games, 10 completed preseason games, and 54 still unplayed. Every `lastUpdate` falls in October, November, or December 2026 (130, 125, 118). There is no 2025/26 season in this file. Period scores are present: 252 finished games have three periods, 38 have four, 29 have five. One finished row is Boston 6 (2, 2, 2), Nashville 0 (0, 0, 0), last update 23 October 2026. Open rows match today's real slate, including Boston against Detroit and Nashville against Columbus. `live-scores` is also public, and it carries a clock and a score, not a price.

That is not enough to backtest a post-goal edge, a period winner, or a period total. There is no quote to fill against, no fee to subtract, and no later price for a closing line. Speed after a goal, and a cross-venue sum under 100%, were not measured.

Sources: [sports](https://docs.overtime.io/overtime-v2-integration/overtime-v2-sports), [market types](https://docs.overtime.io/overtime-v2-integration/overtime-v2-market-types), [markets, key required](https://docs.overtime.io/overtime-v2-integration/overtime-v2-markets-protected), [live markets, key required](https://docs.overtime.io/overtime-v2-integration/overtime-v2-live-markets-protected), [games info](https://docs.overtime.io/overtime-v2-integration/overtime-v2-games-info).

## Recommendation

Leave both venues off the paper watcher.

Azuro can be read, on Polygon, through a third-party proxy, and the quotes are a single decimal with a margin of about 7 to 9 cents on the dollar. The board on this pull was one NHL game that the NHL is not playing, with no second-period or third-period market, no live game to price, and no history. Overtime has the games and the period markets in its catalog, on Optimism, Arbitrum, and Base, and then stops: the odds return 401, and the public history is scores for the first two months of 2026/27 only.
