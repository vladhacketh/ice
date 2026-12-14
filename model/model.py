"""Walk-forward win probabilities.

For each date the logistic regression is fit on games from earlier
dates only. Home ice, rest, and the goalie weight stay at the published
values in constants.py. The other weights start at those priors and can
move if the earlier games disagree.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import math

import numpy as np

import constants


def sigmoid(value: float) -> float:
    value = max(-20.0, min(20.0, value))
    return 1.0 / (1.0 + math.exp(-value))


def logit(probability: float) -> float:
    probability = min(0.98, max(0.02, probability))
    return math.log(probability / (1.0 - probability))


def fit_logistic(x_matrix, goals, offset, prior_mean, prior_pull) -> np.ndarray:
    """Ridge logistic regression. `offset` is added and not fit."""
    beta = np.array(prior_mean, dtype=float)
    mean = np.array(prior_mean, dtype=float)
    pull = np.array(prior_pull, dtype=float)
    for _ in range(30):
        linear = np.clip(offset + x_matrix @ beta, -20, 20)
        probability = 1.0 / (1.0 + np.exp(-linear))
        weight = np.maximum(probability * (1.0 - probability), 1e-6)
        gradient = x_matrix.T @ (goals - probability) - pull * (beta - mean)
        hessian = x_matrix.T @ (x_matrix * weight[:, None]) + np.diag(pull)
        step = np.linalg.solve(hessian, gradient)
        beta = beta + step
        if float(np.max(np.abs(step))) < 1e-8:
            break
    return beta


def columns_for(include: set[str]) -> list[str]:
    """Which inputs are estimated, as opposed to held at a published weight."""
    columns = []
    if "elo" in include:
        columns.append("elo")
    if "xg" in include:
        columns.append("xg")
    if "special" in include:
        columns.extend(["pp", "pk", "pen"])
    return columns


def offset_for(game: dict, include: set[str]) -> float:
    """Published home, goalie, and rest adjustments. Not estimated."""
    offset = 0.0
    if "home" in include:
        offset += constants.HOME_LOG_ODDS
    if "goalie" in include:
        offset += constants.GOALIE_LOG_ODDS * game["gsax"]
    if "rest" in include:
        offset += constants.REST_LOG_ODDS * game["rest"]
    return offset


def walk_forward(
    rows: list[dict],
    include: set[str],
    offset_fn=None,
    prior_mean=None,
    prior_pull=None,
    min_train: int = 40,
) -> dict:
    """Map game id -> home win probability, for scored games only.

    Training rows are every earlier game in `rows`, including warm-up
    games that we do not score. Games on the same date share one fit.
    """
    columns = columns_for(include) if offset_fn is None else list(prior_mean.keys())
    if offset_fn is None:
        def offset_fn(game, include=include):
            return offset_for(game, include)
        prior_mean = {name: constants.PRIOR_WEIGHT[name] for name in columns}
        prior_pull = {name: constants.PRIOR_PULL[name] for name in columns}

    probabilities = {}
    train = []
    index = 0
    while index < len(rows):
        date = rows[index]["date"]
        day = []
        while index < len(rows) and rows[index]["date"] == date:
            day.append(rows[index])
            index += 1
        beta = _weights(train, columns, offset_fn, prior_mean, prior_pull, min_train)
        for game in day:
            if not game["scored"]:
                continue
            linear = offset_fn(game)
            for weight, name in zip(beta, columns):
                linear += float(weight) * game[name]
            probabilities[game["game_id"]] = sigmoid(linear)
        # Same-day results become training only for later dates.
        train.extend(day)
    return probabilities


def _weights(train, columns, offset_fn, prior_mean, prior_pull, min_train):
    if not columns:
        return []
    means = [prior_mean[name] for name in columns]
    if len(train) < min_train:
        return means
    x_matrix = np.array([[game[name] for name in columns] for game in train], dtype=float)
    goals = np.array([game["home_win"] for game in train], dtype=float)
    offset = np.array([offset_fn(game) for game in train], dtype=float)
    pull = [prior_pull[name] for name in columns]
    beta = fit_logistic(x_matrix, goals, offset, means, pull)
    return beta
