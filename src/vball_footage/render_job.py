"""Render the kept-clips video in the background, so the editor can start it and report progress."""

import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RenderStatus:
    state: str  # "idle", "running", "done" or "failed"
    clips: int
    seconds: float
    message: str


class RenderJob:
    """One render at a time. Writes to a temporary file and renames it, so a failed render keeps the old video."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._status = RenderStatus("idle", 0, 0.0, "")
        self._started = 0.0
        self._output: Path | None = None

    def status(self) -> RenderStatus:
        with self._lock:
            if self._status.state != "running":
                return self._status
            return RenderStatus("running", self._status.clips, time.monotonic() - self._started, "")

    @property
    def output(self) -> Path | None:
        """The last finished render, if any."""
        with self._lock:
            return self._output if self._status.state == "done" else None

    def start(self, out_path: Path, clips: int, render: Callable[[Path], None]) -> bool:
        """Run render(partial_path) in the background; returns False if a render is already running."""
        with self._lock:
            if self._status.state == "running":
                return False
            self._status = RenderStatus("running", clips, 0.0, "")
            self._started = time.monotonic()
        threading.Thread(target=self._run, args=(out_path, render), daemon=True).start()
        return True

    def _run(self, out_path: Path, render: Callable[[Path], None]) -> None:
        partial = out_path.with_name(f"{out_path.stem}.partial{out_path.suffix}")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            render(partial)
            partial.replace(out_path)
        except (subprocess.CalledProcessError, OSError) as error:
            print(f"render failed: {error}", flush=True)
            self._finish("failed", str(error), None)
            return
        self._finish("done", str(out_path), out_path)

    def _finish(self, state: str, message: str, output: Path | None) -> None:
        with self._lock:
            self._status = RenderStatus(state, self._status.clips, time.monotonic() - self._started, message)
            self._output = output
