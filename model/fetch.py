"""HTTP GET for the public NHL and Polymarket APIs. No key."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import json
import threading
import time
import urllib.error
import urllib.request

USER_AGENT = "Mozilla/5.0 (compatible; ICE/0.1; +https://github.com/vladhacketh/ice)"

# The replay sets this above zero so a season download does not stampede
# the public APIs. Zero leaves every other caller unpaced.
MIN_GAP = 0.0
_pace_lock = threading.Lock()
_next_start = 0.0

# The live watcher sets FAST_ESPN so a dead ESPN host cannot pin the
# 3-second goal loop. Scoreboard and summary then get one short try.
# espn_block_until is a wall-clock second. Callers that are not the
# watcher leave both alone and keep the long retry.
FAST_ESPN = False
ESPN_TIMEOUT = 8
ESPN_ATTEMPTS = 1
ESPN_BLOCK_SECONDS = 15 * 60
ESPN_MISS_SECONDS = 5 * 60
espn_block_until = 0.0


def _pace() -> None:
    """Wait out the shared gap, if one is set."""
    global _next_start
    gap = MIN_GAP
    if gap <= 0:
        return
    with _pace_lock:
        now = time.monotonic()
        wait = _next_start - now
        if wait > 0:
            time.sleep(wait)
        _next_start = time.monotonic() + gap


def fetch_json(url: str, source: str = "API", timeout: float | None = None, attempts: int | None = None):
    """GET a URL and parse the JSON body. Follows redirects. Retries once in a while.

    The default is five tries and a 60-second timeout. An ESPN URL during
    the live watcher, or a caller that passes timeout and attempts, does
    not get that storm. A host that just returned 403 or timed out is not
    called again until espn_block_until.
    """
    espn = "site.api.espn.com" in str(url)
    if espn and FAST_ESPN and time.time() < espn_block_until:
        raise RuntimeError(f"{source} is cooling down for {url}")
    if timeout is None:
        timeout = ESPN_TIMEOUT if espn and FAST_ESPN else 60
    if attempts is None:
        attempts = ESPN_ATTEMPTS if espn and FAST_ESPN else 5
    tries = attempts if attempts >= 1 else 1
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    last_error = None
    for attempt in range(tries):
        _pace()
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read()
            return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as error:
            last_error = error
            if espn and FAST_ESPN and error.code == 403:
                _block_espn(ESPN_BLOCK_SECONDS)
            if error.code in (429, 500, 502, 503, 504) and attempt + 1 < tries:
                time.sleep(2 ** attempt)
                continue
            raise RuntimeError(f"{source} returned HTTP {error.code} for {url}") from error
        except (urllib.error.URLError, TimeoutError) as error:
            last_error = error
            if attempt + 1 < tries:
                time.sleep(2 ** attempt)
                continue
            if espn and FAST_ESPN:
                _block_espn(ESPN_MISS_SECONDS)
            reason = getattr(error, "reason", error)
            raise RuntimeError(f"Could not reach {source} ({url}): {reason}") from error
    raise RuntimeError(f"Could not fetch {url}: {last_error}")


def _block_espn(seconds: float) -> None:
    """Quiet every ESPN URL until this many seconds from now."""
    global espn_block_until
    until = time.time() + seconds
    if until > espn_block_until:
        espn_block_until = until
