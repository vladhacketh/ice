"""Risk caps, the kill switch, the allowlist, dry-run, and the paper price."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if str(_ice_root) not in sys.path:
    sys.path.insert(0, str(_ice_root))
import icepath  # noqa: F401

import os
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
    print("bot checks passed")


if __name__ == "__main__":
    main()
