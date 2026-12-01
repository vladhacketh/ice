# ICE research: NHL EDGE, public API, and pre-game model inputs

**Date:** 1 December 2026 (Europe/Lisbon)  
**Purpose:** Decide which statistics belong in ICE's formula-based v1 win-probability model, and which can be used in a leak-free backtest of the 2025–26 regular season versus Polymarket.  
**Constraint:** free data only. No paid APIs, no sign-ups.  
**How this was checked:** official NHL EDGE pages, community API docs, and live `curl` probes of `api-web.nhle.com` and `api.nhle.com` on 1 December 2026. Example mid-season game used: Edmonton at Toronto, 13 December 2025, game id `2025020499`.

**Bottom line for v1:** Vlad is right that Elo + starting goalie + rest + home ice + “chance quality” is a short list — but the missing pieces that actually predict future wins are **score-adjusted 5-on-5 expected-goal share, special teams, and the starting goalie's goals saved above expected (GSAx)**, not NHL EDGE skating speed or shot speed. EDGE is a fan-facing tracking product. Almost everything it publishes is a **full-season total** (or the last 10 games of that season). There is **no as-of-date parameter**, so we cannot ask the API “what did this look like before game X.” Using 2025–26 EDGE season totals in a 2025–26 backtest would leak the future. The official tracking numbers (speed, distance, bursts, shot MPH) also **cannot** be rebuilt from play-by-play. For a honest backtest, get chance quality and goaltending from MoneyPuck's free game-by-game files (or from NHL play-by-play), not from EDGE leaderboards.

---

## 1. What NHL EDGE publishes

Official site: [nhl.com/nhl-edge](https://www.nhl.com/nhl-edge/skaters) (skaters, [goalies](https://www.nhl.com/nhl-edge/goalies), [teams](https://www.nhl.com/nhl-edge/teams), [comparisons](https://www.nhl.com/nhl-edge/comparisons)). Redesign announced 9 October 2025: [NHL.com story](https://www.nhl.com/news/topic/nhl-edge/nhl-edge-site-new-look-has-advanced-statistics-for-everybody).

These are puck- and player-tracking stats from arena sensors, plus some ordinary box-score rates dressed up with percentiles and league averages.

### Skaters

| Stat | What it means |
| --- | --- |
| Top / hardest shot speed (MPH) | Fastest recorded shot, plus counts of shots at 100+, 90–100, 80–90, 70–80 MPH |
| Average shot speed | Mean shot velocity |
| Max skating speed (MPH) | Fastest recorded skating burst |
| Speed bursts | Counts of bursts at 22+ MPH, 20–22, 18–20 |
| Total distance skated | Miles for the season |
| Distance per 60 minutes | Mileage rate, so ice time is normalized |
| Most miles in a game / period | Single-game and single-period peaks |
| Last-10-games distance | Miles and time on ice by game, split all / even / PP / PK |
| Shots and goals by location | 17 rink areas (crease, low slot, high slot, circles, points, corners, etc.) plus rolled-up high-danger / mid-range / long-range |
| Shooting percentage by location | Goals / shots on goal in those areas |
| Zone time % | Share of ice time in offensive, neutral, defensive zone (all situations and even strength) |
| Zone-start % | Share of shifts starting in OZ / NZ / DZ (added in the 2025–26 redesign) |

### Goalies

| Stat | What it means |
| --- | --- |
| Save % by location | All / high-danger / mid-range / long-range, plus the same 17 areas |
| 5-on-5 save % | Even-strength save percentage |
| 5-on-5 save % in close games | Same, restricted to close score states |
| Games (or share of games) above .900 | Counting stat of “good” starts |
| Last-10 save % | Per-appearance save % for the last 10 games (all situations and 5v5) |
| GAA, point %, goal support, goal differential per 60 | Ordinary goalie/team context, not tracking-specific |

### Teams

Same tracking family, rolled up to the team: hardest / average shot speed and shot-speed buckets; max speed and burst counts (sometimes split by forwards vs defence); distance total and per 60 (all / even / PP / PK); high-danger shots on goal; zone time % by strength (all / ES / PP / PK); **shot-attempt differential and shots-on-goal differential** (with league ranks).

Shot-location area names observed in the API: Behind the Net, Beyond Red Line, Center Point, Crease, High Slot, L Circle, L Corner, L Net Side, L Point, Low Slot, Offensive Neutral Zone, Outside L, Outside R, R Circle, R Corner, R Net Side, R Point. Rolled-up codes: `all`, `high`, `mid`, `long`, and combinations.

### What EDGE is not

EDGE does not publish expected goals, Corsi, Fenwick, GSAx, score-adjusted shot share, or a pre-game win probability. High-danger shots on EDGE are a **location bucket**, not an xG model.

---

## 2. The public API: what is really returned

No auth, no API key. A browser-like `User-Agent` is enough. `now` URLs **307-redirect** to the current season and game type; clients must follow redirects. On 1 December 2026, `https://api-web.nhle.com/v1/edge/skater-landing/now` redirected to `/v1/edge/skater-landing/20262027/2` (the in-progress 2026–27 regular season).

Community maps of the routes:

- [Edgework investigation](https://problemxl.github.io/edgework/research/nhl-edge-endpoints/) (webpack + live capture; most complete EDGE catalog)
- [Zmalski/NHL-API-Reference](https://github.com/Zmalski/NHL-API-Reference) (issue [#69](https://github.com/Zmalski/NHL-API-Reference/issues/69) is the EDGE thread)
- [sdv-py NHL EDGE docs](https://py.sportsdataverse.org/docs/nhl/reference/nhl_edge/skater)
- Broader web API notes: [sportsapis.dev/nhl-api](https://sportsapis.dev/nhl-api) (tested 2 November 2026)

### EDGE routes that returned data (probed)

Base: `https://api-web.nhle.com/v1/edge/...`  
Season is `YYYYYYYY` (e.g. `20252026`). Game type `2` = regular season, `3` = playoffs. Team ids are numeric (Toronto = `10`). Player ids are standard NHL ids (McDavid = `8478402`).

| Route pattern | What it returns |
| --- | --- |
| `skater-landing/{season}/{gameType}` | League leaders: hardest shot, max speed, total distance, max-game distance, high-danger SOG, OZ/DZ time |
| `goalie-landing/{season}/{gameType}` | Leaders: high-danger SV%, high-danger saves / goals against, 5v5 SV%, games above .900. Includes `minimumGamesPlayed` (25 for 2025–26) |
| `team-landing/{season}/{gameType}` | Leaders: 90+ MPH shots, 22+ MPH bursts, distance per 60, high-danger SOG, OZ/NZ/DZ time |
| `skater-detail/{playerId}/{season}/{gameType}` | Bio + season totals and percentiles: top shot speed, skating speed / bursts, total and max-game distance, SOG by location, zone time % |
| `goalie-detail/{goalieId}/{season}/{gameType}` | Bio + GAA, games above .900, goal differential/60, goal support, point %, save location summary and 17-area detail |
| `team-detail/{teamId}/{season}/{gameType}` | Team record + shot speed, skating speed, total distance, SOG by location, zone time % |
| `*-comparison/{id}/{season}/{gameType}` | Bundled comparison payload. Skater adds last-10 distance and **zone starts**. Goalie adds last-10 SV% (all and 5v5) plus 5v5 detail (SV%, SV% close, shots, shots/60). Team adds last-10 distance and shot differential |
| `skater-shot-speed-detail/{id}/{season}/{gt}` | Top 10 individual hardest shots (each with date and game) + season shot-speed buckets |
| `skater-skating-speed-detail/{id}/{season}/{gt}` | Top 10 individual max-speed bursts + season burst counts |
| `skater-skating-distance-detail/{id}/{season}/{gt}` | **Last 10 games only** (per-game miles and TOI by strength) + **season totals** by strength (`all` / even / PP / PK) |
| `skater-shot-location-detail/{id}/{season}/{gt}` | Season SOG / goals / SH% by 17 areas and by danger bucket |
| `goalie-shot-location-detail/{id}/{season}/{gt}` | Season save % by area and danger bucket |
| `goalie-5v5-detail/{id}/{season}/{gt}` | Last-10 5v5 SV% + season 5v5 / close SV% |
| `team-shot-speed-detail`, `team-skating-speed-detail`, `team-skating-distance-detail`, `team-shot-location-detail` | Team equivalents |
| `team-zone-time-details/{teamId}/{season}/{gt}` | Note the plural `details`. Zone % + rank + league average by strength, plus shot-attempt and SOG differential |
| `*-top-10/...` | Leaderboards; many situation/sort combos legally return `[]` |
| `/v1/cat/edge/skater-detail/...` | A “cat” variant also exists and returned the same 2025–26 McDavid season totals |

Landing and detail responses include `seasonsWithEdgeStats`. On 1 December 2026 this listed regular-season data for **2021–22 through 2026–27**, and playoffs through 2025–26. That is earlier than some write-ups claim (Edgework said tracking pages start in 2024–25). A direct check confirms real numbers, not empty shells: McDavid's 2023–24 `skater-detail` returned 76 GP and 277.68 miles skated. Treat EDGE as available from **2021–22**, with the usual caveat that the public site and some goalie-location views were expanded later (Edgework noted goalie shot-location leaderboards starting 2025–26).

### Probes that failed or do nothing (important for backtesting)

| Probe | Result |
| --- | --- |
| `?date=2025-12-01` or `?asOf=2025-12-01` on detail / distance URLs | HTTP 200, **query string ignored**. McDavid 2025–26 totals were still the full-season 82 GP / 330.27 miles |
| `/skater-detail/{id}/20252026/2/2025-12-01` (date in the path) | 404 |
| `/v1/edge/game/{gameId}` and `/v1/edge/skater-game-detail/{id}/{gameId}` | 404 |
| `/v1/edge/skater-skating-distance-games/...` | 404 |

There is **no as-of-date, no full game-by-game EDGE history, and no game-level EDGE endpoint** in the public API.

### Granularity (the leak question)

| What you see | Granularity | Usable as pre-game input for a 2025–26 backtest? |
| --- | --- | --- |
| Almost all EDGE totals, percentiles, ranks, zone time, shot/save maps, burst counts, shot-speed buckets | **Season-to-date in a live season; full-season totals once the season is over** | **No, not if you query 2025–26 after the season.** Those numbers include games that had not been played yet. |
| `skatingDistanceLast10`, goalie `savePctgLast10` / `savePctg5v5Last10` | The **last 10 appearances of the requested season**, each with a `gameDate` | Only for predicting games **after** those 10 dates. For 2025–26, McDavid's last-10 games were 26 March–16 April 2026. Useless for October–March. |
| Top-10 hardest shots / top-10 max speeds | Individual highlight events, not a complete series | Not a team-strength feature. |
| Prior-season EDGE totals (e.g. 2024–25 queried as a finished season) | Full prior season | Yes, as a **preseason prior only**. Weak, and it goes stale quickly. |

Worked example, queried on 1 December 2026:

- `skater-skating-distance-detail/8478402/20252026/2` returned McDavid last-10 dates `2026-03-26` … `2026-04-16`, and season total **330.27 miles in 82 games**. That is the finished 2025–26 season, not “as of December 2025.”
- Goalie 5v5 last-10 for Scott Wedgewood (`8475809`) in 2025–26 was 12 March–16 April 2026.

**Verdict:** we cannot get “EDGE as it stood before a given game” from this API. Do not use 2025–26 EDGE season totals in the 2025–26 backtest.

### Can we rebuild EDGE from play-by-play or shifts?

**Partly, and only the non-tracking parts.**

Play-by-play (`GET https://api-web.nhle.com/v1/gamecenter/{gameId}/play-by-play`) for the 13 December 2025 sample game returned 323 events with types including `shot-on-goal`, `missed-shot`, `blocked-shot`, `goal`, `faceoff`, `penalty`, `hit`, `giveaway`, `takeaway`. Shot and goal events include `xCoord`, `yCoord`, `zoneCode`, `shotType`, shooter, and `goalieInNetId`, plus `situationCode` (manpower). That is enough to rebuild, game by game, then roll forward:

- Corsi / Fenwick / shots on goal and 5v5 vs special-teams splits
- A simple expected-goals model (distance, angle, shot type, manpower) or MoneyPuck xG (see below)
- High-danger / mid / long **from coordinates**, even if the official EDGE zone map is slightly different
- Faceoff wins, including by zone
- Penalty events and power-play opportunities
- Starting and finishing goalie, by seeing who is in net

Shift charts (`GET https://api.nhle.com/stats/rest/en/shiftcharts?cayenneExp=gameId={gameId}`) returned 742 rows for the same game: player, period, start/end time, duration, team. Type `517` is a real shift; type `505` is an event marker (e.g. `EVG`). Joining shifts to shots lets us rebuild time on ice, line/pair usage, and (with faceoff locations) a decent **zone-start** estimate.

**Cannot be rebuilt from public PBP or shifts:** skating speed, speed bursts, distance skated, shot speed in MPH, and official EDGE zone-time percentages. Those need the tracking feed.

The only public tracking frames found are the Goal Visualizer: `GET /v1/ppt-replay/{gameId}/{eventId}` then the `pptReplayUrl` JSON on `wsr.nhle.com` (needs `Referer: https://www.nhl.com/`). That is ~14 seconds around **each goal**, at 10 fps — not full-game tracking. It cannot reconstruct season distance or speed features.

---

## 3. Other free NHL endpoints we will actually use

All of these are free and were probed.

| Endpoint | Role in a leak-free backtest |
| --- | --- |
| `https://api-web.nhle.com/v1/club-schedule-season/{TEAM}/{season}` | Full team schedule: date, venue, home/away, timezone, final score. 2025–26 TOR regular season: 82 games, 8 Oct 2025–15 Apr 2026. Rest, back-to-backs, travel, and schedule density come from this. |
| `https://api-web.nhle.com/v1/schedule/{date}` and `/v1/score/{date}` | League-wide schedule and scores for a day. |
| `https://api-web.nhle.com/v1/standings/{date}` | Record, goal differential, last-10, home/road splits **as of the end of that date**. Confirmed: on 13 Dec 2025 TOR is 14-12-5, 31 GP, which **includes** that night's 3–6 loss to Edmonton. Pre-game standings for a 13 Dec game must use **`/standings/2025-12-12`** (TOR 14-11-5, 30 GP). |
| `https://api-web.nhle.com/v1/gamecenter/{gameId}/play-by-play` | Event feed, shot coordinates. Also ` /wsc/play-by-play/{gameId} ` (similar events). |
| `https://api-web.nhle.com/v1/gamecenter/{gameId}/boxscore` | Player stat lines. Goalies have `"starter": true/false` and a `decision`. 18 skaters + 2 goalies dressed per side. |
| `https://api-web.nhle.com/v1/gamecenter/{gameId}/landing` | Scoring summary, three stars, penalties. |
| `https://api-web.nhle.com/v1/gamecenter/{gameId}/right-rail` | Team game stats (SOG, faceoffs, PP, PIM, hits, blocks, giveaways/takeaways), **official scratches**, head coaches, linescore. Example scratches on 13 Dec 2025: EDM Jones & Stillman; TOR Joshua, Myers, Maccelli. |
| `https://api.nhle.com/stats/rest/en/shiftcharts?cayenneExp=gameId=` | Shift chart (see above). |
| `https://api-web.nhle.com/v1/player/{id}/game-log/{season}/{gameType}` | One row per game for a skater or goalie (G, A, SOG, FO%, TOI, etc.). McDavid 2025–26: 82 rows. Use only games with `gameDate` **before** the target game. |
| `https://api-web.nhle.com/v1/club-stats/{TEAM}/{season}/{gameType}` | Season-total skater and goalie counting stats. **Snapshot for the whole season** — do not use mid-season without rebuilding from game logs. |
| `https://api.nhle.com/stats/rest/en/team/summary` (also `powerplay`, `penaltykill`, `faceoffpercentages`, `realtime`) | League team tables, **season totals only** (PP%, PK%, FO%, SAT%, giveaways, etc.). Same leak warning. Rebuild rates from games. |
| `https://api-web.nhle.com/v1/roster/{TEAM}/{season}` | Roster (end-of-season or current, not a historical daily roster). |

Official scratches and the official starting goalie in the boxscore are the lists the league recorded for that game. They are normally known before puck drop (starters often the morning of; scratches ~an hour before). Using them as pre-game inputs in a historical backtest is standard. Do **not** use anything that only became known during the game (in-game injury replacements, mid-game goalie pulls, that game's shots or goals).

There is **no official historical injury-report API** on these hosts. Daily injury news for a live product will need a news pass (Jev, or a free injury page) and will be messy to reconstruct for 2025–26.

The old `statsapi.web.nhl.com` host is dead (no DNS). Do not use it.

---

## 4. Other free, pre-game-knowable inputs (and which ones matter)

Public win models converge on the same short list. Markets (especially sharp books; Polymarket is a bit noisier) already price most of this, so the job is to measure it cleanly and not add noise.

**MoneyPuck pre-game model** ([about page](https://moneypuck.com/about.htm), rebuilt January 2025): three components — “ability to win” 17%, “scoring chances” 54%, goaltending 29%. Scoring chances are shooting-talent-adjusted expected goals, actual goals, shot attempts, shots on goal, and defensive-zone giveaways, **computed separately by manpower**. Home ice and rest are layered on for individual games, not in the power rankings. Stated effects: home teams win about **54%**; a team that played yesterday when the opponent did not is about **4 percentage points** worse. Favorites won 60–64% of games in recent seasons; log loss ~0.65–0.66. Flurry-adjusted xG is described as more repeatable and more predictive of future winning than raw xG.

**Evolving-Hockey** ([2025–26 point projections](https://evolving-hockey.com/blog/2025-2026-team-point-projections/)): player-level **xSPAR** plus a box-score game-score, rolled up to forwards / defence / goalies, then a logistic matchup model. They tested SPAR and RAPM and found those **worse** at predicting future game outcomes than xSPAR + game score. That is a vote for “project the players, then the game,” not for dumping raw RAPM into v1.

**Dom Luszczyszyn / The Athletic** ([2019 model write-up](https://www.nytimes.com/athletic/1019070/2019/06/14/improving-our-nhl-projection-model-ahead-of-the-2019-20-season/)): player-level Game Score so injuries and lineup changes flow through immediately. Later versions moved from Corsi toward xG and added GSAx. Faceoff differential had a tiny weight (0.01) even in the earlier formula — a useful hint that faceoffs are almost noise for win probability.

**IceSheet** ([pre-game methodology](https://icesheetstats.com/methodology/pregame-model)): Elo-style team ratings, recent goal differential, rest / back-to-backs / schedule load.

### Input-by-input

| Input | Source | Knowable before puck drop? | Predictive value |
| --- | --- | --- | --- |
| Team strength (Elo, or rolling win% / point%) | Build from schedule results; or `/standings/{yesterday}` | Yes, if you use **prior games only** | Core. MoneyPuck still keeps a 17% “ability to win” term even after adding chance quality. Early-season needs a prior-season regression. |
| 5v5 chance quality (xG share, flurry- and score/venue-adjusted) | **MoneyPuck team game-by-game CSVs** (free download) or a simple xG model on NHL PBP | Yes, rolling through yesterday | **The main process stat.** 54% of MoneyPuck's model. More stable than raw goals. Prefer 5v5 (or score-adjusted) so score effects do not fool you. |
| Corsi / Fenwick / SAT share, score-adjusted | Same CSVs, or rebuild from PBP (`shot-on-goal` + `missed-shot` + `blocked-shot` + `goal`) | Yes | Real, but largely overlapping with xG share. xG is preferred once you have it. Corsi is a fine backup. `team/realtime` `satPct` is season-total only. |
| Special teams (PP%, PK%, PP opportunities / penalty differential) | Rebuild from PBP penalties and PP goals; MoneyPuck situations `5on4` / `4on5`; official season tables are totals only | Yes | Real and in every serious model (MoneyPuck splits all manpower). Raw PP% / PK% are noisy in small samples — shrink toward the mean early, and include how often a team draws or takes penalties, not just conversion. |
| Starting goalie + GSAx / recent form | Boxscore `starter`; MoneyPuck goalie game files or shots file (xG against vs goals against); NHL goalie game log for raw SV% | Official starter: yes for a historical backtest (see caveat above). Live: often known morning-of, sometimes only at warmups. | **Large.** MoneyPuck puts 29% of the model on goaltending (GSAx/60 and SV%, recent play, recent pulls). A backup starting is one of the biggest single-game swings. Do not use un-adjusted last-5 SV% alone — small samples. |
| Home ice | Schedule `homeTeam` / `venue` | Yes | Stable ~54% home win rate (MoneyPuck). Keep it. Some of this is scheduling (rested homes vs tired visitors); still include a home term after rest is modeled, but do not double-count. |
| Rest / back-to-backs | Schedule dates | Yes | **Clear, medium-sized effect.** MoneyPuck: ~4 pp when you played yesterday and they did not. [Until Next Session](https://untilnextsession.com/experiments/the-nhl-back-to-back/): about 5 pp worse than strength and venue predict (recently closer to 8 in that write-up). The jump from 0 to 1 day of rest matters; extra days after that add little. |
| Schedule density (3-in-4, 5-in-7) | Schedule | Yes | Related to rest; weaker than a plain back-to-back flag, worth a v1 or v2 tweak if the B2B flag is already in. |
| Travel distance / time zones | Schedule venues + a static arena-city table (timezone is already on the schedule: `venueTimezone`) | Yes | Real but **smaller than rest**, and mixed with home ice. [Roy & Forest, Journal of Sleep Research (2018)](https://onlinelibrary.wiley.com/doi/10.1111/jsr.12565): westward travel associated with lower win %. A 2013–2020 study in the [Journal of Science and Medicine in Sport](https://www.jsams.org/article/S1440-2440(22)00439-X/abstract) found travel and circadian misalignment affect goal differential, with team quality still dominating. Good for v2, not required to start. |
| Injuries, scratches, lineup strength | Right-rail scratches (historical); no official daily injury API. Live: news / Daily Faceoff-style sources | Scratches: yes shortly before the game. Full injury news: messy historically. | **High when a star is out**, which is why Dom and Evolving-Hockey are player-based. For v1, starting goalie plus official scratches is a pragmatic subset. A full lineup-adjusted team rating is the main v2 upgrade. |
| PDO (SH% + SV%) | Goals and shots from PBP or MoneyPuck | The number is knowable; **as a “hot team” signal it is mostly luck** | Use it to **regress** unsustainable goal results, not as “this team is playing well.” Process stats (xG, Corsi) already do this job. |
| Faceoffs | PBP `faceoff` events; game logs; team faceoff tables (season totals) | Yes | Very small. Dom's old Game Score weight was 0.01. Not worth a v1 feature. |
| Rest-of-opponent / remaining schedule | Schedule | Yes | Matters for season-standings sims, not much for a single-game probability against a known opponent. Skip for game v1. |
| EDGE speed, distance, bursts, shot MPH | EDGE API | **Not leak-free for 2025–26** (see §2). Unusable mid-season historically. | Flashy, weak evidence they add win-probability skill once you already have xG, goalies, and rest. Zone time is largely a restatement of possession. Official high-danger SV% is the right *idea*, but GSAx from an xG model is the better, rebuildable version. |
| Prior-season / closing Elo as a prior | Previous year's results | Yes | Essential in October and November, when current-season xG is a small sample. |

### MoneyPuck files (free, and the practical xG source)

[Data page](https://www.moneypuck.com/data.htm). License on that page: **free for non-commercial use and for journalists' ad-hoc use**; credit MoneyPuck.com; ask `info@moneypuck.com` for other purposes. **If ICE becomes a paid product, get written permission before shipping their xG as an input.** For the internal 2025–26 backtest, these files are the fastest honest path. Alternative: fit a simple location-and-type xG model on NHL play-by-play (no license issue).

Confirmed live:

- Team game-by-game, 2025–26 regular season, e.g. [TOR.csv](https://moneypuck.com/moneypuck/playerData/teamGameByGame/2025/regular/TOR.csv) (and the same pattern for every team under `/teamGameByGame/2025/regular/`). Columns include `gameId`, `gameDate`, `situation` (`all`, `5on5`, `other`, …), `xGoalsPercentage`, `corsiPercentage`, `fenwickPercentage`, `xGoalsFor` / `xGoalsAgainst`, flurry- and score-venue-adjusted xG, high/medium/low danger shots and xG, goals, penalties, faceoffs, giveaways.
- Combined team file: [all_teams.csv](https://moneypuck.com/moneypuck/playerData/careers/gameByGame/all_teams.csv) (HTTP 200 on 1 December 2026).
- Shot-level files (xGoals on every unblocked shot): [shots index](https://moneypuck.com/moneypuck/playerData/shots/), including `20252026_shots.csv`. Blocked shots are not in the shot file.
- Per-game player/line files: [games/20252026/](https://moneypuck.com/moneypuck/playerData/games/20252026/).

Build rolling pre-game features by summing (or exponentially weighting) rows with `gameDate` **strictly before** the game you are predicting. Never include that night's row.

Natural Stat Trick has the same family of team/game tables in the browser ([naturalstattrick.com](https://www.naturalstattrick.com/)). There is no official API; community scrapers exist. Prefer MoneyPuck's published CSVs or our own PBP so we are not scraping a third-party HTML table.

HockeyViz (Micah Blake McCurdy) is excellent for shot-map visualization, not a documented public win model we can copy. Same for raw EDGE leaderboards.

---

## 5. Recommended inputs

Keep v1 small. Markets are efficient; extra noisy features will fit the past and fail the backtest.

### v1 — formula model (build this first)

1. **Team strength prior** — preseason rating from the previous season, updated game by game with an Elo-style rule *or* a blend of recent results and process stats. Only information from before puck drop.
2. **5-on-5 chance quality** — rolling, score-adjusted (and if available, flurry-adjusted) **xG share**. Corsi share as a backup if xG is missing early. Shrink heavily in the first 10–15 games.
3. **Special teams** — shrunk PP and PK rates, plus a bit of penalty differential (how many chances they create/allow).
4. **Starting goalie** — official starter, rated by career/recent **GSAx** (and a backup-vs-starter adjustment). This is the single most important add beyond “team Elo.”
5. **Home ice** — a constant home term (in the ballpark of the well-known ~54% baseline, re-estimated on our data).
6. **Rest** — at least a back-to-back / “played yesterday, opponent did not” flag; optionally days of rest as 0 / 1 / 2+.

That is Vlad's original five ideas, tightened: “chance quality” should be **5v5 xG share**, “team strength” should be a rolling rating with a prior (not just current Elo from wins), and “starting goalie” should be **GSAx**, not raw save percentage. Special teams is the one clear gap in the original list.

**Do not put in v1:** EDGE skating speed, distance, bursts, or shot MPH; official EDGE zone time; faceoffs; PDO as a hot-hand stat; travel/time zones; rest-of-schedule; a full injury system.

### v2 — after the formula beats a simple baseline

1. **Lineup and injuries** — player-level ratings (game score / xSPAR-style) so a missing star moves the number. Official scratches are the easy historical piece; live injury news is the hard operational piece (this is also where Jev can help later).
2. **Travel and time zones** — especially westbound, long-haul, and second night of a trip.
3. **Richer goalie form** — recent pulls, workload, starter-probability when the starter is not yet posted.
4. **Shooting-talent adjustment** on xG (MoneyPuck already does this; we can too once v1 works).
5. **EDGE only if we ever get leak-free history** — we do not have it today. Do not block v1 on it. If we later collect our own daily EDGE snapshots during 2026–27, we can test zone time or high-danger SV% as add-on features *prospectively*.

### Backtest hygiene (non-negotiable)

- For every 2025–26 game, features may use **only games dated before that game**.
- `/v1/standings/{date}` is **end-of-day**. Use yesterday's date.
- Do not use 2025–26 EDGE season totals or end-of-season last-10 lists.
- Official starter and scratches from the finished game sheet are allowed as pre-game information; that game's shots, goals, and TOI are not.
- Compare against Polymarket's **pre-game** price (and, if we add it later, Pinnacle), not the close after puck drop, if the product claim is “edge before the game.”
- Report accuracy, log loss, calibration, hypothetical profit only on pre-game edges, and closing-line value if closing prices exist.

---

## 6. Plain-English scorecard

| Stat | What it means in ordinary language | Available per game, before the game, without leaking the future? | Put in formula v1? |
| --- | --- | --- | --- |
| Team strength (Elo / recent results) | How good the team has been, updated after every game | Yes, if we only use earlier games (and yesterday's standings) | **Yes** |
| 5v5 xG share (chance quality) | Who has been creating and allowing the better chances, not just who got lucky on the scoreboard | Yes, from MoneyPuck game files or our own PBP xG, rolled forward | **Yes — this is the main upgrade** |
| Corsi / Fenwick (shot-attempt share) | Who has been throwing more pucks at the net | Yes, from PBP or MoneyPuck | Backup to xG, not a second copy of it |
| Special teams (PP% / PK% / penalty rate) | How good they are on the power play and penalty kill, and how often they get those chances | Yes, rebuilt from earlier games | **Yes** |
| Starting goalie GSAx / form | How much better or worse than average the likely starter has been at stopping chances | Starter: yes in a historical backtest from the official sheet. Quality: yes from earlier games | **Yes** |
| Home ice | Home teams win a bit more often than away teams | Yes, from the schedule | **Yes** |
| Rest / back-to-backs | Playing on no rest, especially when the other team is fresh, hurts | Yes, from the schedule | **Yes** |
| Schedule density | Three games in four nights, etc. | Yes, from the schedule | Optional v1 / easy v2 |
| Travel / time zones | Long flights and westbound trips can dull a team | Yes, from venues on the schedule | v2 |
| Scratches / injuries / lineup | Missing a star changes the true team strength | Official scratches: yes historically from the game's right-rail. Full injury news: not in the NHL API | v2 (goalie already in v1) |
| PDO | Shooting % + save % — often just luck | The number yes; as a skill signal, no | No (maybe to shrink lucky records) |
| Faceoffs | Who wins the draws | Yes | No |
| Rest of opponent's schedule | How hard their remaining calendar is | Yes, but it is not about *this* game | No for game v1 |
| EDGE skating speed / bursts / distance / shot MPH | How fast they skate and shoot, from arena sensors | **No** leak-free history for 2025–26. API is season totals + last 10 of the season. Cannot rebuild from PBP. | **No** |
| EDGE zone time / zone starts | Where on the ice they spend time, and where shifts start | Official zone time: season totals only. Zone starts can be approximated from faceoffs + shifts. | No for v1 (overlaps possession) |
| EDGE high-danger save % | How well a goalie stops the dangerous looks | Season totals / last 10 only in EDGE. The *idea* is captured better by GSAx from xG. | Use GSAx instead |

---

## 7. Links and probes (for the coding agent)

### Official and docs

- https://www.nhl.com/nhl-edge/skaters
- https://www.nhl.com/nhl-edge/goalies
- https://www.nhl.com/nhl-edge/teams
- https://www.nhl.com/nhl-edge/comparisons
- https://www.nhl.com/news/topic/nhl-edge/nhl-edge-site-new-look-has-advanced-statistics-for-everybody
- https://problemxl.github.io/edgework/research/nhl-edge-endpoints/
- https://github.com/Zmalski/NHL-API-Reference
- https://github.com/Zmalski/NHL-API-Reference/issues/69
- https://py.sportsdataverse.org/docs/nhl/reference/nhl_edge/skater
- https://sportsapis.dev/nhl-api

### Live endpoints used in this memo (all HTTP 200 unless noted)

```
https://api-web.nhle.com/v1/edge/skater-landing/now          # 307 → 20262027/2
https://api-web.nhle.com/v1/edge/skater-landing/20252026/2
https://api-web.nhle.com/v1/edge/goalie-landing/20252026/2
https://api-web.nhle.com/v1/edge/team-landing/20252026/2
https://api-web.nhle.com/v1/edge/skater-detail/8478402/20252026/2
https://api-web.nhle.com/v1/edge/skater-detail/8478402/20232024/2
https://api-web.nhle.com/v1/edge/skater-skating-distance-detail/8478402/20252026/2
https://api-web.nhle.com/v1/edge/skater-skating-speed-detail/8478402/20252026/2
https://api-web.nhle.com/v1/edge/skater-shot-speed-detail/8478402/20252026/2
https://api-web.nhle.com/v1/edge/skater-shot-location-detail/8478402/20252026/2
https://api-web.nhle.com/v1/edge/skater-comparison/8478402/20252026/2
https://api-web.nhle.com/v1/edge/team-detail/10/20252026/2
https://api-web.nhle.com/v1/edge/team-zone-time-details/10/20252026/2
https://api-web.nhle.com/v1/edge/team-comparison/10/20252026/2
https://api-web.nhle.com/v1/edge/goalie-detail/8475809/20252026/2
https://api-web.nhle.com/v1/edge/goalie-comparison/8475809/20252026/2
https://api-web.nhle.com/v1/edge/goalie-shot-location-detail/8475809/20252026/2
https://api-web.nhle.com/v1/edge/goalie-5v5-detail/8475809/20252026/2

https://api-web.nhle.com/v1/club-schedule-season/TOR/20252026
https://api-web.nhle.com/v1/gamecenter/2025020499/play-by-play
https://api-web.nhle.com/v1/gamecenter/2025020499/boxscore
https://api-web.nhle.com/v1/gamecenter/2025020499/landing
https://api-web.nhle.com/v1/gamecenter/2025020499/right-rail
https://api-web.nhle.com/v1/wsc/play-by-play/2025020499
https://api.nhle.com/stats/rest/en/shiftcharts?cayenneExp=gameId=2025020499
https://api-web.nhle.com/v1/standings/2025-12-12
https://api-web.nhle.com/v1/standings/2025-12-13
https://api-web.nhle.com/v1/player/8478402/game-log/20252026/2
https://api-web.nhle.com/v1/club-stats/TOR/20252026/2
https://api.nhle.com/stats/rest/en/team/summary?cayenneExp=gameTypeId=2%20and%20seasonId=20252026
https://api.nhle.com/stats/rest/en/team/powerplay?cayenneExp=gameTypeId=2%20and%20seasonId=20252026
https://api.nhle.com/stats/rest/en/team/penaltykill?cayenneExp=gameTypeId=2%20and%20seasonId=20252026
https://api.nhle.com/stats/rest/en/team/faceoffpercentages?cayenneExp=gameTypeId=2%20and%20seasonId=20252026
https://api.nhle.com/stats/rest/en/team/realtime?cayenneExp=gameTypeId=2%20and%20seasonId=20252026

https://moneypuck.com/about.htm
https://www.moneypuck.com/data.htm
https://moneypuck.com/moneypuck/playerData/teamGameByGame/2025/regular/TOR.csv
https://moneypuck.com/moneypuck/playerData/careers/gameByGame/all_teams.csv
https://moneypuck.com/moneypuck/playerData/shots/
```

404 / not useful: `/v1/edge/game/{gameId}`, date path segments, `?date=` / `?asOf=` (ignored).

### Models and literature

- https://moneypuck.com/about.htm
- https://evolving-hockey.com/blog/2025-2026-team-point-projections/
- https://www.nytimes.com/athletic/1019070/2019/06/14/improving-our-nhl-projection-model-ahead-of-the-2019-20-season/
- https://icesheetstats.com/methodology/pregame-model
- https://untilnextsession.com/experiments/the-nhl-back-to-back/
- https://onlinelibrary.wiley.com/doi/10.1111/jsr.12565
- https://www.jsams.org/article/S1440-2440(22)00439-X/abstract

### IDs and season facts used above

- Toronto team id `10`. McDavid player id `8478402`. Wedgewood `8475809`. Sorokin `8478009`.
- 2025–26 regular season (game type 2): first TOR game `2025020004` on 8 October 2025; sample mid-season `2025020499` on 13 December 2025; last TOR game `2025021304` on 15 April 2026. 82 games per team, 1,312 league games.
- Situation code on 5v5 even-strength events in the sample PBP was `1551`.
- Boxscore goalie field for the starter is boolean `starter`.
- Scratches live at `right-rail` → `gameInfo.awayTeam.scratches` / `homeTeam.scratches`.

Raw JSON from the 1 December 2026 probes was saved under `/tmp/ice-edge/` on the research box and may not persist; re-fetch from the URLs above rather than depending on that folder.
