"""The fade miss names a missing 24-hour trade. The entry rule stays put."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import paper


def check(ok, message):
    if not ok:
        raise SystemExit(message)


def test_miss_reason_keeps_the_24_hour_rule():
    check(paper.miss_reason(True) == paper.STARTED_REASON, "a real 24-hour price was treated as a missing trade")
    check(paper.miss_reason(False) == paper.NO_TRADE_REASON, "a missing 24-hour trade was called a late job")
    check("already started" not in paper.NO_TRADE_REASON, "the missing-trade reason still says the game had started")
    check("A later trade is not the entry" in paper.__doc__, "the frozen entry sentence was edited")
    check(paper.ENTRY_SECONDS == 24 * 3600, "the 24-hour cutoff moved")


if __name__ == "__main__":
    test_miss_reason_keeps_the_24_hour_rule()
    print("fade miss checks passed")
