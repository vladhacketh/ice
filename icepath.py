"""Put each code folder on the import path.

Modules keep the names they already had (`import alert`, `import paper`).
The folders are ordinary directories on that path, not packages. Do not
add `__init__.py` in them: a package named `model` would hide `model.py`.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FOLDERS = ("watcher", "scoring", "model", "search", "studies", "tests")


def install() -> None:
    for name in FOLDERS:
        folder = ROOT / name
        text = str(folder)
        if folder.is_dir() and text not in sys.path:
            sys.path.insert(0, text)


install()
