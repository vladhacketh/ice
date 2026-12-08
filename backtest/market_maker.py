"""Market-making backtest on stored NHL tapes. Research only.

The grid is fixed before the results are read. Pregame fair is the last
trade. In-game fair is the live win model. A quote is bid = fair - X and
ask = fair + X, $25 a side. A later trade has to cross it. The quote is
replaced when fair moves by a cent. After a goal, or a 10 cent jump, quotes
come off for N seconds. N of 0 is the book with no pull.

Hold keeps the position to the final score. Flatten crosses out at the
last trade in that window. Capital is the most that position could still
lose: the premium of an open long, or the unpaid part of an open short.
A crossing trade fills the quote at the quote. One game is in one book.
"""

import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import kalshi
import live
import paper
import paper_edges
import strategies
import timing

ROOT = Path("/agent/repos/ice/data/raw")
XS = (0.02, 0.03, 0.05)
PULLS = (0, 60)
CAPS = (25.0, 50.0, 100.0)
STAKE = 25.0
HOUR = 3600
JUMP = 0.10
QUIET = 5
GOAL_WINDOW = 60
SEED = 8911


def unix_of(text):
    if not text:
        return None
    moment = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return int(moment.timestamp())


def clock_pair(text):
    if not text or ":" not in str(text):
        return None
    minutes, seconds = str(text).split(":", 1)
    try:
        return int(minutes) * 60 + int(seconds)
    except ValueError:
        return None


def season_name(season):
    if season == 20252026:
        return "2025/26"
    if season == 20262027:
        return "2026/27"
    return None


def load_schedules():
    games = {}
    for folder in ("20252026", "20262027"):
        path = ROOT / "nhl" / "schedule" / folder
        for file in path.glob("*.json"):
            raw = json.loads(file.read_text())
            for game in raw.get("games") or []:
                if game.get("gameType") != 2:
                    continue
                name = season_name(game.get("season"))
                if name is None:
                    continue
                if game.get("gameState") not in ("OFF", "FINAL"):
                    continue
                home = game["homeTeam"]["score"]
                away = game["awayTeam"]["score"]
                if home is None or away is None:
                    continue
                games[game["id"]] = {
                    "id": game["id"],
                    "date": game.get("gameDate") or "",
                    "away": game["awayTeam"]["abbrev"],
                    "home": game["homeTeam"]["abbrev"],
                    "home_goals": int(home),
                    "away_goals": int(away),
                    "season": name,
                    "start": unix_of(game.get("startTimeUTC")),
                }
    return games


def load_espn_index():
    index = {}
    folder = ROOT / "espn" / "scoreboard"
    for file in folder.glob("*.json"):
        raw = json.loads(file.read_text())
        for event in raw.get("events") or []:
            comp = (event.get("competitions") or [{}])[0]
            away = home = None
            for side in comp.get("competitors") or []:
                abbrev = live._canon((side.get("team") or {}).get("abbreviation") or "")
                if side.get("homeAway") == "home":
                    home = abbrev
                else:
                    away = abbrev
            if not away or not home:
                continue
            day = (event.get("date") or "")[:10]
            index[(away, home, file.stem)] = str(event["id"])
            if day:
                index[(away, home, day)] = str(event["id"])
    return index


def espn_id_for(index, game):
    away, home = game["away"], game["home"]
    year, month, day = (int(part) for part in game["date"].split("-"))
    base = datetime(year, month, day)
    for shift in (0, -1, 1):
        key = (away, home, (base + timedelta(days=shift)).date().isoformat())
        if key in index:
            return index[key]
    return None


def home_prints(trades):
    rows = []
    for trade in trades or []:
        try:
            price = float(trade["p"])
            size = float(trade["s"])
            stamp = int(trade["t"])
        except (TypeError, ValueError, KeyError):
            continue
        if size <= 0 or price <= 0 or price >= 1:
            continue
        token = trade.get("token")
        if token == "away":
            price = 1.0 - price
        elif token != "home":
            continue
        if price <= 0 or price >= 1:
            continue
        rows.append((stamp, price, size))
    rows.sort()
    return rows


def situation_timeline(game_id):
    path = ROOT / "nhl" / "pbp" / f"{game_id}.json"
    if not path.exists():
        return {}
    raw = json.loads(path.read_text())
    lines = defaultdict(list)
    for play in raw.get("plays") or []:
        desc = play.get("periodDescriptor") or {}
        period = desc.get("number")
        if period not in (1, 2, 3, 4):
            continue
        elapsed = clock_pair(play.get("timeInPeriod"))
        code = str(play.get("situationCode") or "")
        if elapsed is None or not code.isdigit():
            continue
        lines[int(period)].append((elapsed, code.zfill(4)))
    for period in lines:
        lines[period].sort()
    return lines


def situation_at(timeline, period, elapsed):
    rows = timeline.get(int(period)) or []
    code = None
    for mark, value in rows:
        if mark <= elapsed:
            code = value
        else:
            break
    return code


def espn_state(game_id, espn_id):
    path = ROOT / "espn" / "summary" / f"{espn_id}.json"
    if not path.exists():
        return None
    raw = json.loads(path.read_text())
    plays = []
    faceoff = None
    game_end = None
    goals = []
    for play in raw.get("plays") or []:
        wall = unix_of(play.get("wallclock"))
        if wall is None:
            continue
        period = (play.get("period") or {}).get("number") or 0
        elapsed = clock_pair((play.get("clock") or {}).get("displayValue") or "")
        kind = (play.get("type") or {}).get("text") or ""
        if kind == "Period Start" and period == 1 and faceoff is None:
            faceoff = wall
        if kind == "End of Game":
            game_end = wall
        if period in (1, 2, 3, 4) and elapsed is not None:
            plays.append((wall, int(period), int(elapsed), int(play.get("homeScore") or 0), int(play.get("awayScore") or 0)))
        if play.get("scoringPlay") and period in (1, 2, 3, 4):
            goals.append(wall)
    plays.sort()
    if faceoff is None and plays:
        faceoff = plays[0][0]
    if game_end is None and plays:
        game_end = plays[-1][0]
    return {"plays": plays, "faceoff": faceoff, "end": game_end, "goals": goals, "situations": situation_timeline(game_id)}


def state_at(book, stamp):
    found = None
    for play in book["plays"]:
        if play[0] <= stamp:
            found = play
        else:
            break
    if found is None:
        return None
    _wall, period, elapsed, home, away = found
    code = situation_at(book["situations"], period, elapsed)
    minutes = live.minutes_left(period, elapsed, "REG" if period <= 3 else "OT")
    if minutes is None:
        return None
    return home, away, minutes, code


def fair_model(strength, state):
    if state is None or strength is None:
        return None
    home, away, minutes, code = state
    return paper_edges.model_at(strength, home, away, minutes, code)


def jump_flags(prints):
    """True when this print is 10 cents from the last print at least 5 seconds older."""
    flags = [False] * len(prints)
    prior = 0
    for index, (stamp, price, _size) in enumerate(prints):
        while prior < index and stamp - prints[prior][0] > 180:
            prior += 1
        older = None
        for cursor in range(index - 1, prior - 1, -1):
            age = stamp - prints[cursor][0]
            if age < QUIET:
                continue
            older = prints[cursor][1]
            break
        if older is not None and abs(price - older) + 1e-12 >= JUMP:
            flags[index] = True
    return flags


def poly_fee(price, rate, taker_only, taker):
    if not rate:
        return 0.0
    if taker:
        return strategies._poly_fee(price, rate)
    return paper_edges.maker_fee(price, rate, taker_only)


def kalshi_fee(price, taker):
    # The frozen Kalshi moneyline note: makers pay a quarter of the taker fee.
    multiplier = 1.0 if taker else 0.25
    return kalshi.taker_fee_per_contract(price, multiplier)


def later_price(prints, index):
    """Last home print in the 300 seconds after this one. None when the tape has none."""
    stamp = prints[index][0]
    cutoff = stamp + 300
    found = None
    cursor = index + 1
    while cursor < len(prints) and prints[cursor][0] <= cutoff:
        found = prints[cursor][1]
        cursor += 1
    return found


def simulate(prints, fair_of, goals, x, pull, cap, settle, fee):
    """Walk one window. A crossing print fills the resting quote at the quote, not at a better price."""
    quote = None
    pos = 0.0
    avg = 0.0
    cash = 0.0
    peak = 0.0
    worst = 0.0
    high = 0.0
    posted = 0.0
    filled = 0.0
    events = 0
    buys = 0
    sells = 0
    spread = 0.0
    model = 0.0
    goal_pnl = 0.0
    goal_n = 0
    rest_pnl = 0.0
    rest_n = 0
    clv_num = 0.0
    clv_den = 0.0
    pull_until = -1
    goal_at = 0
    close = prints[-1][1] if prints else None

    def risk_now():
        if pos > 0:
            return pos * avg
        if pos < 0:
            return abs(pos) * (1.0 - avg)
        return 0.0

    def remember(mark):
        nonlocal peak, worst, high
        equity = cash + pos * mark
        risk = risk_now()
        if risk > peak:
            peak = risk
        if equity > high:
            high = equity
        drop = high - equity
        if drop > worst:
            worst = drop

    def post(fair):
        nonlocal quote, posted
        if fair is None or not 0.05 <= fair <= 0.95:
            quote = None
            return
        bid = fair - x
        ask = fair + x
        if bid <= 0.01:
            bid = None
        if ask >= 0.99:
            ask = None
        if bid is None and ask is None:
            quote = None
            return
        quote = {
            "fair": fair,
            "bid": bid,
            "ask": ask,
            "bid_left": STAKE if bid is not None else 0.0,
            "ask_left": STAKE if ask is not None else 0.0,
        }
        posted += (STAKE if bid is not None else 0.0) + (STAKE if ask is not None else 0.0)

    def buy_room(bid):
        if pos < 0:
            return -pos + cap / bid
        premium = pos * avg
        if premium >= cap - 1e-9:
            return 0.0
        return (cap - premium) / bid

    def sell_room(ask):
        liability = max(1.0 - ask, 0.01)
        if pos > 0:
            return pos + cap / liability
        risk = abs(pos) * (1.0 - avg)
        if risk >= cap - 1e-9:
            return 0.0
        return (cap - risk) / liability

    def apply_fill(shares, price, buying):
        nonlocal pos, avg
        if buying:
            if pos >= 0:
                avg = (pos * avg + shares * price) / (pos + shares)
                pos += shares
            else:
                cover = min(shares, -pos)
                pos += cover
                leftover = shares - cover
                if abs(pos) < 1e-12:
                    pos = 0.0
                    avg = 0.0
                if leftover > 1e-12:
                    avg = price
                    pos = leftover
        else:
            if pos <= 0:
                held = abs(pos)
                avg = (held * avg + shares * price) / (held + shares) if held + shares else price
                pos -= shares
            else:
                sold = min(shares, pos)
                pos -= sold
                leftover = shares - sold
                if abs(pos) < 1e-12:
                    pos = 0.0
                    avg = 0.0
                if leftover > 1e-12:
                    avg = price
                    pos = -leftover

    for index, (stamp, price, size) in enumerate(prints):
        while goal_at < len(goals) and goals[goal_at] <= stamp:
            if pull:
                pull_until = max(pull_until, goals[goal_at] + pull)
                quote = None
            goal_at += 1
        quiet = bool(pull) and stamp < pull_until
        if not quiet and quote is not None and size > 0:
            take_shares = 0.0
            side = None
            fill_price = None
            if quote["bid"] is not None and price <= quote["bid"] + 1e-12 and quote["bid_left"] > 0:
                room = buy_room(quote["bid"])
                shares = min(quote["bid_left"] / quote["bid"], size, room)
                if shares > 1e-9:
                    take_shares = shares
                    side = "buy"
                    fill_price = quote["bid"]
                    quote["bid_left"] -= shares * quote["bid"]
            elif quote["ask"] is not None and price >= quote["ask"] - 1e-12 and quote["ask_left"] > 0:
                room = sell_room(quote["ask"])
                shares = min(quote["ask_left"] / quote["ask"], size, room)
                if shares > 1e-9:
                    take_shares = shares
                    side = "sell"
                    fill_price = quote["ask"]
                    quote["ask_left"] -= shares * quote["ask"]
            if side is not None:
                take = take_shares * fill_price
                cost = fee(fill_price, False) * take_shares
                if side == "buy":
                    cash -= take + cost
                    edge = (quote["fair"] - fill_price) * take_shares
                    later = (settle - quote["fair"]) * take_shares
                    buys += 1
                else:
                    cash += take - cost
                    edge = (fill_price - quote["fair"]) * take_shares
                    later = (quote["fair"] - settle) * take_shares
                    sells += 1
                apply_fill(take_shares, fill_price, side == "buy")
                filled += take
                events += 1
                spread += edge
                model += later
                piece = edge + later - cost
                if any(goal <= stamp <= goal + GOAL_WINDOW for goal in goals):
                    goal_pnl += piece
                    goal_n += 1
                else:
                    rest_pnl += piece
                    rest_n += 1
                marked = later_price(prints, index)
                if marked is not None:
                    if side == "buy":
                        clv_num += (marked - fill_price) * take_shares
                    else:
                        clv_num += (fill_price - marked) * take_shares
                    clv_den += take
                remember(fill_price)
        if pull and fair_of.jump[index]:
            pull_until = max(pull_until, stamp + pull)
            quote = None
            quiet = True
        if not quiet:
            fair = fair_of(index)
            if quote is None or (fair is not None and abs(fair - quote["fair"]) >= 0.01):
                post(fair)

    hold = cash + pos * settle
    flat_cash = cash
    if abs(pos) > 1e-9 and close is not None:
        cost = fee(close, True) * abs(pos)
        if pos > 0:
            flat_cash += pos * close - cost
        else:
            flat_cash -= abs(pos) * close + cost
    elif abs(pos) > 1e-9:
        flat_cash = hold
    remember(settle)
    return {
        "hold": hold,
        "flat": flat_cash,
        "peak": peak,
        "drawdown": worst,
        "posted": posted,
        "filled": filled,
        "events": events,
        "buys": buys,
        "sells": sells,
        "spread": spread,
        "model": model,
        "goal_pnl": goal_pnl,
        "goal_n": goal_n,
        "rest_pnl": rest_pnl,
        "rest_n": rest_n,
        "clv_num": clv_num,
        "clv_den": clv_den,
    }


class Fair:
    def __init__(self, values, jumps):
        self.values = values
        self.jump = jumps

    def __call__(self, index):
        return self.values[index]


def window_prints(prints, start, end, inclusive_end):
    kept = []
    for stamp, price, size in prints:
        if stamp < start:
            continue
        if inclusive_end:
            if stamp > end:
                break
        elif stamp >= end:
            break
        kept.append((stamp, price, size))
    return kept


def pregame_fairs(prints):
    """The fair after each print is that print. The quote is updated after it."""
    return [price for _stamp, price, _size in prints]


def ingame_fairs(prints, book, strength):
    values = []
    plays = book["plays"]
    cursor = 0
    current = None
    cached_key = None
    cached_fair = None
    for stamp, _price, _size in prints:
        while cursor < len(plays) and plays[cursor][0] <= stamp:
            current = plays[cursor]
            cursor += 1
        if current is None or strength is None:
            values.append(None)
            continue
        _wall, period, elapsed, home, away = current
        code = situation_at(book["situations"], period, elapsed)
        minutes = live.minutes_left(period, elapsed, "REG" if period <= 3 else "OT")
        if minutes is None:
            values.append(None)
            continue
        key = (home, away, round(minutes, 2), code)
        if key != cached_key:
            cached_key = key
            cached_fair = paper_edges.model_at(strength, home, away, minutes, code)
        values.append(cached_fair)
    return values


def blank():
    return {
        "games": 0,
        "filled_games": 0,
        "nights": set(),
        "hold": 0.0,
        "flat": 0.0,
        "capital": 0.0,
        "posted": 0.0,
        "filled": 0.0,
        "events": 0,
        "buys": 0,
        "sells": 0,
        "spread": 0.0,
        "model": 0.0,
        "goal_pnl": 0.0,
        "goal_n": 0,
        "rest_pnl": 0.0,
        "rest_n": 0,
        "clv_num": 0.0,
        "clv_den": 0.0,
        "max_inv": 0.0,
        "worst_game": 0.0,
        "night_hold": defaultdict(float),
        "night_flat": defaultdict(float),
        "night_capital": defaultdict(float),
        "night_clv_num": defaultdict(float),
        "night_clv_den": defaultdict(float),
        "night_filled": defaultdict(float),
        "ends": [],
    }


def add(bucket, game, row):
    bucket["games"] += 1
    if row["events"]:
        bucket["filled_games"] += 1
    bucket["nights"].add(game["date"])
    bucket["hold"] += row["hold"]
    bucket["flat"] += row["flat"]
    bucket["capital"] += row["peak"]
    bucket["posted"] += row["posted"]
    bucket["filled"] += row["filled"]
    bucket["events"] += row["events"]
    bucket["buys"] += row["buys"]
    bucket["sells"] += row["sells"]
    bucket["spread"] += row["spread"]
    bucket["model"] += row["model"]
    bucket["goal_pnl"] += row["goal_pnl"]
    bucket["goal_n"] += row["goal_n"]
    bucket["rest_pnl"] += row["rest_pnl"]
    bucket["rest_n"] += row["rest_n"]
    bucket["clv_num"] += row["clv_num"]
    bucket["clv_den"] += row["clv_den"]
    bucket["max_inv"] = max(bucket["max_inv"], row["peak"])
    bucket["worst_game"] = max(bucket["worst_game"], row["drawdown"])
    day = game["date"]
    bucket["night_hold"][day] += row["hold"]
    bucket["night_flat"][day] += row["flat"]
    bucket["night_capital"][day] += row["peak"]
    bucket["night_clv_num"][day] += row["clv_num"]
    bucket["night_clv_den"][day] += row["clv_den"]
    bucket["night_filled"][day] += row["filled"]
    bucket["ends"].append((game.get("end") or game.get("start") or 0, row["hold"]))


def band(values):
    found = timing._bootstrap(values, SEED)
    if found is None:
        return None
    return found["low"], found["high"]


def _max_window(by_day, days):
    """Largest sum of a value over any span of `days` calendar days."""
    if not by_day:
        return 0.0
    ordered = sorted((datetime.fromisoformat(day).date(), value) for day, value in by_day.items())
    best = 0.0
    start = 0
    total = 0.0
    for end, (day, value) in enumerate(ordered):
        total += value
        while (day - ordered[start][0]).days > days:
            total -= ordered[start][1]
            start += 1
        if total > best:
            best = total
    return round(best, 2)


def finish(bucket):
    nights = len(bucket["nights"])
    capital = bucket["capital"]
    roi = None if capital <= 1e-9 else bucket["hold"] / capital
    roi_flat = None if capital <= 1e-9 else bucket["flat"] / capital
    hold_nights = [bucket["night_hold"][day] for day in sorted(bucket["night_hold"])]
    flat_nights = [bucket["night_flat"][day] for day in sorted(bucket["night_flat"])]
    roi_nights = []
    clv_nights = []
    for day in bucket["night_capital"]:
        used = bucket["night_capital"][day]
        if used > 1e-9:
            roi_nights.append(bucket["night_hold"][day] / used)
        den = bucket["night_clv_den"][day]
        if den > 1e-9:
            clv_nights.append(bucket["night_clv_num"][day] / den)
    equity = 0.0
    peak = 0.0
    drawdown = 0.0
    for _stamp, pnl in sorted(bucket["ends"]):
        equity += pnl
        if equity > peak:
            peak = equity
        drop = peak - equity
        if drop > drawdown:
            drawdown = drop
    clv = None if bucket["clv_den"] <= 1e-9 else bucket["clv_num"] / bucket["clv_den"]
    return {
        "games": bucket["games"],
        "filled_games": bucket["filled_games"],
        "nights": nights,
        "fills": bucket["events"],
        "buys": bucket["buys"],
        "sells": bucket["sells"],
        "filled": round(bucket["filled"], 2),
        "posted": round(bucket["posted"], 2),
        "fill_rate": None if bucket["posted"] <= 1e-9 else round(bucket["filled"] / bucket["posted"], 4),
        "hold": round(bucket["hold"], 2),
        "flat": round(bucket["flat"], 2),
        "capital": round(capital, 2),
        "roi": None if roi is None else round(roi, 4),
        "roi_flat": None if roi_flat is None else round(roi_flat, 4),
        "roi_band": band(roi_nights),
        "flat_band": band([bucket["night_flat"][day] / bucket["night_capital"][day] for day in bucket["night_capital"] if bucket["night_capital"][day] > 1e-9]),
        "pnl_band": band(hold_nights),
        "clv": None if clv is None else round(clv, 4),
        "clv_band": band(clv_nights),
        "clv_nights": len(clv_nights),
        "spread": round(bucket["spread"], 2),
        "model": round(bucket["model"], 2),
        "goal_pnl": round(bucket["goal_pnl"], 2),
        "goal_n": bucket["goal_n"],
        "rest_pnl": round(bucket["rest_pnl"], 2),
        "rest_n": bucket["rest_n"],
        "max_inv": round(bucket["max_inv"], 2),
        "worst_game_dd": round(bucket["worst_game"], 2),
        "drawdown": round(drawdown, 2),
        "per_game": None if not bucket["games"] else round(bucket["hold"] / bucket["games"], 2),
        "per_night": None if not nights else round(bucket["hold"] / nights, 2),
        "max_30_filled": _max_window(bucket["night_filled"], 30),
    }


def run():
    games = load_schedules()
    print("final games", len(games), flush=True)
    index = load_espn_index()
    print("espn keys", len(index), flush=True)
    books = defaultdict(lambda: defaultdict(blank))
    used = {"poly": 0, "kalshi": 0, "no_espn": 0, "no_tape": 0, "no_open": 0}
    seen = 0
    limit = int(__import__("os").environ.get("MM_LIMIT", "0") or 0)
    kept_target = 0
    for game in games.values():
        seen += 1
        if limit and kept_target >= limit:
            break
        espn_id = espn_id_for(index, game)
        if espn_id is None:
            used["no_espn"] += 1
            continue
        state = espn_state(game["id"], espn_id)
        if state is None or state["faceoff"] is None:
            used["no_espn"] += 1
            continue
        slug = f"nhl-{paper.slug_code(game['away'])}-{paper.slug_code(game['home'])}-{game['date']}"
        event_path = ROOT / "edgehunt" / "event" / f"{slug}.json"
        event = json.loads(event_path.read_text()) if event_path.exists() else None
        if not event or event.get("miss") or not event.get("condition"):
            used["no_tape"] += 1
            continue
        tape_path = ROOT / "edgehunt" / "poly" / f"{event['condition']}.json"
        if not tape_path.exists():
            used["no_tape"] += 1
            continue
        tape = json.loads(tape_path.read_text())
        prints = home_prints(tape.get("trades"))
        if len(prints) < 5:
            used["no_tape"] += 1
            continue
        faceoff = state["faceoff"]
        end = state["end"] or prints[-1][0]
        game["end"] = end
        opening = None
        for stamp, price, _size in prints:
            if stamp <= faceoff:
                opening = price
            else:
                break
        if opening is None or not 0.05 <= opening <= 0.95:
            used["no_open"] += 1
            continue
        strength = live.strength_for(opening)
        settle = 1.0 if game["home_goals"] > game["away_goals"] else 0.0
        rate = float(event.get("fee_rate") or 0.0)
        taker_only = bool(event.get("taker_only"))
        fee = lambda price, taker, rate=rate, taker_only=taker_only: poly_fee(price, rate, taker_only, taker)
        pre = window_prints(prints, faceoff - HOUR, faceoff, False)
        live_prints = window_prints(prints, faceoff, end, True)
        pre_jumps = jump_flags(pre)
        live_jumps = jump_flags(live_prints)
        pre_fair = Fair(pregame_fairs(pre), pre_jumps)
        live_fair = Fair(ingame_fairs(live_prints, state, strength), live_jumps)
        goals = state["goals"]
        for x in XS:
            for pull in PULLS:
                for cap in CAPS:
                    key = (x, pull, cap)
                    season = game["season"]
                    if pre:
                        add(books[("polymarket", "pregame", season)][key], game, simulate(pre, pre_fair, [], x, pull, cap, settle, fee))
                    if live_prints:
                        add(books[("polymarket", "in-game", season)][key], game, simulate(live_prints, live_fair, goals, x, pull, cap, settle, fee))
        # Kalshi home tape, same clocks, its own fee.
        ticker = kalshi.ticker(game["date"], game["away"], game["home"], game["home"])
        kalshi_path = ROOT / "edgehunt" / "kalshi" / f"{ticker}.json"
        if kalshi_path.exists():
            kalshi_tape = json.loads(kalshi_path.read_text())
            kprints = home_prints(kalshi_tape.get("trades"))
            if len(kprints) >= 5:
                used["kalshi"] += 1
                kpre = window_prints(kprints, faceoff - HOUR, faceoff, False)
                klive = window_prints(kprints, faceoff, end, True)
                kpre_fair = Fair(pregame_fairs(kpre), jump_flags(kpre))
                klive_fair = Fair(ingame_fairs(klive, state, strength), jump_flags(klive))
                for x in XS:
                    for pull in PULLS:
                        for cap in CAPS:
                            key = (x, pull, cap)
                            if kpre:
                                add(books[("kalshi", "pregame", season)][key], game, simulate(kpre, kpre_fair, [], x, pull, cap, settle, kalshi_fee))
                            if klive:
                                add(books[("kalshi", "in-game", season)][key], game, simulate(klive, klive_fair, goals, x, pull, cap, settle, kalshi_fee))
        used["poly"] += 1
        kept_target += 1
        if seen % 100 == 0:
            print("seen", seen, "kept", used["poly"], flush=True)
    print("coverage", dict(used), flush=True)
    out = {}
    for (venue, phase, season), grid in books.items():
        for key, bucket in grid.items():
            label = f"{venue}|{season}|{phase}|{int(key[0]*100)}c|pull{key[1]}|cap{int(key[2])}"
            out[label] = finish(bucket)
            row = out[label]
            print(
                label,
                "games", row["games"],
                "nights", row["nights"],
                "hold", row["hold"],
                "roi", row["roi"],
                "band", row["roi_band"],
                "clv", row["clv"],
                "clv_band", row["clv_band"],
                flush=True,
            )
    Path("/tmp/mm_results.json").write_text(json.dumps({"coverage": used, "cells": out}, indent=2))
    print("wrote /tmp/mm_results.json", flush=True)


if __name__ == "__main__":
    run()
