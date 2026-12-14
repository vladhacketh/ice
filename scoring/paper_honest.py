"""A second score beside a frozen decision. The frozen score stays as it is.

Some live rules open the bid on a wall clock, a period-start clock, or a
price-jump stamp. This watcher often learns the event later. `detected_at`
is when we actually knew. `fill_at_detection` is the same rule with the bid
opening at that second. A print on that second does not count.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import paper_edges

WINDOW = 60


def fills_after(trades, detected_at):
    """Keep earlier prints for the quote. Drop the detection second."""
    if detected_at is None:
        return list(trades or [])
    cut = int(detected_at)
    kept = []
    for trade in trades or []:
        stamp = trade.get("t")
        if stamp is not None and int(stamp) == cut:
            continue
        kept.append(trade)
    return kept


def ready(now, detected_at, horn=None) -> bool:
    """True once the 60 seconds after detection are over, or the horn has passed."""
    if detected_at is None:
        return True
    end = int(detected_at) + WINDOW
    if horn is not None and int(horn) < end:
        end = int(horn)
    return int(now) >= end


def attach(row: dict, detected_at, honest) -> dict:
    """Add the two fields. Do not touch the frozen price, fill, or reason."""
    if detected_at is None:
        row["detected_at"] = None
        row["fill_at_detection"] = {"filled": False, "reason": "no detection time"}
        return row
    honest = honest or {"filled": False, "reason": "no detection time"}
    fill_at = honest.get("fill_at")
    row["detected_at"] = paper_edges.iso(detected_at)
    row["fill_at_detection"] = {
        "filled": bool(honest.get("filled")),
        "price": honest.get("price"),
        "fill_at": paper_edges.iso(fill_at) if fill_at else None,
        "reason": honest.get("reason"),
        "our_price": honest.get("our_price"),
        "side": honest.get("side"),
    }
    if honest.get("fill_model"):
        row["fill_at_detection"]["fill_model"] = honest["fill_model"]
    return row


def cover_end(frozen_end: int, detected_at) -> int:
    """Pull far enough to score the detection bid, without moving the frozen end earlier."""
    if detected_at is None:
        return int(frozen_end)
    return max(int(frozen_end), int(detected_at) + WINDOW + 5)
