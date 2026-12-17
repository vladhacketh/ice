"""The bot's own log. It is committed to the ice-paper branch, like the paper log."""

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def path() -> Path:
    raw = os.environ.get("BOT_LOG") or ""
    if raw:
        return Path(raw)
    return Path(__file__).resolve().parent / "log.json"


def load() -> dict:
    file = path()
    if not file.is_file():
        return {"entries": [], "seen": []}
    data = json.loads(file.read_text(encoding="utf-8"))
    data.setdefault("entries", [])
    data.setdefault("seen", [])
    return data


def save(book: dict) -> None:
    file = path()
    file.parent.mkdir(parents=True, exist_ok=True)
    tmp = file.with_suffix(file.suffix + ".tmp")
    tmp.write_text(json.dumps(book, indent=2) + "\n", encoding="utf-8")
    tmp.replace(file)


def add(book: dict, entry: dict) -> dict:
    book.setdefault("entries", []).append(entry)
    return entry


def seen(book: dict, key: str) -> bool:
    return key in (book.get("seen") or [])


def mark(book: dict, key: str) -> None:
    book.setdefault("seen", [])
    if key not in book["seen"]:
        book["seen"].append(key)


# A failed import can be retried. Anything else that was logged is final.
TRANSIENT_REASONS = {"ImportError", "ModuleNotFoundError"}


def _rows(book: dict, key: str) -> list:
    return [entry for entry in (book.get("entries") or []) if entry.get("paper_id") == key]


def _blocking(rows: list) -> bool:
    """True when one of these rows is a real order or a final skip."""
    for entry in rows:
        if entry.get("kind") in ("intent",):
            continue
        if entry.get("kind") == "skip" and entry.get("reason") in TRANSIENT_REASONS:
            continue
        return True
    return False


def _lost_goal_order(key: str) -> bool:
    """game:strategy:event. A publish can keep this in seen and drop the row."""
    parts = [part for part in str(key).split(":") if part != ""]
    return len(parts) == 3 and parts[0].isdigit() and parts[-1].isdigit()


def finished(book: dict, key: str) -> bool:
    """True when this bet must not be sent again.

    An old pregame id is marked with no row, and that mark stays. A goal
    order whose row was lost, and a skip that is only an ImportError or a
    crash, do not count: the next tick can still send them. A live order
    counts even when its mark was lost, so it is not sent twice.
    """
    rows = _rows(book, key)
    if any(entry.get("kind") in ("live", "dry-run", "stopped", "fill") for entry in rows):
        return True
    if rows and not _blocking(rows):
        return False
    if key not in (book.get("seen") or []):
        return False
    if not rows and _lost_goal_order(key):
        return False
    return True
