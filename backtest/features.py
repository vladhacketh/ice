"""Pre-game features. Not built yet.

v1, from docs/research/nhl-edge-inputs.md, uses only earlier games:

- team strength, with a prior from the previous season
- rolling 5-on-5 score-adjusted expected-goal share
- shrunk power-play and penalty-kill rates, plus penalty rate
- starting goalie goals saved above expected
- home ice
- rest, including a back-to-back flag

Every value has to be knowable before puck drop.
"""


def build_features(game: dict) -> dict:
    raise NotImplementedError(
        "Features are not built yet. The smoke test only checks the data sources."
    )
