"""Saving a file so that nobody ever sees half of it: not a page reading it meanwhile, nor anyone after a crash."""

import hashlib
import os
import threading
from pathlib import Path

import numpy as np


def write_whole(path: Path, text: str) -> None:
    part = path.with_name(f"{path.name}.{threading.get_ident()}.part")  # two saves at once each write their own
    part.write_text(text)
    os.replace(part, path)


def write_whole_arrays(path: Path, **arrays: np.ndarray) -> None:
    part = path.with_name(f"{path.stem}.{threading.get_ident()}.part.npz")  # numpy adds .npz to any other name
    np.savez_compressed(part, **arrays)
    os.replace(part, path)


def version_of(*paths: Path) -> str:
    """Tells whether files are still what someone read earlier."""
    contents = [hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else "none" for path in paths]
    return hashlib.sha256(" ".join(contents).encode()).hexdigest()
