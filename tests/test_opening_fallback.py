"""A missing opening price is filled before a goal, or the webhook is told.

Utah at Colorado on 15 December 2026 had no Polymarket print in the six
hours before puck drop. The only history point on the puck minute is not
an opening. Kalshi's price at the drop is, and a book that is still empty
one minute later is an error.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import alert
import kalshi
import webhook

PUCK = 1797300000  # 2026-12-15T02:00:00Z, Utah at Colorado


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def game():
    return {
        "id": 2026020534,
        "gameType": 2,
        "gameState": "LIVE",
        "gameDate": "2026-12-14",
        "startTimeUTC": "2026-12-15T02:00:00Z",
        "awayTeam": {"abbrev": "UTA"},
        "homeTeam": {"abbrev": "COL"},
    }


def blank():
    return {
        "games": {
            "2026020534": {
                "game_id": 2026020534,
                "away": "UTA",
                "home": "COL",
                "date": "2026-12-14",
                "start": "2026-12-15T02:00:00Z",
                "token": "home-token",
                "ticker": "KXNHLGAME-26DEC14UTACOL-COL",
                "espn_id": "1",
            }
        }
    }


class _Stub:
    def __init__(self, points, wider, kalshi_price, book=None):
        self.points = points
        self.wider = wider
        self.kalshi_price = kalshi_price
        self.book = book
        self.wider_calls = []
        self.book_calls = []
        self.old_points = alert.paper._poly_points
        self.old_wider = alert._poly_fallback_points
        self.old_kalshi = alert._kalshi_open_price
        self.old_book = alert._fetch_book

    def __enter__(self):
        alert.paper._poly_points = lambda token, start, end: list(self.points)
        def wider(token, puck):
            self.wider_calls.append(token)
            return list(self.wider)
        def book(token):
            self.book_calls.append(token)
            return self.book
        alert._poly_fallback_points = wider
        alert._kalshi_open_price = lambda ticker, puck: self.kalshi_price
        alert._fetch_book = book
        return self

    def __exit__(self, *args):
        alert.paper._poly_points = self.old_points
        alert._poly_fallback_points = self.old_wider
        alert._kalshi_open_price = self.old_kalshi
        alert._fetch_book = self.old_book


def test_a_hole_does_not_use_the_puck_minute_and_kalshi_fills_the_model():
    """The live 6-hour read is only a 0.785 print stamped on the puck.

    The day of history has the same print after eight hours of silence.
    That is not the opening. Kalshi's 0.60 at the drop is, so a goal is
    not skipped, and Polymarket is the book named on the error.
    """
    posted = []

    def fake_error(where, message, game=None, book=None):
        posted.append({"where": where, "message": message, "game": game, "book": book})

    old = webhook.error
    webhook.error = fake_error
    try:
        with _Stub([(PUCK, 0.785)], [(PUCK - 8 * 3600, 0.585), (PUCK, 0.785)], 0.60):
            log = blank()
            info = alert._book(log, game(), now=PUCK + 30)
            check(info.get("poly_opening") is None, "the 0.785 puck-minute print was used")
            check(info.get("opening") == 0.60, "Kalshi did not fill the opening")
            check(info.get("opening_source") == "kalshi", "the source was not Kalshi")
            check(info.get("strength") is not None, "a goal would still skip with no opening price")
            check(info.get("kalshi_opening") == 0.60, "the Kalshi opening was not stored")
            alert.audit_openings(log, [game()], PUCK + 30)
            check(posted == [], "an error was posted before the minute was up")
            alert.audit_openings(log, [game()], PUCK + 90)
            check(len(posted) == 1, "Polymarket's miss was not one error")
            check(posted[0]["where"] == "opening", "the error was not an opening error")
            check(posted[0]["book"] == "polymarket", "the missing book was not Polymarket")
            check(posted[0]["game"] == "UTA@COL", "the game was not Utah at Colorado")
            check("puck" in posted[0]["message"], "the reason did not say the puck drop")
            alert.audit_openings(log, [game()], PUCK + 120)
            check(len(posted) == 1, "the same miss was posted twice")
    finally:
        webhook.error = old


def test_a_wider_history_fills_polymarket_before_the_goal():
    """The 6-hour cache has only a print after the drop. The day of history does not."""
    posted = []
    old = webhook.error
    webhook.error = lambda *args, **kwargs: posted.append(args)
    try:
        tight = {"bids": [{"price": "0.10", "size": "5"}], "asks": [{"price": "0.12", "size": "5"}]}
        with _Stub([(PUCK + 5, 0.80)], [(PUCK - 120, 0.54), (PUCK - 60, 0.55)], 0.60, tight) as stub:
            log = blank()
            info = alert._book(log, game(), now=PUCK + 20)
            check(stub.wider_calls == ["home-token"], "prices-history was not asked for the token")
            check(info.get("poly_opening") == 0.55, "the price a minute before the drop was not used")
            check(info.get("opening_source") == "polymarket", "the live book replaced a good history print")
            check(info.get("kalshi_opening") == 0.60, "Kalshi was not stored beside it")
            check(info.get("strength") is not None, "the strength was still missing")
            alert.audit_openings(log, [game()], PUCK + 90)
            check(posted == [], "an error was posted when both books had a price")
    finally:
        webhook.error = old


def test_both_books_missing_posts_both_errors():
    posted = []

    def fake_error(where, message, game=None, book=None):
        posted.append(book)

    old = webhook.error
    webhook.error = fake_error
    try:
        with _Stub([], [], None):
            log = blank()
            info = alert._book(log, game(), now=PUCK + 90)
            check(info.get("strength") is None, "an opening was invented")
            alert.audit_openings(log, [game()], PUCK + 90)
            check(posted == ["polymarket", "kalshi"], "both books were not named")
    finally:
        webhook.error = old


def test_kalshi_uses_the_candle_at_the_drop_and_ignores_the_next_minute():
    def fake(url):
        if "candlesticks" in url:
            check("token_id" not in url, "the Kalshi read used a Polymarket token")
            return {
                "candlesticks": [
                    {"end_period_ts": PUCK - 60, "price": {"close_dollars": "0.6000"}},
                    {"end_period_ts": PUCK + 60, "price": {"close_dollars": "0.7000"}},
                ]
            }
        return {"trades": []}

    old = kalshi._get
    kalshi._get = fake
    try:
        check(alert._kalshi_open_price("KXNHLGAME-26DEC14UTACOL-COL", PUCK) == 0.60, "the next minute's candle was the opening")
    finally:
        kalshi._get = old


def test_kalshi_uses_a_trade_when_the_candle_is_old():
    def fake(url):
        if "candlesticks" in url:
            return {"candlesticks": [{"end_period_ts": PUCK - 3 * 3600, "price": {"close_dollars": "0.5000"}}]}
        return {
            "trades": [
                {"created_time": "2026-12-15T01:59:41Z", "yes_price_dollars": "0.5900", "taker_side": "yes"},
                {"created_time": "2026-12-15T02:00:30Z", "yes_price_dollars": "0.7000", "taker_side": "yes"},
            ]
        }

    old = kalshi._get
    kalshi._get = fake
    try:
        check(alert._kalshi_open_price("KXNHLGAME-26DEC14UTACOL-COL", PUCK) == 0.59, "the trade at 01:59 was not the opening")
    finally:
        kalshi._get = old


# Rangers at New Jersey, puck drop 2026-12-16T00:00:00Z. The away token's
# history stops at 20:47Z and does not print again until 00:01:10Z.
NYR_PUCK = 1797379200
NYR_TOKEN = "785901598920228807779196602146303256457518131455328416234291780552541339648"


def nyr_game():
    return {
        "id": 2026020539,
        "gameType": 2,
        "gameState": "LIVE",
        "gameDate": "2026-12-15",
        "startTimeUTC": "2026-12-16T00:00:00Z",
        "awayTeam": {"abbrev": "NYR"},
        "homeTeam": {"abbrev": "NJD"},
    }


def nyr_blank():
    return {
        "games": {
            "2026020539": {
                "game_id": 2026020539,
                "away": "NYR",
                "home": "NJD",
                "date": "2026-12-15",
                "start": "2026-12-16T00:00:00Z",
                "token": NYR_TOKEN,
                "ticker": "KXNHLGAME-26DEC15NYRNJD-NJD",
                "espn_id": "1",
            }
        }
    }


def nyr_history():
    """Last real print, the puck-minute bucket after the hole, then the next print."""
    return [
        (NYR_PUCK - 11580, 0.315),
        (NYR_PUCK, 0.655),
        (NYR_PUCK + 70, 0.305),
    ]


def nyr_book():
    """The live book was 0.31 / 0.32. The raw book is not sorted best-first."""
    return {
        "bids": [
            {"price": "0.01", "size": "16090"},
            {"price": "0.30", "size": "40"},
            {"price": "0.31", "size": "120"},
        ],
        "asks": [
            {"price": "0.99", "size": "21791"},
            {"price": "0.40", "size": "15"},
            {"price": "0.32", "size": "80"},
        ],
    }


def test_nyr_history_hole_uses_the_book_midpoint():
    """The 3 hour hole rejects the history. The 0.31/0.32 book is the opening.

    The midpoint is 0.315, the same as the last print before the hole.
    The puck-minute print and the 0.305 print after the drop are not it.
    Kalshi is kept beside it and is not the opening. No error is posted.
    """
    posted = []
    old = webhook.error
    webhook.error = lambda *args, **kwargs: posted.append(args)
    try:
        with _Stub(nyr_history(), nyr_history(), 0.70, nyr_book()) as stub:
            log = nyr_blank()
            info = alert._book(log, nyr_game(), now=NYR_PUCK - 90)
            check(stub.book_calls == [NYR_TOKEN], "the book was not read for the Rangers token")
            check(info.get("poly_opening") == 0.315, "the book midpoint was not the Polymarket opening")
            check(info.get("opening") == 0.315, "the opening was not the book midpoint")
            check(info.get("opening_source") == "polymarket_book", "the source was not the live book")
            check(info["book_snap"]["bid"] == 0.31, "the best bid was not 0.31")
            check(info["book_snap"]["ask"] == 0.32, "the best ask was not 0.32")
            check(info["book_snap"]["spread"] == 0.01, "the spread was not one cent")
            check(info.get("strength") is not None, "the model had no strength")
            check(info.get("kalshi_opening") == 0.70, "Kalshi was not stored beside the book")
            check(info.get("opening_reason") is None, "the history hole was still the reason")
            alert.audit_openings(log, [nyr_game()], NYR_PUCK + 90)
            check(posted == [], "an error was posted when the book had filled the opening")
    finally:
        webhook.error = old


def test_a_wide_book_is_not_the_opening_and_the_error_stays():
    """A spread wider than 3 cents is not an opening. The error is still posted."""
    wide = nyr_book()
    wide["asks"] = [{"price": "0.36", "size": "10"}, {"price": "0.99", "size": "5"}]
    posted = []

    def fake_error(where, message, game=None, book=None):
        posted.append({"book": book, "message": message, "game": game})

    old = webhook.error
    webhook.error = fake_error
    try:
        with _Stub(nyr_history(), nyr_history(), 0.70, wide):
            log = nyr_blank()
            info = alert._book(log, nyr_game(), now=NYR_PUCK - 90)
            check(info.get("poly_opening") is None, "a 5 cent spread was used")
            check(info.get("opening") == 0.70, "Kalshi did not fill after the wide book")
            check(info.get("opening_source") == "kalshi", "the source was not Kalshi")
            alert.audit_openings(log, [nyr_game()], NYR_PUCK + 90)
            check(len(posted) == 1, "the Polymarket miss was not one error")
            check(posted[0]["book"] == "polymarket", "the missing book was not Polymarket")
            check(posted[0]["game"] == "NYR@NJD", "the game was not Rangers at New Jersey")
            check("puck" in posted[0]["message"], "the reason did not say the puck drop")
    finally:
        webhook.error = old


def test_the_away_book_becomes_the_home_opening():
    """A tight away book is the home price when the home book is missing.

    Rangers were 0.31/0.32. That is 0.685 for the Devils, which is the
    price the opening record stores.
    """
    away = nyr_book()
    home = "785901598920228807779196602146303256457518131455328416234291780552541339649"

    def fetch(token):
        if token == NYR_TOKEN:
            return away
        return None

    with _Stub(nyr_history(), nyr_history(), None, None):
        alert._fetch_book = fetch
        log = nyr_blank()
        log["games"]["2026020539"]["token"] = home
        log["games"]["2026020539"]["away_token"] = NYR_TOKEN
        info = alert._book(log, nyr_game(), now=NYR_PUCK + 30)
        check(info.get("poly_opening") == 0.685, "the away book was not turned into the home price")
        check(info.get("opening_source") == "polymarket_book", "the source was not the live book")
        check(info.get("opening_reason") is None, "a filled book still counted as a miss")


def test_a_book_from_before_the_window_is_not_the_opening():
    """Eleven minutes before the drop is too early, even when the spread is one cent."""
    old_snap = {"t": NYR_PUCK - 11 * 60, "bid": 0.31, "ask": 0.32, "mid": 0.315, "spread": 0.01}
    with _Stub(nyr_history(), nyr_history(), 0.70, None):
        log = nyr_blank()
        log["games"]["2026020539"]["book_snap"] = dict(old_snap)
        info = alert._book(log, nyr_game(), now=NYR_PUCK - 90)
        check(info.get("poly_opening") is None, "a book from 11 minutes before the drop was the opening")
        check(info.get("opening_source") == "kalshi", "Kalshi did not fill when the book was too early")
        check(info["book_snap"]["t"] == old_snap["t"], "the early book was replaced")


def _espn_event(event_id, away, home):
    return {
        "id": event_id,
        "competitions": [{
            "competitors": [
                {"homeAway": "away", "team": {"abbreviation": away}},
                {"homeAway": "home", "team": {"abbreviation": home}},
            ],
        }],
    }


def test_eastern_slate_fills_espn_id_after_the_opening_is_saved():
    """Tonight's four games are on the 16 Dec Eastern board, not 17 Dec UTC.

    The opening was already saved with espn_id null, and a UTC board error
    must not throw that Eastern match away. SJ is SJS.
    """
    boards = {
        "20261216": {"events": [
            _espn_event("401892942", "NYR", "PHI"),
            _espn_event("401892943", "NYI", "COL"),
            _espn_event("401892944", "VAN", "ANA"),
            _espn_event("401892945", "SJ", "VGK"),
        ]},
    }

    def fake(url, source, **_extra):
        day = url.rsplit("dates=", 1)[-1]
        if day == "20261217":
            raise RuntimeError("utc board failed")
        if day not in boards:
            raise RuntimeError(f"unexpected board {day}")
        return boards[day]

    old = alert.fetch.fetch_json
    alert.fetch.fetch_json = fake
    try:
        dates = alert._espn_dates({
            "date": "2026-12-17",
            "start": "2026-12-17T00:30:00Z",
        })
        check(dates == ["2026-12-17", "2026-12-16"], "the Eastern slate date was not added")
        index = alert._espn_index(dates)
        check(index[("NYR", "PHI")] == "401892942", "NYR at PHI was not matched")
        check(index[("NYI", "COL")] == "401892943", "NYI at COL was not matched")
        check(index[("VAN", "ANA")] == "401892944", "VAN at ANA was not matched")
        check(index[("SJS", "VGK")] == "401892945", "SJ was not read as SJS")
        log = {"games": {"2026020547": {
            "game_id": 2026020547,
            "away": "NYR",
            "home": "PHI",
            "date": "2026-12-17",
            "start": "2026-12-17T00:30:00Z",
            "strength": 0.1,
            "kalshi_opening": 0.6,
            "poly_opening": 0.595,
            "espn_id": None,
            "token": "tok",
        }}}
        game = {
            "id": 2026020547,
            "gameDate": "2026-12-17",
            "startTimeUTC": "2026-12-17T00:30:00Z",
            "awayTeam": {"abbrev": "NYR"},
            "homeTeam": {"abbrev": "PHI"},
        }
        info = alert._book(log, game, now=1_797_467_000)
        check(info.get("espn_id") == "401892942", "a saved opening did not pick up espn_id")
        goal = {
            "game_id": 2026020547,
            "period": 1,
            "clock": "02:22",
            "home_score": 1,
            "away_score": 0,
            "detect_time": 1_797_468_280,
        }
        sheet = {"goals": [goal], "alerts": []}

        def summary(url, source, **_extra):
            return {"plays": [{
                "scoringPlay": True,
                "period": {"number": 1},
                "clock": {"displayValue": "2:22"},
                "homeScore": 1,
                "awayScore": 0,
                "wallclock": "2026-12-17T00:43:00Z",
            }]}

        alert.fetch.fetch_json = summary
        alert._attach_clocks(sheet, info)
        check(goal.get("goal_at") == "2026-12-17T00:43:00Z", "the goal clock was not attached")
        check(goal.get("goal_time") is not None, "goal_time stayed empty")
        check(log.get("espn_error") is None, "a matched board left an ESPN error")
    finally:
        alert.fetch.fetch_json = old


def test_dec16_board_is_kept_and_espn_errors_are_logged():
    """NYR@PHI is on the 16 Dec board. The UTC board must not replace that id.

    A thrown fetch is stored on espn_error, cut at 300 characters, and
    cleared once ESPN answers. A failed summary does not invent goal_at.
    """
    def boards(url, source, **_extra):
        day = url.rsplit("dates=", 1)[-1]
        if day == "20261216":
            return {"events": [_espn_event("401892942", "NYR", "PHI")]}
        if day == "20261217":
            return {"events": [_espn_event("999", "NYR", "PHI")]}
        raise RuntimeError(f"unexpected board {day}")

    old = alert.fetch.fetch_json
    alert.fetch.fetch_json = boards
    try:
        info = {
            "away": "NYR",
            "home": "PHI",
            "date": "2026-12-16",
            "start": "2026-12-17T00:30:00Z",
        }
        dates = alert._espn_dates(info)
        check(dates[0] == "2026-12-16", "the NHL date was not first")
        check("2026-12-16" in dates and "2026-12-17" in dates, "a slate date was skipped")
        index = alert._espn_index(dates)
        check(index[("NYR", "PHI")] == "401892942", "the UTC board replaced the 16 Dec id")
        log = {"espn_error": "stale", "games": {"2026020547": {
            "game_id": 2026020547,
            "away": "NYR",
            "home": "PHI",
            "date": "2026-12-16",
            "start": "2026-12-17T00:30:00Z",
            "strength": 0.1,
            "kalshi_opening": 0.6,
            "poly_opening": 0.595,
            "espn_id": None,
            "token": "tok",
        }}}
        game = {
            "id": 2026020547,
            "gameDate": "2026-12-16",
            "startTimeUTC": "2026-12-17T00:30:00Z",
            "awayTeam": {"abbrev": "NYR"},
            "homeTeam": {"abbrev": "PHI"},
        }
        filled = alert._book(log, game, now=1_797_467_000)
        check(filled.get("espn_id") == "401892942", "a saved opening kept espn_id null")
        check(log.get("espn_error") is None, "a successful board left the ESPN error set")

        def eastern_down(url, source, **_extra):
            day = url.rsplit("dates=", 1)[-1]
            if day == "20261216":
                raise RuntimeError("x" * 400)
            if day == "20261217":
                return {"events": [_espn_event("401892946", "STL", "BOS")]}
            raise RuntimeError(f"unexpected board {day}")

        alert.fetch.fetch_json = eastern_down
        log["games"]["2026020547"]["espn_id"] = None
        missed = alert._book(log, game, now=1_797_467_000)
        check(missed.get("espn_id") is None, "a failed 16 Dec board still stored an id")
        check(log.get("espn_error") == "x" * 300, "the ESPN error was not cut at 300 characters")

        def broken(url, source, **_extra):
            raise KeyError("id")

        alert.fetch.fetch_json = broken
        log["games"]["2026020547"]["espn_id"] = None
        alert._book(log, game, now=1_797_467_000 + alert.ESPN_MISS_SECONDS)
        check(log.get("espn_error") == "'id'", "a non-RuntimeError ESPN failure was swallowed")

        missed["espn_id"] = "401892942"
        goal = {
            "game_id": 2026020547,
            "period": 1,
            "clock": "02:22",
            "home_score": 1,
            "away_score": 0,
            "detect_time": 1_797_468_280,
            "goal_time": None,
            "goal_at": None,
        }
        sheet = {"goals": [goal], "alerts": []}

        def summary_down(url, source, **_extra):
            raise RuntimeError("summary down")

        missed.pop("espn_try", None)
        alert.fetch.espn_block_until = 0.0
        alert.fetch.fetch_json = summary_down
        alert._attach_clocks(sheet, missed)
        check(goal.get("goal_at") is None, "a failed summary filled goal_at")
        check(goal.get("goal_time") is None, "a failed summary filled goal_time from detect_time")
        check(sheet.get("espn_error") == "summary down", "the summary error was swallowed")

        def summary_ok(url, source, **_extra):
            return {"plays": [{
                "scoringPlay": True,
                "period": {"number": 1},
                "clock": {"displayValue": "2:22"},
                "homeScore": 1,
                "awayScore": 0,
                "wallclock": "2026-12-17T00:43:00Z",
            }]}

        missed.pop("espn_try", None)
        alert.fetch.espn_block_until = 0.0
        alert.fetch.fetch_json = summary_ok
        alert._attach_clocks(sheet, missed)
        check(goal.get("goal_at") == "2026-12-17T00:43:00Z", "the wall clock was not stored")
        check(goal.get("goal_time") is not None, "goal_time stayed empty after the summary")
        check(sheet.get("espn_error") is None, "a successful summary left the ESPN error set")
    finally:
        alert.fetch.fetch_json = old


def test_espn_403_does_not_refetch_on_the_next_tick():
    """A blocked ESPN host is one failed scoreboard, then fifteen minutes.

    The live loop asks every few seconds. The next tick, and a second
    game on that tick, must not call ESPN again. One short try, not the
    60-second retry storm.
    """
    calls = []

    def fake(url, source="ESPN", timeout=60, attempts=5):
        calls.append({"url": url, "timeout": timeout, "attempts": attempts})
        raise RuntimeError(f"ESPN returned HTTP 403 for {url}")

    old = alert.fetch.fetch_json
    old_block = alert.fetch.espn_block_until
    alert.fetch.fetch_json = fake
    alert.fetch.espn_block_until = 0.0
    try:
        log = {}
        info = {
            "away": "NYR",
            "home": "PHI",
            "date": "2026-12-16",
            "start": "2026-12-17T00:30:00Z",
            "espn_id": None,
        }
        other = {
            "away": "NYI",
            "home": "COL",
            "date": "2026-12-16",
            "start": "2026-12-17T00:30:00Z",
            "espn_id": None,
        }
        now = 1_800_000_000.0
        alert._ensure_espn(info, log, now=now)
        check(len(calls) == 1, "HTTP 403 fetched more than one board")
        check("20261216" in calls[0]["url"], "the first board was not the Eastern date")
        check(calls[0]["timeout"] == alert.ESPN_TIMEOUT, "the scoreboard used the long timeout")
        check(calls[0]["attempts"] == 1, "the scoreboard retried")
        check(info.get("espn_id") is None, "a 403 stored an espn id")
        check("403" in (log.get("espn_error") or ""), "the 403 was not logged")
        check(info.get("espn_try") == now + alert.ESPN_BLOCK_SECONDS, "the 403 backoff was not 15 minutes")
        alert._ensure_espn(info, log, now=now + alert.FAST_SECONDS)
        alert._ensure_espn(other, log, now=now + alert.FAST_SECONDS)
        check(len(calls) == 1, "the next tick called ESPN again after HTTP 403")
        check(log.get("espn_error") and "403" in log["espn_error"], "the skipped tick cleared the 403")
        alert._ensure_espn(info, log, now=now + alert.ESPN_BLOCK_SECONDS - 1)
        check(len(calls) == 1, "the 403 backoff ended early")
        alert._ensure_espn(info, log, now=now + alert.ESPN_BLOCK_SECONDS)
        alert._ensure_espn(other, log, now=now + alert.ESPN_BLOCK_SECONDS + alert.FAST_SECONDS)
        check(len(calls) == 2, "ESPN was not tried again after the backoff, or the next tick tried too")
    finally:
        alert.fetch.fetch_json = old
        alert.fetch.espn_block_until = old_block


def test_error_event_names_the_book():
    sent = []
    old = webhook.emit
    webhook.emit = sent.append
    try:
        webhook.error("opening", "no Polymarket price within 30 minutes of puck drop", game="UTA@COL", book="polymarket")
    finally:
        webhook.emit = old
    check(len(sent) == 1, "the error was not emitted")
    check(sent[0]["type"] == "error", "the event was not an error")
    check(sent[0]["book"] == "polymarket", "the book was left off the error")
    check(sent[0]["game"] == "UTA@COL", "the game was left off the error")
    check(sent[0]["where"] == "opening", "the error was not from the opening check")


if __name__ == "__main__":
    test_a_hole_does_not_use_the_puck_minute_and_kalshi_fills_the_model()
    test_a_wider_history_fills_polymarket_before_the_goal()
    test_both_books_missing_posts_both_errors()
    test_kalshi_uses_the_candle_at_the_drop_and_ignores_the_next_minute()
    test_kalshi_uses_a_trade_when_the_candle_is_old()
    test_nyr_history_hole_uses_the_book_midpoint()
    test_the_away_book_becomes_the_home_opening()
    test_a_wide_book_is_not_the_opening_and_the_error_stays()
    test_a_book_from_before_the_window_is_not_the_opening()
    test_eastern_slate_fills_espn_id_after_the_opening_is_saved()
    test_dec16_board_is_kept_and_espn_errors_are_logged()
    test_espn_403_does_not_refetch_on_the_next_tick()
    test_error_event_names_the_book()
    print("opening fallback tests passed")
