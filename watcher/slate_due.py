"""Whether the gate should start a watcher. Stdlib only, so the gate can run it.

A live game starts it. So does a puck drop inside the next twenty minutes,
and a pregame whose listed start has already passed. A finished game
does not. Pregame rows are decided fifteen minutes before puck drop, and
the check runs about every ten minutes, so a ten-minute lead starts the
watcher after that decision. Twenty minutes leaves a check inside the
window before it.

This does not decide a bet. The frozen quote, size, and grade rules are
untouched.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import json
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

LEAD_SECONDS = 20 * 60
LOOKBACK_SECONDS = 6 * 3600
LIVE = {"LIVE", "CRIT"}
FINAL = {"OFF", "FINAL"}
EASTERN = ZoneInfo("America/New_York")
USER_AGENT = "Mozilla/5.0 (compatible; ICE/0.1; +https://github.com/vladhacketh/ice)"


def slate_day(now: float) -> str:
    """The NHL slate date. The league day rolls at midnight Eastern, not UTC.

    A puck drop at 00:30 UTC is still the previous Eastern date. In
    December, midnight Eastern is 05:00 UTC, which is the next slate.
    """
    return datetime.fromtimestamp(now, EASTERN).date().isoformat()


def due_state(state: str, start: float, now: float) -> bool:
    """True when this game should start a watcher at `now`.

    A live game starts it. So does a puck drop inside the next twenty
    minutes, and a pregame whose listed start has already passed.
    A finished game does not, even inside the six-hour lookback.
    """
    if state in LIVE:
        return True
    if state in FINAL:
        return False
    if now <= start <= now + LEAD_SECONDS:
        return True
    if state in {"PRE", "FUT"} and now - LOOKBACK_SECONDS <= start < now:
        return True
    return False


def _unix(text: str):
    if not text:
        return None
    moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.timestamp()


def _games(now: float) -> list:
    """Yesterday's slate and today's. The week feed drops the previous day."""
    moment = datetime.fromtimestamp(now, timezone.utc)
    found = []
    seen = set()
    for shift in (-1, 0):
        day = (moment + timedelta(days=shift)).date().isoformat()
        request = urllib.request.Request(
            f"https://api-web.nhle.com/v1/schedule/{day}",
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
        for block in payload.get("gameWeek") or []:
            for game in block.get("games") or []:
                if game.get("id") in seen:
                    continue
                seen.add(game.get("id"))
                found.append(game)
    return found


def due_now(now: float | None = None) -> bool:
    """True when any regular-season game needs a watcher. Fail open."""
    now = time.time() if now is None else now
    try:
        games = _games(now)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"schedule unavailable: {error}", file=sys.stderr)
        return True
    for game in games:
        if game.get("gameType") not in (None, 2):
            continue
        start = _unix(game.get("startTimeUTC") or "")
        if start is None:
            continue
        if due_state(game.get("gameState") or "", start, now):
            return True
    return False


def main() -> int:
    print("yes" if due_now() else "no")
    return 0


if __name__ == "__main__":
    sys.exit(main())
