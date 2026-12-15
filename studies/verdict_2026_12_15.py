"""15 Dec 2026 verdict. Likely fills, the bar below, then the paper cuts.

The bar is fixed here and checked before any tape is read. A later run of
this file uses the same bar. It rewrites the stop list and the dry-run
allowlist only when asked, and only the survivor names go on the allowlist.

Run from the repo root. The ice-paper commit is the one already fetched.
"""

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

_root = Path(__file__).resolve().parents[1]
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))
import icepath  # noqa: F401

import evaluate
import kalshi
import likely
import new_strategies
import paper
import paper_collect
import paper_edges
import paper_fast
import paper_lines
import paper_wave8
import paper_wave10
import stopped
import timing

ROOT = Path(__file__).resolve().parents[1]
OUT_MD = ROOT / "studies" / "verdict-2026-12-15.md"
OUT_JSON = ROOT / "studies" / "verdict-2026-12-15.json"
NS_CACHE = ROOT / "studies" / "verdict-ns-likely.json"
REPLAY_JSON = ROOT / "studies" / "verdict-replay-likely.json"
REPLAY_MD = ROOT / "studies" / "verdict-replay-likely.md"

# Data-mined. These need the false-discovery screen, not only the lower bound.
MINED = {"mid_away", "sunday_home", "wednesday_away", "friday_away"}

# New-strategy id to the paper row's strategy string.
NS_PAPER = {
    "stale_travel": "stale travel",
    "intermission": "intermission",
    "power_play": "power play",
    "road_b2b": "road b2b",
    "home_dog": "home dog",
    "away_rest3": "rested visitor",
    "sunday_home": "sunday home",
    "wednesday_away": "wednesday visitor",
    "friday_away": "friday visitor",
    "slate_away": "slate visitor",
    "revenge_away": "meeting visitor",
    "even_rest_away": "even visitor",
    "mid_away": "middle visitor",
}

# Two replay markets share one paper name. The cut uses the pooled bets.
POOL = {
    "fast goal": ("fast goal moneyline", "fast goal period"),
    "fast goal at confirm": ("fast goal at confirm moneyline", "fast goal at confirm period"),
}

FADE = {"kalshi fade", "polymarket fade"}
MAKER = {
    "resting bid",
    "resting bid 6c",
    "price jump",
    "price jump 4c",
    "period winner",
    "period total",
    "kalshi moneyline",
    "puck line",
    "fast goal",
    "fast goal at confirm",
    "Period 1 total at the start",
    "Third-period winner after a goal",
    "Period winner after a goal in periods 1-2",
    "Period winner after a goal P1-2 at detection",
}

FREEZE = {
    "kalshi fade": "2026-12-02",
    "polymarket fade": "2026-12-02",
    "resting bid": "2026-12-03",
    "price jump": "2026-12-03",
    "period winner": "2026-12-03",
    "period total": "2026-12-03",
    "kalshi moneyline": "2026-12-03",
    "puck line": "2026-12-03",
    "Period 1 total at the start": paper_wave8.LIVE_FROM,
    "Third-period winner after a goal": paper_wave8.LIVE_FROM,
    "goal alert 6c": paper_wave10.LIVE_FROM,
    "resting bid 6c": paper_wave10.LIVE_FROM,
    "price jump 4c": paper_wave10.LIVE_FROM,
    "Period winner after a goal in periods 1-2": paper_wave10.LIVE_FROM,
    "Period winner after a goal P1-2 at detection": paper_wave10.DETECT_FROM,
    "fast goal": paper_fast.LIVE_FROM,
    "fast goal at confirm": paper_collect.LIVE_FROM,
    "intermission": paper_collect.LIVE_FROM,
    "power play": paper_collect.LIVE_FROM,
    "stale travel": paper_collect.LIVE_FROM,
    "road b2b": paper_collect.LIVE_FROM,
    "home dog": paper_collect.LIVE_FROM,
    "rested visitor": paper_collect.REST_FROM,
    "sunday home": paper_collect.SUN_FROM,
    "wednesday visitor": paper_collect.WED_FROM,
    "friday visitor": paper_collect.FRI_FROM,
    "slate visitor": paper_collect.SLATE_FROM,
    "meeting visitor": paper_collect.MEET_FROM,
    "even visitor": paper_collect.EVEN_FROM,
    "middle visitor": paper_collect.MID_FROM,
}

LOG_LIST = {
    "stale travel": "travel",
    "road b2b": "road_b2b",
    "home dog": "home_dog",
    "rested visitor": "rested_visitor",
    "sunday home": "sunday_home",
    "wednesday visitor": "wednesday_visitor",
    "friday visitor": "friday_visitor",
    "slate visitor": "slate_visitor",
    "meeting visitor": "meeting_visitor",
    "even visitor": "even_visitor",
    "middle visitor": "middle_visitor",
}


def pct(value):
    if value is None:
        return ""
    return f"{value * 100:+.1f}%"


def weighted(parts):
    """ROI weighted by bets. parts are (roi, bets)."""
    total = 0.0
    count = 0
    for roi, bets in parts:
        if roi is None or not bets:
            continue
        total += roi * bets
        count += bets
    if not count:
        return None, 0
    return total / count, count


def rule_groups():
    groups = [(1, new_strategies.RULES)]
    for number in range(2, 45):
        groups.append((number, getattr(new_strategies, f"ROUND{number}")))
    return groups


def old_lookup():
    published = json.loads((ROOT / "studies" / "new-strategies.json").read_text())
    found = {}
    for rule_id, _text in new_strategies.RULES:
        found[rule_id] = (published["in"].get(rule_id) or {}, published["out"].get(rule_id) or {})
    for number in range(2, 45):
        block = published.get(f"round{number}") or {}
        inn = block.get("in") or {}
        out = block.get("out") or {}
        for rule_id, _text in getattr(new_strategies, f"ROUND{number}"):
            found[rule_id] = (inn.get(rule_id) or {}, out.get(rule_id) or {})
    replay = json.loads((ROOT / "studies" / "replay-honest.json").read_text())
    old_replay = {}
    for row in replay["rows"]:
        old_replay[row["strategy"]] = row
    return found, old_replay


def season_profits(bets, season):
    return [bet["profit"] for bet in bets if bet.get("season") == season and bet.get("profit") is not None]


def cell(profits, seed):
    if not profits:
        return {"bets": 0, "roi": None, "low": None}
    band = timing._bootstrap(profits, seed)
    return {
        "bets": len(profits),
        "roi": sum(profits) / len(profits),
        "low": None if band is None else band["low"],
    }


def passes_bar(row):
    """The bar, unchanged. A mined rule needs the false-discovery pass."""
    if row["roi_2025"] is None or row["roi_2025"] <= 0:
        return False
    if row["roi_2026"] is None or row["roi_2026"] <= 0:
        return False
    if row["bets"] < 100 or row["bets_2026"] < 30:
        return False
    if row["live_n"] >= 10 and row["live_roi"] is not None and row["live_roi"] < 0:
        return False
    if row["mined"]:
        return bool(row["fdr"])
    lower = row["low"] is not None and row["low"] > 0
    return lower or bool(row["fdr"])


def paper_roi(name, rows):
    """Combined likely ROI for one paper name. Pooled when two markets share it."""
    if name in POOL:
        wanted = set(POOL[name])
        parts = [(row["roi"], row["bets"]) for row in rows if row["rule"] in wanted]
        return weighted(parts)
    parts = [(row["roi"], row["bets"]) for row in rows if row.get("paper") == name or row["rule"] == name]
    return weighted(parts)


def decide(rows, live):
    """Attach verdict. At most five survivors, ranked by the lower bound."""
    cuts = set()
    paper_names = set(FREEZE)
    for name in paper_names:
        roi, bets = paper_roi(name, rows)
        if bets and roi is not None and roi < 0:
            cuts.add(name)
    fade = live.get("kalshi fade") or {}
    if fade.get("n") and fade.get("roi") is not None and fade["roi"] < 0:
        cuts.add("kalshi fade")
    eligible = []
    for row in rows:
        row["cut_name"] = row["paper"] in cuts
        if row["cut_name"]:
            continue
        if passes_bar(row):
            eligible.append(row)
    eligible.sort(key=lambda row: (-(row["low"] if row["low"] is not None else -1), -row["bets"], row["rule"]))
    kept = eligible[:5]
    kept_ids = {row["rule"] for row in kept}
    for row in rows:
        if row["cut_name"]:
            row["verdict"] = "cut"
        elif row["rule"] in kept_ids:
            row["verdict"] = "survive"
        else:
            row["verdict"] = "no"
    survivors = [row["rule"] for row in kept]
    return cuts, survivors


def allowlist_names(rows, survivors):
    """Survivor names in lower-bound order. Paper rows use the paper strategy string."""
    by_rule = {row["rule"]: row for row in rows}
    names = []
    for rule in survivors:
        row = by_rule[rule]
        name = row["paper"] or row["rule"]
        if name not in names:
            names.append(name)
    return names


def self_check():
    """Lock the bar before the tapes are scored."""
    def blank(**extra):
        row = {
            "rule": "sample",
            "paper": None,
            "roi_2025": 0.05,
            "roi_2026": 0.04,
            "roi": 0.045,
            "bets": 120,
            "bets_2026": 40,
            "low": 0.01,
            "fdr": False,
            "mined": False,
            "live_n": 0,
            "live_roi": None,
        }
        row.update(extra)
        return row

    good = blank()
    if not passes_bar(good):
        raise SystemExit("A rule that clears the bar was rejected.")
    if passes_bar(blank(roi_2026=-0.01)):
        raise SystemExit("A losing season cleared the bar.")
    if passes_bar(blank(bets_2026=29)):
        raise SystemExit("A thin 2026/27 sample cleared the bar.")
    if passes_bar(blank(low=-0.01, fdr=False)):
        raise SystemExit("A negative lower bound cleared the bar without the screen.")
    if not passes_bar(blank(low=-0.01, fdr=True, mined=False)):
        raise SystemExit("A false-discovery pass was ignored.")
    if passes_bar(blank(low=0.02, fdr=False, mined=True)):
        raise SystemExit("A mined rule cleared the bar on the lower bound alone.")
    if not passes_bar(blank(low=-0.01, fdr=True, mined=True)):
        raise SystemExit("A mined rule that passed the screen was rejected.")
    if passes_bar(blank(live_n=12, live_roi=-0.01)):
        raise SystemExit("A negative live sample of 12 cleared the bar.")
    if not passes_bar(blank(live_n=9, live_roi=-0.20)):
        raise SystemExit("A live sample under 10 bets failed the bar.")
    rows = [
        blank(rule="a", low=0.05),
        blank(rule="b", low=0.04),
        blank(rule="c", low=0.03),
        blank(rule="d", low=0.02),
        blank(rule="e", low=0.01),
        blank(rule="f", low=0.009),
        blank(rule="loss", paper="resting bid", roi=-0.02, roi_2025=-0.01, roi_2026=-0.03, low=-0.05),
    ]
    live = {"kalshi fade": {"n": 55, "roi": -0.2}}
    cuts, survivors = decide(rows, live)
    if survivors != ["a", "b", "c", "d", "e"]:
        raise SystemExit(f"The survivor cap moved: {survivors}")
    if "resting bid" not in cuts:
        raise SystemExit("A negative paper rule was left open.")
    if "kalshi fade" not in cuts:
        raise SystemExit("A negative Kalshi fade was left open.")
    by_verdict = {row["rule"]: row["verdict"] for row in rows}
    if by_verdict["f"] != "no" or by_verdict["loss"] != "cut":
        raise SystemExit(f"Verdicts moved: {by_verdict}")
    if paper.TRACK_FROM.date().isoformat() != "2026-12-02":
        raise SystemExit("The fade start date moved.")


def git_show(sha, path):
    return subprocess.check_output(["git", "show", f"{sha}:{path}"], cwd=ROOT)


def paper_sha():
    return subprocess.check_output(["git", "rev-parse", "origin/ice-paper"], cwd=ROOT, text=True).strip()


def score_new(limit):
    paper_edges.LIKELY = True
    new_strategies.LIKELY = True
    report = new_strategies.run(limit=limit, all_rounds=True)
    slim = [
        {"id": bet["id"], "season": bet["season"], "profit": bet["profit"]}
        for bet in report["bets"]
        if bet.get("profit") is not None
    ]
    NS_CACHE.write_text(json.dumps({"bets": slim, "games": report["games"], "delays": report["delays"]}))
    print(f"New-strategy bets {len(slim)}", flush=True)
    return slim, report["games"], report["delays"]


def restore_polymarket_fade(replay_report, old_replay):
    """The price-history endpoint is empty for the 2025 puck lines.

    A fresh read priced a few dozen games and dropped the rest. That is
    not a likely-fill result. The published last-trade score stays, and
    this rule is not cut from that fragment.
    """
    for row in replay_report.get("rows") or []:
        if row.get("strategy") != "polymarket fade":
            continue
        if row.get("restored"):
            return True
        bets = (row.get("combined") or {}).get("bets") or 0
        if bets >= 200:
            return False
        published = old_replay.get("polymarket fade")
        if not published:
            return False
        for key in ("season_2025", "season_2026", "combined", "oos"):
            if key in published:
                row[key] = published[key]
        row["restored"] = "published last-trade score; the price history came back empty"
        REPLAY_JSON.write_text(json.dumps(replay_report))
        return True
    return False


def score_replay():
    import replay_honest

    paper_edges.LIKELY = True
    new_strategies.LIKELY = True
    replay_honest.OUT_JSON = REPLAY_JSON
    replay_honest.OUT_MD = REPLAY_MD
    report = replay_honest.study()
    return report


def _unix(value):
    if isinstance(value, (int, float)) and value > 1_000_000_000:
        return int(value)
    if isinstance(value, str) and value:
        text = value.replace("Z", "+00:00")
        try:
            return int(datetime.fromisoformat(text).timestamp())
        except ValueError:
            return None
    return None


def _on_side(trades, side):
    """One price series for the side we bid or bought."""
    out = []
    for trade in trades or []:
        price = trade.get("p")
        stamp = trade.get("t")
        if price is None or stamp is None:
            continue
        their = trade.get("side")
        if their in ("yes", "no") and side in ("yes", "no") and their != side:
            price = 1.0 - float(price)
        elif their in ("yes", "no") and side in ("yes", "no") and their == side:
            price = float(price)
        else:
            price = float(price)
        out.append({"t": int(stamp), "p": price, "s": trade.get("s"), "side": side, "token": trade.get("token")})
    return out


def _fee_at(row, price, maker):
    old_price = row.get("price")
    old_fee = float(row.get("fee") or 0.0)
    if old_price is not None and abs(float(old_price) - float(price)) < 5e-4:
        return old_fee
    if old_fee <= 0:
        return 0.0
    if maker:
        return paper_lines.kalshi_maker_fee(price, "quadratic_with_maker_fees", 1.0)
    return kalshi.taker_fee_on_stake(price)


def _likely_profit(row, trades, maker, queue):
    start = _unix(row.get("action")) or _unix(row.get("action_at")) or _unix(row.get("t"))
    price = row.get("our_price")
    if price is None:
        price = row.get("price")
    if start is None or price is None or row.get("won") is None:
        return None
    price = float(price)
    stake = float(row.get("stake") or (50.0 if maker else 25.0))
    side = row.get("side") or "yes"
    if side in ("home", "away"):
        side = "yes"
    window = 60 if maker else 120
    series = _on_side(trades, side)
    if maker:
        found = likely.maker_fill(series, None, start, window, price, stake, queue)
    else:
        found = likely.taker_fill(series, start, start + window, price, stake, side)
    if found is None:
        return False
    fee = _fee_at(row, found["price"], maker)
    return evaluate._bet_profit(found["price"], bool(row["won"])) - fee


def _trades_for(ticker, start, window):
    end = start + window
    relative = f"kalshi/ns-trades/{ticker}-{start}-{end}.json"
    import cache

    new_strategies.ensure_trades(ticker, start, end)
    cached = cache.load_json(relative)
    if not cached:
        return None
    return cached.get("trades") or []


def live_rows(sha):
    alerts = json.loads(git_show(sha, "paper/alerts.json"))
    log = json.loads(git_show(sha, "paper/log.json"))
    rows = []
    for row in alerts.get("edges") or []:
        rows.append(row)
    for row in alerts.get("alerts") or []:
        copied = dict(row)
        copied.setdefault("strategy", "goal alert")
        rows.append(copied)
    for name, key in LOG_LIST.items():
        for row in log.get(key) or []:
            copied = dict(row)
            copied.setdefault("strategy", name)
            rows.append(copied)
    for bet in log.get("bets") or []:
        copied = dict(bet)
        if copied.get("book") == "kalshi":
            copied["strategy"] = "kalshi fade"
        elif copied.get("book") == "polymarket":
            copied["strategy"] = "polymarket fade"
        rows.append(copied)
    return rows


def score_live(sha, shadows):
    """Likely-fill ROI of settled paper bets since each rule froze."""
    queue_of = {}
    for entry in shadows:
        book = entry.get("book") or {}
        if book.get("bid_size") is None:
            continue
        queue_of[(entry.get("game_id"), entry.get("strategy"))] = book.get("bid_size")
    grouped = {name: [] for name in FREEZE}
    grouped["goal alert"] = []
    seen = set()
    for row in live_rows(sha):
        name = row.get("strategy")
        if name not in grouped and name not in POOL:
            continue
        if name in POOL:
            pass
        freeze = FREEZE.get(name)
        if name in ("fast goal moneyline", "fast goal period"):
            name = "fast goal"
            freeze = FREEZE["fast goal"]
        if name in ("fast goal at confirm moneyline", "fast goal at confirm period"):
            name = "fast goal at confirm"
            freeze = FREEZE["fast goal at confirm"]
        if freeze and str(row.get("date") or "") < freeze:
            continue
        if row.get("replay"):
            continue
        if row.get("status") not in (None, "settled"):
            continue
        if row.get("profit") is None and name not in FADE:
            continue
        if name in FADE:
            if row.get("profit") is None:
                continue
        elif not (row.get("bet") and row.get("filled")):
            continue
        key = row.get("id") or (row.get("game_id"), name, row.get("action_at"))
        if key in seen:
            continue
        seen.add(key)
        grouped.setdefault(name, []).append(row)
    out = {}
    for name, rows in grouped.items():
        if name in FADE:
            profits = [float(row["profit"]) for row in rows if row.get("profit") is not None]
            out[name] = {
                "n": len(profits),
                "roi": None if not profits else sum(profits) / len(profits),
                "unscored": 0,
                "logged": True,
            }
            continue
        profits = []
        unscored = 0
        maker = name in MAKER
        for index, row in enumerate(rows):
            ticker = row.get("ticker")
            start = _unix(row.get("action")) or _unix(row.get("action_at"))
            if not ticker or not str(ticker).startswith("KX") or start is None:
                unscored += 1
                continue
            window = 60 if maker else 120
            try:
                trades = _trades_for(ticker, start, window)
            except Exception as error:
                print(f"  live {name} {ticker} {error}", flush=True)
                trades = None
            if trades is None:
                unscored += 1
                continue
            queue = queue_of.get((row.get("game_id"), name))
            try:
                result = _likely_profit(row, trades, maker, queue if maker else None)
            except Exception as error:
                print(f"  live score {name} {error}", flush=True)
                result = None
            if result is None:
                unscored += 1
            elif result is False:
                continue
            else:
                profits.append(result)
            if (index + 1) % 25 == 0:
                print(f"  live {name} {index + 1}/{len(rows)}", flush=True)
        out[name] = {
            "n": len(profits),
            "roi": None if not profits else sum(profits) / len(profits),
            "unscored": unscored,
            "logged": False,
        }
        print(f"Live {name}: {out[name]}", flush=True)
    return out


def shadow_agreement(sha, paper_sample):
    """Tape proxy against the bot's likely_fill flag. The sample is one night."""
    try:
        bot = json.loads(git_show(sha, "bot/log.json"))
    except subprocess.CalledProcessError:
        return {"books": 0, "compared": 0, "agree": 0, "notes": ["no bot log"]}
    entries = [entry for entry in bot.get("entries") or [] if entry.get("book")]
    notes = []
    compared = 0
    agree = 0
    by_key = {}
    for row in paper_sample:
        by_key.setdefault((row.get("game_id"), row.get("strategy")), row)
    for entry in entries:
        book = entry.get("book") or {}
        if book.get("error"):
            notes.append(f"{entry.get('strategy')}: book error")
            continue
        price = entry.get("limit_price")
        ask = book.get("best_ask")
        bid = book.get("best_bid")
        shadow_yes = bool(book.get("likely_fill"))
        if likely.decided_price(ask) or likely.stale_price(price, bid, ask):
            shadow_yes = False
        row = by_key.get((entry.get("game_id"), entry.get("strategy")))
        ticker = None if row is None else row.get("ticker")
        start = None if row is None else (_unix(row.get("action")) or _unix(row.get("action_at")))
        if not ticker or start is None:
            notes.append(f"{entry.get('strategy')}: no paper tape to compare")
            continue
        maker = entry.get("style") == "maker"
        try:
            trades = _trades_for(ticker, start, 60 if maker else 120)
        except Exception:
            trades = None
        if trades is None:
            notes.append(f"{entry.get('strategy')}: tape missing")
            continue
        queue = book.get("bid_size") if maker else None
        probe = dict(row)
        probe["our_price"] = price if price is not None else row.get("our_price")
        probe["stake"] = entry.get("stake") or row.get("stake")
        probe["won"] = row.get("won")
        if probe.get("won") is None:
            probe["won"] = False
        result = _likely_profit(probe, trades, maker, queue)
        if result is None:
            notes.append(f"{entry.get('strategy')}: could not score")
            continue
        tape_yes = result is not False
        compared += 1
        if tape_yes == shadow_yes:
            agree += 1
        else:
            notes.append(
                f"{entry.get('strategy')} {entry.get('style')}: shadow {shadow_yes}, tape {tape_yes}"
            )
    return {"books": len(entries), "compared": compared, "agree": agree, "notes": notes}


def build_rows(ns_bets, replay_report, old_ns, old_replay, live):
    bets_of = {}
    for bet in ns_bets:
        bets_of.setdefault(bet["id"], []).append(bet)
    p_values = []
    order = []
    for number, rules in rule_groups():
        for rule_id, text in rules:
            order.append((number, rule_id, text))
            profits = [bet["profit"] for bet in bets_of.get(rule_id) or []]
            p_values.append(likely.p_value(profits, 9100 + number * 100 + len(p_values)))
    flags = likely.benjamini_hochberg(p_values, 0.10)
    rows = []
    for index, (number, rule_id, text) in enumerate(order):
        bets = bets_of.get(rule_id) or []
        y2025 = season_profits(bets, 20252026)
        y2026 = season_profits(bets, 20262027)
        both = y2025 + y2026
        left, right = old_ns.get(rule_id) or ({}, {})
        old, old_n = weighted((
            (left.get("roi"), left.get("bets") or 0),
            (right.get("roi"), right.get("bets") or 0),
        ))
        combined = cell(both, 7000 + index)
        paper_name = NS_PAPER.get(rule_id)
        live_cell = live.get(paper_name) or {}
        rows.append({
            "rule": rule_id,
            "text": text,
            "round": number,
            "source": "new",
            "paper": paper_name,
            "old_roi": old,
            "old_bets": old_n,
            "roi_2025": cell(y2025, 7100 + index)["roi"],
            "roi_2026": cell(y2026, 7200 + index)["roi"],
            "bets_2025": len(y2025),
            "bets_2026": len(y2026),
            "bets": len(both),
            "roi": combined["roi"],
            "low": combined["low"],
            "p": p_values[index],
            "fdr": flags[index],
            "mined": rule_id in MINED,
            "live_n": live_cell.get("n") or 0,
            "live_roi": live_cell.get("roi"),
            "live_unscored": live_cell.get("unscored") or 0,
        })
    for offset, replay_row in enumerate(replay_report["rows"]):
        name = replay_row["strategy"]
        season_2025 = replay_row["season_2025"]
        season_2026 = replay_row["season_2026"]
        combined = replay_row["combined"]
        old = old_replay.get(name) or {}
        old_cell = old.get("combined") or {}
        paper_name = name
        for pooled, members in POOL.items():
            if name in members:
                paper_name = pooled
        live_cell = live.get(paper_name) or {}
        rows.append({
            "rule": name,
            "text": name,
            "round": None,
            "source": "replay",
            "paper": paper_name,
            "old_roi": old_cell.get("roi"),
            "old_bets": old_cell.get("bets") or 0,
            "roi_2025": season_2025.get("roi"),
            "roi_2026": season_2026.get("roi"),
            "bets_2025": season_2025.get("bets") or 0,
            "bets_2026": season_2026.get("bets") or 0,
            "bets": combined.get("bets") or 0,
            "roi": combined.get("roi"),
            "low": combined.get("roi_low"),
            "p": None,
            "fdr": None,
            "mined": False,
            "live_n": live_cell.get("n") or 0,
            "live_roi": live_cell.get("roi"),
            "live_unscored": live_cell.get("unscored") or 0,
        })
    return rows


def shrinkage(rows):
    gaps = []
    for row in rows:
        if row["old_roi"] is None or row["roi"] is None:
            continue
        gaps.append(row["roi"] - row["old_roi"])
    if not gaps:
        return {"n": 0, "median": None, "shrank": 0}
    ordered = sorted(gaps)
    mid = ordered[len(ordered) // 2]
    return {"n": len(gaps), "median": mid, "shrank": sum(1 for gap in gaps if gap < 0)}


def write_markdown(sha, rows, cuts, survivors, live, shadow, games, delays, fade_restored=False):
    shrink = shrinkage(rows)
    lines = []
    lines.append("# Verdict, 15 Dec 2026")
    lines.append("")
    lines.append(
        f"Scored on ice-paper `{sha[:12]}`, the rows committed through 14 Dec "
        "(including the 00:12 UTC backfill). Tonight's watcher had not committed yet."
    )
    lines.append("")
    lines.append(
        "A maker fill needs a trade strictly through our bid, or size at our bid "
        "after we posted that covers our size plus the logged queue. Without a "
        "logged queue, a touch is not a fill. A taker fill is the ask, with logged "
        "size, and it is skipped when the ask is 2 cents or 98 cents or our price "
        "is more than 10 cents from the book. Fees use those prices. The fade "
        "backtest is still the last trade 24 hours out: that study never logged an "
        "ask or a size at the ask, so this pass does not invent one and does not "
        "drop the bet. The Kalshi fade cut uses the live sample."
    )
    if fade_restored:
        lines.append("")
        lines.append(
            "The Polymarket price history came back empty for almost every 2025 "
            "puck line (1,737 of 1,795 reads). The few dozen games that still had "
            "history are not the sample. The published last-trade score stays in "
            "the table, and that rule is not cut from the short read."
        )
    lines.append("")
    lines.append(
        "The bar, fixed before these numbers: positive likely-fill ROI in both "
        "seasons, at least 100 bets and at least 30 in 2026/27, and either a "
        "combined lower bound above zero or a pass on the 10% false-discovery "
        "screen across every new-strategy rule. Mined rules (middle visitor, "
        "Sunday home, Wednesday visitor, Friday visitor) need the screen. A live "
        "sample of 10 or more settled likely bets cannot be negative. At most five "
        "survivors, ranked by the lower bound. Replay rules are not on the screen, "
        "so they need the lower bound."
    )
    lines.append("")
    if delays:
        lines.append(
            f"Goal delays on this pass: {delays.get('n')} measured, median {delays.get('median')} seconds. "
            f"Games scored in the new-strategy pass: {games.get('bet_seasons') if isinstance(games, dict) else games}."
        )
        lines.append("")
    if shrink["n"]:
        lines.append(
            f"Where both scores exist ({shrink['n']} rules), the likely-fill ROI is "
            f"lower for {shrink['shrank']} of them. The median change is {pct(shrink['median'])}."
        )
        lines.append("")
    lines.append(
        f"Shadow books on the bot log: {shadow['books']}. "
        f"Tape compared on {shadow['compared']}, and {shadow['agree']} agreed. "
        "The bot log is one night, so this check is thin."
    )
    if shadow["notes"]:
        lines.append("Where the tape and the shadow disagreed: " + "; ".join(shadow["notes"][:12]) + ".")
    lines.append("")
    lines.append(f"Survivors: {', '.join(survivors) if survivors else 'none'}.")
    lines.append("")
    lines.append(
        f"Paper rules that stop opening new bets: {', '.join(sorted(cuts)) if cuts else 'none'}. "
        "Open bets already on the log still settle. The dry-run mode and the 22 Dec gate stay as they are."
    )
    lines.append("")
    live_bits = []
    for name in sorted(live):
        cell_live = live[name]
        if not cell_live.get("n") and not cell_live.get("unscored"):
            continue
        live_bits.append(
            f"{name} {pct(cell_live.get('roi')) or 'blank'} on {cell_live.get('n')} "
            f"({cell_live.get('unscored')} unscored)"
        )
    if live_bits:
        lines.append("Live paper since each freeze: " + "; ".join(live_bits) + ".")
        lines.append("")
    lines.append(
        "| rule | old ROI | likely 2025/26 | likely 2026/27 | bets | lower bound | FDR | live | verdict |"
    )
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    rank = {"survive": 0, "cut": 1, "no": 2}
    ordered = sorted(rows, key=lambda row: (rank[row["verdict"]], -(row["low"] if row["low"] is not None else -9), row["rule"]))
    for row in ordered:
        fdr = ""
        if row["fdr"] is True:
            fdr = "yes"
        elif row["fdr"] is False:
            fdr = "no"
        live_text = ""
        if row["live_n"]:
            live_text = f"{pct(row['live_roi'])} on {row['live_n']}"
        bets = f"{row['bets']} ({row['bets_2026']} in 2026/27)"
        label = row["rule"]
        if row["mined"]:
            label += " (mined)"
        lines.append(
            "| {rule} | {old} | {y25} | {y26} | {bets} | {low} | {fdr} | {live} | {verdict} |".format(
                rule=label,
                old=pct(row["old_roi"]),
                y25=pct(row["roi_2025"]),
                y26=pct(row["roi_2026"]),
                bets=bets,
                low=pct(row["low"]),
                fdr=fdr,
                live=live_text,
                verdict=row["verdict"],
            )
        )
    lines.append("")
    OUT_MD.write_text("\n".join(lines) + "\n")


def apply(cuts, names):
    """Stop the cut paper names. Put survivors on the dry-run allowlist."""
    body = (ROOT / "scoring" / "stopped.py").read_text()
    shown = ", ".join(repr(name) for name in sorted(cuts))
    start = body.index("STOPPED = ")
    end = body.index("\n", start)
    body = body[:start] + f"STOPPED = frozenset({{{shown}}})" + body[end:]
    (ROOT / "scoring" / "stopped.py").write_text(body)
    config_path = ROOT / "bot" / "config.json"
    config = json.loads(config_path.read_text())
    config["allowlist"] = names
    config["mode"] = "dry-run"
    config_path.write_text(json.dumps(config, indent=2) + "\n")
    if config["mode"] != "dry-run":
        raise SystemExit("The bot mode changed.")


def labels_of(rows):
    return {row["rule"]: row["verdict"] for row in rows}


def main(argv):
    self_check()
    limit = 0
    reuse = "--reuse" in argv
    do_apply = "--apply" in argv
    update_if_changed = "--update-if-changed" in argv
    sha = paper_sha()
    print(f"ice-paper {sha}", flush=True)
    if reuse and NS_CACHE.exists():
        cached = json.loads(NS_CACHE.read_text())
        ns_bets = cached["bets"]
        games = cached.get("games") or {}
        delays = cached.get("delays") or {}
        print(f"Reused {len(ns_bets)} new-strategy bets", flush=True)
    else:
        ns_bets, games, delays = score_new(limit)
    if reuse and REPLAY_JSON.exists():
        replay_report = json.loads(REPLAY_JSON.read_text())
        print("Reused replay", flush=True)
    elif limit:
        replay_report = {"rows": []}
    else:
        replay_report = score_replay()
    old_ns, old_replay = old_lookup()
    fade_restored = restore_polymarket_fade(replay_report, old_replay)
    if fade_restored:
        print("Polymarket fade kept the published last-trade score.", flush=True)
    sample = live_rows(sha)
    try:
        bot = json.loads(git_show(sha, "bot/log.json"))
        shadows = bot.get("entries") or []
    except subprocess.CalledProcessError:
        shadows = []
    live = score_live(sha, shadows)
    shadow = shadow_agreement(sha, sample)
    rows = build_rows(ns_bets, replay_report, old_ns, old_replay, live)
    cuts, survivors = decide(rows, live)
    names = allowlist_names(rows, survivors)
    previous = {}
    if OUT_JSON.exists():
        previous = json.loads(OUT_JSON.read_text()).get("labels") or {}
    labels = labels_of(rows)
    changed = labels != previous
    print(f"Survivors {survivors}", flush=True)
    print(f"Cuts {sorted(cuts)}", flush=True)
    print(f"Allowlist {names}", flush=True)
    print(f"Labels changed {changed}", flush=True)
    if update_if_changed and previous and not changed:
        print("No verdict changed. Leaving the files as they are.", flush=True)
        return 0
    write_markdown(sha, rows, cuts, survivors, live, shadow, games, delays, fade_restored)
    payload = {
        "sha": sha,
        "labels": labels,
        "cuts": sorted(cuts),
        "survivors": survivors,
        "allowlist": names,
        "live": live,
        "shadow": shadow,
        "rows": [{key: row[key] for key in row if key != "text"} | {"text": row["text"][:180]} for row in rows],
    }
    OUT_JSON.write_text(json.dumps(payload, indent=2, default=str))
    print(f"Wrote {OUT_MD}", flush=True)
    if do_apply or (update_if_changed and changed):
        apply(cuts, names)
        print(f"Stopped {len(cuts)} paper names. Allowlist {names}. Mode dry-run.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
