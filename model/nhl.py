"""Read games from the public NHL API. No key."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import fetch

NHL_WEB = "https://api-web.nhle.com"

# Edmonton at Toronto, 13 December 2025. Used in docs/research/nhl-edge-inputs.md.
SAMPLE_GAME_ID = 2025020499


def fetch_json(url: str):
    """GET a URL and parse the JSON body. Follows redirects."""
    return fetch.fetch_json(url, source="NHL API")


def fetch_boxscore(game_id: int) -> dict:
    """Box score for one game: teams, date, score, season."""
    url = f"{NHL_WEB}/v1/gamecenter/{game_id}/boxscore"
    return fetch_json(url)


def fetch_schedule(team: str, season: int) -> dict:
    """One club's season schedule, including preseason and playoffs."""
    url = f"{NHL_WEB}/v1/club-schedule-season/{team}/{season}"
    return fetch_json(url)


def fetch_play_by_play(game_id: int) -> dict:
    """Every event in one game: shots, goals, penalties."""
    url = f"{NHL_WEB}/v1/gamecenter/{game_id}/play-by-play"
    return fetch_json(url)


def is_final_regular_season(game: dict, season: int) -> bool:
    """True for a finished regular-season game in `season`.

    gameType 2 is the regular season. OFF and FINAL both mean the game
    is over. Preseason is type 1. Playoffs are type 3.
    """
    if game.get("season") != season or game.get("gameType") != 2:
        return False
    return game.get("gameState") in ("OFF", "FINAL")


def team_label(team: dict) -> str:
    """'Edmonton Oilers' from the box score team object."""
    city = team["placeName"]["default"]
    name = team["commonName"]["default"]
    return f"{city} {name}"


def common_name(team: dict) -> str:
    return team["commonName"]["default"]
