"""Score a finished backtest. Not built yet.

The plan asks for accuracy, log loss, calibration, hypothetical profit
when the edge is above 5 points, and closing-line value. The warm-up
weeks at the start of the season are not scored.
"""


def score(predictions: list) -> dict:
    raise NotImplementedError(
        "Scoring starts after the model has predictions for the season."
    )
