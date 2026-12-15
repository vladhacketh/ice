"""Likely fills: a touch is not a maker fill, and a taker needs size at the ask."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import likely
import paper_edges
import stopped


def check(ok, message):
    if not ok:
        raise SystemExit(message)


def test_maker_needs_a_trade_through_when_the_queue_is_unknown():
    touch = [{"t": 10, "token": "home", "p": 0.40, "s": 500}]
    check(likely.maker_fill(touch, "home", 5, 60, 0.40, 50) is None, "a print at the bid filled without a queue")
    through = [{"t": 10, "token": "home", "p": 0.39}]
    found = likely.maker_fill(through, "home", 5, 60, 0.40, 50)
    check(found and found["price"] == 0.40 and found["how"] == "through", "a trade under the bid did not fill at our bid")
    check(likely.maker_fill(through, "home", 10, 60, 0.40, 50) is None, "a trade on the post second counted")


def test_maker_at_the_price_needs_the_queue_and_our_size():
    trades = [{"t": 10, "token": "home", "p": 0.40, "s": 100}]
    # 50 dollars at 0.40 is 125 contracts. 100 is short of 125 plus a queue of 10.
    check(likely.maker_fill(trades, "home", 5, 60, 0.40, 50, queue_ahead=10) is None, "a short queue fill counted")
    trades = [{"t": 10, "token": "home", "p": 0.40, "s": 200}]
    found = likely.maker_fill(trades, "home", 5, 60, 0.40, 50, queue_ahead=10)
    check(found and found["how"] == "queue", "size past the queue did not fill")
    check(likely.maker_fill([{"t": 10, "token": "home", "p": 0.40}], "home", 5, 60, 0.40, 50, queue_ahead=0) is None, "a print with no size filled")


def test_taker_is_the_ask_with_size_and_skips_a_decided_book():
    at_ask = [{"t": 20, "p": 0.40, "s": 100, "side": "yes"}]
    found = likely.taker_fill(at_ask, 10, 130, 0.40, 25, "yes", bid=0.39, ask=0.40)
    check(found and found["price"] == 0.40, "a print at the ask with size did not fill")
    cheap = [{"t": 20, "p": 0.39, "s": 100, "side": "yes"}]
    check(likely.taker_fill(cheap, 10, 130, 0.40, 25, "yes", bid=0.39, ask=0.40) is None, "a print a cent under the ask counted")
    check(likely.taker_fill(at_ask, 10, 130, 0.01, 25, "yes", bid=0.0, ask=0.01) is None, "a decided ask filled")
    check(likely.taker_fill(at_ask, 10, 130, 0.40, 25, "yes", bid=0.20, ask=0.21) is None, "a price 10 cents off the book filled")
    small = [{"t": 20, "p": 0.40, "s": 10, "side": "yes"}]
    check(likely.taker_fill(small, 10, 130, 0.40, 25, "yes") is None, "ten contracts covered a $25 bid at 40 cents")


def test_the_frozen_fill_is_unchanged_until_the_verdict_asks():
    previous = paper_edges.LIKELY
    paper_edges.LIKELY = False
    touch = [{"t": 70, "token": "home", "p": 0.40, "s": 200}]
    frozen = paper_edges.vwap_through(touch, "home", 60, 60, 0.40, 50)
    paper_edges.LIKELY = True
    strict = paper_edges.vwap_through(touch, "home", 60, 60, 0.40, 50)
    paper_edges.LIKELY = previous
    check(frozen and frozen["price"] == 0.40, "the frozen bid did not fill on a touch")
    check(strict is None, "the likely bid filled on a touch")


def test_benjamini_keeps_the_small_p_values():
    passed = likely.benjamini_hochberg([0.001, 0.20, 0.80], 0.10)
    check(passed == [True, False, False], "the false-discovery screen moved")
    check(likely.p_value([], 1) == 1.0, "an empty sample was called significant")


def test_a_stopped_name_does_not_open():
    previous = stopped.STOPPED
    stopped.STOPPED = frozenset({"resting bid"})
    try:
        check(stopped.opens("price jump"), "a rule that was not cut was blocked")
        check(not stopped.opens("resting bid"), "a cut rule still opened")
        check(not stopped.keep({"strategy": "resting bid"}), "a cut row was kept")
        check(stopped.keep({"strategy": "price jump"}), "a live row was dropped")
    finally:
        stopped.STOPPED = previous


if __name__ == "__main__":
    test_maker_needs_a_trade_through_when_the_queue_is_unknown()
    test_maker_at_the_price_needs_the_queue_and_our_size()
    test_taker_is_the_ask_with_size_and_skips_a_decided_book()
    test_the_frozen_fill_is_unchanged_until_the_verdict_asks()
    test_benjamini_keeps_the_small_p_values()
    test_a_stopped_name_does_not_open()
    print("likely fill checks passed")
