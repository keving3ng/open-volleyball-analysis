"""Find and follow the players of an already cut video in a background process, for the guide's "Find players" step."""

import fcntl
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import IO

LOG_NAME = "find_players.log"
LOCK_NAME = "find_players.lock"


@dataclass(frozen=True)
class FindPlayersStatus:
    state: str  # "idle", "running", "done", "failed", or "busy" with another video
    message: str


def _take_lock(work_dir: Path) -> IO[str] | None:
    """The search holds this until it ends, also when the app that started it is restarted meanwhile. None when held."""
    lock = (work_dir / LOCK_NAME).open("w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        return None
    return lock


def _is_locked(work_dir: Path) -> bool:
    if not (work_dir / LOCK_NAME).exists():
        return False
    lock = _take_lock(work_dir)
    if lock is None:
        return True
    lock.close()
    return False


class FindPlayersJob:
    """One video at a time: runs `open-volleyball --track-only --work-dir FOLDER`, output in FOLDER/find_players.log."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state = "idle"
        self._work_dir: Path | None = None

    def start(self, work_dir: Path) -> bool:
        """False when a video's players are already being found."""
        with self._lock:
            if self._state == "running":
                return False
            lock = _take_lock(work_dir)
            if lock is None:
                return False
            self._state, self._work_dir = "running", work_dir
        threading.Thread(target=self._run, args=(work_dir, lock), daemon=True).start()
        return True

    def _run(self, work_dir: Path, lock: IO[str]) -> None:
        command = [sys.executable, "-m", "vball_footage.cli", "--track-only", "--work-dir", str(work_dir)]
        with lock, (work_dir / LOG_NAME).open("w") as log:
            result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=False, pass_fds=(lock.fileno(),))
        with self._lock:
            self._state = "done" if result.returncode == 0 else "failed"

    def status(self, work_dir: Path) -> FindPlayersStatus:
        """How this video's search is going."""
        with self._lock:
            state, running_for = self._state, self._work_dir
            if state != "running" and _is_locked(work_dir):  # started before the app was last restarted
                state, running_for = "running", work_dir
        if running_for != work_dir:
            return FindPlayersStatus("busy" if state == "running" else "idle", "")
        log = work_dir / LOG_NAME
        lines = log.read_text(errors="replace").strip().splitlines() if log.exists() else []
        return FindPlayersStatus(state, lines[-1] if lines else "")
