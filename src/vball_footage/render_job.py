"""Render the kept-clips video in the background, so the editor can start it and report progress."""

import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from vball_footage.dead_time import Span
from vball_footage.review import render_kept_video


@dataclass(frozen=True)
class RenderStatus:
    state: str  # "idle", "running", "done" or "failed"
    clips: int
    seconds: float
    message: str


class RenderJob:
    """One render at a time. Writes to a temporary file and renames it, so a failed render keeps the old video."""

    def __init__(self, video: Path, out_path: Path) -> None:
        self._video = video
        self._out_path = out_path
        self._lock = threading.Lock()
        self._status = RenderStatus("idle", 0, 0.0, "")
        self._started = 0.0

    def status(self) -> RenderStatus:
        with self._lock:
            if self._status.state != "running":
                return self._status
            return RenderStatus("running", self._status.clips, time.monotonic() - self._started, "")

    def start(self, spans: list[Span]) -> bool:
        """Start rendering; returns False if a render is already running."""
        with self._lock:
            if self._status.state == "running":
                return False
            self._status = RenderStatus("running", len(spans), 0.0, "")
            self._started = time.monotonic()
        threading.Thread(target=self._run, args=(spans,), daemon=True).start()
        return True

    def _run(self, spans: list[Span]) -> None:
        partial = self._out_path.with_suffix(".partial.mp4")
        try:
            render_kept_video(self._video, spans, partial)
            partial.replace(self._out_path)
        except (subprocess.CalledProcessError, OSError) as error:
            print(f"render failed: {error}", flush=True)
            self._finish("failed", str(error))
            return
        self._finish("done", f"Saved {self._out_path.name}")

    def _finish(self, state: str, message: str) -> None:
        with self._lock:
            self._status = RenderStatus(state, self._status.clips, time.monotonic() - self._started, message)
