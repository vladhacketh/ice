"""Price history comes from the v2 data API and keeps the old point shape."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))

import cache
import paper
import polymarket


def check(ok, message):
    if not ok:
        raise SystemExit(message)


def test_v2_pages_map_to_the_old_shape():
    calls = []

    def fake(url):
        calls.append(url)
        if "cursor=" not in url:
            return {
                "data": [
                    {"timestamp": 1000, "price": 0.41, "resolution_seconds": 120},
                    {"timestamp": "1120", "price": "0.42", "resolution_seconds": 120},
                ],
                "pagination": {"has_more": True, "next_cursor": "page-2"},
            }
        return {
            "data": [{"timestamp": 1240, "price": 0.40, "resolution_seconds": 120}],
            "pagination": {"has_more": False, "next_cursor": None},
        }

    original = polymarket.fetch_json
    polymarket.fetch_json = fake
    try:
        points = polymarket.fetch_price_history("token-1", 900, 2000, fidelity=2)
    finally:
        polymarket.fetch_json = original
    check(
        points == [{"t": 1000, "p": 0.41}, {"t": 1120, "p": 0.42}, {"t": 1240, "p": 0.40}],
        "the v2 page was not returned as t/p points",
    )
    check(len(calls) == 2, "the next cursor was not followed")
    check(calls[0].startswith("https://data-api.polymarket.com/v2/prices-history?"), "the retired CLOB url is still used")
    check("token_id=token-1" in calls[0], "token_id was not sent")
    check("start=900" in calls[0] and "end=2000" in calls[0], "the window was not sent")
    check("bucket_seconds=120" in calls[0], "fidelity of 2 minutes was not 120 seconds")
    check("cursor=page-2" in calls[1], "the second page did not send the cursor")
    check("bucket_seconds=120" in calls[1], "the second page dropped the bucket")


def test_bucket_stays_at_least_a_minute_and_failures_raise():
    seen = []

    def fake(url):
        seen.append(url)
        return {"data": [], "pagination": {"has_more": False, "next_cursor": None}}

    original = polymarket.fetch_json
    polymarket.fetch_json = fake
    try:
        polymarket.fetch_price_history("t", 1, 2, fidelity=1)
        check("bucket_seconds=60" in seen[-1], "one minute was finer than 60 seconds")
        polymarket.fetch_price_history("t", 1, 2, fidelity=60)
        check("bucket_seconds=3600" in seen[-1], "an hour of fidelity was not 3600 seconds")

        def boom(url):
            raise RuntimeError("Polymarket returned HTTP 410 for prices-history")

        polymarket.fetch_json = boom
        raised = False
        try:
            polymarket.fetch_price_history("t", 1, 2)
        except RuntimeError as error:
            raised = "410" in str(error)
        check(raised, "a failed fetch did not raise RuntimeError")

        def stuck(url):
            return {"data": [], "pagination": {"has_more": True, "next_cursor": None}}

        polymarket.fetch_json = stuck
        raised = False
        try:
            polymarket.fetch_price_history("t", 1, 2)
        except RuntimeError:
            raised = True
        check(raised, "a page that does not advance was treated as success")
    finally:
        polymarket.fetch_json = original


def test_a_resolved_market_does_not_keep_the_payout():
    def fake(url):
        return {
            "data": [
                {"timestamp": 1000, "price": 0.64, "resolution_seconds": 60},
                {"timestamp": 1057, "price": 0.65, "resolution_seconds": 0},
                {"timestamp": 1058, "price": 0.0, "resolution_seconds": 0},
            ],
            "pagination": {"has_more": False, "next_cursor": None},
        }

    original = polymarket.fetch_json
    polymarket.fetch_json = fake
    try:
        points = polymarket.fetch_price_history("token-1", 900, 1100, fidelity=1)
    finally:
        polymarket.fetch_json = original
    check(
        points == [{"t": 1000, "p": 0.64}, {"t": 1057, "p": 0.65}],
        "the settlement payout was kept as a trade",
    )


def test_an_empty_price_cache_is_not_reused():
    original_dir = cache.RAW_DIR
    original_fetch = polymarket.fetch_price_history
    calls = {"n": 0}

    def fake(token, start, end, fidelity=2):
        calls["n"] += 1
        if calls["n"] == 1:
            return []
        return [{"t": start + 30, "p": 0.55}]

    cache.RAW_DIR = Path(tempfile.mkdtemp())
    polymarket.fetch_price_history = fake
    try:
        # The window has already ended, which is when a saved empty file used to stick.
        end = 1_700_000_000
        start = end - 3600
        first = paper._poly_points("tok", start, end)
        check(first == [], "the empty read was not empty")
        second = paper._poly_points("tok", start, end)
        check(calls["n"] == 2, "the empty cache was reused")
        check(second == [(start + 30, 0.55)], "the refetch did not return the point")
        third = paper._poly_points("tok", start, end)
        check(calls["n"] == 2, "a real history was fetched again")
        check(third == second, "the cached point changed")
    finally:
        cache.RAW_DIR = original_dir
        polymarket.fetch_price_history = original_fetch


if __name__ == "__main__":
    test_v2_pages_map_to_the_old_shape()
    test_bucket_stays_at_least_a_minute_and_failures_raise()
    test_a_resolved_market_does_not_keep_the_payout()
    test_an_empty_price_cache_is_not_reused()
    print("price history checks passed")
