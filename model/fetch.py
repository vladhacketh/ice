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


def fetch_json(url: str, source: str = "API"):
    """GET a URL and parse the JSON body. Follows redirects. Retries once in a while."""
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    last_error = None
    for attempt in range(5):
        _pace()
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                raw = response.read()
            return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as error:
            last_error = error
            if error.code in (429, 500, 502, 503, 504) and attempt < 4:
                time.sleep(2 ** attempt)
                continue
            raise RuntimeError(f"{source} returned HTTP {error.code} for {url}") from error
        except (urllib.error.URLError, TimeoutError) as error:
            last_error = error
            if attempt < 4:
                time.sleep(2 ** attempt)
                continue
            reason = getattr(error, "reason", error)
            raise RuntimeError(f"Could not reach {source} ({url}): {reason}") from error
    raise RuntimeError(f"Could not fetch {url}: {last_error}")
