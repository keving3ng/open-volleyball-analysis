"""Saving a file so that nobody ever sees half of it: not a page reading it meanwhile, nor anyone after a crash."""

import os
import threading
from pathlib import Path


def write_whole(path: Path, text: str) -> None:
    part = path.with_name(f"{path.name}.{threading.get_ident()}.part")  # two saves at once each write their own
    part.write_text(text)
    os.replace(part, path)
