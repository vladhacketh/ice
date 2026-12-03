"""HTTP GET for the public NHL and Polymarket APIs. No key."""

import json
import time
import urllib.error
import urllib.request

USER_AGENT = "Mozilla/5.0 (compatible; ICE/0.1; +https://github.com/vladhacketh/ice)"


def fetch_json(url: str, source: str = "API"):
    """GET a URL and parse the JSON body. Follows redirects. Retries once in a while."""
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    last_error = None
    for attempt in range(5):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                raw = response.read()
            return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as error:
            last_error = error
            if error.code in (429, 500, 502, 503, 504) and attempt < 4:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise RuntimeError(f"{source} returned HTTP {error.code} for {url}") from error
        except urllib.error.URLError as error:
            last_error = error
            if attempt < 4:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise RuntimeError(f"Could not reach {source} ({url}): {error.reason}") from error
    raise RuntimeError(f"Could not fetch {url}: {last_error}")
