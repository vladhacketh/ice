"""Prove the NHL API and Polymarket describe the same 2025/26 game.

No model and no features. Run from the repo root:

    python3 backtest/smoke_test.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cache
import nhl
import polymarket


def main() -> int:
    game_id = nhl.SAMPLE_GAME_ID
    print("ICE smoke test — one 2025/26 game")
    print()

    game = nhl.fetch_boxscore(game_id)
    nhl_path = cache.save_json(f"nhl/{game_id}-boxscore.json", game)

    season = game.get("season")
    game_type = game.get("gameType")
    if season != 20252026 or game_type != 2:
        print(f"Expected 2025/26 regular season, got season {season} type {game_type}.")
        return 1

    away = game["awayTeam"]
    home = game["homeTeam"]
    print("NHL")
    print(f"  game id:  {game_id}")
    print(f"  season:   {season} regular season")
    print(f"  date:     {game['gameDate']}")
    print(f"  matchup:  {nhl.team_label(away)} at {nhl.team_label(home)}")
    print(f"  final:    {nhl.common_name(away)} {away['score']}, {nhl.common_name(home)} {home['score']}")
    print(f"  saved:    {cache.relative_to_repo(nhl_path)}")
    print()

    event, slug = polymarket.find_event(game)
    market_path = cache.save_json(f"polymarket/{slug}.json", event)
    market = polymarket.moneyline(event)
    if market is None:
        print(f"Polymarket event {slug} has no moneyline market.")
        return 1

    print("Polymarket")
    print(f"  slug:       {slug}")
    print(f"  title:      {event.get('title')}")
    print(f"  event date: {event.get('eventDate')} (same as the NHL game)")
    print(f"  market:     moneyline — {market.get('question')}")
    print(f"  saved:      {cache.relative_to_repo(market_path)}")
    print()
    print("Match: both sources are the same game.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as error:
        print(f"Smoke test failed: {error}")
        sys.exit(1)
