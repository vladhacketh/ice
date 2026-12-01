"""Read one game from the public NHL API. No key."""

import json
import urllib.error
import urllib.request

NHL_WEB = "https://api-web.nhle.com"
USER_AGENT = "Mozilla/5.0 (compatible; ICE/0.1; +https://github.com/vladhacketh/ice)"

# Edmonton at Toronto, 13 December 2025. Used in docs/research/nhl-edge-inputs.md.
SAMPLE_GAME_ID = 2025020499


def fetch_json(url: str):
    """GET a URL and parse the JSON body. Follows redirects."""
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"NHL API returned HTTP {error.code} for {url}") from error
    except urllib.error.URLError as error:
        raise RuntimeError(f"Could not reach the NHL API ({url}): {error.reason}") from error
    return json.loads(raw.decode("utf-8"))


def fetch_boxscore(game_id: int) -> dict:
    """Box score for one game: teams, date, score, season."""
    url = f"{NHL_WEB}/v1/gamecenter/{game_id}/boxscore"
    return fetch_json(url)


def team_label(team: dict) -> str:
    """'Edmonton Oilers' from the box score team object."""
    city = team["placeName"]["default"]
    name = team["commonName"]["default"]
    return f"{city} {name}"


def common_name(team: dict) -> str:
    return team["commonName"]["default"]
