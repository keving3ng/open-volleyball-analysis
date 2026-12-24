"""Find and follow the players of already cut videos in a background process, one video after another, for the guide's
"Find players" step. The line is kept in a file, so it carries on when the app is restarted."""

import fcntl
import json
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import IO

LOG_NAME = "find_players.log"
LOCK_NAME = "find_players.lock"
LINE_FILE_NAME = ".player_search_line.json"
FINISHED = "Everyone is found"  # the search's last words, so one that outlived the app that started it can be told apart
LOOK_AGAIN_SECONDS = 1.0


@dataclass(frozen=True)
class FindPlayersStatus:
    state: str  # "idle", "running", "waiting" in line, "done" or "failed"
    message: str


@dataclass(frozen=True)
class SearchInLine:
    work_dir: Path
    status: FindPlayersStatus
    ended_at: float | None  # seconds since 1970


@dataclass(frozen=True)
class _Ended:
    state: str
    at: float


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


def _last_words(work_dir: Path) -> str:
    log = work_dir / LOG_NAME
    lines = log.read_text(errors="replace").strip().splitlines() if log.exists() else []
    return lines[-1] if lines else ""


def _search(work_dir: Path, lock: IO[str]) -> str:
    command = [sys.executable, "-m", "vball_footage.cli", "--track-only", "--work-dir", str(work_dir)]
    with lock, (work_dir / LOG_NAME).open("w") as log:
        result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=False, pass_fds=(lock.fileno(),))
    return "done" if result.returncode == 0 else "failed"


def _outlive(work_dir: Path) -> str:
    """How a search started before the app was restarted ended, once it has."""
    while _is_locked(work_dir):
        time.sleep(LOOK_AGAIN_SECONDS)
    return "done" if _last_words(work_dir) == FINISHED else "failed"


class FindPlayersJob:
    """Runs `open-volleyball --track-only --work-dir FOLDER` for each video in line, output in FOLDER/find_players.log."""

    def __init__(self, library_root: Path | None = None) -> None:
        self._lock = threading.Lock()
        self._root = library_root
        self._waiting: list[Path] = []
        self._ended: dict[Path, _Ended] = {}
        started_before = self._read_line()
        self._current = started_before
        self._is_working = started_before is not None or bool(self._waiting)
        if self._is_working:
            threading.Thread(target=self._work_through, args=(started_before,), daemon=True).start()

    def start(self, work_dir: Path) -> bool:
        """Put a video in line; it is searched at once when nothing else is. False when it is already there."""
        with self._lock:
            if work_dir == self._current or work_dir in self._waiting or _is_locked(work_dir):
                return False
            self._ended.pop(work_dir, None)
            self._waiting.append(work_dir)
            self._save_line()
            if not self._is_working:
                self._is_working = True
                self._take_next()
                threading.Thread(target=self._work_through, args=(None,), daemon=True).start()
        return True

    def leave_line(self, work_dir: Path) -> bool:
        """False when it isn't waiting: a search under way is not stopped."""
        with self._lock:
            if work_dir not in self._waiting:
                return False
            self._waiting.remove(work_dir)
            self._save_line()
        return True

    def status(self, work_dir: Path) -> FindPlayersStatus:
        """How this video's search is going."""
        with self._lock:
            return self._status(work_dir)

    def line(self) -> list[SearchInLine]:
        """The search under way, those waiting in order, then those that ended since the app was started."""
        with self._lock:
            current = [self._current] if self._current is not None else []
            going = [SearchInLine(work_dir, self._status(work_dir), None) for work_dir in [*current, *self._waiting]]
            return going + [SearchInLine(work_dir, self._status(work_dir), ended.at) for work_dir, ended in self._ended.items()]

    def _status(self, work_dir: Path) -> FindPlayersStatus:
        if work_dir in self._waiting:
            return FindPlayersStatus("waiting", "")
        if work_dir in self._ended:
            return FindPlayersStatus(self._ended[work_dir].state, _last_words(work_dir))
        if work_dir == self._current or _is_locked(work_dir):
            return FindPlayersStatus("running", _last_words(work_dir))
        return FindPlayersStatus("idle", "")

    def _work_through(self, started_before: Path | None) -> None:
        if started_before is not None:
            self._end(started_before, _outlive(started_before))
        while (work_dir := self._next()) is not None:
            lock = _take_lock(work_dir)
            self._end(work_dir, _search(work_dir, lock) if lock is not None else _outlive(work_dir))

    def _next(self) -> Path | None:
        with self._lock:
            if self._current is None:
                self._take_next()
            self._is_working = self._current is not None
            return self._current

    def _take_next(self) -> None:
        if not self._waiting:
            return
        self._current = self._waiting.pop(0)
        (self._current / LOG_NAME).unlink(missing_ok=True)  # an earlier search's last words are not this one's
        self._save_line()

    def _end(self, work_dir: Path, state: str) -> None:
        with self._lock:
            self._current = None
            self._ended[work_dir] = _Ended(state, time.time())
            self._save_line()

    def _read_line(self) -> Path | None:
        """Fills in who is waiting; returns the video whose search was under way."""
        if self._root is None or not (self._root / LINE_FILE_NAME).exists():
            return None
        saved = json.loads((self._root / LINE_FILE_NAME).read_text())
        self._waiting = [self._root / folder for folder in saved["waiting"] if (self._root / folder).is_dir()]
        current = self._root / saved["searching"] if saved["searching"] else None
        return current if current is not None and current.is_dir() else None

    def _save_line(self) -> None:
        if self._root is None:
            return
        # Beside the videos and by their folders in it, so a copy of the library never searches the original's videos.
        saved = {"searching": str(self._current.relative_to(self._root)) if self._current else None,
                 "waiting": [str(work_dir.relative_to(self._root)) for work_dir in self._waiting]}
        (self._root / LINE_FILE_NAME).write_text(json.dumps(saved))
