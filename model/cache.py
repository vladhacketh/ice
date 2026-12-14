"""Save raw API replies under data/raw/. That folder is gitignored."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = REPO_ROOT / "data" / "raw"


def raw_path(relative_path: str) -> Path:
    return RAW_DIR / relative_path


def exists(relative_path: str) -> bool:
    path = raw_path(relative_path)
    return path.exists() and path.stat().st_size > 0


def load_json(relative_path: str):
    """Read one cached JSON file. Returns None if it is not there yet."""
    path = raw_path(relative_path)
    if not path.exists() or path.stat().st_size == 0:
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(relative_path: str, payload, pretty: bool = True) -> Path:
    """Write one JSON file and return its path.

    Bulk downloads use pretty=False so the cache stays smaller.
    """
    path = raw_path(relative_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if pretty:
        text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    else:
        text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    path.write_text(text, encoding="utf-8")
    return path


def relative_to_repo(path: Path) -> str:
    """Path printed to the terminal, starting at the repo root."""
    return path.relative_to(REPO_ROOT).as_posix()
