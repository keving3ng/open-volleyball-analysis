"""Add a video to the library from the editor: cut it in a background process, one folder per video."""

import re
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlparse

PROCESS_LOG_NAME = "process.log"
LOG_TAIL_LINES = 1
UNSAFE_NAME_CHARACTERS = re.compile(r"[^A-Za-z0-9_-]+")


def folder_name_for(source: str) -> str:
    """A short folder name: the YouTube id for a YouTube link, otherwise the file or last path part."""
    if source.startswith(("http://", "https://")):
        parsed = urlparse(source)
        video_id = parse_qs(parsed.query).get("v", [""])[0]
        stem = video_id or Path(parsed.path).stem
    else:
        stem = Path(source).expanduser().stem
    return UNSAFE_NAME_CHARACTERS.sub("-", stem).strip("-") or "video"


def unused_folder(root: Path, name: str) -> Path:
    """root/name, or root/name-2, -3, ... when that folder already exists."""
    candidate = root / name
    number = 2
    while candidate.exists():
        candidate = root / f"{name}-{number}"
        number += 1
    return candidate


@dataclass(frozen=True)
class JobStatus:
    name: str
    source: str
    state: str  # "running", "done" or "failed"
    last_line: str


class ProcessingJob:
    """Runs `open-volleyball SOURCE --work-dir FOLDER` and keeps its output in FOLDER/process.log."""

    def __init__(self, source: str, work_dir: Path) -> None:
        self.source = source
        self.work_dir = work_dir
        self._state = "running"
        self._lock = threading.Lock()
        work_dir.mkdir(parents=True)
        self._log_path = work_dir / PROCESS_LOG_NAME
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        command = [sys.executable, "-m", "vball_footage.cli", self.source, "--work-dir", str(self.work_dir)]
        with self._log_path.open("w") as log:
            result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=False)
        with self._lock:
            self._state = "done" if result.returncode == 0 else "failed"

    def status(self) -> JobStatus:
        with self._lock:
            state = self._state
        lines = self._log_path.read_text(errors="replace").strip().splitlines() if self._log_path.exists() else []
        last_line = lines[-1] if lines else "starting"
        return JobStatus(self.work_dir.name, self.source, state, last_line)
