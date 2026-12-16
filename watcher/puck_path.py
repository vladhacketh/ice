"""Geoblock from the order path when the watcher starts.

A blocked path sends an error webhook. The watcher still logs paper.
Each order checks again and is skipped when the path is blocked.
"""

import sys
from pathlib import Path

_root = Path(__file__).resolve().parents[1]
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))
if (_root / "icepath.py").is_file():
    import icepath  # noqa: F401

import bot.route as route
import webhook


def blocked_reason(path) -> str | None:
    try:
        payload = path.geoblock()
    except Exception:
        return "geoblock did not answer at puck drop"
    if not isinstance(payload, dict) or not isinstance(payload.get("blocked"), bool):
        return "geoblock did not answer at puck drop"
    if payload["blocked"]:
        return route.explain(payload) + " at puck drop"
    return None


def startup_reason(environ=None) -> str | None:
    try:
        path = route.OrderRoute.from_env(environ)
    except RuntimeError as error:
        return str(error)
    return blocked_reason(path)


def main(environ=None) -> int:
    reason = startup_reason(environ)
    if reason:
        webhook.error("geoblock", reason)
        webhook.flush()
        print(reason, flush=True)
    else:
        print("order path is clear", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
