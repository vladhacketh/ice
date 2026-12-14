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
