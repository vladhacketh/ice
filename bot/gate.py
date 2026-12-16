"""When a real order is allowed.

A real order needs BOT_ENABLED to be the word true and config mode to be
live. bot/KILL stops even the dry-run order. The calendar does not.
"""

import os
from datetime import datetime
from pathlib import Path


def kill_file() -> bool:
    """True when the stop file is on this checkout or on the path the job sets."""
    here = Path(__file__).resolve().parent / "KILL"
    if here.is_file():
        return True
    flag = os.environ.get("BOT_KILL_PATH") or ""
    return bool(flag) and Path(flag).is_file()


def live_on(config: dict, now: datetime | None = None) -> bool:
    """True only when BOT_ENABLED is true and mode is live."""
    del now
    if os.environ.get("BOT_ENABLED") != "true":
        return False
    if (config.get("mode") or "") != "live":
        return False
    return True
