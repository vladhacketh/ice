"""Risk caps, the kill switch, the allowlist, dry-run, and the paper price."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if str(_ice_root) not in sys.path:
    sys.path.insert(0, str(_ice_root))
import icepath  # noqa: F401

import io
import os
import sys
import tempfile
from contextlib import redirect_stdout
from datetime import datetime, timezone

import bot.books as books
import bot.gate as gate
import bot.hook as hook
import bot.intent as intent
import bot.logbook as logbook
import bot.prove as prove
import bot.risk as risk
import bot.route as route
import bot.run as run
import bot.shadow as shadow
import webhook


def check(name, ok):
    if not ok:
        raise SystemExit(name)


class Spy(books.Book):
    """Stands in for the venue. place_order is the order endpoint."""

    def __init__(self):
        self.calls = []

    def place_order(self, order):
        self.calls.append("place_order")
        return {"order_id": "test-order", "status": "resting"}

    def cancel(self, order_id, ticker=""):
        self.calls.append("cancel")
        return {"order_id": order_id}

    def order_status(self, order_id):
        self.calls.append("order_status")
        return {"order_id": order_id, "size_matched": 0, "fill_price": None, "status": "LIVE"}

    def positions(self):
        self.calls.append("positions")
        return []

    def balance(self):
        self.calls.append("balance")
        return 100.0


def _row(**extra):
    row = {
        "id": "game:resting bid:1",
        "strategy": "resting bid",
        "game_id": "game",
        "away": "WPG",
        "home": "MIN",
        "date": "2026-12-12",
        "side": "away",
        "our_price": 0.4648,
        "price": 0.45,
        "bet": True,
        "market": "",
    }
    row.update(extra)
    return row


def _log():
    return {
        "games": {
            "game": {"token": "home-token", "away_token": "away-token", "condition": "cond"},
        },
        "line_markets": {},
        "edges": [],
    }


def _config(**extra):
    config = {
        "mode": "dry-run",
        "stake": 5,
        "daily_loss_cap": 20,
        "max_open_exposure": 50,
        "allowlist": ["resting bid"],
    }
    config.update(extra)
    return config


def _use(directory):
    os.environ["BOT_LOG"] = os.path.join(directory, "log.json")
    os.environ.pop("BOT_ENABLED", None)
    os.environ.pop("BOT_KILL_PATH", None)


def test_config_starts_empty():
    config = run.load_config()
    check("allowlist", config["allowlist"] == [
        "resting bid 6c", "price jump 4c", "meeting visitor", "resting bid",
    ])
    check("kalshi stays off the live list", "kalshi moneyline" not in config["allowlist"])
    check("mode", config["mode"] == "live")
    check("stake", config["stake"] == 5.0)
    check("loss", config["daily_loss_cap"] == 20)
    check("exposure", config["max_open_exposure"] == 50)


def test_price_never_worse_than_paper():
    maker = intent.build(_log(), _row(), 5)
    check("maker pays the bid", maker["limit_price"] == 0.46)
    check("maker not worse", maker["limit_price"] <= maker["paper_price"])
    check("maker posts", maker["order"]["post_only"] is True)
    taker = intent.build(_log(), _row(
        id="game:goal alert:1",
        strategy="goal alert",
        side="home",
        our_price=0.556,
        price=0.55,
        fill_model=None,
    ), 5)
    check("taker pays the ask", taker["limit_price"] == 0.55)
    check("taker not worse", taker["limit_price"] <= 0.556)
    check("taker can take", taker["order"]["post_only"] is False)
    no = intent.build(_log(), _row(
        id="game:period:1",
        strategy="period winner",
        side="no",
        ticker="KXNHL1P-26DEC13TBSTL-STL",
        our_price=0.6761,
        price=0.71,
    ), 5)
    check("no not worse", no["limit_price"] <= 0.6761)
    check("no order pays", intent.order_pays(no) <= 0.6761)
    check("no is an ask", no["order"]["side"] == "ask")


def test_dry_run_does_not_call_the_venue():
    spy = Spy()
    now = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    entry = run.handle(_log(), _row(), config=_config(), now=now, venue=spy)
    check("dry-run", entry["kind"] == "dry-run")
    check("order logged", entry["order"]["token_id"] == "away-token")
    check("shadow", entry["shadow"] is True)
    check("book attached", entry["book"]["best_ask"] == 0.47)
    check("price held", entry["limit_price"] == 0.46)
    check("no venue call", spy.calls == [])


def test_live_calls_the_venue_only_when_allowed():
    spy = Spy()
    os.environ["BOT_ENABLED"] = "true"
    now = datetime(2026, 12, 22, 1, 0, tzinfo=timezone.utc)
    entry = run.handle(
        _log(),
        _row(id="live-1", market="live"),
        config=_config(mode="live"),
        now=now,
        venue=spy,
    )
    check("sent", entry["kind"] == "live")
    check("balance then order", spy.calls == ["balance", "place_order"])
    os.environ.pop("BOT_ENABLED", None)


def test_kill_switch():
    spy = Spy()
    now = datetime(2026, 12, 22, 1, 0, tzinfo=timezone.utc)
    os.environ["BOT_ENABLED"] = "true"
    early = run.handle(
        _log(),
        _row(id="early", market="early"),
        config=_config(mode="live"),
        now=datetime(2026, 12, 21, 23, 0, tzinfo=timezone.utc),
        venue=spy,
    )
    check("date does not block", early["kind"] == "live")
    check("date sent", spy.calls == ["balance", "place_order"])
    spy.calls.clear()
    os.environ.pop("BOT_ENABLED", None)
    off = run.handle(
        _log(),
        _row(id="off", market="off"),
        config=_config(mode="live"),
        now=now,
        venue=spy,
    )
    check("enabled required", off["kind"] == "dry-run")
    os.environ["BOT_ENABLED"] = "true"
    flagged = run.handle(
        _log(),
        _row(id="flagged", market="flagged"),
        config=_config(mode="dry-run"),
        now=now,
        venue=spy,
    )
    check("mode required", flagged["kind"] == "dry-run")
    folder = tempfile.mkdtemp()
    flag = os.path.join(folder, "KILL")
    Path(flag).write_text("", encoding="utf-8")
    os.environ["BOT_KILL_PATH"] = flag
    stopped = run.handle(
        _log(),
        _row(id="killed", market="killed"),
        config=_config(mode="live"),
        now=now,
        venue=spy,
    )
    check("kill file", stopped["kind"] == "stopped")
    check("kill did not send", spy.calls == [])
    os.environ.pop("BOT_KILL_PATH", None)
    os.environ.pop("BOT_ENABLED", None)


def test_settled_paper_loss_is_scaled():
    row = _row(profit=-1.0, status="settled")
    hook.settle_open({"edges": [row], "alerts": [], "games": {}})
    saved = logbook.load()
    fills = [entry for entry in saved["entries"] if entry.get("kind") == "fill"]
    check("one fill", len(fills) == 1)
    check("scaled loss", fills[0]["profit"] == -5.0)
    closed = [
        entry for entry in saved["entries"]
        if entry.get("kind") == "dry-run" and entry.get("paper_id") == row["id"]
    ]
    check("order closed", closed and closed[0]["status"] == "settled")


def _quiet_book(built):
    return {
        "best_bid": 0.40,
        "best_ask": 0.47,
        "bid_size": 10.0,
        "ask_size": 8.0,
        "size_at_limit": 0.0,
        "likely_fill": False,
    }


def test_shadow_records_the_book_and_never_orders():
    view = shadow.snapshot([(0.44, 20), (0.45, 5)], [(0.46, 12), (0.50, 3)], 0.46)
    check("best bid", view["best_bid"] == 0.45)
    check("best ask", view["best_ask"] == 0.46)
    check("bid size", view["bid_size"] == 5)
    check("size at our limit", view["size_at_limit"] == 12.0)
    check("would trade", view["likely_fill"] is True)
    missed = shadow.snapshot([(0.44, 20), (0.45, 5)], [(0.46, 12)], 0.45)
    check("not through", missed["likely_fill"] is False and missed["size_at_limit"] == 0)
    bids, asks = shadow.contract_book([(0.40, 7)], [(0.54, 9)], "yes")
    crossed = shadow.snapshot(bids, asks, 0.46)
    check("yes ask is one minus the no bid", crossed["best_ask"] == 0.46)
    check("that size", crossed["size_at_limit"] == 9.0)
    check("does not pay more", shadow.snapshot(bids, asks, 0.45)["likely_fill"] is False)

    spy = Spy()
    now = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    calls = []

    def raising(built):
        calls.append("quote")
        raise TimeoutError("slow")

    shadow.quote = raising
    entry = run.handle(
        _log(),
        _row(id="shadow-miss", market="shadow-miss"),
        config=_config(allowlist=[]),
        now=now,
        venue=spy,
    )
    check("still logged", entry["kind"] == "dry-run" and entry["shadow"] is True)
    check("error name only", entry["book"] == {"error": "TimeoutError"})
    check("timeout did not order", spy.calls == [])
    check("quote ran", calls == ["quote"])
    shadow.quote = _quiet_book


def test_cross_and_decided_market_are_not_sent():
    """A post-only maker that crosses, and a decided book, are skips. Neither is sent."""
    spy = Spy()
    now = datetime(2026, 12, 22, 1, 0, tzinfo=timezone.utc)
    os.environ["BOT_ENABLED"] = "true"

    def crossing(_built):
        return {
            "best_bid": 0.40,
            "best_ask": 0.46,
            "bid_size": 10.0,
            "ask_size": 12.0,
            "size_at_limit": 12.0,
            "likely_fill": True,
        }

    shadow.quote = crossing
    try:
        entry = run.handle(
            _log(),
            _row(id="cross-1", market="cross"),
            config=_config(mode="live"),
            now=now,
            venue=spy,
        )
        check("cross status", entry["status"] == "skip" and entry["kind"] == "skip")
        check("cross reason", entry["reason"] == "would cross")
        check("cross not a fill", entry["book"]["likely_fill"] is False)
        check("cross not sent", spy.calls == [])

        def decided(_built):
            return {
                "best_bid": None,
                "best_ask": 0.01,
                "bid_size": 0.0,
                "ask_size": 36837.85,
                "size_at_limit": 64753.72,
                "likely_fill": True,
            }

        shadow.quote = decided
        night = run.handle(
            _log(),
            _row(
                id="decided-1",
                market="decided",
                strategy="period total",
                side="no",
                ticker="KXNHL1PTOTAL-26DEC14BUFOTT-2",
                our_price=0.2304,
                price=0.2304,
            ),
            config=_config(mode="dry-run"),
            now=datetime(2026, 12, 14, 19, 18, tzinfo=timezone.utc),
            venue=spy,
        )
        check("decided status", night["status"] == "skip")
        check("decided reason", night["reason"] == "decided market")
        check("decided not a fill", night["book"]["likely_fill"] is False)
        check("decided not sent", spy.calls == [])

        live_decided = run.handle(
            _log(),
            _row(
                id="decided-live",
                market="decided-live",
                strategy="period total",
                side="no",
                ticker="KXNHL1PTOTAL-26DEC14BUFOTT-2",
                our_price=0.2304,
                price=0.2304,
            ),
            config=_config(mode="live", allowlist=["period total"]),
            now=now,
            venue=spy,
        )
        check("live decided", live_decided["reason"] == "decided market")
        check("live decided not sent", spy.calls == [])

        def cheap(_built):
            return {
                "best_bid": 0.30,
                "best_ask": 0.40,
                "bid_size": 5.0,
                "ask_size": 8.0,
                "size_at_limit": 8.0,
                "likely_fill": True,
            }

        shadow.quote = cheap
        taken = run.handle(
            _log(),
            _row(
                id="taker-cross",
                strategy="goal alert",
                side="home",
                our_price=0.55,
                price=0.55,
                fill_model=None,
                market="take",
            ),
            config=_config(mode="live", allowlist=["goal alert"]),
            now=now,
            venue=spy,
        )
        check("taker still sent", taken["kind"] == "live")
        check("taker called", spy.calls == ["balance", "place_order"])
    finally:
        os.environ.pop("BOT_ENABLED", None)
        shadow.quote = _quiet_book

    bids, asks = shadow.contract_book([(0.99, 36837)], [], "no")
    view = shadow.snapshot(bids, asks, 0.23)
    check("no bid stays empty", view["best_bid"] is None)
    check("no ask is one minus the yes bid", view["best_ask"] == 0.01)
    maker = {"style": "maker", "limit_price": 0.23, "order": {"post_only": True}}
    check("empty no book is decided", shadow.skip_reason(maker, view) == "decided market")
    yes_bids, yes_asks = shadow.contract_book([(0.99, 100)], [], "yes")
    yes_view = shadow.snapshot(yes_bids, yes_asks, 0.50)
    check("yes bid is kept", yes_view["best_bid"] == 0.99)
    check("yes ask is empty without a no bid", yes_view["best_ask"] is None)
    check("two cents is decided", shadow.decided_book({"best_bid": 0.01, "best_ask": 0.02}))
    check("98 cents is decided", shadow.decided_book({"best_bid": 0.97, "best_ask": 0.98}))
    check("a normal book is open", shadow.decided_book({"best_bid": 0.90, "best_ask": 0.92}) is False)
    check(
        "an empty side is decided",
        shadow.skip_reason(maker, {"best_bid": None, "best_ask": 0.50}) == "decided market",
    )


def test_allowlist():
    spy = Spy()
    now = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    logged = run.handle(
        _log(),
        _row(id="not-listed", market="not-listed"),
        config=_config(allowlist=[]),
        now=now,
        venue=spy,
    )
    check("empty still logged", logged["kind"] == "dry-run")
    check("empty is shadow", logged["shadow"] is True)
    check("empty does not reserve", logged["status"] == "shadow")
    check("empty did not send", spy.calls == [])
    other = run.handle(
        _log(),
        _row(id="other", strategy="price jump", market="other"),
        config=_config(allowlist=["resting bid"]),
        now=now,
        venue=spy,
    )
    check("other still logged", other["kind"] == "dry-run" and other["shadow"] is True)
    os.environ["BOT_ENABLED"] = "true"
    blocked = run.handle(
        _log(),
        _row(id="live-blocked", market="live-blocked"),
        config=_config(mode="live", allowlist=[]),
        now=datetime(2026, 12, 22, 1, 0, tzinfo=timezone.utc),
        venue=spy,
    )
    check("live allowlist", blocked["reason"] == "not on the allowlist")
    check("live allowlist did not send", spy.calls == [])
    os.environ.pop("BOT_ENABLED", None)


def test_risk_caps():
    now = datetime(2026, 12, 22, 3, 0, tzinfo=timezone.utc)
    book = {"entries": [], "seen": []}
    built = intent.build(_log(), _row(), 10)
    worse = dict(built)
    worse["limit_price"] = worse["paper_price"] + 0.01
    check("worse price", risk.reject(worse, book, _config(), now) == "price is worse than the paper bet")
    for index in range(5):
        book["entries"].append({
            "kind": "dry-run",
            "status": "open",
            "stake": 10,
            "game_id": f"g{index}",
            "strategy": "resting bid",
            "market": "",
        })
    check("exposure", risk.reject(built, book, _config(stake=10, max_open_exposure=50), now) == "open exposure cap")
    book["entries"] = [{
        "kind": "fill",
        "day": "2026-12-22",
        "profit": -20,
        "status": "settled",
    }]
    check("loss", risk.reject(built, book, _config(), now) == "daily loss cap")
    check("stake", risk.reject(built, {"entries": [], "seen": []}, _config(stake=5), now) == "stake cap")
    book["entries"] = [{
        "kind": "dry-run",
        "status": "open",
        "stake": 5,
        "game_id": "game",
        "strategy": "resting bid",
        "market": "",
    }]
    check("one per game", risk.reject(built, book, _config(), now) == "already ordered this game")
    fast = dict(built)
    fast["market"] = "period"
    fast["strategy"] = "fast goal"
    book["entries"][0]["strategy"] = "fast goal"
    book["entries"][0]["market"] = "moneyline"
    check("fast goal period", risk.reject(fast, book, _config(allowlist=["fast goal"], stake=10), now) is None)


def test_hook_cannot_break_the_watcher():
    def boom(*args, **kwargs):
        raise RuntimeError("bot broke")

    original = hook.on_paper_bet
    hook.on_paper_bet = boom
    try:
        webhook._hand_bot({"edges": []}, {"id": "x", "strategy": "resting bid"})
        webhook._hand_bot_rest({"edges": []})
    finally:
        hook.on_paper_bet = original
    os.environ["BOT_ENABLED"] = "true"
    check(
        "no date gate",
        gate.live_on({"mode": "live"}, datetime(2026, 1, 1, tzinfo=timezone.utc)) is True,
    )
    os.environ.pop("BOT_ENABLED", None)
    check("log still a log", isinstance(logbook.load(), dict))


class _Body:
    def __init__(self, raw):
        self.raw = raw

    def read(self):
        return self.raw

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


def test_geoblock_and_kalshi_live():
    direct = route.OrderRoute()
    check("direct geoblock", direct.geoblock_url() == "https://polymarket.com/api/geoblock")
    relay = route.OrderRoute("https://relay.example", "test-token")
    seen = {}

    def opener(request, timeout):
        del timeout
        seen["url"] = request.full_url
        seen["token"] = request.get_header("X-ice-relay")
        return _Body(b'{"blocked": false, "ip": "1.1.1.1", "country": "ES", "region": "MD"}')

    relay._opener = opener
    cleared = relay.require_clear()
    check("relay url", seen["url"] == "https://relay.example/geoblock")
    check("relay token", seen["token"] == "test-token")
    check("clear", cleared["country"] == "ES")

    def blocked_opener(request, timeout):
        del request, timeout
        return _Body(b'{"blocked": true, "ip": "9.9.9.9", "country": "US", "region": "CA"}')

    blocked = route.OrderRoute(opener=blocked_opener)
    try:
        blocked.require_clear()
        raise SystemExit("a blocked path was allowed")
    except route.Geoblocked as error:
        check("blocked why", str(error) == "geoblock US-CA 9.9.9.9")

    def silent(request, timeout):
        del request, timeout
        raise TimeoutError("slow")

    try:
        route.OrderRoute(opener=silent).require_clear()
        raise SystemExit("a failed geoblock was allowed")
    except route.Geoblocked as error:
        check("geoblock miss", str(error) == "geoblock did not answer")

    try:
        route.OrderRoute.from_env({"POLYMARKET_RELAY_URL": "https://relay.example"})
        raise SystemExit("a half-set relay was allowed")
    except RuntimeError as error:
        check("relay pair", str(error) == "relay url and token are both required")

    class Stopped(books.PolymarketBook):
        def _client(self):
            raise AssertionError("client was built")

    try:
        Stopped().place_order(
            {"token_id": "t", "price": 0.5, "size": 2},
            order_route=route.OrderRoute(opener=blocked_opener),
        )
        raise SystemExit("blocked place_order continued")
    except route.Geoblocked as error:
        check("place stopped", "US-CA" in str(error))

    try:
        books.KalshiBook().place_order({})
        raise SystemExit("kalshi order was allowed")
    except RuntimeError as error:
        check("kalshi method", str(error) == "kalshi is not live")

    url = books.positions_url("0xaa77b24f7734d89f237edd7d23689aeb873617e2")
    check("positions v2", url.startswith("https://data-api.polymarket.com/v2/positions?"))
    check("positions user", "user=0xaa77b24f7734d89f237edd7d23689aeb873617e2" in url)
    check("positions are not filtered to open", "status=" not in url)
    rows = books.position_rows({
        "data": [{"token_id": "tok", "current_size": 3, "size": 9}],
    })
    check("position token", len(rows) == 1 and rows[0]["token_id"] == "tok" and rows[0]["size"] == 3)
    check(
        "secret names",
        prove.missing(prove.ACCOUNT_SECRETS, {}) == list(prove.ACCOUNT_SECRETS),
    )

    spy = Spy()
    os.environ["BOT_ENABLED"] = "true"
    try:
        refused = run.handle(
            _log(),
            _row(
                id="kalshi-live",
                strategy="kalshi moneyline",
                side="yes",
                ticker="KXNHL-TEST",
                our_price=0.40,
                price=0.40,
                market="ml",
            ),
            config=_config(mode="live", allowlist=["kalshi moneyline"]),
            now=datetime(2026, 12, 21, tzinfo=timezone.utc),
            venue=spy,
        )
    finally:
        os.environ.pop("BOT_ENABLED", None)
    check("kalshi live skip", refused["reason"] == "kalshi is not live")
    check("kalshi live did not send", spy.calls == [])

    class Geo(Spy):
        def place_order(self, order):
            self.calls.append("place_order")
            raise route.Geoblocked("geoblock US-CA 1.2.3.4")

    geo = Geo()
    notes = []
    real_error = webhook.error
    webhook.error = lambda where, message, game=None, book=None: notes.append((where, message, game))
    os.environ["BOT_ENABLED"] = "true"
    try:
        logged = run.handle(
            _log(),
            _row(id="geo-live", market="geo", away="NYR", home="NJD"),
            config=_config(mode="live"),
            now=datetime(2026, 12, 21, tzinfo=timezone.utc),
            venue=geo,
        )
    finally:
        webhook.error = real_error
        os.environ.pop("BOT_ENABLED", None)
    check("geoblock logged", logged["reason"] == "geoblock US-CA 1.2.3.4")
    check("geoblock kind", logged["kind"] == "skip")
    check("geoblock webhook", notes == [("geoblock", "geoblock US-CA 1.2.3.4", "NYR@NJD")])


GOAL = 1_700_000_000
GAME = 2026020991
JUMP_GAME = 2026020992


def _live_config():
    return _config(
        mode="live",
        allowlist=["resting bid 6c", "price jump 4c", "meeting visitor", "resting bid"],
    )


def _alert(game_id, goals, strength=0.0):
    return {
        "joined": {str(game_id): "1970-01-01T00:00:00Z"},
        "games": {
            str(game_id): {
                "token": "home-token",
                "away_token": "away-token",
                "condition": "cond",
                "strength": strength,
            },
        },
        "goals": goals,
        "edges": [],
    }


def _slate(game_id, period=1, clock="0:00", home=0, away=0):
    return {
        "id": game_id,
        "gameState": "LIVE",
        "period": period,
        "clock": clock,
        "awayTeam": {"abbrev": "WPG", "score": away},
        "homeTeam": {"abbrev": "MIN", "score": home},
    }


def _goal(game_id, event_id, when):
    return {
        "game_id": game_id,
        "event_id": event_id,
        "goal_time": when,
        "detect_time": when + 2,
        "period": 1,
        "period_type": "REG",
        "clock": "0:00",
        "home_score": 0,
        "away_score": 0,
        "situation": "1551",
        "away": "WPG",
        "home": "MIN",
    }


def test_action_time_emits_once():
    """Resting bids go out at 45 seconds. The later paper row does not send again."""
    import paper_edges
    import bot.early as early

    goal = _goal(GAME, 501, GOAL)
    alert = _alert(GAME, [goal])
    alert["edges"].append({"strategy": "meeting visitor", "bet": True, "id": "meet"})
    act = GOAL + paper_edges.ACT_DELAY
    model = paper_edges.fair_at(0.0, 1, "0:00", 0, 0, {}, "1551")
    trades = [{"t": act - 5, "p": round(model - 0.20, 4), "s": 100, "side": "BUY", "token": "home"}]
    slate = [_slate(GAME)]

    def trades_for(_game_id):
        return trades

    early_rows = early.due(alert, slate, act - 1, trades_for)
    check("too early to bid", early_rows == [])
    check("paper edges were not written", alert["edges"] == [{"strategy": "meeting visitor", "bet": True, "id": "meet"}])
    paper_rows, waiting = paper_edges.records_for({
        "game_id": GAME,
        "trades": trades,
        "goals": [goal],
        "goal_times": [GOAL],
        "strength": 0.0,
    }, act)
    check("paper still waits at 45 seconds", waiting and not any(row.get("bet") for row in paper_rows))

    rows = early.due(alert, slate, act, trades_for)
    names = [row["strategy"] for row in rows]
    check("both resting bids", names == ["resting bid", "resting bid 6c"])
    check("meeting visitor is not an action-time order", "meeting visitor" not in names)
    by_name = {row["strategy"]: row for row in rows}
    check("8 cent bid", by_name["resting bid"]["our_price"] == round(model - 0.08, 4))
    check("6 cent bid", by_name["resting bid 6c"]["our_price"] == round(model - 0.06, 4))
    check("same id the paper row will use", by_name["resting bid"]["id"] == f"{GAME}:resting bid:501")
    check("window is the fill window", by_name["resting bid"]["window_end"] == act + paper_edges.FILL_WINDOW)
    check("no bid after the window", early.due(alert, slate, act + paper_edges.FILL_WINDOW, trades_for) == [])

    os.environ.pop("BOT_ENABLED", None)
    held = early.emit(alert, slate, act, config=_live_config(), venue=Spy(), trades_for=trades_for)
    check("live flag still required", held == [])
    check("dry-run did not take the id", logbook.load().get("seen") == [])
    spy = Spy()
    os.environ["BOT_ENABLED"] = "true"
    sent = early.emit(alert, slate, act, config=_live_config(), venue=spy, trades_for=trades_for)
    live = [entry for entry in sent if entry and entry.get("kind") == "live"]
    check("two live orders", [entry["strategy"] for entry in live] == ["resting bid", "resting bid 6c"])
    check("posted at the bid", live[0]["limit_price"] == round(model - 0.08, 4))
    check("six cent posted at its bid", live[1]["limit_price"] == round(model - 0.06, 4))
    check("maker", live[0]["order"]["post_only"] is True)
    places = spy.calls.count("place_order")
    check("sent twice", places == 2)
    again = early.emit(alert, slate, act + 1, config=_live_config(), venue=spy, trades_for=trades_for)
    check("second pass is quiet", again == [])
    check("no duplicate send", spy.calls.count("place_order") == places)
    paper = {
        "id": f"{GAME}:resting bid:501",
        "strategy": "resting bid",
        "game_id": GAME,
        "away": "WPG",
        "home": "MIN",
        "side": "home",
        "our_price": round(model - 0.08, 4),
        "price": round(model - 0.08, 4),
        "bet": True,
        "fill_model": "bid",
        "market": "",
    }
    later = datetime.fromtimestamp(act + 120, timezone.utc)
    duplicate = run.handle(alert, paper, config=_live_config(), now=later, venue=spy)
    check("paper row is the same order", duplicate is None)
    check("paper row did not send", spy.calls.count("place_order") == places)
    other = run.handle(
        alert,
        _row(id=f"{GAME}:resting bid:999", game_id=GAME, market=""),
        config=_live_config(),
        now=later,
        venue=spy,
    )
    check("second goal is already ordered", other["reason"] == "already ordered this game")
    check("second goal was not sent", spy.calls.count("place_order") == places)


def test_jump_emits_when_detected():
    """Price jump 4c is sent when the jump prints, not 120 seconds later."""
    import paper_edges
    import paper_wave10
    import bot.early as early

    stamp = GOAL + 1000
    trades = [
        {"t": stamp - 50, "p": 0.40, "s": 100, "side": "BUY", "token": "home"},
        {"t": stamp - 10, "p": 0.10, "s": 100, "side": "BUY", "token": "away"},
        {"t": stamp, "p": 0.52, "s": 100, "side": "BUY", "token": "home"},
    ]
    alert = _alert(JUMP_GAME, [])
    slate = [_slate(JUMP_GAME)]
    capped = early.jump_quote(
        [{"t": 10, "p": 0.47, "s": 1, "side": "BUY", "token": "home"}],
        0.50, 10, paper_wave10.JUMP_EDGE,
    )
    check("a price above the 4 cent edge is not bought", capped is None)
    under = early.jump_quote(
        [{"t": 10, "p": 0.40, "s": 1, "side": "BUY", "token": "home"}],
        0.50, 10, paper_wave10.JUMP_EDGE,
    )
    check("signal price is the limit", under["our_price"] == 0.40)
    check("signal stays under the model", under["our_price"] <= 0.50 - paper_wave10.JUMP_EDGE)

    now = stamp + 1
    check("paper would still be waiting", stamp > now - paper_edges.SHOCK_GOAL_PAD)
    rows = early.due(alert, slate, now, lambda _game: trades)
    check("one jump", len(rows) == 1)
    check("jump strategy", rows[0]["strategy"] == "price jump 4c")
    check("jump id", rows[0]["id"] == f"{JUMP_GAME}:price jump 4c:{stamp}:0.5200")
    check("cheap side", rows[0]["side"] == "away")
    check("capped at the signal", rows[0]["our_price"] == 0.10)
    check("not above fair minus 4 cents", rows[0]["our_price"] <= 0.50 - paper_wave10.JUMP_EDGE + 1e-9)

    spy = Spy()
    os.environ["BOT_ENABLED"] = "true"
    sent = early.emit(alert, slate, now, config=_live_config(), venue=spy, trades_for=lambda _game: trades)
    check("jump sent", sent and sent[-1]["kind"] == "live")
    check("taker", sent[-1]["order"]["post_only"] is False)
    check("limit is the signal", sent[-1]["limit_price"] <= rows[0]["our_price"] + 1e-9)
    places = spy.calls.count("place_order")
    paper = dict(rows[0])
    paper["bet"] = True
    duplicate = run.handle(
        alert, paper, config=_live_config(),
        now=datetime.fromtimestamp(now + 120, timezone.utc), venue=spy,
    )
    check("later paper jump is not a second order", duplicate is None)
    check("jump was sent once", spy.calls.count("place_order") == places)


def test_jump_suppressed_when_goal_time_is_missing():
    """A goal with only detect_time still blocks price jump 4c."""
    import paper_edges
    import bot.early as early

    game_id = JUMP_GAME + 1
    stamp = GOAL + 1000
    trades = [
        {"t": stamp - 50, "p": 0.40, "s": 100, "side": "BUY", "token": "home"},
        {"t": stamp - 10, "p": 0.10, "s": 100, "side": "BUY", "token": "away"},
        {"t": stamp, "p": 0.52, "s": 100, "side": "BUY", "token": "home"},
    ]
    slate = [_slate(game_id)]
    open_jump = early.due(_alert(game_id, []), slate, stamp + 1, lambda _game: trades)
    check("the same tape jumps when no goal is nearby", len(open_jump) == 1)
    goal = _goal(game_id, 434, stamp)
    goal["goal_time"] = None
    goal["detect_time"] = stamp
    blocked = early.due(_alert(game_id, [goal]), slate, stamp + 1, lambda _game: trades)
    check("detect_time blocks the jump", blocked == [])
    goal["detect_time"] = stamp - paper_edges.SHOCK_GOAL_PAD - 1
    rows = early.due(_alert(game_id, [goal]), slate, stamp + 1, lambda _game: trades)
    check("a jump away from detect_time still fires", len(rows) == 1)
    check("that jump is price jump 4c", rows[0]["strategy"] == "price jump 4c")


def _live_entry(paper_id, game_id, strategy, order_id, stake=5, limit=0.42, window_end=None, event_id=None):
    entry = {
        "kind": "live",
        "status": "open",
        "paper_id": paper_id,
        "strategy": strategy,
        "game_id": game_id,
        "market": "",
        "stake": stake,
        "limit_price": limit,
        "side": "home",
        "result": {"order_id": order_id},
        "day": "2026-12-16",
    }
    if window_end is not None:
        entry["window_end"] = window_end
    if event_id is not None:
        entry["event_id"] = event_id
    return entry


def test_cancel_on_window_and_overturn():
    """An unfilled resting bid is cancelled when the window ends or the goal is taken off."""
    import alert
    import bot.early as early

    saved = logbook.load()
    saved["entries"].extend([
        _live_entry("g:resting bid:1", "g", "resting bid", "oid-open", window_end=GOAL),
        _live_entry("g:resting bid 6c:1", "g", "resting bid 6c", "oid-six", window_end=GOAL + 10),
        _live_entry("g:price jump 4c:1", "g", "price jump 4c", "oid-jump"),
        _live_entry("final:resting bid:2", "final-game", "resting bid", "oid-final", event_id=2),
    ])
    logbook.save(saved)
    before = risk.open_exposure(logbook.load())
    spy = Spy()
    hook.sync_orders(
        {"goals": []},
        [{"id": "final-game", "gameState": "FINAL"}],
        GOAL + 5,
        venue=spy,
    )
    saved = logbook.load()
    by_id = {entry["paper_id"]: entry for entry in saved["entries"] if entry.get("kind") == "live"}
    check("window cancel", by_id["g:resting bid:1"]["status"] == "cancelled")
    check("window profit", by_id["g:resting bid:1"]["profit"] == 0)
    check("window size", by_id["g:resting bid:1"]["size_matched"] == 0)
    check("later window still open", by_id["g:resting bid 6c:1"]["status"] == "open")
    check("jump is not a resting cancel", by_id["g:price jump 4c:1"]["status"] == "open")
    check("final game cancels the bid", by_id["final:resting bid:2"]["status"] == "cancelled")
    check("exposure freed", risk.open_exposure(saved) == before - 10)
    check("cancel was called", spy.calls.count("cancel") == 2)

    partial = Spy()
    partial.order_status = lambda order_id: {
        "size_matched": 8, "fill_price": 0.42, "status": "LIVE",
    }
    hook.sync_orders({"goals": []}, [], GOAL + 10, venue=partial)
    saved = logbook.load()
    six = [entry for entry in saved["entries"] if entry.get("paper_id") == "g:resting bid 6c:1" and entry.get("kind") == "live"][0]
    check("partial stays open", six["status"] == "open")
    check("partial size", six["size_matched"] == 8)
    check("partial price", six["fill_price"] == 0.42)
    check("partial stake", six["stake"] == round(8 * 0.42, 2))

    overturn_game = 2026020993
    goal = _goal(overturn_game, 501, GOAL)
    alert_log = _alert(overturn_game, [goal])
    os.environ["BOT_ENABLED"] = "true"
    overturn_spy = Spy()
    early.emit(
        alert_log, [_slate(overturn_game)], GOAL + 45,
        config=_live_config(), venue=overturn_spy,
        trades_for=lambda _game: [{
            "t": GOAL + 40, "p": 0.30, "s": 100, "side": "BUY", "token": "home",
        }],
    )
    live = [
        entry for entry in logbook.load()["entries"]
        if entry.get("kind") == "live" and str(entry.get("game_id")) == str(overturn_game)
    ]
    check("overturn setup", len(live) == 2 and all(entry["status"] == "open" for entry in live))
    original = books.open_book
    books.open_book = lambda venue="polymarket": overturn_spy
    try:
        alert._void_bot(goal, "2026-12-16T00:00:00Z")
    finally:
        books.open_book = original
    live = [
        entry for entry in logbook.load()["entries"]
        if entry.get("kind") == "live" and str(entry.get("game_id")) == str(overturn_game)
    ]
    check("overturn cancelled", live and all(entry["status"] == "cancelled" for entry in live))
    check("overturn profit", all(entry["profit"] == 0 for entry in live))
    check("overturn asked the venue", overturn_spy.calls.count("cancel") == 2)

    class Down(Spy):
        def order_status(self, order_id):
            raise TimeoutError("down")

        def cancel(self, order_id, ticker=""):
            raise TimeoutError("down")

    saved = logbook.load()
    saved["entries"].append(_live_entry("down:resting bid:3", "down", "resting bid", "oid-down", window_end=GOAL))
    logbook.save(saved)
    hook.sync_orders({"goals": []}, [], GOAL + 1, venue=Down())
    down = [
        entry for entry in logbook.load()["entries"]
        if entry.get("paper_id") == "down:resting bid:3"
    ][0]
    check("status hiccup leaves the order open", down["status"] == "open")
    books.open_book = lambda venue="polymarket": Down()
    try:
        alert._void_bot({"game_id": "down", "event_id": 3}, "2026-12-16T00:01:00Z")
    finally:
        books.open_book = original
    down = [
        entry for entry in logbook.load()["entries"]
        if entry.get("paper_id") == "down:resting bid:3"
    ][0]
    check("cancel hiccup leaves the order open", down["status"] == "open")


def test_live_pnl_uses_the_fill():
    """A live loss is the matched shares. An unfilled order is not a loss. Dry-run stays scaled."""
    day = datetime(2026, 12, 16, 5, 0, tzinfo=timezone.utc)
    saved = logbook.load()
    saved["entries"].extend([
        _live_entry("pnl:win", "pnl", "resting bid", "oid-win", limit=0.40),
        _live_entry("pnl:loss", "pnl", "resting bid 6c", "oid-loss", limit=0.40),
        _live_entry("pnl:none", "pnl", "price jump 4c", "oid-none", limit=0.40),
        {
            "kind": "dry-run",
            "status": "open",
            "paper_id": "pnl:dry",
            "strategy": "resting bid",
            "game_id": "dry",
            "market": "dry",
            "stake": 5,
            "day": "2026-12-16",
        },
    ])
    logbook.save(saved)

    class Fills(Spy):
        def order_status(self, order_id):
            self.calls.append("order_status")
            if order_id == "oid-win":
                return {"size_matched": 10, "fill_price": 0.40, "status": "MATCHED"}
            if order_id == "oid-loss":
                return {"size_matched": 10, "price": 0.40, "status": "MATCHED"}
            return {"size_matched": 0, "status": "CANCELED"}

    edges = [
        {"id": "pnl:win", "status": "settled", "profit": -1.0, "won": True, "strategy": "resting bid"},
        {"id": "pnl:loss", "status": "settled", "profit": -1.0, "won": False, "strategy": "resting bid 6c"},
        {"id": "pnl:none", "status": "settled", "profit": -1.0, "won": False, "strategy": "price jump 4c"},
        {"id": "pnl:dry", "status": "settled", "profit": -1.0, "won": False, "strategy": "resting bid"},
    ]
    hook.settle_open({"edges": edges, "alerts": [], "games": {}}, now=day, venue=Fills())
    saved = logbook.load()
    fills = {}
    for entry in saved["entries"]:
        if entry.get("kind") == "fill":
            fills.setdefault(entry["paper_id"], []).append(entry)
    orders = {
        entry["paper_id"]: entry
        for entry in saved["entries"]
        if entry.get("kind") in ("live", "dry-run") and str(entry.get("paper_id", "")).startswith("pnl:")
    }
    check("win profit", fills["pnl:win"][0]["profit"] == 6.0)
    check("win size", fills["pnl:win"][0]["size_matched"] == 10)
    check("win price", fills["pnl:win"][0]["fill_price"] == 0.40)
    check("win stored on the order", orders["pnl:win"]["profit"] == 6.0)
    check("loss is the shares", fills["pnl:loss"][0]["profit"] == -4.0)
    check("unfilled has no fill", "pnl:none" not in fills)
    check("unfilled status", orders["pnl:none"]["status"] == "unfilled")
    check("unfilled profit", orders["pnl:none"]["profit"] == 0)
    check("dry-run still scales", fills["pnl:dry"][0]["profit"] == -5.0)
    check("dry-run closed", orders["pnl:dry"]["status"] == "settled")


def test_final_score_settles_without_paper():
    """A real fill is graded from the final score when the paper row never settles."""
    saved = logbook.load()
    saved.setdefault("entries", []).append({
        "at": "2026-02-09T00:00:00Z",
        "day": "2026-02-09",
        "paper_id": "finalscore:resting bid:1",
        "strategy": "resting bid",
        "game": "A@B",
        "game_id": "finalscore",
        "event_id": 1,
        "side": "home",
        "market": "m",
        "limit_price": 0.40,
        "stake": 5,
        "order_type": "GTC",
        "post_only": True,
        "kind": "live",
        "status": "open",
        "window_end": 1,
        "result": {"order_id": "ord-final"},
    })
    logbook.save(saved)

    class Filled(Spy):
        def order_status(self, order_id):
            self.calls.append("order_status")
            return {"size_matched": 10, "fill_price": 0.40, "status": "MATCHED", "order_id": order_id}

    hook.sync_orders([], [{
        "id": "finalscore",
        "gameState": "FINAL",
        "homeTeam": {"score": 3},
        "awayTeam": {"score": 1},
    }], 9_999, venue=Filled())
    saved = logbook.load()
    graded = next(row for row in saved["entries"] if row.get("paper_id") == "finalscore:resting bid:1" and row.get("kind") == "live")
    check("final score pays the real fill", graded["status"] == "settled" and graded["profit"] == 6.0)
    fills = [row for row in logbook.load()["entries"] if row.get("kind") == "fill" and row.get("paper_id") == "finalscore:resting bid:1"]
    check("final fill is one row", len(fills) == 1 and fills[0]["profit"] == 6.0)


def test_secure_client_is_not_the_model_module():
    """icepath loads model/polymarket.py as `polymarket`. The order client is the package."""
    import polymarket as model_poly

    check("model file", str(model_poly.__file__).replace("\\", "/").endswith("model/polymarket.py"))
    check("model has no client", not hasattr(model_poly, "SecureClient"))
    books._SECURE_CLIENT = None
    client = books._load_secure_client()
    check("client class", getattr(client, "__name__", "") == "SecureClient")
    import polymarket as still

    check("model stays loaded", still is model_poly)
    check("cached", books._load_secure_client() is client)
    module_file = str(sys.modules[client.__module__].__file__ or "")
    check("class is not the model file", "model/polymarket.py" not in module_file.replace("\\", "/"))

    class Fake:
        wallet_type = "DEPOSIT_WALLET"

        def close(self):
            pass

        @classmethod
        def create(cls, private_key, wallet):
            return cls()

    books._SECURE_CLIENT = Fake
    os.environ["POLYMARKET_PRIVATE_KEY"] = "test-key"
    os.environ["POLYMARKET_FUNDER"] = "test-funder"
    try:
        opened = books.PolymarketBook()._client()
    except ImportError as error:
        raise SystemExit(f"model shadow: {error}")
    finally:
        os.environ.pop("POLYMARKET_PRIVATE_KEY", None)
        os.environ.pop("POLYMARKET_FUNDER", None)
        books._SECURE_CLIENT = client
    check("book used the loader", isinstance(opened, Fake))


def test_import_error_does_not_eat_the_strategy():
    """Goal 85's ImportError was marked seen, and the other bid had no row."""
    class Boom(Spy):
        def balance(self):
            self.calls.append("balance")
            raise ImportError("cannot import name 'SecureClient' from 'polymarket'")

    os.environ["BOT_ENABLED"] = "true"
    boom = Boom()
    now = datetime(2026, 12, 22, 1, 0, tzinfo=timezone.utc)
    row = _row(id="2026020547:resting bid:85", game_id="game", market="import")
    try:
        first = run.handle(_log(), row, config=_config(mode="live"), now=now, venue=boom)
        check("import logged", first["kind"] == "skip" and first["reason"] == "ImportError")
        saved = logbook.load()
        check("import is not finished", logbook.finished(saved, row["id"]) is False)
        check("import was not marked", row["id"] not in saved.get("seen"))
        second = run.handle(_log(), row, config=_config(mode="live"), now=now, venue=boom)
        check("import retried", boom.calls.count("balance") == 2)
        check("retry returned the same skip", second["reason"] == "ImportError")
        skips = [
            entry for entry in logbook.load()["entries"]
            if entry.get("paper_id") == row["id"] and entry.get("kind") == "skip"
        ]
        check("one import skip", len(skips) == 1)
        saved = logbook.load()
        saved["seen"] = ["2026020547:resting bid:85", "2026020498:road-b2b"]
        saved["entries"] = [entry for entry in saved["entries"] if entry.get("paper_id") != row["id"]]
        check("lost goal order can be tried", logbook.finished(saved, "2026020547:resting bid:85") is False)
        check("old pregame stays marked", logbook.finished(saved, "2026020498:road-b2b") is True)
    finally:
        os.environ.pop("BOT_ENABLED", None)


def test_a_crash_is_logged_and_can_be_retried():
    real = intent.build

    def boom(*args, **kwargs):
        raise RuntimeError("disk")

    intent.build = boom
    try:
        entry = hook.on_paper_bet(
            _log(),
            _row(id="2026020547:resting bid:86", game_id="game"),
            now=datetime(2026, 12, 22, 1, 0, tzinfo=timezone.utc),
        )
    finally:
        intent.build = real
    check("crash logged", entry["kind"] == "skip" and entry["reason"] == "RuntimeError")
    check("crash was not marked", "2026020547:resting bid:86" not in logbook.load().get("seen"))
    check("crash can be retried", logbook.finished(logbook.load(), "2026020547:resting bid:86") is False)


def _iso(stamp) -> str:
    return datetime.fromtimestamp(stamp, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class _Rejected(Exception):
    """Same shape as polymarket.RequestRejectedError. The name is the log line."""

    def __init__(self, message, *, status=None, code=None):
        super().__init__(message)
        self.status = status
        self.code = code


_Rejected.__name__ = "RequestRejectedError"


def _live_fill(paper_id, order_id, token, size, price, at):
    return {
        "kind": "live",
        "status": "open",
        "paper_id": paper_id,
        "strategy": "meeting visitor",
        "game_id": paper_id.split(":")[0],
        "side": "away",
        "market": "",
        "stake": 5,
        "size": size,
        "limit_price": price,
        "at": at,
        "day": "2026-12-17",
        "order": {
            "token_id": token,
            "price": price,
            "size": size,
            "side": "BUY",
            "order_type": "GTC",
            "post_only": True,
        },
        "result": {"order_id": order_id},
    }


def test_data_api_settles_last_nights_fills():
    """A resolved order is gone from the CLOB. The data API still has the fill and the fee."""
    funder = "0xaa77b24f7734d89f237edd7d23689aeb873617e2"
    islanders = "0x7e3afe0023e167a4b90b39a5970ee584756e4f16c95673b74a2a4c2aba5c446c"
    canucks = "0x9784a297a384597d57e5cd4f6e85af766971a6a111e3316d3ada3728d9335efc"
    tok_nyi = "tok-nyi"
    tok_van = "tok-van"
    nyi_at = 1797472068
    van_at = 1797472073
    activity = books.activity_url(funder)
    check("activity v2", activity.startswith("https://data-api.polymarket.com/v2/activity?"))
    check("activity user", f"user={funder}" in activity)
    parsed = books.position_rows({
        "data": [{
            "token_id": tok_nyi,
            "current_size": 16.0,
            "avg_price": 0.3,
            "entry_cost_usdc": 4.8,
            "entry_fees_usdc": 0.168,
            "total_cost_usdc": 4.968,
            "total_size": 16.0,
            "status": "REDEEMABLE",
            "first_entry_at": nyi_at,
        }],
    })
    check("v2 position fee", parsed[0]["entry_fees_usdc"] == 0.168 and parsed[0]["total_cost_usdc"] == 4.968)
    check("v2 position size", parsed[0]["size"] == 16.0 and parsed[0]["status"] == "REDEEMABLE")
    trades = books.activity_rows({
        "data": [
            {"type": "REDEEM", "token_id": tok_nyi, "size": 16, "price": 0, "side": "SELL"},
            {
                "type": "TRADE",
                "token_id": tok_van,
                "side": "BUY",
                "size": 15.0,
                "price": 0.32,
                "usdc_size": 4.9632,
                "timestamp": van_at,
            },
        ],
        "pagination": {"limit": 30, "offset": 0, "has_more": False, "next_cursor": None},
    })
    check("activity keeps the trade", len(trades) == 1 and trades[0]["usdc_size"] == 4.9632)

    nyi = _live_fill("2026020548:meeting-visitor", islanders, tok_nyi, 16, 0.30, _iso(nyi_at))
    van = _live_fill("2026020549:meeting-visitor", canucks, tok_van, 15, 0.32, _iso(van_at))
    check(
        "wallet loss",
        hook.live_profit(16, 0.30, False, total_cost=4.968) == -4.968
        and hook.live_profit(15, 0.32, False, fee=0.1632) == -4.9632
        and hook.live_profit(10, 0.40, True) == 6.0
        and hook.live_profit(10, 0.40, False) == -4.0,
    )
    fee_only = books.recover_match(van, [], trades)
    check(
        "activity fee is the wallet cost",
        fee_only["fee"] == 0.1632 and fee_only["total_cost"] == 4.9632,
    )
    held = {
        "token_id": tok_nyi,
        "current_size": 16.0,
        "total_size": 16.0,
        "avg_price": 0.3,
        "entry_fees_usdc": 0.168,
        "total_cost_usdc": 4.968,
        "status": "REDEEMABLE",
        "first_entry_at": nyi_at,
    }
    position_only = books.recover_match(nyi, [held], [])
    check(
        "position fee",
        position_only["status"] == "REDEEMABLE"
        and position_only["fee"] == 0.168
        and position_only["total_cost"] == 4.968,
    )
    check("redeemable is not resting", hook._still_open("REDEEMABLE") is False)
    check("live is resting", hook._still_open("LIVE") is True)
    scaled = dict(held)
    scaled["total_size"] = 32.0
    scaled["current_size"] = 32.0
    scaled["entry_fees_usdc"] = 0.336
    scaled["total_cost_usdc"] = 9.936
    trade = {
        "token_id": tok_nyi,
        "side": "BUY",
        "size": 16.0,
        "price": 0.30,
        "usdc_size": 4.968,
        "timestamp": nyi_at,
    }
    shared = books.recover_match(nyi, [scaled], [trade])
    check("fee scales with the fill", shared["fee"] == 0.168 and shared["total_cost"] == 4.968)
    wrong = _live_fill("other", "oid-other", "other-token", 16, 0.30, _iso(nyi_at))
    check("wrong token does not match", books.recover_match(wrong, [held], [trade]) is None)
    stale = _live_fill("stale", islanders, tok_nyi, 16, 0.30, _iso(nyi_at - 7 * 3600))
    check("old fill does not match", books.recover_match(stale, [held], [trade]) is None)

    saved = logbook.load()
    saved["entries"] = [nyi, van]
    logbook.save(saved)
    check("exposure held", risk.open_exposure(logbook.load()) == 10)

    class Client:
        wallet_type = "DEPOSIT_WALLET"

        def close(self):
            pass

        @classmethod
        def create(cls, private_key, wallet):
            return cls()

        def get_order(self, order_id):
            raise _Rejected(f"Order {order_id} not found", status=404, code="order_not_found")

    pages = {"activity": 0}

    def fake_get(url):
        check("data url is v2", "/v2/" in url and "status=" not in url)
        if "/v2/positions" in url:
            return {
                "data": [held, {
                    "token_id": tok_van,
                    "current_size": 15.0,
                    "total_size": 15.0,
                    "avg_price": 0.32,
                    "entry_fees_usdc": 0.1632,
                    "total_cost_usdc": 4.9632,
                    "status": "REDEEMABLE",
                    "first_entry_at": van_at,
                }],
                "pagination": {"next_cursor": None},
            }
        if "/v2/activity" in url:
            pages["activity"] += 1
            if "cursor=" not in url:
                return {
                    "data": [{
                        "type": "TRADE",
                        "token_id": tok_van,
                        "side": "BUY",
                        "size": 15.0,
                        "price": 0.32,
                        "usdc_size": 4.9632,
                        "timestamp": van_at,
                    }],
                    "pagination": {"limit": 100, "offset": 0, "has_more": True, "next_cursor": "p2"},
                }
            return {
                "data": [trade],
                "pagination": {"limit": 100, "offset": 100, "has_more": False, "next_cursor": None},
            }
        raise RuntimeError(f"unexpected {url}")

    saved_client = books._SECURE_CLIENT
    saved_get = books._get_public
    saved_env = {
        name: os.environ.get(name)
        for name in (
            "POLYMARKET_PRIVATE_KEY",
            "POLYMARKET_FUNDER",
            "POLYMARKET_RELAY_URL",
            "POLYMARKET_RELAY_TOKEN",
        )
    }
    books._SECURE_CLIENT = Client
    books._get_public = fake_get
    os.environ["POLYMARKET_PRIVATE_KEY"] = "test-key"
    os.environ["POLYMARKET_FUNDER"] = funder
    os.environ.pop("POLYMARKET_RELAY_URL", None)
    os.environ.pop("POLYMARKET_RELAY_TOKEN", None)
    hook._status_notes.clear()
    try:
        day = datetime(2026, 12, 17, 5, 0, tzinfo=timezone.utc)
        edges = [
            {"id": nyi["paper_id"], "status": "settled", "won": False, "strategy": "meeting visitor"},
            {"id": van["paper_id"], "status": "settled", "won": False, "strategy": "meeting visitor"},
        ]
        hook.settle_open({"edges": edges, "alerts": [], "games": {}}, now=day, venue=books.PolymarketBook())
    finally:
        books._SECURE_CLIENT = saved_client
        books._get_public = saved_get
        for name, value in saved_env.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
    saved = logbook.load()
    orders = {
        entry["paper_id"]: entry
        for entry in saved["entries"]
        if entry.get("kind") == "live"
    }
    check("islanders settled", orders[nyi["paper_id"]]["status"] == "settled")
    check("islanders loss", orders[nyi["paper_id"]]["profit"] == -4.968)
    check("canucks settled", orders[van["paper_id"]]["status"] == "settled")
    check("canucks loss", orders[van["paper_id"]]["profit"] == -4.9632)
    check("exposure freed", risk.open_exposure(saved) == 0)
    check("activity pages", pages["activity"] >= 2)

    def gone(url):
        raise RuntimeError("Polymarket data HTTP 410")

    books._get_public = gone
    books._SECURE_CLIENT = Client
    os.environ["POLYMARKET_PRIVATE_KEY"] = "test-key"
    os.environ["POLYMARKET_FUNDER"] = funder
    try:
        try:
            books.PolymarketBook().order_status(islanders)
            raise SystemExit("410 was accepted")
        except books.OrderStatusError as error:
            text = str(error)
            check("410 is named", "410" in text and "RequestRejectedError" in text)
            check("order id is not a dumped key", islanders not in text)
    finally:
        books._SECURE_CLIENT = saved_client
        books._get_public = saved_get
        for name, value in saved_env.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    class Bare(Spy):
        def order_status(self, order_id):
            raise _Rejected(f"Order {order_id} not found", status=404)

    real_lookup = books.lookup_fill

    def found_fill(entry, getter=None, environ=None):
        return {
            "size_matched": 16,
            "fill_price": 0.30,
            "status": "MATCHED",
            "fee": 0.168,
            "total_cost": 4.968,
        }

    books.lookup_fill = found_fill
    try:
        match = hook._match(Bare(), nyi)
    finally:
        books.lookup_fill = real_lookup
    check("hook reads the data api", match["total_cost"] == 4.968 and match["fee"] == 0.168)

    graded = _live_fill("fee:meeting-visitor", "oid-fee", tok_nyi, 16, 0.30, _iso(nyi_at))
    graded["game_id"] = "fee-game"
    saved = logbook.load()
    saved["entries"].append(graded)
    logbook.save(saved)

    class Priced(Spy):
        def order_status(self, order_id):
            return {
                "size_matched": 16,
                "fill_price": 0.30,
                "status": "MATCHED",
                "fee": 0.168,
                "total_cost": 4.968,
            }

    hook.sync_orders(
        {"goals": []},
        [{"id": "fee-game", "gameState": "FINAL", "homeTeam": {"score": 4}, "awayTeam": {"score": 2}}],
        nyi_at + 10_000,
        venue=Priced(),
    )
    fee_row = next(
        entry for entry in logbook.load()["entries"]
        if entry.get("paper_id") == "fee:meeting-visitor" and entry.get("kind") == "live"
    )
    check("final grade keeps the fee", fee_row["status"] == "settled" and fee_row["profit"] == -4.968)


def test_order_status_throttles_and_redacts():
    """Seventy polls of one dead order print once, and a key does not."""
    hook._status_notes.clear()
    caught = io.StringIO()
    with redirect_stdout(caught):
        for offset in range(70):
            hook._note_status_failure(
                "oid-repeat",
                _Rejected("Order down", status=404, code="order_not_found"),
                now=1_000 + offset,
            )
        hook._note_status_failure(
            "oid-repeat",
            _Rejected("Order down", status=404, code="order_not_found"),
            now=1_000 + hook.STATUS_GAP,
        )
    lines = [line for line in caught.getvalue().splitlines() if line.startswith("order status failed:")]
    check("throttled", len(lines) == 2)
    check("throttle names the error", "RequestRejectedError" in lines[0] and "404" in lines[0])
    os.environ["POLYMARKET_PRIVATE_KEY"] = "super-secret-key"
    try:
        text = books.public_failure(RuntimeError("leaked super-secret-key and 0x" + ("ab" * 32)))
    finally:
        os.environ.pop("POLYMARKET_PRIVATE_KEY", None)
    check("secret redacted", "super-secret-key" not in text and "0x[redacted]" in text)
    funder = "0xaa77b24f7734d89f237edd7d23689aeb873617e2"
    check("funder stays", funder in books.public_failure(RuntimeError(f"wallet {funder}")))
    hook._status_notes.clear()


def test_proof_names_the_hosts():
    """ESPN 403 is a warning. Any other host that fails is a failure. The import is the loader."""
    warned = dict(prove.probe_hosts(lambda url: 403 if "espn" in url else 200))
    check("espn warn", warned["espn"] == "WARN HTTP 403")
    check("other hosts pass", warned["nhl"] == "PASS" and warned["clob"] == "PASS" and warned["kalshi"] == "PASS")
    failed = dict(prove.probe_hosts(lambda url: 500 if "kalshi" in url else 200))
    check("kalshi fail", failed["kalshi"] == "FAIL HTTP 500")

    def boom(url):
        if "nhle.com" in url:
            raise TimeoutError("timed out")
        return 200

    down = dict(prove.probe_hosts(boom))
    check("nhl timeout", down["nhl"].startswith("FAIL"))
    ok, detail = prove.check_client_import()
    check("proof import", ok is True and detail == "PASS")


def main():
    folder = tempfile.mkdtemp(prefix="ice-bot-test-")
    _use(folder)
    test_config_starts_empty()
    test_price_never_worse_than_paper()
    shadow.quote = _quiet_book
    test_dry_run_does_not_call_the_venue()
    test_settled_paper_loss_is_scaled()
    test_shadow_records_the_book_and_never_orders()
    test_cross_and_decided_market_are_not_sent()
    test_live_calls_the_venue_only_when_allowed()
    test_kill_switch()
    test_allowlist()
    test_risk_caps()
    test_hook_cannot_break_the_watcher()
    test_geoblock_and_kalshi_live()
    test_secure_client_is_not_the_model_module()
    test_import_error_does_not_eat_the_strategy()
    test_a_crash_is_logged_and_can_be_retried()
    folder = tempfile.mkdtemp(prefix="ice-bot-live-")
    _use(folder)
    shadow.quote = _quiet_book
    try:
        test_action_time_emits_once()
        test_jump_emits_when_detected()
        test_jump_suppressed_when_goal_time_is_missing()
        test_cancel_on_window_and_overturn()
        test_live_pnl_uses_the_fill()
        test_final_score_settles_without_paper()
    finally:
        os.environ.pop("BOT_ENABLED", None)
    folder = tempfile.mkdtemp(prefix="ice-bot-settle-")
    _use(folder)
    test_data_api_settles_last_nights_fills()
    test_order_status_throttles_and_redacts()
    test_proof_names_the_hosts()
    print("bot checks passed")


if __name__ == "__main__":
    main()
