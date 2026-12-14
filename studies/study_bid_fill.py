"""Resting bids fill at our price, not at the average of cheaper prints.

`vwap_through` now records a maker fill at our bid once the size test
passes. 2026-12-14: fills at our bid, owner-approved. This study compared
the old print average with that bid. Re-running it no longer reproduces
the old column, because the helper already returns the bid. It does not
rewrite `web/` or the ice-paper log.

    python studies/study_bid_fill.py
    python studies/study_bid_fill.py --paper-only
    python studies/study_bid_fill.py --backtest-only

Paper rows come from `origin/ice-paper` (`paper/alerts.json` and
`paper/log.json`). The season numbers re-score the honest replay. A
fill still needs the same dollars printed at or below the bid. Only the
price on that fill changes, and with it the fee when the fee depends on
the price. Profit stays the $1 stake the logs already use.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import evaluate
import fetch
import kalshi
import paper_edges
import paper_lines
import replay_honest

OUT_MD = ROOT / "studies" / "bid-fill.md"
BRANCH = "origin/ice-paper"
GAP = 0.01

# Print-VWAP at or below a resting bid. The price on the row is that average.
# `our_price` is the bid we posted.
VWAP_RULES = (
    "resting bid",
    "period winner",
    "period total",
    "kalshi moneyline",
    "puck line",
    "Period 1 total at the start",
    "Third-period winner after a goal",
    "resting bid 6c",
    "Period winner after a goal in periods 1-2",
    "Period winner after a goal P1-2 at detection",
    "fast goal",
    "fast goal at confirm",
)

# Season replay names that go through the same helper.
REPLAY_VWAP = (
    "resting bid",
    "resting bid 6c",
    "kalshi moneyline",
    "puck line",
    "period winner",
    "period total",
    "Period 1 total at the start",
    "Third-period winner after a goal",
    "Period winner after a goal in periods 1-2",
    "Period winner after a goal P1-2 at detection",
    "fast goal moneyline",
    "fast goal period",
    "fast goal at confirm moneyline",
    "fast goal at confirm period",
)

# Pregame taker rows. They are not in-game, and they are not this fill.
PREGAME = {
    "stale travel",
    "road b2b",
    "home dog",
    "rested visitor",
    "sunday home",
    "wednesday visitor",
    "friday visitor",
    "slate visitor",
    "meeting visitor",
    "even visitor",
}

LOG_LISTS = (
    "intermission",
    "power_play",
    "travel",
    "road_b2b",
    "home_dog",
    "rested_visitor",
    "sunday_home",
    "wednesday_visitor",
    "friday_visitor",
    "slate_visitor",
    "meeting_visitor",
    "even_visitor",
)

_ORIGINAL_VWAP = paper_edges.vwap_through


def _show(path: str) -> bytes:
    try:
        return subprocess.check_output(
            ["git", "show", f"{BRANCH}:{path}"],
            cwd=ROOT,
            stderr=subprocess.DEVNULL,
        )
    except subprocess.CalledProcessError as error:
        raise RuntimeError(f"{BRANCH} has no {path}. Fetch ice-paper and run again.") from error


def _sha() -> str:
    return subprocess.check_output(
        ["git", "rev-parse", BRANCH], cwd=ROOT, stderr=subprocess.DEVNULL,
    ).decode().strip()


def _fetch_paper() -> None:
    subprocess.check_call(["git", "fetch", "origin", "ice-paper"], cwd=ROOT)


def rule_name(row: dict) -> str:
    """Fast goal is two bets. The market field says which one."""
    strategy = row.get("strategy") or ""
    market = row.get("market")
    if strategy in ("fast goal", "fast goal at confirm") and market:
        return f"{strategy} {market}"
    return strategy


def _key(row: dict):
    return (
        row.get("strategy"),
        str(row.get("game_id")),
        str(row.get("action") or row.get("event_at") or row.get("fill_at") or row.get("fill_t") or ""),
        str(row.get("market") or ""),
        str(row.get("side") or ""),
        str(row.get("label") or ""),
    )


def _counting(row: dict) -> bool:
    """The one settled fill the nightly tally keeps. Replays are not in it."""
    if row.get("replay"):
        return False
    if row.get("strategy") in PREGAME:
        return False
    if not row.get("filled") or not row.get("bet"):
        return False
    if row.get("status") != "settled":
        return False
    if row.get("price") is None or row.get("won") is None or row.get("profit") is None:
        return False
    return True


def load_paper() -> tuple[list[dict], dict]:
    """Settled filled in-game bets from the ice-paper alert log and the paper log."""
    alerts = json.loads(_show("paper/alerts.json").decode("utf-8"))
    log = json.loads(_show("paper/log.json").decode("utf-8"))
    rows = []
    seen = set()
    for row in alerts.get("edges") or []:
        if not _counting(row):
            continue
        key = _key(row)
        if key in seen:
            continue
        seen.add(key)
        rows.append(row)
    for name in LOG_LISTS:
        for row in log.get(name) or []:
            if not _counting(row):
                continue
            key = _key(row)
            if key in seen:
                continue
            seen.add(key)
            rows.append(row)
    fees = (alerts.get("line_fees") or {}).get("KXNHLGAME") or ["quadratic_with_maker_fees", 1.0]
    return rows, {"fee_type": fees[0], "multiplier": float(fees[1]), "sha": _sha()}


def _fee_at(row: dict, price: float, recorded_price: float, recorded_fee: float, meta: dict) -> tuple[float, bool]:
    """Same fee rule, at `price`. Returns the fee and whether the rule was identified.

    A zero maker fee stays zero at every price. When the recorded fee does not
    match a known rule, it is left as stored.
    """
    if abs(price - recorded_price) <= 1e-12:
        return recorded_fee, True
    fee_type = row.get("fee_type")
    if fee_type == "quadratic_with_maker_fees":
        maker = paper_lines.kalshi_maker_fee(recorded_price, fee_type, meta["multiplier"])
        if abs(maker - recorded_fee) <= 0.001:
            return paper_lines.kalshi_maker_fee(price, fee_type, meta["multiplier"]), True
        return recorded_fee, False
    if fee_type == "quadratic" or recorded_fee == 0.0:
        return 0.0, True
    taker = kalshi.taker_fee_on_stake(recorded_price, 1.0)
    if abs(taker - recorded_fee) <= 0.001:
        return kalshi.taker_fee_on_stake(price, 1.0), True
    if 0.0 < recorded_price < 1.0:
        rate = recorded_fee / (1.0 - recorded_price)
        if abs(rate * (1.0 - recorded_price) - recorded_fee) <= 1e-6:
            return rate * (1.0 - price), True
    return recorded_fee, False


def _pnl(price: float, won: bool, fee: float) -> float:
    return round(evaluate._bet_profit(price, won) - fee, 4)


def score_paper(rows: list[dict], meta: dict) -> dict:
    """Reprice each counted bet at `our_price`. Stake stays $1. The fee rule stays."""
    grouped = defaultdict(list)
    missing_bid = 0
    formula_off = 0
    kept_fee = 0
    for row in rows:
        price = float(row["price"])
        fee = float(row.get("fee") or 0.0)
        won = bool(row["won"])
        recorded = _pnl(price, won, fee)
        if abs(recorded - float(row["profit"])) > 0.00015:
            formula_off += 1
        bid = row.get("our_price")
        if bid is None:
            missing_bid += 1
            bid_price = price
            bid_fee = fee
        else:
            bid_price = float(bid)
            bid_fee, named = _fee_at(row, bid_price, price, fee, meta)
            if not named:
                kept_fee += 1
        inflated = bid is not None and price < float(bid) - GAP - 1e-9
        grouped[rule_name(row)].append({
            "recorded": float(row["profit"]),
            "at_bid": _pnl(bid_price, won, bid_fee),
            "inflated": inflated,
            "vwap": row.get("strategy") in VWAP_RULES,
        })
    order = []
    for name in (
        "period winner",
        "period total",
        "kalshi moneyline",
        "puck line",
        "resting bid",
        "resting bid 6c",
        "Period 1 total at the start",
        "Third-period winner after a goal",
        "Period winner after a goal in periods 1-2",
        "Period winner after a goal P1-2 at detection",
        "fast goal moneyline",
        "fast goal period",
        "fast goal at confirm moneyline",
        "fast goal at confirm period",
        "intermission",
        "power play",
        "price jump",
        "price jump 4c",
        "goal alert 6c",
        "goal alert",
    ):
        if name in grouped:
            order.append(name)
    for name in sorted(grouped):
        if name not in order:
            order.append(name)
    table = []
    for name in order:
        bets = grouped[name]
        recorded = [item["recorded"] for item in bets]
        honest = [item["at_bid"] for item in bets]
        table.append({
            "rule": name,
            "fill": "bid VWAP" if bets[0]["vwap"] else "taker",
            "bets": len(bets),
            "recorded_roi": sum(recorded) / len(recorded),
            "bid_roi": sum(honest) / len(honest),
            "inflated": sum(1 for item in bets if item["inflated"]),
        })
    return {
        "rows": table,
        "bets": len(rows),
        "missing_bid": missing_bid,
        "formula_off": formula_off,
        "kept_fee": kept_fee,
        "sha": meta["sha"],
    }


def _pct(roi) -> str:
    if roi is None:
        return ""
    return f"{roi * 100:+.1f}%"


def _paper_table(rows: list[dict]) -> list[str]:
    lines = [
        "| Rule | Fill | Bets | Recorded ROI | ROI at our bid | Inflated fills |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    bets = recorded = honest = inflated = 0
    rec_sum = bid_sum = 0.0
    for row in rows:
        lines.append(
            f"| {row['rule']} | {row['fill']} | {row['bets']} | {_pct(row['recorded_roi'])} | "
            f"{_pct(row['bid_roi'])} | {row['inflated']} |"
        )
        bets += row["bets"]
        inflated += row["inflated"]
        rec_sum += row["recorded_roi"] * row["bets"]
        bid_sum += row["bid_roi"] * row["bets"]
        recorded += row["bets"]
        honest += row["bets"]
    if bets:
        lines.append(
            f"| Total |  | {bets} | {_pct(rec_sum / bets)} | {_pct(bid_sum / bets)} | {inflated} |"
        )
    return lines


def _at_bid(original):
    def vwap_through(trades, token, start, window, limit, stake):
        filled = original(trades, token, start, window, limit, stake)
        if not filled:
            return None
        return {"price": float(limit), "t": filled["t"]}

    return vwap_through


def _install(at_bid: bool) -> None:
    paper_edges.vwap_through = _at_bid(_ORIGINAL_VWAP) if at_bid else _ORIGINAL_VWAP


def _roi(bets: list) -> float | None:
    if not bets:
        return None
    return sum(row["profit"] for row in bets) / len(bets)


def _season_slice(books, season: str) -> list[dict]:
    found = []
    for name in REPLAY_VWAP:
        bets = replay_honest.bets_for(books[name], season, None)
        found.append({
            "rule": name,
            "bets": len(bets),
            "roi": _roi(bets),
        })
    return found


def _prepare_replay():
    """The same tapes the honest replay scores. Nothing here is written to the study files."""
    replay_honest.self_check()
    fetch.MIN_GAP = 0.15
    delays = replay_honest.load_delays()
    games = replay_honest.refresh_games()
    by_game = {game["id"]: game for game in games}
    latest = max((game["date"] for game in games), default=None)
    boards = replay_honest.edge_hunt._scoreboards(games)
    jobs, coverage = replay_honest.edge_hunt._match_jobs(games, boards)
    for _pass in range(2):
        if len(jobs) >= 0.9 * max(len(games), 1):
            break
        print(f"Rematching. Have {len(jobs)} of {len(games)}.", flush=True)
        import time
        time.sleep(20)
        jobs, coverage = replay_honest.edge_hunt._match_jobs(games, boards)
    for job in jobs:
        game = by_game.get(job["game_id"])
        if not game:
            continue
        job["away_name"] = game["away_name"]
        job["home_name"] = game["home_name"]
    print(f"Matched {len(jobs)} games. Latest finished date {latest}.", flush=True)
    failures = replay_honest.download_tapes(jobs)
    if failures:
        print(f"  tape failures {len(failures)}", flush=True)
    print("Period markets", flush=True)
    from concurrent.futures import ThreadPoolExecutor

    periods = {}
    pending = list(games)
    for attempt in range(3):
        if attempt:
            pending = [game for game in games if not periods.get(game["id"], {}).get("complete", False)]
            print(f"Period markets still open: {len(pending)} (pass {attempt + 1})", flush=True)
            if not pending:
                break
            import time
            time.sleep(10 * attempt)

        def one_period(game):
            try:
                return game["id"], replay_honest.period_books(game)
            except Exception as error:
                print(f"  period book {game['id']} failed: {error}", flush=True)
                return game["id"], {"winner": {}, "total": {}, "complete": False}

        with ThreadPoolExecutor(replay_honest.WORKERS) as pool:
            for game_id, table in pool.map(one_period, pending):
                periods[game_id] = table
    tickers = []
    for table in periods.values():
        for sides in (table.get("winner") or {}).values():
            for market in (sides or {}).values():
                if isinstance(market, dict) and market.get("ticker"):
                    tickers.append(market["ticker"])
        for market in (table.get("total") or {}).values():
            if isinstance(market, dict) and market.get("ticker"):
                tickers.append(market["ticker"])
    replay_honest.ensure_trades(tickers)
    replay_honest.download_spreads(games, {job["game_id"]: job for job in jobs})
    fees = replay_honest.fee_table()
    try:
        spread_fee = fees.get("KXNHLSPREAD", ("quadratic", 1.0))
        multiplier = spread_fee[1] if str(spread_fee[0] or "").startswith("quadratic") else 0.0
    except Exception:
        multiplier = 1.0
    print("Walk-forward priors", flush=True)
    probabilities = replay_honest.fold_probabilities(games)
    return {
        "jobs": jobs,
        "periods": periods,
        "probabilities": probabilities,
        "delays": delays,
        "fees": fees,
        "multiplier": multiplier,
        "games": games,
        "latest": latest,
        "coverage": coverage,
        "tape_failures": len(failures),
    }


def _score_pass(ready: dict, at_bid: bool):
    _install(at_bid)
    books = replay_honest.new_books()
    errors = []
    scored = []
    game_seasons = {}
    jobs = ready["jobs"]
    tapes = {}
    try:
        for index, job in enumerate(jobs):
            game_seasons[job["date"]] = replay_honest.edge_hunt.season_name(job["season"])
            try:
                prepared = replay_honest.prepare_game(job, ready["periods"].get(job["game_id"]) or {})
            except (KeyError, TypeError, ValueError, ZeroDivisionError) as error:
                errors.append(f"{job['game_id']} {type(error).__name__}: {error}")
                continue
            if prepared is None:
                continue
            prepared["spread"] = prepared.get("puck_line")
            prepared["puck"] = int(job["start"]) + 6 * 3600
            prepared["prior"] = ready["probabilities"].get(int(job["game_id"]))
            prepared["periods"] = prepared.get("periods") or {}
            try:
                replay_honest.score_game(
                    prepared, books, ready["delays"], ready["fees"], tapes, ready["multiplier"],
                )
            except (KeyError, TypeError, ValueError, ZeroDivisionError) as error:
                errors.append(f"{job['game_id']} {type(error).__name__}: {error}")
                continue
            scored.append(prepared["season"])
            if (index + 1) % 100 == 0 or index + 1 == len(jobs):
                label = "at bid" if at_bid else "recorded VWAP"
                print(f"  {label} {index + 1}/{len(jobs)}", flush=True)
    finally:
        _install(False)
    replay_honest.attach_seasons(books, game_seasons)
    return books, scored, errors


def score_replay(ready: dict) -> dict:
    """Two passes over the same games. The second pass fills at the posted bid."""
    print("Scoring recorded VWAP fills", flush=True)
    before, scored, errors = _score_pass(ready, False)
    print("Scoring fills at the posted bid", flush=True)
    after, scored_after, errors_after = _score_pass(ready, True)
    seasons = ("2025/26", "2026/27")
    table = {season: [] for season in seasons}
    for season in seasons:
        left = {row["rule"]: row for row in _season_slice(before, season)}
        right = {row["rule"]: row for row in _season_slice(after, season)}
        for name in REPLAY_VWAP:
            table[season].append({
                "rule": name,
                "bets": left[name]["bets"],
                "roi": left[name]["roi"],
                "bid_bets": right[name]["bets"],
                "bid_roi": right[name]["roi"],
            })
    scheduled_2025 = sum(1 for game in ready["games"] if game["season"] == 20252026)
    scheduled_2026 = sum(1 for game in ready["games"] if game["season"] == 20262027)
    scored_2025 = sum(1 for season in scored if season == "2025/26")
    scored_2026 = sum(1 for season in scored if season == "2026/27")
    complete = True
    if scheduled_2025 and scored_2025 < 0.8 * scheduled_2025:
        complete = False
    if scheduled_2026 and scored_2026 < 0.8 * scheduled_2026:
        complete = False
    return {
        "seasons": table,
        "scored": len(scored),
        "scored_after": len(scored_after),
        "scheduled": len(ready["games"]),
        "scored_2025": scored_2025,
        "scored_2026": scored_2026,
        "latest": ready["latest"],
        "complete": complete,
        "errors": (errors + errors_after)[:8],
        "tape_failures": ready["tape_failures"],
        "delays": replay_honest.delay_summary(ready["delays"]),
    }


def _replay_table(rows: list[dict]) -> list[str]:
    lines = [
        "| Rule | Bets | Recorded ROI | Bets at our bid | ROI at our bid |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for row in rows:
        lines.append(
            f"| {row['rule']} | {row['bets']} | {_pct(row['roi'])} | {row['bid_bets']} | {_pct(row['bid_roi'])} |"
        )
    bets = sum(row["bets"] for row in rows)
    bid_bets = sum(row["bid_bets"] for row in rows)
    rec = sum((row["roi"] or 0.0) * row["bets"] for row in rows)
    honest = sum((row["bid_roi"] or 0.0) * row["bid_bets"] for row in rows)
    lines.append(
        f"| Total | {bets} | {_pct(rec / bets) if bets else None} | {bid_bets} | "
        f"{_pct(honest / bid_bets) if bid_bets else None} |"
    )
    return lines


def _positive(rows: list[dict], roi_key: str, bets_key: str) -> list[str]:
    kept = []
    for row in rows:
        roi = row.get(roi_key)
        bets = row.get(bets_key) or 0
        if roi is not None and roi > 0 and bets:
            noun = "bet" if bets == 1 else "bets"
            kept.append(f"{row['rule']} ({_pct(roi)}, {bets} {noun})")
    return kept


def _callers() -> list[str]:
    return [
        "The shared helper is `paper_edges.vwap_through`. It used to average the first stake dollars printed at or below the bid, buys and sells both. It now returns our bid once that size prints. `edge_hunt.vwap_through` calls the same helper. `wave10.rest_fill` and `replay_honest` score through it too.",
        "",
        "Live paper, in-game, this fill:",
        "",
        "- `paper_edges.decide_rest` — resting bid. `paper_lines.offer` calls it for the Kalshi moneyline and the puck line.",
        "- `paper_periods.decide` — period winner and period total.",
        "- `paper_wave8.offer` — Period 1 total at the start, and third-period winner after a goal.",
        "- `paper_wave10.decide_bid` — resting bid 6c. `paper_fast._moneyline` calls the same bid for fast goal and fast goal at confirm.",
        "- `paper_wave8.offer` again — Period winner after a goal in periods 1-2 (`paper_wave10`).",
        "- `paper_periods.decide` again — the fast-goal period bid (`paper_fast._period_fill`), frozen and at confirm.",
        "- `paper_wave10.at_detection_offer` — Period winner after a goal P1-2 at detection, which drops the open second and then calls `paper_wave8.offer`.",
        "",
        "Season backtest, same fill, scored here again:",
        "",
        "- `replay_honest.score_resting` calls `paper_wave10.decide_bid` for the resting bid, resting bid 6c, the Kalshi moneyline, and the puck line.",
        "- `replay_honest.score_periods` calls `paper_wave8.offer` for the period winner, the period total, Period 1 total at the start, the third-period winner, the period-1-and-2 winner, and that winner at detection.",
        "- `replay_honest.score_fast` calls `decide_bid` for the fast-goal moneylines and `_post_winner` (which calls `paper_wave8.offer`) for the fast-goal period bids.",
        "",
        "Same average, not re-scored here. The frozen rules' 2025/26 and 2026/27 numbers are the honest replay, not these earlier grids:",
        "",
        "- `wave10.rest_fill` — the wave 10 gap-and-size grid.",
        "- `edge_hunt._rest` — the edge study, through its own copy of the helper.",
        "",
        "Not this fill. The price is the ask, or a print within a cent of the ask:",
        "",
        "- Goal alert, goal alert 6c, price jump, and price jump 4c take the first ask (`decide_buy` / `first_buy`).",
        "- Intermission and power play use `paper_collect.taker_fill`. The 2025/26 and 2026/27 runs of those rules use `new_strategies.taker_fill`. Prints count only within a cent of the ask, and not above it.",
        "- The pregame rows (stale travel, road back-to-back, home dog, and the weekday rows) use that same taker fill. They are not in the in-game table.",
    ]


def _read(paper: dict | None, replay: dict | None) -> str:
    """One paragraph. The tables above are the numbers."""
    parts = []
    if paper and paper.get("rows"):
        bets = sum(row["bets"] for row in paper["rows"])
        recorded = sum(row["recorded_roi"] * row["bets"] for row in paper["rows"]) / bets
        honest = sum(row["bid_roi"] * row["bets"] for row in paper["rows"]) / bets
        inflated = sum(row["inflated"] for row in paper["rows"])
        parts.append(
            f"On the live log, {bets} counted in-game bets make {_pct(recorded)} at the recorded prices and {_pct(honest)} at the posted bid. "
            f"{inflated} of them filled more than a cent under the bid. "
            "A losing bet is still about a full loss when the fee is zero, so that drop is winners scored at the sweep's cheaper prints."
        )
    if replay:
        left = {row["rule"]: row for row in replay["seasons"]["2025/26"]}
        right = {row["rule"]: row for row in replay["seasons"]["2026/27"]}
        both = []
        for name in REPLAY_VWAP:
            one = left[name]
            two = right[name]
            if (
                one["bid_roi"] is not None and one["bid_roi"] > 0 and one["bid_bets"]
                and two["bid_roi"] is not None and two["bid_roi"] > 0 and two["bid_bets"]
            ):
                both.append(
                    f"{name} ({_pct(one['bid_roi'])} on {one['bid_bets']}, {_pct(two['bid_roi'])} on {two['bid_bets']})"
                )
        p1 = right["Period 1 total at the start"]
        tail = (
            "On the season replay the same price change cuts every rule that uses this fill. "
            + (
                "Above zero at the bid in both seasons: " + "; ".join(both) + ". "
                if both
                else "No rule is above zero at the bid in both seasons. "
            )
            + f"Period 1 total at the start is {_pct(p1['bid_roi'])} on {p1['bid_bets']} bets in 2026/27 and has no 2025/26 tape. "
            "A positive point estimate on these counts is not a proven edge."
        )
        parts.append(tail)
    return " ".join(parts)


def render(paper: dict | None, replay: dict | None) -> str:
    lines = [
        "# Resting bids at our price",
        "",
        "2026-12-14: fills at our bid, owner-approved. Live paper and the search scoring that uses `vwap_through` now record a maker fill at our bid. "
        "The tables below are the study that compared the old print average with that bid. "
        "A resting bid filled by `vwap_through` was scored at the average of prints at or below the bid. "
        "A bid we posted at `our_price` trades at `our_price` when a sweep goes through that level. "
        "The size test is unchanged: the same dollars still have to print at or below the bid. "
        "Profit is still on a $1 stake. The fee is the same rule, evaluated at the price we use. "
        "A series that charges takers only still pays nothing on the bid.",
        "",
        "An inflated fill is a counted bet whose recorded price is more than 1 cent under our bid.",
        "",
        "This file is the study. The live rule changed after it was written.",
        "",
        "## Who uses this fill",
        "",
    ]
    lines.extend(_callers())
    lines.append("")
    lines.append("## Live paper")
    lines.append("")
    if paper is None:
        lines.append("The ice-paper log was not scored on this run.")
    else:
        lines.append(
            f"Counted bets are settled, filled, and the one bet the nightly tally keeps (`bet` is true). "
            f"Replays dated before a rule went live are left out. Pregame rows are left out. "
            f"The log is `ice-paper` at `{paper['sha']}`."
        )
        lines.append("")
        if paper["formula_off"]:
            lines.append(
                f"{paper['formula_off']} stored profits do not match the $1 formula at the recorded price and fee. "
                "The recorded ROI column still uses the stored profit."
            )
            lines.append("")
        if paper["missing_bid"]:
            lines.append(f"{paper['missing_bid']} bets had no posted bid. Those stay at the recorded price.")
            lines.append("")
        if paper["kept_fee"]:
            lines.append(
                f"{paper['kept_fee']} bets had a fee this study could not recompute from the published rule, so that fee was left as recorded."
            )
            lines.append("")
        lines.extend(_paper_table(paper["rows"]))
        lines.append("")
        vwap_rows = [row for row in paper["rows"] if row["fill"] == "bid VWAP"]
        positive = _positive(vwap_rows, "bid_roi", "bets")
        if positive:
            lines.append(
                "In-game VWAP rules whose live point estimate is still above zero at our bid: "
                + "; ".join(positive)
                + "."
            )
        else:
            lines.append("No in-game VWAP rule has a live point estimate above zero at our bid.")
        lines.append("")
        lines.append(
            f"The total is {paper['bets']} counted in-game bets, taker fills included. "
            "A taker row moves only when the recorded price is not the posted ask. "
            "Resting bid, price jump, the goal alert, and power play had no counted settled fill in this log. "
            f"The ANA@TOR print at 2026-12-14T00:08:22Z is later than this ice-paper commit, so it is not in these {paper['bets']}."
        )
    lines.append("")
    lines.append("## 2025/26 and 2026/27")
    lines.append("")
    if replay is None:
        lines.append("The season replay was not scored on this run.")
    else:
        delays = replay["delays"]
        lines.append(
            "Same games and the same clocks as `studies/replay_honest.py`, run again on the current ice-paper delay list. "
            "That list is longer than the one behind `studies/replay-honest.md`, so the recorded column is not a copy of that file. "
            "The two columns here share one draw. "
            "The first pass is the print average. The second pass fills at the bid once that average would have filled, "
            "and it also keeps a fill the average had thrown out for printing under 5 cents while the bid itself was inside 5 to 95. "
            f"Delays: {delays['n']}, median {delays['median']} seconds. "
            f"Games scored {replay['scored']} of {replay['scheduled']}. "
            f"2025/26 scored {replay['scored_2025']}. 2026/27 scored {replay['scored_2026']}. "
            f"Latest finished date {replay['latest']}. "
            f"Tape failures {replay['tape_failures']}. "
            "The total adds the rows. One game can sit in more than one rule. "
            "A blank 2025/26 period row is a season with no Kalshi period tape."
        )
        if not replay["complete"]:
            lines.append("")
            lines.append("This run scored under 80% of a season. Treat the table as incomplete.")
        if replay["errors"]:
            lines.append("")
            lines.append("Errors, first few: " + "; ".join(replay["errors"]))
        for season in ("2025/26", "2026/27"):
            lines.append("")
            lines.append(f"### {season}")
            lines.append("")
            lines.extend(_replay_table(replay["seasons"][season]))
            positive = _positive(replay["seasons"][season], "bid_roi", "bid_bets")
            lines.append("")
            if positive:
                lines.append("Point estimate still above zero at our bid: " + "; ".join(positive) + ".")
            else:
                lines.append("No rule in this season has a point estimate above zero at our bid.")
        both = []
        left = {row["rule"]: row for row in replay["seasons"]["2025/26"]}
        right = {row["rule"]: row for row in replay["seasons"]["2026/27"]}
        for name in REPLAY_VWAP:
            a = left[name]
            b = right[name]
            if (
                a["bid_roi"] is not None and a["bid_roi"] > 0 and a["bid_bets"]
                and b["bid_roi"] is not None and b["bid_roi"] > 0 and b["bid_bets"]
            ):
                both.append(name)
        lines.append("")
        if both:
            lines.append(
                "Above zero at our bid in both seasons: " + ", ".join(both) + ". "
                "A positive point estimate on a short sample is not a proven edge."
            )
        else:
            lines.append(
                "No VWAP rule is above zero at our bid in both seasons. "
                "A positive point estimate on a short sample is not a proven edge."
            )
    lines.append("")
    lines.append("## Read")
    lines.append("")
    lines.append(_read(paper, replay))
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    paper_only = "--paper-only" in sys.argv
    backtest_only = "--backtest-only" in sys.argv
    paper = None
    replay = None
    if not backtest_only:
        print("Fetching ice-paper", flush=True)
        _fetch_paper()
        rows, meta = load_paper()
        paper = score_paper(rows, meta)
        print(f"Paper bets {paper['bets']}", flush=True)
        for row in paper["rows"]:
            print(
                f"  {row['rule']}: {row['bets']} {_pct(row['recorded_roi'])} -> {_pct(row['bid_roi'])} inflated {row['inflated']}",
                flush=True,
            )
    if not paper_only:
        ready = _prepare_replay()
        replay = score_replay(ready)
        for season, rows in replay["seasons"].items():
            print(season, flush=True)
            for row in rows:
                print(
                    f"  {row['rule']}: {row['bets']} {_pct(row['roi'])} -> {row['bid_bets']} {_pct(row['bid_roi'])}",
                    flush=True,
                )
    OUT_MD.write_text(render(paper, replay), encoding="utf-8")
    print(f"Wrote {OUT_MD}", flush=True)


if __name__ == "__main__":
    main()
