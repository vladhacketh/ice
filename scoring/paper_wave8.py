"""Two paper rows from the wave 8 study. No real orders.

Frozen on 5 December 2026, before that night's first game. These rows
do not change the goal alert, the resting bid, the price jump, the
period winner, the period total, the Kalshi moneyline, the puck line,
or the puck-line fade.

The numbers are the ones written in studies/wave8.md. Period 1 total
at the start uses the ESPN period-start clock, score 0-0, 20 minutes
left. Third-period winner after a goal opens at that goal's wall
clock. A print on the goal's own second is not the fill, so the bid
is read from one second later. A moment that does not fill does not
block a later moment. One bet per game per row.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import evaluate
import paper_edges
import paper_periods
import strategies

EDGE = 0.08
STAKE = 50.0
FILL_WINDOW = 60
STALE_SECONDS = 180
PERIOD_GAP = 60
MIN_LEFT = 1.0
# A print on the goal's own second is not a fill. The period-start bid
# uses the start clock itself.
WINNER_OFFSET = 1
# The 4 Dec slate was already final when these rows were first scored.
# Live tally starts with the 5 Dec slate.
LIVE_FROM = "2026-12-05"
P1_TOTAL = "Period 1 total at the start"
P3_WINNER = "Third-period winner after a goal"
NAMES = (P1_TOTAL, P3_WINNER)
SEED = {P1_TOTAL: 8710, P3_WINNER: 8705}

WAVE_RULES = (
    "Paper only. Period 1 total at the start, and third-period winner "
    "after a goal. Frozen on 5 December 2026. The rules are in the README. "
    "Bid the model minus 8 cents for 60 seconds, only when the last trade "
    "in the previous 3 minutes is more than 8 cents under the model. "
    "Fill on later trades at or below the bid once $50 prints there. "
    "The recorded price is our bid. 2026-12-14: fills at our bid, owner-approved. "
    "One bet per game. A moment that does not fill does not block a later moment. "
    "The goal alert's own rows are separate."
)


def iso(stamp):
    return paper_edges.iso(stamp)


def offer(prints, sides, act, horn):
    """The fill wave 8 would take, or why this moment is not a fill.

    `sides` already has token, bid, fair, rank, side, label, and ticker.
    The earlier fill wins. The wider gap breaks a tie.
    """
    window = _window(act, horn)
    if window is None:
        return {"filled": False, "reason": "no horn"}
    if window <= 0:
        return {"filled": False, "reason": "late"}
    posted = []
    saw_quote = False
    locked = 0
    for side in sides or []:
        fair = side.get("fair")
        if fair is None or fair <= 0.0 or fair >= 1.0:
            locked += 1
            continue
        last = paper_edges.last_price(prints, act - 1, act - 1 - STALE_SECONDS, side["token"])
        if last is None:
            continue
        saw_quote = True
        # More than 8 cents, on the cent grid the book prints.
        gap = round(float(fair) - float(last), 4)
        if gap <= EDGE:
            continue
        posted.append((gap, side))
    if not posted:
        if not sides:
            return {"filled": False, "reason": "outside 5 to 95 cents"}
        if locked == len(sides):
            return {"filled": False, "reason": "already decided"}
        if not saw_quote:
            return {"filled": False, "reason": "no quote in the previous 3 minutes"}
        return {"filled": False, "reason": "not 8 cents under"}
    best = None
    for gap, side in posted:
        filled = paper_edges.vwap_through(prints, side["token"], act, window, side["bid"], STAKE)
        if filled is None:
            continue
        rank = (filled["t"], -gap, side["rank"])
        if best is None or rank < best[0]:
            best = (rank, gap, side, filled)
    shown_gap, shown = max(posted, key=lambda item: item[0])
    if best is None:
        return {
            "filled": False,
            "reason": "less than $50 traded at our price",
            "our_price": round(shown["bid"], 4),
            "fair": round(shown["fair"], 4),
            "gap": round(shown_gap, 4),
            "side": shown["side"],
            "label": shown["label"],
            "ticker": shown["ticker"],
        }
    _rank, gap, side, filled = best
    price = filled["price"]
    if not paper_periods._in_band(price):
        return {
            "filled": False,
            "reason": "outside 5 to 95 cents",
            "our_price": round(side["bid"], 4),
            "fair": round(side["fair"], 4),
            "gap": round(gap, 4),
            "side": side["side"],
            "label": side["label"],
            "ticker": side["ticker"],
        }
    return {
        "filled": True,
        "reason": None,
        "our_price": round(side["bid"], 4),
        "price": round(price, 4),
        "fair": round(side["fair"], 4),
        "gap": round(gap, 4),
        "side": side["side"],
        "label": side["label"],
        "ticker": side["ticker"],
        "fill_at": filled["t"],
        "fill_model": "bid",
    }


def _window(act, horn):
    """Seconds the bid stays up. None when we have no clock to open it.

    A missing horn means the caller already knows the period cannot end
    inside the 60 seconds, so the bid stays up for the full minute.
    """
    if act is None:
        return None
    if horn is None:
        return FILL_WINDOW
    gap = horn - act
    if gap <= 0:
        return 0
    return min(FILL_WINDOW, gap)


def _blank(reason, **extra):
    return {"filled": False, "reason": reason, **extra}


def _row(strategy, game, moment, act, outcome, bet, fee_type, multiplier, period):
    filled = bool(outcome.get("filled"))
    price = outcome.get("price")
    fee = 0.0
    if filled and price is not None:
        fee = round(paper_periods.maker_fee(price, fee_type, multiplier), 4)
    row = {
        "id": f"{game['id']}:{strategy}:{moment}",
        "strategy": strategy,
        "game_id": game["id"],
        "away": game["awayTeam"]["abbrev"],
        "home": game["homeTeam"]["abbrev"],
        "date": game.get("gameDate"),
        "event_at": iso(act),
        "action_at": iso(act),
        "fill_at": iso(outcome.get("fill_at")),
        "side": outcome.get("side"),
        "label": outcome.get("label"),
        "period": period,
        "ticker": outcome.get("ticker"),
        "our_price": outcome.get("our_price"),
        "price": price,
        "fair": outcome.get("fair"),
        "gap": outcome.get("gap"),
        "filled": filled,
        "reason": outcome.get("reason"),
        "bet": bool(bet and filled),
        "fee": fee,
        "stake": STAKE,
        "status": "open" if bet and filled else "no-fill",
        "won": None,
        "profit": None,
        "venue": "kalshi",
        "moment": moment,
        "replay": bool(outcome.get("replay")),
    }
    if filled:
        row["fill_model"] = "bid"
    return row


def _have(log, game_id, strategy, replay: bool = False) -> bool:
    for row in log.get("edges") or []:
        if str(row.get("game_id")) != str(game_id) or row.get("strategy") != strategy or not row.get("bet"):
            continue
        if bool(row.get("replay")) != replay:
            continue
        return True
    return False


def _replay(game, outcome, log=None) -> bool:
    """A row scored after the game was already over is not a live result.

    A game we booked and never joined is the same kind of replay. Its
    rows stay out of the live tally.
    """
    if log is not None and str((game or {}).get("id")) in {
        str(item) for item in (log.get("_wave8_force_replay") or [])
    }:
        return True
    date = (game or {}).get("gameDate") or ""
    if date and date < LIVE_FROM:
        return True
    return bool(outcome.get("_final"))


def missed_final(log, game) -> bool:
    """Booked on the slate, never joined, and already over."""
    import alert

    key = str(game.get("id"))
    if key in (log.get("joined") or {}):
        return False
    if key not in (log.get("games") or {}) and game.get("id") not in (log.get("games") or {}):
        return False
    return (game.get("gameState") or "") in alert.FINAL_STATES


def stamp_replays(log: dict) -> None:
    """Mark the finished 4 Dec slate so it stays out of the live tally."""
    for row in log.get("edges") or []:
        if row.get("strategy") not in NAMES:
            continue
        date = row.get("date") or ""
        if date and date < LIVE_FROM:
            row["replay"] = True


def _seen(log, game_id) -> dict:
    box = log.setdefault("wave8_seen", {})
    key = str(game_id)
    found = box.get(key)
    if not isinstance(found, dict):
        found = {"start": False, "goals": []}
        box[key] = found
    found.setdefault("goals", [])
    return found


def _write(log, game, strategy, moment, act, outcome, period, seen_key, honest_at=None, honest=None) -> bool:
    import stopped
    if not stopped.opens(strategy):
        seen = _seen(log, game["id"])
        if seen_key == "start":
            seen["start"] = True
        else:
            seen["goals"].append(str(seen_key))
        return True
    fee_type, multiplier = "quadratic", 1.0
    if outcome.get("filled"):
        if outcome.get("ticker"):
            series = str(outcome["ticker"]).split("-")[0]
        elif strategy == P1_TOTAL:
            series = "KXNHL1PTOTAL"
        else:
            series = "KXNHL3P"
        fees = log.setdefault("wave8_fees", {})
        if series not in fees:
            try:
                fees[series] = list(paper_periods._series_fee(series))
            except RuntimeError:
                if not outcome.get("_final"):
                    return False
                fees[series] = ["quadratic", 1.0]
        fee_type, multiplier = fees[series]
    replay = _replay(game, outcome, log)
    outcome["replay"] = replay
    bet = not _have(log, game["id"], strategy, replay)
    row = _row(strategy, game, moment, act, outcome, bet, fee_type, multiplier, period)
    if strategy in (P1_TOTAL, P3_WINNER):
        import paper_honest
        scored = honest if honest is not None else {"filled": False, "reason": outcome.get("reason")}
        paper_honest.attach(row, honest_at, scored)
    log["edges"].append(row)
    seen = _seen(log, game["id"])
    if seen_key == "start":
        seen["start"] = True
    else:
        seen["goals"].append(str(seen_key))
    return True


def _opening(log, game_id):
    info = (log.get("games") or {}).get(str(game_id)) or {}
    if not info:
        info = (log.get("games") or {}).get(game_id) or {}
    value = info.get("opening")
    if value is None:
        return None
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None
    if not 0.0 < price < 1.0:
        return None
    return price


def _info(log, game_id) -> dict:
    games = log.get("games") or {}
    return games.get(str(game_id)) or games.get(game_id) or {}


def _plays(game_id, espn_id, tapes):
    import fetch

    if game_id in tapes:
        return tapes[game_id]
    if not espn_id:
        tapes[game_id] = None
        return None
    summary = fetch.fetch_json(
        "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/summary?event=" + str(espn_id),
        "ESPN",
    )
    tapes[game_id] = summary.get("plays") or []
    return tapes[game_id]


def period_marks(plays) -> tuple:
    starts = {}
    ends = {}
    for play in plays or []:
        kind = (play.get("type") or {}).get("text")
        period = (play.get("period") or {}).get("number") or 0
        stamp = paper_edges.unix_of(play.get("wallclock"))
        if stamp is None or period not in (1, 2, 3):
            continue
        if kind == "Period Start" and period not in starts:
            starts[period] = int(stamp)
        if kind == "Period End":
            ends[period] = int(stamp)
    return starts, ends


def _third_goals(log, game_id) -> list:
    import alert

    rows = []
    for goal in log.get("goals") or []:
        if str(goal.get("game_id")) != str(game_id):
            continue
        if goal.get("skip") == alert.RESTART_SKIP or goal.get("period") != 3:
            continue
        if not alert.regulation(goal) and not alert.withheld(goal):
            continue
        rows.append(goal)
    rows.sort(key=lambda goal: (
        goal.get("goal_time") or goal.get("detect_time") or 0,
        str(goal.get("event_id")),
    ))
    return rows


def _cancelled(goal, others, pbp=None) -> bool:
    moment = goal.get("goal_time")
    if moment is None:
        return False
    moment = int(moment)
    for other in others:
        if str(other.get("event_id")) == str(goal.get("event_id")):
            continue
        if other.get("status") in ("retracted", "void"):
            continue
        other_moment = other.get("goal_time")
        if other_moment is None:
            continue
        gap = int(other_moment) - moment
        if gap <= paper_edges.TWIN_SECONDS:
            continue
        if 0 < gap <= PERIOD_GAP:
            if pbp is not None and not paper_edges._feed_goal(pbp, other.get("event_id")):
                continue
            return True
    return False


def _cancel_ready(now, moment, horn, final, cancelled) -> bool:
    if cancelled:
        return True
    if final or (horn is not None and now >= horn):
        return True
    if moment is None:
        return final
    return now >= int(moment) + PERIOD_GAP


def _window_ready(now, act, horn, minutes_left, final) -> bool:
    if act is None:
        return False
    if horn is not None:
        return final or now >= min(act + FILL_WINDOW, horn)
    if minutes_left is not None and minutes_left >= 2.0 and now >= act + FILL_WINDOW:
        return True
    return final


def _markets(log, game) -> dict:
    key = str(game["id"])
    books = log.setdefault("wave8_markets", {})
    table = books.get(key)
    if table and table.get("complete"):
        return table
    try:
        table = paper_periods.lookup_markets(
            game.get("gameDate") or "",
            game["awayTeam"]["abbrev"],
            game["homeTeam"]["abbrev"],
        )
    except RuntimeError:
        return table or {"winner": {}, "total": {}, "complete": False}
    if table.get("complete"):
        books[key] = table
    return table


def _load(sides, act, horn):
    end = act + FILL_WINDOW
    if horn is not None:
        end = min(end, horn)
    start = act - STALE_SECONDS
    prints = []
    seen = set()
    ready = True
    for side in sides:
        ticker = side["ticker"]
        if ticker in seen:
            continue
        seen.add(ticker)
        loaded = paper_periods.fetch_trades(ticker, start, end)
        if loaded is None:
            return None, False
        trades, complete = loaded
        ready = ready and complete
        prints.extend(paper_periods.prints_for(trades, ticker))
    prints.sort(key=lambda trade: trade["t"])
    return prints, ready


def _honest_offer(probe, sides, detected, horn):
    """Same bid, opened when we actually saw the event. The detection second does not fill."""
    import paper_honest

    if detected is None:
        return None
    loaded, complete = _load(probe, int(detected), horn)
    if loaded is None or not complete:
        return {"filled": False, "reason": "trade list incomplete"}
    return offer(paper_honest.fills_after(loaded, detected), sides, int(detected), horn)


def _finish_start(log, game, now, final, plays, opening) -> None:
    seen = _seen(log, game["id"])
    if seen.get("start"):
        return
    starts, ends = period_marks(plays)
    act = starts.get(1)
    horn = ends.get(1)
    if act is None:
        if final:
            _write(log, game, P1_TOTAL, "start", None, _blank("no period start", _final=final), 1, "start")
        return
    if seen.get("start_seen") is None:
        seen["start_seen"] = int(now)
    detected = seen.get("start_seen")
    import paper_honest
    if not final and not paper_honest.ready(now, detected, horn):
        return
    if not _window_ready(now, act, horn, 20.0, final):
        return
    if opening is None:
        if final:
            _write(log, game, P1_TOTAL, "start", act, _blank("no opening price", _final=final), 1, "start", honest_at=detected)
        return
    if horn is None and final:
        _write(log, game, P1_TOTAL, "start", act, _blank("no horn", _final=final), 1, "start", honest_at=detected)
        return
    table = _markets(log, game)
    ticker = (table.get("total") or {}).get("1")
    if not ticker:
        if final or table.get("complete"):
            _write(log, game, P1_TOTAL, "start", act, _blank("no market", _final=final), 1, "start", honest_at=detected)
        return
    home, away = paper_periods.split_rates(opening)
    state = paper_periods.period_state(home, away, 1, 0, 0, 0)
    sides = paper_periods.total_sides(state[3], ticker)
    probe = sides or [{"ticker": ticker}]
    loaded, complete = _load(probe, act, horn)
    if loaded is None or not complete:
        if final:
            _write(log, game, P1_TOTAL, "start", act, _blank("trade list incomplete", _final=final), 1, "start", honest_at=detected)
        return
    outcome = offer(loaded, sides, act, horn)
    outcome["_final"] = final
    honest = _honest_offer(probe, sides, detected, horn)
    _write(log, game, P1_TOTAL, "start", act, outcome, 1, "start", honest_at=detected, honest=honest)


def _finish_goal(log, game, goal, others, now, final, pbp, opening, horn) -> bool:
    """Write this goal or leave it for the next pass. False means stop the later goals."""
    import live

    event = str(goal.get("event_id"))
    seen = _seen(log, game["id"])
    if event in seen["goals"]:
        return True
    import alert
    # Not on the live sheet. Waiting here returned False and stopped
    # every later goal. Third-period winner is stopped, so handled
    # means the event id is remembered and no row is written.
    if alert.withheld(goal):
        return _write(log, game, P3_WINNER, event, None, _blank("goal retracted"), 3, event)
    moment = goal.get("goal_time")
    cancelled = _cancelled(goal, others, pbp)
    if moment is None:
        if final:
            return _write(log, game, P3_WINNER, event, None, _blank("no wall clock", _final=final), 3, event)
        return False
    moment = int(moment)
    if not _cancel_ready(now, moment, horn, final, cancelled):
        return False
    act = moment + WINNER_OFFSET
    detect = goal.get("detect_time")
    if cancelled:
        return _write(log, game, P3_WINNER, event, act, _blank("another goal within 60 seconds"), 3, event, honest_at=detect)
    elapsed = live.elapsed_seconds(goal.get("clock") or "")
    if elapsed is None:
        if final:
            return _write(log, game, P3_WINNER, event, act, _blank("no clock", _final=final), 3, event, honest_at=detect)
        return False
    left = 20.0 - elapsed / 60.0
    if left < MIN_LEFT:
        return _write(log, game, P3_WINNER, event, act, _blank("under 1 minute left"), 3, event, honest_at=detect)
    if not _window_ready(now, act, horn, left, final):
        return False
    import paper_honest
    if detect is not None and not final and not paper_honest.ready(now, detect, horn):
        return False
    if opening is None:
        if final:
            return _write(log, game, P3_WINNER, event, act, _blank("no opening price", _final=final), 3, event, honest_at=detect)
        return False
    if horn is None and final:
        return _write(log, game, P3_WINNER, event, act, _blank("no horn", _final=final), 3, event, honest_at=detect)
    scored = paper_periods.period_score(pbp, goal.get("event_id")) if pbp is not None else None
    if scored is None:
        if final:
            return _write(log, game, P3_WINNER, event, act, _blank("goal not on the play-by-play", _final=final), 3, event, honest_at=detect)
        return False
    period, home_goals, away_goals = scored
    if period != 3:
        return _write(log, game, P3_WINNER, event, act, _blank("not a third-period goal"), 3, event, honest_at=detect)
    table = _markets(log, game)
    tickers = (table.get("winner") or {}).get("3") or {}
    if not tickers:
        if final or table.get("complete"):
            return _write(log, game, P3_WINNER, event, act, _blank("no market", _final=final), 3, event, honest_at=detect)
        return False
    home_rate, away_rate = paper_periods.split_rates(opening)
    state = paper_periods.period_state(home_rate, away_rate, 3, elapsed, home_goals, away_goals)
    sides = paper_periods.winner_sides(state, tickers)
    probe = sides or [{"ticker": ticker} for ticker in tickers.values() if ticker]
    loaded, complete = _load(probe, act, horn)
    if loaded is None or not complete:
        if final:
            return _write(log, game, P3_WINNER, event, act, _blank("trade list incomplete", _final=final), 3, event, honest_at=detect)
        return False
    outcome = offer(loaded, sides, act, horn)
    outcome["_final"] = final
    honest = _honest_offer(probe, sides, detect, horn)
    wrote = _write(log, game, P3_WINNER, event, act, outcome, 3, event, honest_at=detect, honest=honest)
    return wrote


def _tape_goals(game, pbp, plays) -> list:
    """Regulation goals off the final tape. Not written onto the live goal list."""
    import alert

    rows = []
    for goal in alert.nhl_goals(pbp):
        if not alert.regulation(goal):
            continue
        home = goal.get("home_score")
        away = goal.get("away_score")
        if home is None or away is None:
            continue
        wall = alert.match_wallclock(plays or [], int(goal["period"]), goal.get("clock") or "", int(home), int(away))
        rows.append({
            "game_id": game["id"],
            "event_id": goal.get("event_id"),
            "period": goal.get("period"),
            "period_type": goal.get("period_type") or "",
            "clock": goal.get("clock") or "",
            "goal_time": int(wall) if wall is not None else None,
            "home_score": int(home),
            "away_score": int(away),
        })
    rows.sort(key=lambda item: (item.get("goal_time") is None, item.get("goal_time") or 0, str(item.get("event_id"))))
    return rows


def _one(log, game, now, tapes, pbps) -> None:
    import alert
    import nhl

    key = str(game["id"])
    final = (game.get("gameState") or "") in alert.FINAL_STATES
    opening = _opening(log, key)
    info = _info(log, key)
    try:
        plays = _plays(key, info.get("espn_id"), tapes)
    except RuntimeError:
        plays = None
    if plays is None and not final:
        return
    _finish_start(log, game, now, final, plays, opening)

    goals = _third_goals(log, key)
    forced = str(game["id"]) in {str(item) for item in (log.get("_wave8_force_replay") or [])}
    if forced and not goals and final:
        if key not in pbps:
            try:
                pbps[key] = nhl.fetch_play_by_play(game["id"])
            except RuntimeError:
                pbps[key] = None
        goals = [row for row in _tape_goals(game, pbps.get(key), plays) if row.get("period") == 3]
    if not goals:
        seen = _seen(log, game["id"])
        if final and "none" not in seen["goals"]:
            _write(log, game, P3_WINNER, "none", None, _blank("no third-period goal"), 3, "none")
        return
    horn = None
    if plays is not None:
        _starts, ends = period_marks(plays)
        horn = ends.get(3)
    if key not in pbps:
        try:
            pbps[key] = nhl.fetch_play_by_play(game["id"])
        except RuntimeError:
            pbps[key] = None
    for goal in goals:
        if not _finish_goal(log, game, goal, goals, now, final, pbps.get(key), opening, horn):
            break


def advance(log: dict, games: list, now: float) -> None:
    """One pass. Writes the two wave 8 rows onto edges. Does not touch the others."""
    import alert

    log.setdefault("edges", [])
    log["wave8_rules"] = WAVE_RULES
    log.pop("wave8_error", None)
    stamp_replays(log)
    try:
        joined = log.get("joined") or {}
        tapes = {}
        pbps = {}
        force = []
        chosen = []
        for game in games or []:
            key = str(game.get("id"))
            if game.get("gameType") not in (None, 2):
                continue
            if key in joined:
                chosen.append(game)
                continue
            if not missed_final(log, game):
                continue
            force.append(key)
            booked = _info(log, key)
            if not game.get("gameDate") and booked.get("date"):
                game["gameDate"] = booked["date"]
            chosen.append(game)
        log["_wave8_force_replay"] = force
        for game in chosen:
            key = str(game.get("id"))
            try:
                _one(log, game, now, tapes, pbps)
            except Exception as error:
                log["wave8_error"] = f"{key}: {error}"[:300]
    finally:
        log.pop("_wave8_force_replay", None)
        tally(log)


def settle(log: dict, games: list) -> int:
    """Grade a filled bet from that period's goals. No-fills stay no-fills."""
    import alert
    import nhl

    by_id = {}
    for game in games or []:
        by_id[game.get("id")] = game
        by_id[str(game.get("id"))] = game
    graded = 0
    books = {}
    for row in log.get("edges") or []:
        if row.get("replay"):
            continue
        if row.get("strategy") not in NAMES or row.get("status") != "open" or not row.get("bet"):
            continue
        game = by_id.get(row.get("game_id"))
        if not game or (game.get("gameState") or "") not in alert.FINAL_STATES:
            continue
        if not row.get("filled") or row.get("price") is None:
            continue
        game_id = game["id"]
        if game_id not in books:
            try:
                books[game_id] = paper_periods.final_counts(
                    nhl.fetch_play_by_play(game_id),
                    game["homeTeam"]["id"],
                    game["awayTeam"]["id"],
                )
            except RuntimeError:
                continue
        period = row.get("period")
        if period not in books[game_id]:
            continue
        home_goals, away_goals = books[game_id][period]
        won = paper_periods._won(row, home_goals, away_goals)
        if won is None:
            continue
        row["won"] = bool(won)
        row["period_home"] = home_goals
        row["period_away"] = away_goals
        row["profit"] = round(evaluate._bet_profit(row["price"], won) - float(row.get("fee") or 0.0), 4)
        row["status"] = "settled"
        graded += 1
    tally(log)
    return graded


def tally(log: dict) -> None:
    stamp_replays(log)
    summary = {}
    for name in NAMES:
        rows = [
            row for row in (log.get("edges") or [])
            if row.get("strategy") == name and not row.get("replay")
        ]
        bets = [row for row in rows if row.get("bet")]
        profits = [
            row["profit"] for row in bets
            if row.get("status") == "settled" and row.get("profit") is not None
        ]
        money = strategies._money(profits, None, SEED[name])
        summary[name] = {
            "decisions": len(rows),
            "bets": len(bets),
            "fills": sum(1 for row in rows if row.get("filled")),
            "no_fills": sum(1 for row in rows if not row.get("filled")),
            "open": sum(1 for row in bets if row.get("status") == "open"),
            "settled": len(profits),
            "roi": money["roi"],
            "roi_low": money["roi_low"],
            "roi_high": money["roi_high"],
        }
    log["wave8_summary"] = summary


def report(log: dict) -> None:
    summary = log.get("wave8_summary") or {}
    for name in NAMES:
        row = summary.get(name) or {}
        roi = row.get("roi")
        roi_text = "not graded yet" if roi is None else f"roi {roi * 100:+.1f}%"
        print(
            f"{name}: {row.get('bets') or 0} bets, {row.get('no_fills') or 0} no-fills, {roi_text}",
            flush=True,
        )
    if log.get("wave8_error"):
        print(f"Wave 8 strategies hit an error: {log['wave8_error']}", flush=True)


def self_check() -> None:
    """Lock the wave 8 cutoffs and show the older frozen cutoffs did not move."""
    import alert

    if alert.ALERT_DELAY != 30 or alert.FILL_WAIT != 30 or alert.STAKE != 50:
        raise RuntimeError("The goal alert rules moved.")
    if paper_edges.EDGE != 0.08 or paper_edges.FILL_WINDOW != 60 or paper_edges.STAKE != 50:
        raise RuntimeError("The resting-bid cutoffs moved.")
    if paper_periods.BID_GAP != 0.08 or paper_periods.REST_SECONDS != 60 or paper_periods.STAKE != 50:
        raise RuntimeError("The period-strategy cutoffs moved.")
    if paper_periods.MIN_LEFT != 1 or paper_periods.GOAL_GAP != 60:
        raise RuntimeError("The period-strategy clock gates moved.")
    if EDGE != 0.08 or STAKE != 50 or FILL_WINDOW != 60 or STALE_SECONDS != 180:
        raise RuntimeError("The wave 8 cutoffs moved.")
    if PERIOD_GAP != 60 or MIN_LEFT != 1 or WINNER_OFFSET != 1:
        raise RuntimeError("The wave 8 clock gates moved.")
    if SEED[P1_TOTAL] != 8710 or SEED[P3_WINNER] != 8705:
        raise RuntimeError("The wave 8 seeds moved.")
    if LIVE_FROM != "2026-12-05":
        raise RuntimeError("The live slate date moved.")
    if paper_periods.maker_fee(0.40, "quadratic", 1.0) != 0.0:
        raise RuntimeError("A taker-only series charged the resting bid.")
    if paper_periods.maker_fee(0.40, "quadratic_with_maker_fees", 1.0) <= 0:
        raise RuntimeError("A series that charges makers did not charge the resting bid.")
    home, away = paper_periods.split_rates(0.55)
    state = paper_periods.period_state(home, away, 1, 0, 0, 0)
    if abs(sum(state[:3]) - 1.0) > 1e-6 or not 0.0 < state[3] < 1.0:
        raise RuntimeError("The period-1 total at 0-0 is not a probability.")
