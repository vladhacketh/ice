"""Wave 6. Refresh 2026/27, then score the frozen rules.

The rules in studies/edge-hunt-wave6.md were committed before this file
counts a bet. It does not move a cutoff. The two held-off strategies
call the same functions as the studies that first scored them.
"""

import json
import sys
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed

import cache
import constants
import edgehunt
import edgehunt2
import edgehunt3
import edgehunt4
import edge_hunt
import edge_hunt_wave2
import kalshi
import nhl

RULES = cache.REPO_ROOT / "studies" / "edge-hunt-wave6.md"
STUDY = RULES
OUT_JSON = cache.REPO_ROOT / "studies" / "edge-hunt-wave6.json"
MARKER = "## Results"
NEXT_SEASON = 20262027
WORKERS = 8

# The closed-season redraws stay on the seeds that produced the published ranges.
RESCORE = (
    ("jump", "Kalshi price jump", 8507, {"2025/26": 8527, "2026/27": 8528}),
    ("spread", "Kalshi -1.5 puck line", 8405, {"2025/26": 8425, "2026/27": 8426}),
)
PUBLISHED_2526 = {
    "jump": (137, 0.580),
    "spread": (161, 0.173),
}

# Pooled seed, then plus 100 for 2025/26 and plus 200 for 2026/27.
SLICES = (
    ("first", "First goal of the game", 8611),
    ("later", "Later goals", 8612),
    ("tied", "Puck line, game tied", 8621),
    ("lead1", "Puck line, lead of 1", 8622),
    ("lead2", "Puck line, lead of 2 or more", 8623),
    ("t45", "Puck line, 45 minutes or more left", 8631),
    ("t30", "Puck line, 30 to 45 minutes left", 8632),
    ("t15", "Puck line, 15 to 30 minutes left", 8633),
    ("t0", "Puck line, under 15 minutes left", 8634),
    ("home_scorer", "Home team scored", 8641),
    ("road_scorer", "Road team scored", 8642),
    ("fav_scorer", "Favourite scored", 8651),
    ("dog_scorer", "Underdog scored", 8652),
    ("p2", "Period winner after a 2nd-period goal", 8661),
)


def time_bucket(minutes: float) -> str:
    """The four clocks in the rules. A boundary stays in the higher bucket."""
    if minutes >= 45:
        return "t45"
    if minutes >= 30:
        return "t30"
    if minutes >= 15:
        return "t15"
    return "t0"


def score_name(margin: int) -> str:
    if margin == 0:
        return "tied"
    if margin == 1:
        return "lead1"
    return "lead2"


def favourite(opening) -> str | None:
    """Home when the pre-faceoff home price is above 50 cents."""
    if opening is None or abs(opening - 0.5) < 1e-9:
        return None
    return "home" if opening > 0.5 else "away"


def regulation_goals(game: dict) -> list:
    found = []
    for play in game["plays"]:
        period = (play.get("period") or {}).get("number") or 0
        if not play.get("scoringPlay") or period < 1 or period > 3:
            continue
        state = edge_hunt._play_state(play, game["timeline"])
        if state is not None:
            found.append(state)
    found.sort(key=lambda state: (state["t"], state["elapsed"], state["home"], state["away"]))
    return found


def annotate(goals: list, state: dict) -> tuple:
    """Whether this goal is the game's first, and which team scored it."""
    first = False
    scorer = None
    prev_home = 0
    prev_away = 0
    for goal in goals:
        same = goal["t"] == state["t"] and goal["home"] == state["home"] and goal["away"] == state["away"]
        if same:
            first = goal is goals[0] or (
                goals[0]["t"] == goal["t"] and goals[0]["home"] == goal["home"] and goals[0]["away"] == goal["away"]
            )
            home_up = goal["home"] - prev_home
            away_up = goal["away"] - prev_away
            if home_up == 1 and away_up == 0:
                scorer = "home"
            elif away_up == 1 and home_up == 0:
                scorer = "away"
            break
        prev_home = goal["home"]
        prev_away = goal["away"]
    return first, scorer


def cell_for(bets: list, seed: int, season_seeds: dict) -> dict:
    cell = edge_hunt._cell(bets, seed)
    seasons = {}
    for label, season_seed in season_seeds.items():
        seasons[label] = edge_hunt._cell(edge_hunt._by_season(bets, label), season_seed)
    cell["verdict"] = edge_hunt.verdict_word(cell)
    cell["seasons"] = seasons
    low = seasons["2026/27"].get("roi_low")
    cell["qualifies"] = low is not None and low > 0
    sizes = [bet["dollars"] for bet in bets if bet.get("dollars") is not None]
    cell["median_dollars"] = None if not sizes else round(sorted(sizes)[len(sizes) // 2], 2)
    return cell


def slice_seeds(seed: int) -> dict:
    return {"2025/26": seed + 100, "2026/27": seed + 200}


def self_check() -> None:
    """The labels and the seeds. No trade tape is read."""
    if not RULES.exists():
        raise RuntimeError("The wave 6 rules are not on disk. Score nothing.")
    text = RULES.read_text(encoding="utf-8")
    for seed in (
        "8507", "8527", "8528", "8405", "8425", "8426",
        "8611", "8612", "8621", "8622", "8623", "8631", "8632", "8633", "8634",
        "8641", "8642", "8651", "8652", "8661",
    ):
        if seed not in text:
            raise RuntimeError(f"Seed {seed} is missing from the rules.")
    for phrase in (
        "45 minutes or more",
        "30 minutes up to 45",
        "15 minutes up to 30",
        "Under 15 minutes",
        "Lead of 1",
        "first goal",
        "book's own 90% range",
    ):
        if phrase not in text:
            raise RuntimeError(f"The rules are missing the phrase {phrase!r}.")
    goals = [
        {"t": 10, "home": 1, "away": 0, "minutes": 50.0},
        {"t": 20, "home": 1, "away": 1, "minutes": 30.0},
        {"t": 30, "home": 2, "away": 1, "minutes": 14.0},
    ]
    first, scorer = annotate(goals, goals[0])
    if not first or scorer != "home":
        raise RuntimeError("The first goal was not read as a home goal.")
    first, scorer = annotate(goals, goals[1])
    if first or scorer != "away":
        raise RuntimeError("The second goal was not read as a road goal.")
    _first, scorer = annotate(goals, goals[2])
    if scorer != "home":
        raise RuntimeError("A one-goal change was not attributed.")
    if (time_bucket(45), time_bucket(30), time_bucket(15), time_bucket(14.9)) != ("t45", "t30", "t15", "t0"):
        raise RuntimeError("A time boundary moved.")
    if (score_name(0), score_name(1), score_name(2), score_name(4)) != ("tied", "lead1", "lead2", "lead2"):
        raise RuntimeError("The score buckets moved.")
    if favourite(0.62) != "home" or favourite(0.40) != "away" or favourite(0.50) is not None or favourite(None) is not None:
        raise RuntimeError("The favourite rule moved.")
    if edge_hunt.verdict_word({"bets": 19, "roi_low": 0.2}) != "not enough data":
        raise RuntimeError("Under 20 bets was not left unscored.")
    if edge_hunt.verdict_word({"bets": 40, "roi_low": 0.01}) != "real":
        raise RuntimeError("A range above zero was not called real.")
    if edge_hunt.verdict_word({"bets": 40, "roi_low": 0.0}) != "noise":
        raise RuntimeError("A range that touches zero was not called noise.")
    used = set(range(7100, 7108))
    used |= set(range(8101, 8107)) | set(range(8201, 8207)) | set(range(8301, 8314))
    used |= set(range(8401, 8407)) | set(range(8411, 8416)) | set(range(8501, 8508)) | set(range(8521, 8529))
    claimed = set()
    for _key, _name, seed in SLICES:
        for item in (seed, seed + 100, seed + 200):
            if item in used or item in claimed:
                raise RuntimeError(f"Seed {item} was already used.")
            claimed.add(item)
    edge_hunt.self_check()
    edge_hunt_wave2.self_check()
    print("  self-check passed", flush=True)


def refresh_next_season() -> None:
    """Fetch 2026/27 again, even when a schedule is already saved."""
    print("Refreshing 2026/27 schedules", flush=True)

    def one(team: str):
        payload = nhl.fetch_schedule(team, NEXT_SEASON)
        cache.save_json(f"nhl/schedule/{NEXT_SEASON}/{team}.json", payload, pretty=False)
        finals = [
            game for game in payload.get("games") or []
            if nhl.is_final_regular_season(game, NEXT_SEASON)
        ]
        return len(finals)

    with ThreadPoolExecutor(WORKERS) as pool:
        counts = list(pool.map(one, constants.TEAMS))
    print(f"  schedule rows touched, team final-counts sum {sum(counts)} (each game is on two teams)", flush=True)


def download_pbp(games: list) -> int:
    missing = [game for game in games if cache.load_json(f"nhl/pbp/{game['id']}.json") is None]
    print(f"Play-by-play: {len(games) - len(missing)} cached, {len(missing)} to fetch", flush=True)
    failures = []

    def one(game: dict):
        try:
            cache.save_json(f"nhl/pbp/{game['id']}.json", nhl.fetch_play_by_play(game["id"]), pretty=False)
            return None
        except RuntimeError as error:
            return f"{game['id']}: {error}"[:180]

    done = 0
    with ThreadPoolExecutor(WORKERS) as pool:
        futures = [pool.submit(one, game) for game in missing]
        for future in as_completed(futures):
            failure = future.result()
            if failure:
                failures.append(failure)
            done += 1
            if done % 200 == 0 or done == len(futures):
                print(f"  play-by-play {done}/{len(futures)}", flush=True)
    if failures:
        print(f"  {len(failures)} play-by-play failures, first: {failures[0]}", flush=True)
    return len(failures)


def download_inventory(series_names: tuple) -> None:
    """The period-winner list. load_series reads edgehunt/inventory, so the pages land there."""
    for series in series_names:
        for kind in ("historical", "settled"):
            cursor = ""
            print(f"  list {series} {kind}", flush=True)
            for page in range(400):
                relative = f"edgehunt/inventory/{series}-{kind}-{page}.json"
                cached = cache.load_json(relative)
                if cached:
                    batch = cached.get("markets") or []
                    cursor = cached.get("cursor") or ""
                else:
                    if kind == "historical":
                        url = f"{kalshi.BASE}/historical/markets?series_ticker={series}&limit=1000"
                    else:
                        url = f"{kalshi.BASE}/markets?series_ticker={series}&limit=1000&status=settled"
                    if cursor:
                        url += "&cursor=" + urllib.parse.quote(cursor)
                    payload = kalshi._get(url) or {}
                    raw = payload.get("markets") or []
                    cursor = payload.get("cursor") or ""
                    batch = [edgehunt._slim_market(market) for market in raw]
                    cache.save_json(relative, {"markets": batch, "cursor": cursor}, pretty=False)
                print(f"    page {page}: {len(batch)}", flush=True)
                if not batch or not cursor:
                    break


def season_blurb(cell: dict) -> str:
    parts = []
    for label in ("2025/26", "2026/27"):
        season = cell["seasons"][label]
        if not season["bets"]:
            parts.append(f"{label}: no bets")
            continue
        parts.append(
            f"{label}: {season['bets']} bets, {edge_hunt._format_pct(season.get('roi'))}, "
            f"range {edge_hunt._format_range(season)}, close {edge_hunt._format_clv(season)}"
        )
    return "; ".join(parts)


def one_line(name: str, cell: dict, candidate: bool) -> str:
    word = cell["verdict"]
    if candidate:
        tail = "qualifies" if cell["qualifies"] else "does not qualify"
        return f"{name}: {word}. 2026/27 range {edge_hunt._format_range(cell['seasons']['2026/27'])}, so it {tail}."
    return (
        f"{name}: {word}. {cell['bets']} bets, {edge_hunt._format_pct(cell.get('roi'))}, "
        f"range {edge_hunt._format_range(cell)}."
    )


def write_study(report: dict) -> None:
    lines = [
        f"Scored once, under the rules above. Finished games on the feed: {report['games_2025']} in 2025/26 and {report['games_2026']} in 2026/27. The latest finished 2026/27 game is {report['latest']}. Fees read from the series files: game winner {report['fee_game']}, puck line {report['fee_spread']}. {report['reprint']}",
        "",
        "| Idea | Verdict |",
        "| --- | --- |",
    ]
    for name, cell, candidate in report["rows"]:
        lines.append(f"| {name} | {cell['verdict']} |")
    lines.append("")
    lines.append("One line each:")
    lines.append("")
    for name, cell, candidate in report["rows"]:
        lines.append(f"- {one_line(name, cell, candidate)}")
    lines.append("")
    lines.append("| Idea | Bets | ROI | 90% range | CLV | 2025/26 | 2026/27 | 2026/27 qualifies |")
    lines.append("| --- | ---: | ---: | --- | ---: | --- | --- | --- |")
    for name, cell, candidate in report["rows"]:
        old = cell["seasons"]["2025/26"]
        new = cell["seasons"]["2026/27"]
        flag = "yes" if cell["qualifies"] else "no"
        if not candidate:
            flag = "not a candidate"
        lines.append(
            f"| {name} | {cell['bets']} | {edge_hunt._format_pct(cell.get('roi'))} | "
            f"{edge_hunt._format_range(cell)} | {edge_hunt._format_clv(cell)} | "
            f"{old['bets']} bets, {edge_hunt._format_pct(old.get('roi'))}, {edge_hunt._format_range(old)} | "
            f"{new['bets']} bets, {edge_hunt._format_pct(new.get('roi'))}, {edge_hunt._format_range(new)} | {flag} |"
        )
    lines.append("")
    for name, cell, candidate in report["rows"]:
        lines.append(f"{name}. {season_blurb(cell)} Verdict: {cell['verdict']}.")
        lines.append("")
    lines.append(report["note"])
    lines.append("")
    current = STUDY.read_text(encoding="utf-8")
    if MARKER not in current:
        raise RuntimeError("The results marker is missing. The rules file was not the one that was committed.")
    head = current[:current.index(MARKER)]
    STUDY.write_text(head + MARKER + "\n\n" + "\n".join(lines), encoding="utf-8")
    OUT_JSON.write_text(json.dumps(report["saved"], indent=2) + "\n", encoding="utf-8")


def score_live(jobs, books, fees) -> dict:
    """The price jump, the puck line, and the game-winner labels. Same functions as before."""
    maker = edgehunt4.kalshi_fee(fees["KXNHLGAME"])
    taker = edgehunt4.taker_fee(fees["KXNHLGAME"])
    jumps = []
    spreads = []
    moneys = []
    openings_won = []
    openings_lost = []
    unlabelled = 0
    prepared = 0
    for job in jobs:
        game = edge_hunt._prepare_game(job)
        if game is None:
            continue
        game["game_id"] = job["game_id"]
        prepared += 1
        if game["opening"] is not None:
            bucket = openings_won if game["home_won"] else openings_lost
            bucket.append(game["opening"])
        states = edgehunt4.states_of(game)
        jump = edgehunt4.price_jump(game, states, taker)
        if jump is not None:
            jumps.append(jump)
        spread_row = edge_hunt_wave2.score_prepared(game, job, books[job["game_id"]], fees).get("kalshi_spread")
        if spread_row is not None:
            goal_states = edge_hunt_wave2.goal_states(game)
            state = goal_states[spread_row["rank"]]
            spread_row = dict(spread_row)
            spread_row["minutes"] = state["minutes"]
            spread_row["margin"] = abs(state["home"] - state["away"])
            spreads.append(spread_row)
        goal_states = edge_hunt_wave2.goal_states(game)
        money = edgehunt4.detail_fill(
            game, goal_states, edgehunt4.money_quotes(game), game["kalshi"],
            edgehunt4._won_side(game), maker, True,
        )
        if money is None:
            continue
        state = next(
            (item for item in goal_states if item["t"] == money["event_t"]),
            None,
        )
        goals = regulation_goals(game)
        first, scorer = (False, None) if state is None else annotate(goals, state)
        if state is None or scorer is None:
            unlabelled += 1
        fav = favourite(game["opening"])
        money = dict(money)
        money["first"] = bool(first and scorer is not None)
        money["later"] = bool(not first and scorer is not None and state is not None)
        money["scorer"] = scorer
        money["favourite"] = fav
        moneys.append(money)
    if openings_won and openings_lost:
        won_mean = sum(openings_won) / len(openings_won)
        lost_mean = sum(openings_lost) / len(openings_lost)
        if won_mean <= lost_mean:
            raise RuntimeError("The home price was not higher when the home team won. No bet is kept.")
    print(f"Prepared {prepared} games. Jump {len(jumps)}, puck line {len(spreads)}, game winner {len(moneys)}.", flush=True)
    if unlabelled:
        print(f"  {unlabelled} game-winner bets had no clean scorer", flush=True)
    return {"jump": jumps, "spread": spreads, "money": moneys, "unlabelled": unlabelled}


def grouped(report_bets: dict) -> dict:
    """Drop the label fields the bootstrap does not read. Profit, clv, and season stay."""
    return report_bets


def main() -> dict:
    self_check()
    print("Wave 6. Rules are studies/edge-hunt-wave6.md", flush=True)
    refresh_next_season()
    games = edgehunt.load_games()
    by_season = {}
    latest = None
    for game in games:
        by_season[game["season"]] = by_season.get(game["season"], 0) + 1
        if game["season"] == NEXT_SEASON and (latest is None or game["date"] > latest):
            latest = game["date"]
    print(
        f"  finished games: 2024/25 {by_season.get(constants.PRIOR_SEASON, 0)}, "
        f"2025/26 {by_season.get(constants.TEST_SEASON, 0)}, "
        f"2026/27 {by_season.get(NEXT_SEASON, 0)}, latest {latest}",
        flush=True,
    )
    download_pbp(games)
    # A processed file from an earlier, shorter schedule would hide the new games.
    processed = cache.REPO_ROOT / "data" / "processed" / "games.json"
    if processed.exists():
        processed.unlink()

    fees = {
        "KXNHLGAME": edge_hunt_wave2._fee_schedule("KXNHLGAME"),
        "KXNHLTOTAL": edge_hunt_wave2._fee_schedule("KXNHLTOTAL"),
        "KXNHLSPREAD": edge_hunt_wave2._fee_schedule("KXNHLSPREAD"),
        "KXNHLTEAMTOTAL": edge_hunt_wave2._fee_schedule("KXNHLTEAMTOTAL"),
    }
    print("Fees", {name: (info["fee_type"], info["fee_multiplier"]) for name, info in fees.items()}, flush=True)
    jobs, books = edgehunt4.prepare_jobs()
    live = score_live(jobs, books, fees)

    print("Period-winner lists and second-period trades", flush=True)
    download_inventory(("KXNHL1P", "KXNHL2P", "KXNHL3P"))
    second = edgehunt2.load_series("KXNHL2P")
    tickers = []
    seen = set()
    for markets in second.values():
        for market in markets:
            ticker = market.get("ticker") or ""
            if ticker and ticker not in seen:
                seen.add(ticker)
                tickers.append(ticker)
    print(f"  {len(tickers)} second-period markets", flush=True)
    edgehunt._download([edgehunt2._trade_job(ticker) for ticker in tickers], "Second-period trades")
    print("Scoring period winners, then keeping the second period", flush=True)
    winners, _totals = edgehunt4.collect_period()
    second_period = [bet for bet in winners if bet.get("period") == 2]
    print(f"  period-winner fills {len(winners)}, second period {len(second_period)}", flush=True)

    rows = []
    saved = []
    books_for = {
        "jump": live["jump"],
        "spread": live["spread"],
        "first": [bet for bet in live["money"] if bet["first"]],
        "later": [bet for bet in live["money"] if bet["later"]],
        "tied": [bet for bet in live["spread"] if score_name(bet["margin"]) == "tied"],
        "lead1": [bet for bet in live["spread"] if score_name(bet["margin"]) == "lead1"],
        "lead2": [bet for bet in live["spread"] if score_name(bet["margin"]) == "lead2"],
        "t45": [bet for bet in live["spread"] if time_bucket(bet["minutes"]) == "t45"],
        "t30": [bet for bet in live["spread"] if time_bucket(bet["minutes"]) == "t30"],
        "t15": [bet for bet in live["spread"] if time_bucket(bet["minutes"]) == "t15"],
        "t0": [bet for bet in live["spread"] if time_bucket(bet["minutes"]) == "t0"],
        "home_scorer": [bet for bet in live["money"] if bet["scorer"] == "home"],
        "road_scorer": [bet for bet in live["money"] if bet["scorer"] == "away"],
        "fav_scorer": [
            bet for bet in live["money"]
            if bet["favourite"] and bet["scorer"] == bet["favourite"]
        ],
        "dog_scorer": [
            bet for bet in live["money"]
            if bet["favourite"] and bet["scorer"] and bet["scorer"] != bet["favourite"]
        ],
        "p2": second_period,
    }
    reprint_bits = []
    for key, name, seed, season_seeds in RESCORE:
        cell = cell_for(books_for[key], seed, season_seeds)
        rows.append((name, cell, True))
        old = cell["seasons"]["2025/26"]
        want_bets, want_roi = PUBLISHED_2526[key]
        ok = old["bets"] == want_bets and old.get("roi") is not None and abs(old["roi"] - want_roi) <= 0.005
        reprint_bits.append(
            f"{name} 2025/26 reprinted as {old['bets']} bets at {edge_hunt._format_pct(old.get('roi'))} "
            f"against the published {want_bets} at {want_roi * 100:+.1f}% ({'matches' if ok else 'does not match'})."
        )
        saved.append({"name": name, "cell": _public(cell)})
        print(f"  {name}: {cell['verdict']} bets {cell['bets']} roi {cell.get('roi')} qualifies {cell['qualifies']}", flush=True)
    for key, name, seed in SLICES:
        cell = cell_for(books_for[key], seed, slice_seeds(seed))
        rows.append((name, cell, False))
        saved.append({"name": name, "cell": _public(cell)})
        print(f"  {name}: {cell['verdict']} bets {cell['bets']} roi {cell.get('roi')}", flush=True)

    money_bets = len(live["money"])
    spread_bets = len(live["spread"])
    labelled = sum(1 for bet in live["spread"] if score_name(bet["margin"]) in ("tied", "lead1", "lead2"))
    timed = sum(1 for bet in live["spread"] if time_bucket(bet["minutes"]) in ("t45", "t30", "t15", "t0"))
    note = (
        f"The game-winner labels are a report on the refreshed Kalshi game-winner resting bids "
        f"({money_bets} bets). They are not a new entry. "
        f"The score and the clock are a report on the refreshed Kalshi −1.5 bets ({spread_bets} bets). "
        f"The score rows cover {labelled} of them and the clock rows cover {timed}. "
        f"{live['unlabelled']} game-winner bets had no clean scorer and sit in neither the home/road row nor the favourite/underdog row. "
        "A context row does not join the paper test."
    )
    report = {
        "games_2025": by_season.get(constants.TEST_SEASON, 0),
        "games_2026": by_season.get(NEXT_SEASON, 0),
        "latest": latest or "none",
        "fee_game": f"{fees['KXNHLGAME']['fee_type']}, multiplier {fees['KXNHLGAME']['fee_multiplier']}",
        "fee_spread": f"{fees['KXNHLSPREAD']['fee_type']}, multiplier {fees['KXNHLSPREAD']['fee_multiplier']}",
        "reprint": " ".join(reprint_bits),
        "rows": rows,
        "note": note,
        "saved": saved,
    }
    write_study(report)
    print("Wrote studies/edge-hunt-wave6.md", flush=True)
    return report


def _public(cell: dict) -> dict:
    """JSON-safe numbers. The bet list itself is not stored."""
    kept = {
        "bets": cell.get("bets"),
        "roi": cell.get("roi"),
        "roi_low": cell.get("roi_low"),
        "roi_high": cell.get("roi_high"),
        "mean_clv": cell.get("mean_clv"),
        "verdict": cell.get("verdict"),
        "qualifies": cell.get("qualifies"),
        "median_dollars": cell.get("median_dollars"),
        "seasons": {},
    }
    for label, season in (cell.get("seasons") or {}).items():
        kept["seasons"][label] = {
            "bets": season.get("bets"),
            "roi": season.get("roi"),
            "roi_low": season.get("roi_low"),
            "roi_high": season.get("roi_high"),
            "mean_clv": season.get("mean_clv"),
        }
    return kept


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        sys.stderr.write(str(error) + "\n")
        sys.exit(1)
