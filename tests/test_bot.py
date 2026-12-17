"""Risk caps, the kill switch, the allowlist, dry-run, and the paper price."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if str(_ice_root) not in sys.path:
    sys.path.insert(0, str(_ice_root))
import icepath  # noqa: F401

import os
import sys
import tempfile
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
    rows = books.position_rows({
        "data": [{"token_id": "tok", "current_size": 3, "size": 9}],
    })
    check("position token", rows == [{"token_id": "tok", "size": 3}])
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


NYI_TOKEN = "nyi-token"
VAN_TOKEN = "van-token"
NYI_ORDER = "0x7e3afe0023e167a4b90b39a5970ee584756e4f16c95673b74a2a4c2aba5c446c"
VAN_ORDER = "0x9784a297a384597d57e5cd4f6e85af766971a6a111e3316d3ada3728d9335efc"
NYI_AT = 1797472068
VAN_AT = 1797472073


def _iso(stamp):
    return datetime.fromtimestamp(stamp, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _nyi_position():
    return {
        "proxy_wallet": "0xaa77",
        "token_id": NYI_TOKEN,
        "current_size": 16.0,
        "avg_price": 0.3,
        "entry_cost_usdc": 4.8,
        "entry_fees_usdc": 0.168,
        "total_cost_usdc": 4.968,
        "current_price": 0.0,
        "current_value": 0.0,
        "total_size": 16.0,
        "realized_pnl": -0.168,
        "unrealized_pnl": -4.8,
        "total_pnl": -4.968,
        "status": "REDEEMABLE",
        "redeemable": True,
        "slug": "nhl-nyi-col-2026-12-16",
        "outcome": "Islanders",
        "first_entry_at": NYI_AT,
    }


def _van_position():
    return {
        "proxy_wallet": "0xaa77",
        "token_id": VAN_TOKEN,
        "current_size": 15.0,
        "avg_price": 0.32,
        "entry_cost_usdc": 4.8,
        "entry_fees_usdc": 0.1632,
        "total_cost_usdc": 4.9632,
        "current_price": 0.0,
        "current_value": 0.0,
        "total_size": 15.0,
        "total_pnl": -4.9632,
        "status": "REDEEMABLE",
        "redeemable": True,
        "slug": "nhl-van-ana-2026-12-16",
        "outcome": "Canucks",
        "first_entry_at": VAN_AT,
    }


def _activity():
    return [
        {
            "proxy_wallet": "0xaa77",
            "timestamp": VAN_AT,
            "type": "TRADE",
            "size": 15.0,
            "usdc_size": 4.9632,
            "price": 0.32,
            "token_id": VAN_TOKEN,
            "side": "BUY",
            "slug": "nhl-van-ana-2026-12-16",
            "outcome": "Canucks",
        },
        {
            "timestamp": NYI_AT,
            "type": "TRADE",
            "size": 16.0,
            "usdc_size": 4.968,
            "price": 0.3,
            "token_id": NYI_TOKEN,
            "side": "BUY",
        },
        {
            "timestamp": NYI_AT - 8 * 3600,
            "type": "TRADE",
            "size": 16.0,
            "usdc_size": 4.0,
            "price": 0.25,
            "token_id": NYI_TOKEN,
            "side": "SELL",
        },
    ]


def _fill_entry(paper_id, order_id, token, size, price, stamp, stake):
    return {
        "kind": "live",
        "status": "open",
        "at": _iso(stamp),
        "paper_id": paper_id,
        "strategy": "meeting-visitor",
        "game_id": paper_id.split(":")[0],
        "market": "",
        "stake": stake,
        "size": size,
        "limit_price": price,
        "market_id": token,
        "order": {"token_id": token, "side": "BUY", "size": size, "price": price},
        "result": {"order_id": order_id},
        "day": "2026-12-17",
    }


class _Rejected(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.status = 400
        self.code = "order_matched"


# The class name is what status_rejected matches. The base stays Exception.
_Rejected.__name__ = "RequestRejectedError"


def test_data_api_v2_parses_fees_and_matches_the_fill():
    """v2 pages carry the wallet cost. A bare list is the retired shape."""
    url = books.positions_url("0xabc")
    check("positions stay v2", url.startswith("https://data-api.polymarket.com/v2/positions?"))
    check("positions are not filtered open", "status=" not in url)
    check("activity v2", books.activity_url("0xabc").startswith("https://data-api.polymarket.com/v2/activity?"))
    check("activity cursor", "cursor=c2" in books.activity_url("0xabc", cursor="c2"))
    try:
        books.position_rows([{"token_id": "tok", "current_size": 1}])
        raise SystemExit("a bare position list was accepted")
    except RuntimeError as error:
        check("bare list refused", "v2" in str(error))
    try:
        books.activity_rows({"rows": []})
        raise SystemExit("a v1 activity object was accepted")
    except RuntimeError as error:
        check("activity page refused", "v2" in str(error))

    positions = books.position_rows({
        "data": [_nyi_position(), _van_position(), {"token_id": "other", "current_size": 4}],
        "pagination": {"limit": 500, "offset": 0, "has_more": False, "next_cursor": None},
    })
    nyi = positions[0]
    check("nyi size", nyi["size"] == 16 and nyi["token_id"] == NYI_TOKEN)
    check("nyi fee", nyi["fee"] == 0.168 and nyi["total_cost"] == 4.968)
    check("nyi price", nyi["avg_price"] == 0.3 and nyi["status"] == "REDEEMABLE")
    trades = books.activity_rows({"data": _activity(), "pagination": {"next_cursor": None}})
    check("trade cost", trades[0]["total_cost"] == 4.9632 and trades[0]["side"] == "BUY")

    nyi_entry = _fill_entry("2026020548:meeting-visitor", NYI_ORDER, NYI_TOKEN, 16, 0.30, NYI_AT, 4.968)
    van_entry = _fill_entry("2026020549:meeting-visitor", VAN_ORDER, VAN_TOKEN, 15, 0.32, VAN_AT, 4.9632)
    nyi_fill = books.match_fill(nyi_entry, positions, trades)
    van_fill = books.match_fill(van_entry, positions, trades)
    check("nyi matched", nyi_fill["size_matched"] == 16 and nyi_fill["fill_price"] == 0.3)
    check("nyi wallet cost", nyi_fill["fee"] == 0.168 and nyi_fill["total_cost"] == 4.968)
    check("van wallet cost", van_fill["size_matched"] == 15 and van_fill["total_cost"] == 4.9632)
    check("matched status", nyi_fill["status"] == "MATCHED")
    trade_only = books.match_fill(nyi_entry, [], trades)
    check("trade fee", trade_only["fee"] == 0.168 and trade_only["total_cost"] == 4.968)
    conflict = books.match_fill(
        nyi_entry,
        positions,
        [{"token_id": NYI_TOKEN, "side": "SELL", "size": 16, "price": 0.3, "timestamp": NYI_AT, "type": "TRADE"}],
    )
    check("other side is not our fill", conflict is None)
    partial = books.match_fill(
        nyi_entry,
        [{"token_id": NYI_TOKEN, "size": 10, "avg_price": 0.3, "fee": 0.1, "total_cost": 3.1, "first_entry_at": NYI_AT}],
        [],
    )
    check("one candidate is a partial", partial["size_matched"] == 10 and partial["total_cost"] == 3.1)

    check("loss is the wallet cost", hook.live_profit(16, 0.30, False, total_cost=4.968) == -4.968)
    check("other loss", hook.live_profit(15, 0.32, False, total_cost=4.9632) == -4.9632)
    check("win pays the shares", hook.live_profit(16, 0.30, True, total_cost=4.968) == 11.032)
    check("fee without a total", hook.live_profit(16, 0.30, False, fee=0.168) == -4.968)
    check("old profit is unchanged", hook.live_profit(10, 0.40, True) == 6.0)
    check("old loss is unchanged", hook.live_profit(10, 0.40, False) == -4.0)

    timeout = TimeoutError("slow")
    check("a timeout is not a resolved order", books.status_rejected(timeout) is False)
    missing = TimeoutError("missing")
    missing.status = 404
    check("404 falls back", books.status_rejected(missing) is True)
    check("rejected falls back", books.status_rejected(_Rejected("order matched")) is True)
    saved_key = os.environ.get("POLYMARKET_PRIVATE_KEY")
    os.environ["POLYMARKET_PRIVATE_KEY"] = "supersecretvalue"
    try:
        shown = books.public_error(RuntimeError("leaked supersecretvalue status"))
    finally:
        if saved_key is None:
            os.environ.pop("POLYMARKET_PRIVATE_KEY", None)
        else:
            os.environ["POLYMARKET_PRIVATE_KEY"] = saved_key
    check("the key is not in the log", "supersecretvalue" not in shown and "[redacted]" in shown)

    roots = [Path(__file__).resolve().parents[1] / "bot", Path(__file__).resolve().parents[1] / "watcher"]
    retired = []
    for root in roots:
        for path in root.rglob("*.py"):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if "data-api.polymarket.com/" in line and "/v2/" not in line:
                    retired.append(f"{path.name}:{number}")
    check("no retired data url", retired == [])


def _hold_env(names):
    return {name: os.environ.get(name) for name in names}


def _restore_env(saved):
    for name, value in saved.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value


def test_rejected_order_settles_and_does_not_spam():
    """get_order refuses a matched order. v2 still settles it, and the log says so once."""
    import io
    from contextlib import redirect_stdout

    class Client:
        wallet_type = "DEPOSIT_WALLET"

        def __init__(self, mode):
            self.mode = mode

        def get_order(self, order_id=None):
            if self.mode == "timeout":
                raise TimeoutError("slow")
            if self.mode == "ok":
                return {
                    "size_matched": 16,
                    "fill_price": 0.30,
                    "status": "MATCHED",
                    "fee": 0.168,
                    "total_cost": 4.968,
                }
            secret = os.environ.get("POLYMARKET_PRIVATE_KEY") or ""
            Client.reads += 1
            raise _Rejected(f"order {order_id} matched {secret} req-{Client.reads}")

        def close(self):
            return None

        @classmethod
        def create(cls, private_key=None, wallet=None):
            del private_key, wallet
            return cls(cls.mode)

    Client.mode = "rejected"
    Client.reads = 0
    saved_client = books._SECURE_CLIENT
    saved_env = _hold_env([
        "POLYMARKET_PRIVATE_KEY",
        "POLYMARKET_FUNDER",
        "POLYMARKET_RELAY_URL",
        "POLYMARKET_RELAY_TOKEN",
    ])
    real_get = books._get_public
    calls = []

    def pages(url):
        calls.append(url)
        if "/v2/positions" in url:
            if "cursor=" in url:
                return {"data": [_van_position()], "pagination": {"next_cursor": None}}
            return {
                "data": [_nyi_position(), {"token_id": "other", "current_size": 9}],
                "pagination": {"next_cursor": "c2", "has_more": True},
            }
        if "/v2/activity" in url:
            return {"data": _activity(), "pagination": {"next_cursor": None}}
        raise AssertionError(url)

    def gone(url):
        calls.append(url)
        raise RuntimeError("Polymarket data HTTP 410")

    books._SECURE_CLIENT = Client
    os.environ["POLYMARKET_PRIVATE_KEY"] = "supersecretvalue"
    os.environ["POLYMARKET_FUNDER"] = "0xaa77b24f7734d89f237edd7d23689aeb873617e2"
    os.environ.pop("POLYMARKET_RELAY_URL", None)
    os.environ.pop("POLYMARKET_RELAY_TOKEN", None)
    hook._STATUS_SEEN.clear()
    try:
        books._get_public = pages
        calls.clear()
        found = books.PolymarketBook().order_status(NYI_ORDER, entry=_fill_entry(
            "2026020548:meeting-visitor", NYI_ORDER, NYI_TOKEN, 16, 0.30, NYI_AT, 4.968,
        ))
        check("fallback size", found["size_matched"] == 16 and found["total_cost"] == 4.968)
        check("fallback used v2", any("/v2/positions" in url and "status=" not in url for url in calls))
        check("fallback followed the cursor", any("cursor=c2" in url for url in calls))

        Client.mode = "ok"
        calls.clear()
        direct = books.PolymarketBook().order_status("oid-direct")
        check("a live order skips the data api", direct["size_matched"] == 16 and calls == [])

        Client.mode = "timeout"
        calls.clear()
        try:
            books.PolymarketBook().order_status("oid-slow")
            raise SystemExit("a timeout was swallowed")
        except TimeoutError:
            check("a timeout does not fetch positions", calls == [])

        Client.mode = "rejected"
        books._get_public = gone
        calls.clear()
        nyi = _fill_entry("2026020548:meeting-visitor", NYI_ORDER, NYI_TOKEN, 16, 0.30, NYI_AT, 4.968)
        van = _fill_entry("2026020549:meeting-visitor", VAN_ORDER, VAN_TOKEN, 15, 0.32, VAN_AT, 4.9632)
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            for _ in range(70):
                check("nyi stays unread", hook._match(books.PolymarketBook(), nyi) is None)
                check("van stays unread", hook._match(books.PolymarketBook(), van) is None)
        lines = [line for line in buffer.getvalue().splitlines() if "order status failed" in line]
        check("one line per order", len(lines) == 2)
        check("the order ids are in the line", NYI_ORDER in lines[0] and VAN_ORDER in lines[1])
        check("the error is named", all("RequestRejectedError" in line and "HTTP 410" in line for line in lines))
        check("the code is named", all("code=order_matched" in line for line in lines))
        check("the key is not printed", all("supersecretvalue" not in line for line in lines))

        books._get_public = pages
        saved = logbook.load()
        saved["entries"] = [
            _fill_entry("2026020548:meeting-visitor", NYI_ORDER, NYI_TOKEN, 16, 0.30, NYI_AT, 4.968),
            _fill_entry("2026020549:meeting-visitor", VAN_ORDER, VAN_TOKEN, 15, 0.32, VAN_AT, 4.9632),
        ]
        logbook.save(saved)
        paper = {"edges": [
            {"id": "2026020548:meeting-visitor", "status": "settled", "won": False, "strategy": "meeting-visitor"},
            {"id": "2026020549:meeting-visitor", "status": "settled", "won": False, "strategy": "meeting-visitor"},
        ], "alerts": [], "games": {}}
        hook.settle_open(paper, now=datetime(2026, 12, 17, 5, 0, tzinfo=timezone.utc), venue=books.PolymarketBook())
        saved = logbook.load()
        orders = {
            entry["paper_id"]: entry
            for entry in saved["entries"]
            if entry.get("kind") == "live"
        }
        fills = {
            entry["paper_id"]: entry
            for entry in saved["entries"]
            if entry.get("kind") == "fill"
        }
        check("nyi settled", orders["2026020548:meeting-visitor"]["status"] == "settled")
        check("van settled", orders["2026020549:meeting-visitor"]["status"] == "settled")
        check("nyi loss", orders["2026020548:meeting-visitor"]["profit"] == -4.968)
        check("van loss", orders["2026020549:meeting-visitor"]["profit"] == -4.9632)
        check("nyi fee stored", fills["2026020548:meeting-visitor"]["fee"] == 0.168)
        check("van fee stored", fills["2026020549:meeting-visitor"]["fee"] == 0.1632)
        check("exposure is free", risk.open_exposure(saved) == 0)
    finally:
        books._get_public = real_get
        books._SECURE_CLIENT = saved_client
        _restore_env(saved_env)
        hook._STATUS_SEEN.clear()


def _proof_client(path):
    import types

    name = "proof_client_mod"
    module = types.ModuleType(name)
    module.__file__ = path
    sys.modules[name] = module

    class SecureClient:
        @staticmethod
        def create(private_key=None, wallet=None):
            del private_key, wallet
            raise AssertionError("create was called")

        def close(self):
            return None

    SecureClient.__module__ = name
    return SecureClient


def test_purged_unfilled_order_is_cancelled():
    """A 404 with no Data API v2 fill is a cancel. A 401 or 500 still raises."""

    class Client:
        wallet_type = "DEPOSIT_WALLET"
        mode = "missing"

        def get_order(self, order_id=None):
            if Client.mode == "missing":
                raise _Missing(f"Order {order_id} not found")
            if Client.mode == "denied":
                error = _Rejected("unauthorized")
                error.status = 401
                raise error
            if Client.mode == "down":
                error = _Rejected("unavailable")
                error.status = 500
                raise error
            if Client.mode == "forbidden":
                error = _Rejected("forbidden")
                error.status = 403
                raise error
            raise _Rejected(f"order {order_id} matched")

        def close(self):
            return None

        @classmethod
        def create(cls, private_key=None, wallet=None):
            del private_key, wallet
            return cls()

    class _Missing(_Rejected):
        def __init__(self, message):
            super().__init__(message)
            self.status = 404

    _Missing.__name__ = "RequestRejectedError"
    saved_client = books._SECURE_CLIENT
    saved_env = _hold_env([
        "POLYMARKET_PRIVATE_KEY",
        "POLYMARKET_FUNDER",
        "POLYMARKET_RELAY_URL",
        "POLYMARKET_RELAY_TOKEN",
    ])
    real_get = books._get_public
    calls = []
    pages = {"positions": [], "activity": []}

    def fetch(url):
        calls.append(url)
        if "/v2/positions" in url:
            return {"data": pages["positions"], "pagination": {"next_cursor": None}}
        if "/v2/activity" in url:
            return {"data": pages["activity"], "pagination": {"next_cursor": None}}
        raise AssertionError(url)

    def gone(url):
        calls.append(url)
        raise RuntimeError("Polymarket data HTTP 410")

    entry = _fill_entry(
        "2026020548:resting bid 6c", "0x75e224", NYI_TOKEN, 16, 0.30, NYI_AT, 4.968,
    )
    books._SECURE_CLIENT = Client
    os.environ["POLYMARKET_PRIVATE_KEY"] = "supersecretvalue"
    os.environ["POLYMARKET_FUNDER"] = "0xaa77b24f7734d89f237edd7d23689aeb873617e2"
    os.environ.pop("POLYMARKET_RELAY_URL", None)
    os.environ.pop("POLYMARKET_RELAY_TOKEN", None)
    try:
        books._get_public = fetch
        missing = _Missing("Order 0x75e224 not found")
        check("404 is a dropped order", books.order_not_found(missing) is True)
        named = _Rejected("Order 0x75e224 not found")
        named.status = None
        check("not found without a code", books.order_not_found(named) is True)
        check("a matched reject is not a drop", books.order_not_found(_Rejected("order matched")) is False)
        denied = _Rejected("unauthorized")
        denied.status = 401
        check("401 is not a drop", books.order_not_found(denied) is False)
        down = _Rejected("unavailable")
        down.status = 500
        check("500 is not a drop", books.order_not_found(down) is False)
        noisy = _Rejected("Order 0x75e224 not found")
        noisy.status = 500
        check("500 not found is not a drop", books.order_not_found(noisy) is False)

        calls.clear()
        found = books.PolymarketBook().order_status("0x75e224", entry=entry)
        check("purged shape", found == {"status": "cancelled", "size_matched": 0.0, "fill_price": None})
        check("purged read positions", any("/v2/positions" in url for url in calls))
        check("purged read activity", any("/v2/activity" in url for url in calls))

        calls.clear()
        pages["positions"] = [_van_position()]
        pages["activity"] = [_activity()[0]]
        other = books.PolymarketBook().order_status("0x75e224", entry=entry)
        check("another token is not a fill", other["size_matched"] == 0.0 and other["status"] == "cancelled")
        check("the other token was fetched", calls != [])

        pages["positions"] = [_nyi_position()]
        pages["activity"] = _activity()
        filled = books.PolymarketBook().order_status("0x75e224", entry=entry)
        check("a 404 that filled still settles", filled["size_matched"] == 16 and filled["status"] == "MATCHED")
        check("a 404 fill keeps the fee", filled["total_cost"] == 4.968)

        pages["positions"] = []
        pages["activity"] = []
        for mode, code in (("denied", 401), ("forbidden", 403), ("down", 500)):
            Client.mode = mode
            try:
                books.PolymarketBook().order_status("0x75e224", entry=entry)
                raise SystemExit(f"HTTP {code} was treated as cancelled")
            except Exception as error:
                check(f"{code} still raises", type(error).__name__ == "RequestRejectedError")
                check(f"{code} keeps its status", getattr(error, "status", None) == code)

        Client.mode = "matched"
        try:
            books.PolymarketBook().order_status("0x75e224", entry=entry)
            raise SystemExit("a matched reject with no fill was cancelled")
        except Exception as error:
            check("matched reject still raises", type(error).__name__ == "RequestRejectedError")
            check("matched reject is not a 404", getattr(error, "status", None) == 400)

        Client.mode = "missing"
        books._get_public = gone
        try:
            books.PolymarketBook().order_status("0x75e224", entry=entry)
            raise SystemExit("a broken data api became a cancel")
        except RuntimeError as error:
            text = str(error)
            check("a broken fallback still raises", "not found" in text and "HTTP 410" in text)
    finally:
        books._get_public = real_get
        books._SECURE_CLIENT = saved_client
        _restore_env(saved_env)


def test_proof_checks_the_path_without_trading():
    """Hosts, the client shadow, v2 positions, and an order read. No order is posted."""
    import io
    from contextlib import redirect_stdout

    rows = prove.reachability(lambda url: 403 if "espn" in url else 200, day="2026-12-17")
    by_name = {row["name"]: row for row in rows}
    check("nhl answers", by_name["nhl"]["line"] == "PASS 200" and by_name["nhl"]["fail"] is False)
    check("nhl day", "2026-12-17" in by_name["nhl"]["url"])
    check("clob answers", by_name["clob"]["line"] == "PASS 200")
    check("kalshi answers", by_name["kalshi"]["fail"] is False)
    check("espn 403 is a warning", by_name["espn"]["line"] == "WARN 403" and by_name["espn"]["fail"] is False)
    down = prove.reachability(lambda url: 503 if "nhle.com" in url else 200)
    nhl = next(row for row in down if row["name"] == "nhl")
    check("nhl failure", nhl["fail"] is True and nhl["line"] == "FAIL 503")
    check("a failure outranks a block", prove.exit_code(True, True, True) == 1)
    check("missing secrets", prove.exit_code(True, False, True) == 2)
    check("geoblock exit", prove.exit_code(True, False, False) == 3)
    check("clear exit", prove.exit_code(False, False, False) == 0)

    shadow = _proof_client("/opt/ice/model/polymarket.py")
    try:
        prove.check_client(lambda: shadow)
        raise SystemExit("the model module was accepted as the client")
    except RuntimeError as error:
        check("shadow refused", "shadowed" in str(error))
    loaded = prove.check_client(lambda: _proof_client("/tmp/site-packages/polymarket/__init__.py"))
    check("client accepted", loaded.__name__ == "SecureClient")

    log = {"entries": [
        {"at": "2026-12-17T01:00:00Z", "result": {"order_id": "old"}, "kind": "live"},
        {"at": "2026-12-17T03:00:00Z", "kind": "skip"},
        {"at": "2026-12-17T02:00:00Z", "result": {"order_id": NYI_ORDER}, "kind": "live"},
    ]}
    check("latest order", prove.latest_order_id(log) == NYI_ORDER)
    check("no order", prove.latest_order_id({"entries": []}) == "")
    check("no cancelled order", prove.cancelled_order_id(log) == "")
    preferred = {"entries": [
        {"at": "2026-12-17T04:00:00Z", "kind": "live", "status": "cancelled", "reason": "unfilled",
         "result": {"order_id": "0x75e224", "status": "live"}},
        {"at": "2026-12-17T01:00:00Z", "kind": "live", "status": "open",
         "result": {"order_id": "0xopen", "status": "live"}},
        {"at": "2026-12-17T02:00:00Z", "kind": "live", "status": "open",
         "result": {"order_id": NYI_ORDER, "status": "matched"}},
        {"at": "2026-12-17T03:00:00Z", "kind": "dry-run", "status": "open",
         "result": {"order_id": "0xdry", "status": "matched"}},
    ]}
    check("proof prefers the matched order", prove.latest_order_id(preferred) == NYI_ORDER)
    check("proof names the cancelled order", prove.cancelled_order_id(preferred) == "0x75e224")
    only_cancel = {"entries": [
        {"at": "2026-12-17T04:00:00Z", "kind": "live", "status": "cancelled",
         "result": {"order_id": "0x75e224", "status": "live"}},
    ]}
    check("a cancelled order is still read", prove.latest_order_id(only_cancel) == "0x75e224")

    class Ready:
        def positions(self):
            return [{"token_id": NYI_TOKEN, "size": 16}]

        def order_status(self, order_id):
            return {"size_matched": 16, "fill_price": 0.3, "status": "MATCHED", "total_cost": 4.968}

    check("settlement read", prove._settlement(Ready(), NYI_ORDER) is True)
    check("no order is a skip", prove._settlement(Ready(), "") is True)

    class Split:
        def positions(self):
            return []

        def order_status(self, order_id):
            if order_id == "0x75e224":
                return {"status": "cancelled", "size_matched": 0.0, "fill_price": None}
            return {"size_matched": 16, "fill_price": 0.3, "status": "MATCHED"}

    check("fill and cancel both pass", prove._settlement(Split(), NYI_ORDER, "0x75e224") is True)

    class FilledCancel:
        def positions(self):
            return []

        def order_status(self, order_id):
            del order_id
            return {"status": "cancelled", "size_matched": 4, "fill_price": 0.3}

    check("a cancelled fill fails the proof", prove._settlement(FilledCancel(), "0x75e224", "0x75e224") is False)

    class Gone:
        def positions(self):
            raise RuntimeError("Polymarket data HTTP 410")

    check("410 fails the proof", prove._settlement(Gone(), NYI_ORDER) is False)

    real_geo = route.OrderRoute.geoblock
    route.OrderRoute.geoblock = lambda self: {"blocked": False, "country": "UA", "region": "30"}
    try:
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            missing = prove.main(
                environ={},
                opener=lambda url: 200,
                loader=lambda: _proof_client("/tmp/site-packages/polymarket/__init__.py"),
            )
        text = buffer.getvalue()
        check("missing secrets exit", missing == 2)
        check("missing secrets named", "POLYMARKET_PRIVATE_KEY" in text and "client PASS" in text)
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            failed = prove.main(
                environ={},
                opener=lambda url: 503 if "nhle.com" in url else 200,
                loader=lambda: _proof_client("/tmp/site-packages/polymarket/__init__.py"),
            )
        check("a down host fails", failed == 1 and "FAIL 503" in buffer.getvalue())
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            shadowed = prove.main(
                environ={},
                opener=lambda url: 200,
                loader=lambda: _proof_client("/opt/ice/model/polymarket.py"),
            )
        check("a shadow fails the proof", shadowed == 1 and "client FAIL" in buffer.getvalue())
    finally:
        route.OrderRoute.geoblock = real_geo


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
    test_data_api_v2_parses_fees_and_matches_the_fill()
    test_proof_checks_the_path_without_trading()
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
        test_rejected_order_settles_and_does_not_spam()
        test_purged_unfilled_order_is_cancelled()
    finally:
        os.environ.pop("BOT_ENABLED", None)
    print("bot checks passed")


if __name__ == "__main__":
    main()
