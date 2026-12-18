"""ESPN relay retry, detect_time fallback, and no-quote skip rows."""

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if str(_ice_root) not in sys.path:
    sys.path.insert(0, str(_ice_root))
import icepath  # noqa: F401

import alert
import bot.early as early
import bot.logbook as logbook
import paper_edges
import paper_lines
import paper_wave10


ESPN_URL = "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard?dates=20261216"
DETECT = 1_800_000_000
GOAL = DETECT - 8


class _RelayResponse:
    def __init__(self, payload):
        self._payload = payload

    def read(self):
        return json.dumps(self._payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_espn_403_retries_through_relay(monkeypatch):
    """A direct HTTP 403 retries <relay>/espn/... with the relay token."""
    calls = []

    def blocked(url, source="ESPN", timeout=60, attempts=5):
        raise RuntimeError(f"ESPN returned HTTP 403 for {url}")

    def urlopen(request, timeout=None):
        calls.append({
            "url": request.full_url,
            "token": request.get_header("X-ice-relay") or request.headers.get("x-ice-relay"),
            "accept": request.get_header("Accept"),
            "timeout": timeout,
        })
        return _RelayResponse({"events": [{"id": "401"}]})

    monkeypatch.setattr(alert.fetch, "fetch_json", blocked)
    monkeypatch.setattr(alert.urllib.request, "urlopen", urlopen)
    monkeypatch.setenv("POLYMARKET_RELAY_URL", "https://relay.example")
    monkeypatch.setenv("POLYMARKET_RELAY_TOKEN", "relay-token")

    payload = alert._espn_get(ESPN_URL)
    assert payload == {"events": [{"id": "401"}]}
    assert len(calls) == 1
    assert calls[0]["url"] == (
        "https://relay.example/espn/apis/site/v2/sports/hockey/nhl/scoreboard?dates=20261216"
    )
    assert calls[0]["token"] == "relay-token"
    assert calls[0]["timeout"] == alert.ESPN_TIMEOUT


def test_espn_relay_url_skips_direct_fetch(monkeypatch):
    """An explicit ESPN_RELAY_URL goes through the relay first."""
    direct = []

    def blocked(url, source="ESPN", timeout=60, attempts=5):
        direct.append(url)
        raise RuntimeError(f"ESPN returned HTTP 403 for {url}")

    def urlopen(request, timeout=None):
        return _RelayResponse({"ok": True})

    monkeypatch.setattr(alert.fetch, "fetch_json", blocked)
    monkeypatch.setattr(alert.urllib.request, "urlopen", urlopen)
    monkeypatch.setenv("ESPN_RELAY_URL", "https://espn-relay.example")
    monkeypatch.setenv("POLYMARKET_RELAY_TOKEN", "relay-token")

    assert alert._espn_get(ESPN_URL) == {"ok": True}
    assert direct == []


def test_espn_403_without_relay_still_raises(monkeypatch):
    def blocked(url, source="ESPN", timeout=60, attempts=5):
        raise RuntimeError(f"ESPN returned HTTP 403 for {url}")

    monkeypatch.setattr(alert.fetch, "fetch_json", blocked)
    try:
        alert._espn_get(ESPN_URL)
    except RuntimeError as error:
        assert "HTTP 403" in str(error)
    else:
        raise AssertionError("a 403 with no relay was swallowed")


def _goal(**extra):
    goal = {
        "game_id": 2026020560,
        "event_id": 77,
        "goal_time": None,
        "detect_time": DETECT,
        "period": 1,
        "period_type": "REG",
        "clock": "5:00",
        "home_score": 1,
        "away_score": 0,
        "situation": "1551",
        "away": "CHI",
        "home": "OTT",
    }
    goal.update(extra)
    return goal


def test_detect_time_fallback_only_after_espn_error():
    log = {"espn_error": "ESPN returned HTTP 403"}
    goal = _goal()
    assert alert.effective_goal_time(goal, log, DETECT + 10) == (None, None)
    assert alert.effective_goal_time(goal, {}, DETECT + 60) == (None, None)
    moment, source = alert.effective_goal_time(goal, log, DETECT + 45)
    assert (moment, source) == (DETECT, "detect_time")
    kept = _goal(goal_time=GOAL)
    assert alert.effective_goal_time(kept, log, DETECT + 60) == (GOAL, "goal_time")
    view = alert.clocked_goal(goal, log, DETECT + 45)
    assert goal.get("goal_time") is None
    assert view["goal_time"] == DETECT
    assert view["clock_source"] == "detect_time"


def test_paper_scorers_fall_back_to_detect_time():
    log = {"espn_error": "ESPN returned HTTP 403"}
    goal = _goal()
    view = alert.clocked_goal(goal, log, DETECT + 120)
    model = paper_edges.fair_at(0.0, 1, "5:00", 1, 0, {}, "1551")
    trades = [{"t": DETECT + 45, "p": round(model - 0.20, 4), "s": 200, "side": "BUY", "token": "home"}]

    waiting_rows, waiting = paper_edges.records_for({
        "game_id": 2026020560,
        "trades": trades,
        "goals": [goal],
        "goal_times": [],
        "strength": 0.0,
    }, DETECT + 200)
    assert waiting and waiting_rows == []

    rows, still = paper_edges.records_for({
        "game_id": 2026020560,
        "trades": trades,
        "goals": [view],
        "goal_times": [DETECT],
        "strength": 0.0,
    }, DETECT + 200)
    assert rows
    paper_edges_row = next(row for row in rows if row["strategy"] == "resting bid")
    alert.stamp_clock_source(paper_edges_row, view)
    assert paper_edges_row["clock_source"] == "detect_time"
    assert paper_edges_row["event_at"] == paper_edges.iso(DETECT)

    normal = _goal(goal_time=GOAL)
    normal_rows, _still = paper_edges.records_for({
        "game_id": 2026020560,
        "trades": [{"t": GOAL + 45, "p": round(model - 0.20, 4), "s": 200, "side": "BUY", "token": "home"}],
        "goals": [normal],
        "goal_times": [GOAL],
        "strength": 0.0,
    }, GOAL + 200)
    normal_row = next(row for row in normal_rows if row["strategy"] == "resting bid")
    assert normal_row["event_at"] == paper_edges.iso(GOAL)
    assert "clock_source" not in normal_row

    assert paper_wave10.goal_action(goal) is None
    assert paper_wave10.goal_action(view) == max(DETECT + paper_wave10.GOAL_LATE, DETECT + paper_wave10.DETECT_WAIT)
    assert paper_lines._ready(goal, DETECT + 200, False) == "wait"
    assert paper_lines._ready(view, DETECT + 200, False) is None


def _live_config():
    return {
        "mode": "live",
        "stake": 5,
        "daily_loss_cap": 20,
        "max_open_exposure": 50,
        "allowlist": ["resting bid 6c", "price jump 4c", "meeting visitor", "resting bid"],
    }


def _alert(goal):
    return {
        "joined": {"2026020560": "2026-12-18T00:00:00Z"},
        "games": {
            "2026020560": {
                "token": "home-token",
                "away_token": "away-token",
                "condition": "cond",
                "strength": 0.0,
            },
        },
        "goals": [goal],
        "edges": [],
    }


def _slate():
    return [{
        "id": 2026020560,
        "gameState": "LIVE",
        "period": 1,
        "clock": "5:00",
        "awayTeam": {"abbrev": "CHI", "score": 0},
        "homeTeam": {"abbrev": "OTT", "score": 1},
    }]


def test_early_logs_one_no_quote_skip(monkeypatch, tmp_path):
    monkeypatch.setenv("BOT_LOG", str(tmp_path / "bot-log.json"))
    monkeypatch.setenv("BOT_ENABLED", "true")
    goal = _goal(goal_time=GOAL, home_score=1, away_score=0, clock="5:00")
    alert_log = _alert(goal)
    act = GOAL + paper_edges.ACT_DELAY
    model = paper_edges.fair_at(0.0, 1, "5:00", 1, 0, {}, "1551")
    last_home = round(model - 0.02, 4)
    last_away = round((1.0 - model) - 0.02, 4)
    trades = [
        {"t": act - 5, "p": last_home, "s": 40, "side": "BUY", "token": "home"},
        {"t": act - 5, "p": last_away, "s": 40, "side": "BUY", "token": "away"},
    ]
    assert early.resting_quote(trades, model, act, paper_edges.EDGE) is None
    assert early.resting_quote(trades, model, act, paper_wave10.REST_EDGE) is None

    during = early.emit(
        alert_log, _slate(), act, config=_live_config(), venue=None, trades_for=lambda _game: trades,
    )
    assert during == []
    assert logbook.load().get("entries") == []

    closed = act + paper_edges.FILL_WINDOW
    early.emit(
        alert_log, _slate(), closed, config=_live_config(), venue=None, trades_for=lambda _game: trades,
    )
    early.emit(
        alert_log, _slate(), closed + 5, config=_live_config(), venue=None, trades_for=lambda _game: trades,
    )
    skips = [entry for entry in logbook.load().get("entries") or [] if entry.get("kind") == "skip"]
    assert len(skips) == 2
    by_name = {entry["strategy"]: entry for entry in skips}
    assert set(by_name) == {"resting bid", "resting bid 6c"}
    for entry in skips:
        assert entry["status"] == "skipped"
        assert entry["game_id"] == 2026020560
        assert entry["event_id"] == 77
        assert entry["paper_id"] == f"2026020560:{entry['strategy']}:77"
        assert entry["fair_price"] == round(model, 4)
        assert entry["last_home_price"] == last_home
        assert entry["last_away_price"] == last_away
        assert entry["reason"].startswith("no quote: gap below threshold")
        assert "home" in entry["reason"] and "away" in entry["reason"]


def test_early_skip_does_not_block_a_qualifying_quote(monkeypatch, tmp_path):
    monkeypatch.setenv("BOT_LOG", str(tmp_path / "bot-log.json"))
    monkeypatch.setenv("BOT_ENABLED", "true")
    goal = _goal(goal_time=GOAL, home_score=1, away_score=0, clock="5:00")
    alert_log = _alert(goal)
    act = GOAL + paper_edges.ACT_DELAY
    model = paper_edges.fair_at(0.0, 1, "5:00", 1, 0, {}, "1551")
    trades = [{"t": act - 5, "p": round(model - 0.20, 4), "s": 100, "side": "BUY", "token": "home"}]

    class Spy:
        def __init__(self):
            self.calls = []

        def place_order(self, order):
            self.calls.append("place_order")
            return {"order_id": "test-order", "status": "resting"}

        def cancel(self, order_id, ticker=""):
            return {"order_id": order_id}

        def order_status(self, order_id):
            return {"order_id": order_id, "size_matched": 0, "fill_price": None, "status": "LIVE"}

        def positions(self):
            return []

        def balance(self):
            return 100.0

    import bot.shadow as shadow

    def quiet(_built):
        return {
            "best_bid": 0.40,
            "best_ask": 0.90,
            "bid_size": 10.0,
            "ask_size": 8.0,
            "size_at_limit": 0.0,
            "likely_fill": False,
        }

    previous = shadow.quote
    shadow.quote = quiet
    spy = Spy()
    try:
        sent = early.emit(
            alert_log, _slate(), act, config=_live_config(), venue=spy, trades_for=lambda _game: trades,
        )
    finally:
        shadow.quote = previous
    live = [entry for entry in sent if entry and entry.get("kind") == "live"]
    assert [entry["strategy"] for entry in live] == ["resting bid", "resting bid 6c"]
    shadow.quote = quiet
    try:
        early.emit(
            alert_log, _slate(), act + paper_edges.FILL_WINDOW, config=_live_config(),
            venue=spy, trades_for=lambda _game: trades,
        )
    finally:
        shadow.quote = previous
    skips = [entry for entry in logbook.load().get("entries") or [] if entry.get("kind") == "skip"]
    assert skips == []
    assert spy.calls.count("place_order") == 2
