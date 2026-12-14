"""When a real order is allowed.

A real order needs all of these at once: BOT_ENABLED is the word true,
config mode is live, the date is 22 Dec 2026 or later, and bot/KILL is
not present. Anything else is a dry-run. The kill file stops even the
dry-run order.
"""

import os
from datetime import datetime, timezone
from pathlib import Path

LIVE_START = "2026-12-22"


def kill_file() -> bool:
    """True when the stop file is on this checkout or on the path the job sets."""
    here = Path(__file__).resolve().parent / "KILL"
    if here.is_file():
        return True
    flag = os.environ.get("BOT_KILL_PATH") or ""
    return bool(flag) and Path(flag).is_file()


def live_on(config: dict, now: datetime | None = None) -> bool:
    """True only when a real order is allowed."""
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    if os.environ.get("BOT_ENABLED") != "true":
        return False
    if (config.get("mode") or "") != "live":
        return False
    if moment.astimezone(timezone.utc).strftime("%Y-%m-%d") < LIVE_START:
        return False
    return True
