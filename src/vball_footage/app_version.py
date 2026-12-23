"""Which version of the app is running, so a page opened before an update can tell (static/newer_version.js)."""

import hashlib
from collections.abc import Iterable
from pathlib import Path

PACKAGE_DIR = Path(__file__).parent
STATIC_DIR = PACKAGE_DIR / "static"


def _digest(files: Iterable[Path]) -> str:
    digest = hashlib.sha256()
    for file in sorted(files):
        digest.update(file.name.encode())
        digest.update(file.read_bytes())
    return digest.hexdigest()


# The code is the one this process started with; the pages are read from disk each time they are opened.
_CODE = _digest(PACKAGE_DIR.glob("*.py"))


def app_version() -> str:
    return hashlib.sha256(f"{_CODE} {_digest(STATIC_DIR.iterdir())}".encode()).hexdigest()
