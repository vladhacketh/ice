"""Expected goals from shot distance, angle, and type.

The chance a shot becomes a goal is a logistic regression. For a game
in 2025/26 the fit uses only shots from earlier games. Last season is
allowed, because that season was already over.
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

# Goal line sits 11 feet from the end boards, and the rink is 200 feet,
# so each net is at x = +89 or x = -89 in the NHL coordinates.
NET_X = 89.0

RIDGE = 1e-4


def shot_distance_and_angle(x, y, defending_side, shooter_is_home):
    """Feet and degrees to the net the shooter is attacking.

    `defending_side` is which end the home goalie is on ("left" or
    "right"). Returns None when the coordinates are missing or absurd.
    """
    side = (defending_side or "").lower()
    if side not in ("left", "right"):
        return None
    if x is None or y is None:
        return None
    home_net = NET_X if side == "right" else -NET_X
    net_x = -home_net if shooter_is_home else home_net
    dx = abs(net_x - float(x))
    dy = abs(float(y))
    distance = math.hypot(dx, dy)
    if distance < 1 or distance > 125:
        return None
    angle = math.degrees(math.atan2(dy, max(dx, 0.5)))
    return distance, angle


def shot_type_flags(shot_type: str) -> dict:
    """Four yes/no flags. Wrist and snap shots are the baseline."""
    name = (shot_type or "").lower()
    return {
        "tip": 1 if name in ("tip-in", "deflection", "bat", "poke") else 0,
        "slap": 1 if name in ("slap", "slapshot") else 0,
        "backhand": 1 if name == "backhand" else 0,
        "wrap": 1 if "wrap" in name else 0,
    }


def _matrix(shots: list[dict]) -> tuple[np.ndarray, np.ndarray]:
    rows = []
    goals = []
    for shot in shots:
        rows.append([
            1.0,
            shot["dist"],
            shot["angle"],
            shot["tip"],
            shot["slap"],
            shot["backhand"],
            shot["wrap"],
        ])
        goals.append(shot["is_goal"])
    return np.asarray(rows, dtype=float), np.asarray(goals, dtype=float)


def fit_shot_model(shots: list[dict]) -> np.ndarray:
    """Logistic fit. One row per shot. Target is 1 if that shot was a goal."""
    x_matrix, goals = _matrix(shots)
    beta = np.zeros(x_matrix.shape[1])
    for _ in range(25):
        linear = np.clip(x_matrix @ beta, -20, 20)
        probability = 1.0 / (1.0 + np.exp(-linear))
        weight = np.maximum(probability * (1.0 - probability), 1e-6)
        gradient = x_matrix.T @ (goals - probability)
        hessian = x_matrix.T @ (x_matrix * weight[:, None])
        hessian = hessian + np.eye(len(beta)) * RIDGE
        step = np.linalg.solve(hessian, gradient)
        beta = beta + step
        if np.max(np.abs(step)) < 1e-8:
            break
    return beta


def predict_shot(beta: np.ndarray, shot: dict) -> float:
    linear = (
        beta[0]
        + beta[1] * shot["dist"]
        + beta[2] * shot["angle"]
        + beta[3] * shot["tip"]
        + beta[4] * shot["slap"]
        + beta[5] * shot["backhand"]
        + beta[6] * shot["wrap"]
    )
    linear = max(-20.0, min(20.0, float(linear)))
    return 1.0 / (1.0 + math.exp(-linear))


def check_distance_makes_sense(beta: np.ndarray) -> None:
    """A shot from the slot should be more dangerous than a shot from the point."""
    close = predict_shot(beta, {"dist": 12, "angle": 15, "tip": 0, "slap": 0, "backhand": 0, "wrap": 0})
    far = predict_shot(beta, {"dist": 55, "angle": 20, "tip": 0, "slap": 0, "backhand": 0, "wrap": 0})
    if close <= far:
        raise RuntimeError(
            "Expected goals are higher from far away than from close in. "
            "Shot distance is pointed at the wrong net. "
            f"Close shot {close:.3f}, far shot {far:.3f}."
        )


def coefficient_names() -> list[str]:
    return ["intercept", "distance", "angle", "tip", "slap", "backhand", "wrap"]
