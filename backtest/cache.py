"""Save raw API replies under data/raw/. That folder is gitignored."""

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = REPO_ROOT / "data" / "raw"


def save_json(relative_path: str, payload) -> Path:
    """Write one JSON file and return its path."""
    path = RAW_DIR / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8")
    return path


def relative_to_repo(path: Path) -> str:
    """Path printed to the terminal, starting at the repo root."""
    return path.relative_to(REPO_ROOT).as_posix()
