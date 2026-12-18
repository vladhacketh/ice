"""Live orders at action time. Paper scoring is not touched.

Resting bid and resting bid 6c are posted 45 seconds after the goal, at
the strategy's bid. Price jump 4c is posted when the jump is detected,
at the signal price, and never above the model's edge. The paper row
that arrives later uses the same id, so the bot sends one order.
"""

import sys
from datetime import datetime, timezone
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if str(_ice_root) not in sys.path:
    sys.path.insert(0, str(_ice_root))
import icepath  # noqa: F401

import bot.gate as gate
import bot.logbook as logbook
import bot.risk as risk
import bot.run as run

# Goals the watcher has already refused. A later goal can still be a bet.
_SKIP = ("not regulation", "no score on the play", "seen before restart")


def _rules():
    import paper_edges
    import paper_wave10

    return paper_edges, paper_wave10


def resting_quote(trades, model, act, edge):
    """The bid we would post at `act`. None when the edge is not there.

    This is the side choice from the paper bid, without the fill window.
    The price is the model minus `edge`, which is our bid.
    """
    import live
    import paper_edges

    if model is None or act is None:
        return None
    trades = sorted(trades or [], key=lambda trade: trade["t"])
    last_home = paper_edges.last_price(trades, act - 1, act - 1 - paper_edges.STALE_SECONDS, "home")
    last_away = paper_edges.last_price(trades, act - 1, act - 1 - paper_edges.STALE_SECONDS, "away")
    best = None
    if last_home is not None:
        limit = float(model) - float(edge)
        gap = float(model) - last_home
        if gap > edge and live.PRICE_FLOOR <= limit <= 1.0 - live.PRICE_FLOOR:
            best = ("home", limit, gap, float(model))
    away_fair = 1.0 - float(model)
    if last_away is not None:
        limit = away_fair - float(edge)
        gap = away_fair - last_away
        if gap > edge and live.PRICE_FLOOR <= limit <= 1.0 - live.PRICE_FLOOR and (best is None or gap > best[2]):
            best = ("away", limit, gap, away_fair)
    if best is None:
        return None
    side, limit, _gap, fair = best
    price = round(limit, 4)
    return {
        "side": side,
        "our_price": price,
        "price": price,
        "fair": round(fair, 4),
        "fill_model": "bid",
    }


def jump_quote(trades, model, stamp, edge):
    """The taker limit at a jump. None when neither side is `edge` under the model.

    The limit is the price we just saw, and it is also capped at fair
    minus `edge`, so the order cannot pay more than the signal.
    """
    import live
    import paper_edges

    if model is None or stamp is None:
        return None
    trades = sorted(trades or [], key=lambda trade: trade["t"])
    home = paper_edges.last_price(trades, stamp, stamp - paper_edges.STALE_SECONDS, "home")
    away = paper_edges.last_price(trades, stamp, stamp - paper_edges.STALE_SECONDS, "away")
    best = None
    home_fair = float(model)
    if home is not None:
        cap = home_fair - float(edge)
        gap = home_fair - home
        if gap > edge and live.PRICE_FLOOR <= home <= 1.0 - live.PRICE_FLOOR:
            limit = min(home, cap)
            if live.PRICE_FLOOR <= limit <= 1.0 - live.PRICE_FLOOR:
                best = ("home", limit, gap, home_fair)
    away_fair = 1.0 - home_fair
    if away is not None:
        cap = away_fair - float(edge)
        gap = away_fair - away
        if gap > edge and live.PRICE_FLOOR <= away <= 1.0 - live.PRICE_FLOOR and (best is None or gap > best[2]):
            limit = min(away, cap)
            if live.PRICE_FLOOR <= limit <= 1.0 - live.PRICE_FLOOR:
                best = ("away", limit, gap, away_fair)
    if best is None:
        return None
    side, limit, _gap, fair = best
    price = round(limit, 4)
    return {
        "side": side,
        "our_price": price,
        "price": price,
        "fair": round(fair, 4),
    }


def _tradable(goal) -> bool:
    if not isinstance(goal, dict):
        return False
    if goal.get("status") in ("retracted", "void"):
        return False
    if (goal.get("period_type") or "REG") not in ("REG", ""):
        return False
    try:
        period = int(goal.get("period") or 0)
    except (TypeError, ValueError):
        return False
    if not 1 <= period <= 3:
        return False
    if goal.get("skip") in _SKIP:
        return False
    if goal.get("home_score") is None or goal.get("away_score") is None:
        return False
    if goal.get("event_id") is None:
        return False
    return True


def _act(goal, delay: int):
    """45 seconds after the goal. The detect time is used when the wall clock is still missing."""
    moment = goal.get("goal_time")
    if moment is None:
        moment = goal.get("detect_time")
    if moment is None:
        return None
    try:
        return int(moment) + int(delay)
    except (TypeError, ValueError):
        return None


def _final(game) -> bool:
    return (game or {}).get("gameState") in ("OFF", "FINAL")


def _info(log, game_id) -> dict:
    games = (log or {}).get("games") or {}
    info = games.get(str(game_id))
    if info is None:
        info = games.get(game_id)
    return info if isinstance(info, dict) else {}


def _names(game) -> tuple:
    away = (game.get("awayTeam") or {}).get("abbrev") or ""
    home = (game.get("homeTeam") or {}).get("abbrev") or ""
    return away, home


def _board(game):
    """Period, elapsed clock, and the score. A scoreboard clock is time remaining."""
    if not isinstance(game, dict):
        return None, None, None, None
    desc = game.get("periodDescriptor") or {}
    period = desc.get("number", game.get("period"))
    kind = desc.get("periodType") or game.get("period_type") or "REG"
    if kind not in ("REG", "", None):
        return None, None, None, None
    clock = game.get("clock")
    text = None
    if isinstance(clock, str):
        text = clock
    elif isinstance(clock, dict):
        if clock.get("inIntermission"):
            return None, None, None, None
        remaining = clock.get("secondsRemaining")
        if remaining is None and isinstance(clock.get("timeRemaining"), str) and ":" in clock["timeRemaining"]:
            minutes, seconds = clock["timeRemaining"].split(":", 1)
            try:
                remaining = int(minutes) * 60 + int(seconds)
            except ValueError:
                remaining = None
        if remaining is not None:
            try:
                elapsed = max(0, 20 * 60 - int(remaining))
            except (TypeError, ValueError):
                elapsed = None
            else:
                text = f"{elapsed // 60}:{elapsed % 60:02d}"
    home = _score(game.get("homeTeam"))
    away = _score(game.get("awayTeam"))
    if home is None:
        home = game.get("home_score")
    if away is None:
        away = game.get("away_score")
    return period, text, home, away


def _score(team):
    if not isinstance(team, dict):
        return None
    value = team.get("score")
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _model(info, period, clock, home, away, situation):
    import paper_edges

    try:
        return paper_edges.fair_at(info.get("strength"), period, clock, home, away, {}, situation)
    except (TypeError, ValueError):
        return None


def _game_map(games) -> dict:
    found = {}
    for game in games or []:
        if isinstance(game, dict) and game.get("id") is not None:
            found[str(game.get("id"))] = game
    return found


def _taken(saved, game_id, strategy, paper_id) -> bool:
    if logbook.finished(saved, paper_id):
        return True
    return risk.already_ordered(saved, game_id, strategy, "")


def _row(strategy, game_id, event_id, quote, goal, game, window_end) -> dict:
    away = (goal or {}).get("away") or ""
    home = (goal or {}).get("home") or ""
    if game and not (away and home):
        board_away, board_home = _names(game)
        away = away or board_away
        home = home or board_home
    info_date = (goal or {}).get("date") or ""
    row = {
        "id": f"{game_id}:{strategy}:{event_id}",
        "strategy": strategy,
        "game_id": game_id,
        "event_id": (goal or {}).get("event_id"),
        "away": away,
        "home": home,
        "date": info_date,
        "side": quote["side"],
        "our_price": quote["our_price"],
        "price": quote["price"],
        "fair": quote.get("fair"),
        "bet": True,
        "market": "",
    }
    if quote.get("fill_model"):
        row["fill_model"] = quote["fill_model"]
    if window_end is not None:
        row["window_end"] = int(window_end)
    return row


def due(log, games, now, trades_for) -> list:
    """Bet rows that are ready now. Does not write a paper row."""
    paper_edges, paper_wave10 = _rules()
    moment = int(now)
    saved = logbook.load()
    by_game = _game_map(games)
    rows = []
    goals_by_game = {}
    for goal in (log or {}).get("goals") or []:
        if not _tradable(goal):
            continue
        goals_by_game.setdefault(str(goal.get("game_id")), []).append(goal)

    seen_games = set(goals_by_game) | set(by_game)
    joined = (log or {}).get("joined") or {}
    for game_id in seen_games:
        if str(game_id) not in joined and game_id not in joined:
            continue
        game = by_game.get(str(game_id))
        if _final(game):
            continue
        if game and game.get("gameType") not in (None, 2):
            continue
        info = _info(log, game_id)
        if info.get("strength") is None:
            continue
        need_rest = False
        for name, _edge in ((paper_edges.REST, paper_edges.EDGE), (paper_wave10.REST, paper_wave10.REST_EDGE)):
            for goal in goals_by_game.get(str(game_id)) or []:
                act = _act(goal, paper_edges.ACT_DELAY)
                if act is None or moment < act or moment >= act + paper_edges.FILL_WINDOW:
                    continue
                paper_id = f"{game_id}:{name}:{paper_edges.event_key(goal)}"
                if not _taken(saved, game_id, name, paper_id):
                    need_rest = True
                    break
        need_jump = not _taken(saved, game_id, paper_wave10.JUMP, "")
        # already_ordered with an empty paper id still checks game and strategy.
        if need_jump and risk.already_ordered(saved, game_id, paper_wave10.JUMP, ""):
            need_jump = False
        state = (game or {}).get("gameState") or ""
        if state not in ("LIVE", "CRIT"):
            need_jump = False
        if not need_rest and not need_jump:
            continue
        try:
            trades = trades_for(game_id) if trades_for else None
        except Exception:
            trades = None
        if not trades:
            continue
        if need_rest:
            for goal in goals_by_game.get(str(game_id)) or []:
                act = _act(goal, paper_edges.ACT_DELAY)
                if act is None or moment < act or moment >= act + paper_edges.FILL_WINDOW:
                    continue
                model = _model(
                    info, goal.get("period"), goal.get("clock") or "",
                    goal.get("home_score"), goal.get("away_score"), goal.get("situation"),
                )
                for name, edge in ((paper_edges.REST, paper_edges.EDGE), (paper_wave10.REST, paper_wave10.REST_EDGE)):
                    event_id = paper_edges.event_key(goal)
                    paper_id = f"{game_id}:{name}:{event_id}"
                    if _taken(saved, game_id, name, paper_id):
                        continue
                    quote = resting_quote(trades, model, act, edge)
                    if quote is None:
                        continue
                    rows.append(_row(name, game_id, event_id, quote, goal, game, act + paper_edges.FILL_WINDOW))
        if need_jump and not risk.already_ordered(saved, game_id, paper_wave10.JUMP, ""):
            rows.extend(_jumps(log, game_id, game, info, trades, moment, saved, paper_edges, paper_wave10))
    return rows


def _jumps(log, game_id, game, info, trades, moment, saved, paper_edges, paper_wave10) -> list:
    period, clock, home, away = _board(game)
    if period is None or not clock or home is None or away is None:
        return []
    model = _model(info, period, clock, home, away, (game or {}).get("situation"))
    if model is None:
        return []
    times = []
    for goal in (log or {}).get("goals") or []:
        if str(goal.get("game_id")) != str(game_id):
            continue
        # The wall clock is still missing until ESPN answers. The detect time
        # is the same fallback _act() uses, so a goal jump is not a live order.
        when = goal.get("goal_time") if goal.get("goal_time") is not None else goal.get("detect_time")
        if when is None:
            continue
        try:
            times.append(int(when))
        except (TypeError, ValueError):
            continue
    joined = paper_edges.unix_of(((log or {}).get("joined") or {}).get(str(game_id)))
    marks = paper_edges.jump_marks(trades, times, None, None, joined)
    found = []
    for mark in marks:
        stamp = int(mark["t"])
        if mark.get("blocked"):
            continue
        if stamp > moment or moment - stamp > paper_edges.SHOCK_MAX_AGE:
            continue
        event_id = f"{stamp}:{float(mark['price']):.4f}"
        paper_id = f"{game_id}:{paper_wave10.JUMP}:{event_id}"
        if _taken(saved, game_id, paper_wave10.JUMP, paper_id):
            continue
        if risk.already_ordered(saved, game_id, paper_wave10.JUMP, ""):
            continue
        quote = jump_quote(trades, model, stamp, paper_wave10.JUMP_EDGE)
        if quote is None:
            continue
        found.append(_row(paper_wave10.JUMP, game_id, event_id, quote, None, game, None))
        break
    return found


def _pull(log, game_id, now):
    """Recent Polymarket prints. None when the tape is missing, so this tick retries."""
    import alert
    import paper_edges

    info = _info(log, game_id)
    if not info.get("condition") or not info.get("token"):
        return None
    start = int(now) - paper_edges.STALE_SECONDS - paper_edges.SHOCK_MAX_AGE - 10
    end = int(now)
    try:
        trades, complete = alert._trades(
            f"https://data-api.polymarket.com/v2/trades?condition={info['condition']}&limit=1000",
            "Polymarket",
            start,
            end,
            lambda row: alert._strip_poly(row, info["token"], info.get("away_token") or ""),
        )
    except Exception:
        return None
    if not complete:
        return None
    return trades


def _cents(gap: float) -> str:
    return f"{gap * 100:+.1f}c"


def _no_quote_reason(model, last_home, last_away, edge) -> str:
    """Why neither resting bid cleared. Gaps are fair minus the last print."""
    if last_home is None and last_away is None:
        return "no quote: no recent trades"
    parts = []
    if model is not None and last_home is not None:
        parts.append(f"home {_cents(float(model) - float(last_home))}")
    if model is not None and last_away is not None:
        parts.append(f"away {_cents((1.0 - float(model)) - float(last_away))}")
    shown = ", ".join(parts) if parts else "no recent trades"
    return f"no quote: gap below threshold ({shown} < {float(edge) * 100:.1f}c)"


def _logged(saved, paper_id) -> bool:
    if logbook.finished(saved, paper_id):
        return True
    return any(entry.get("paper_id") == paper_id for entry in saved.get("entries") or [])


def note_closed_skips(log, games, now, trades_for, config=None) -> list:
    """One skip row when a resting-bid window closed with no qualifying quote.

    Logged after the window, so a later tick inside the window can still
    send the order. At most one row per game, event, and strategy.
    """
    paper_edges, paper_wave10 = _rules()
    active = config if config is not None else run.load_config()
    allowed = set(active.get("allowlist") or [])
    strategies = [
        (name, edge)
        for name, edge in ((paper_edges.REST, paper_edges.EDGE), (paper_wave10.REST, paper_wave10.REST_EDGE))
        if name in allowed
    ]
    if not strategies:
        return []
    moment = int(now)
    saved = logbook.load()
    by_game = _game_map(games)
    joined = (log or {}).get("joined") or {}
    goals_by_game = {}
    for goal in (log or {}).get("goals") or []:
        if not _tradable(goal):
            continue
        goals_by_game.setdefault(str(goal.get("game_id")), []).append(goal)
    written = []
    changed = False
    when = datetime.fromtimestamp(moment, timezone.utc)
    stamp = when.strftime("%Y-%m-%dT%H:%M:%SZ")
    day = when.strftime("%Y-%m-%d")
    for game_id, goals in goals_by_game.items():
        if str(game_id) not in joined and game_id not in joined:
            continue
        game = by_game.get(str(game_id))
        if game and game.get("gameType") not in (None, 2):
            continue
        info = _info(log, game_id)
        if info.get("strength") is None:
            continue
        trades = None
        pulled = False
        for goal in goals:
            act = _act(goal, paper_edges.ACT_DELAY)
            if act is None or moment < act + paper_edges.FILL_WINDOW:
                continue
            model = _model(
                info, goal.get("period"), goal.get("clock") or "",
                goal.get("home_score"), goal.get("away_score"), goal.get("situation"),
            )
            pending = []
            for name, edge in strategies:
                event_id = paper_edges.event_key(goal)
                paper_id = f"{game_id}:{name}:{event_id}"
                if _taken(saved, game_id, name, paper_id) or _logged(saved, paper_id):
                    continue
                pending.append((name, edge, event_id, paper_id))
            if not pending:
                continue
            if not pulled:
                try:
                    trades = trades_for(game_id) if trades_for else None
                except Exception:
                    trades = None
                pulled = True
            if trades is None:
                continue
            last_home = paper_edges.last_price(
                trades, act - 1, act - 1 - paper_edges.STALE_SECONDS, "home",
            )
            last_away = paper_edges.last_price(
                trades, act - 1, act - 1 - paper_edges.STALE_SECONDS, "away",
            )
            away, home = _names(game) if game else ("", "")
            away = (goal or {}).get("away") or away
            home = (goal or {}).get("home") or home
            for name, edge, event_id, paper_id in pending:
                quote = resting_quote(trades, model, act, edge)
                if quote is not None:
                    continue
                entry = {
                    "at": stamp,
                    "day": day,
                    "paper_id": paper_id,
                    "paper_key": paper_id,
                    "strategy": name,
                    "game": f"{away}@{home}" if away or home else "",
                    "game_id": goal.get("game_id"),
                    "event_id": goal.get("event_id"),
                    "market": "",
                    "kind": "skip",
                    "status": "skipped",
                    "reason": _no_quote_reason(model, last_home, last_away, edge),
                    "fair_price": None if model is None else round(float(model), 4),
                    "last_home_price": None if last_home is None else round(float(last_home), 4),
                    "last_away_price": None if last_away is None else round(float(last_away), 4),
                }
                logbook.add(saved, entry)
                logbook.mark(saved, paper_id)
                written.append(entry)
                changed = True
    if changed:
        logbook.save(saved)
    return written


def emit(log, games, now, config=None, venue=None, trades_for=None) -> list:
    """Hand due rows to the bot. A failure on one row does not stop the next.

    Nothing is written unless live mode is on. A dry-run stays on the
    paper path, so turning the bot on later can still send that bet.
    """
    active = config if config is not None else run.load_config()
    if not gate.live_on(active):
        return []
    if isinstance(now, datetime):
        moment = now.timestamp()
    else:
        moment = float(now)
    source = trades_for if trades_for is not None else (lambda game_id: _pull(log, game_id, moment))
    try:
        rows = due(log, games, moment, source)
    except Exception as failure:
        print(f"live entry failed: {failure.__class__.__name__}", flush=True)
        return []
    sent = []
    when = datetime.fromtimestamp(moment, timezone.utc)
    for row in rows:
        try:
            entry = run.handle(log, row, config=config, now=when, venue=venue)
        except Exception as failure:
            print(f"live entry failed: {failure.__class__.__name__}", flush=True)
            entry = run.note_failure(row, failure, when)
        if entry is not None:
            sent.append(entry)
    try:
        note_closed_skips(log, games, moment, source, config=active)
    except Exception as failure:
        print(f"live skip log failed: {failure.__class__.__name__}", flush=True)
    return sent
