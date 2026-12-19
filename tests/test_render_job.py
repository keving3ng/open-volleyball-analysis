import subprocess
import threading
import time
from pathlib import Path

import pytest

from vball_footage import render_job
from vball_footage.dead_time import Span
from vball_footage.render_job import RenderJob

SPANS = [Span(1.0, 2.0)]


def _wait_until_finished(job: RenderJob) -> str:
    deadline = time.monotonic() + 5
    while job.status().state == "running" and time.monotonic() < deadline:
        time.sleep(0.01)
    return job.status().state


def test_second_start_is_refused_while_running(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    release = threading.Event()

    def slow_render(video: Path, spans: list[Span], out_path: Path) -> None:
        release.wait(5)
        out_path.write_bytes(b"video")

    monkeypatch.setattr(render_job, "render_kept_video", slow_render)
    job = RenderJob(tmp_path / "in.mp4", tmp_path / "out.mp4")
    assert job.start(SPANS) is True
    assert job.start(SPANS) is False
    release.set()
    assert _wait_until_finished(job) == "done"
    assert (tmp_path / "out.mp4").read_bytes() == b"video"


def test_failed_render_keeps_previous_video(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def failing_render(video: Path, spans: list[Span], out_path: Path) -> None:
        raise subprocess.CalledProcessError(1, "ffmpeg")

    monkeypatch.setattr(render_job, "render_kept_video", failing_render)
    previous = tmp_path / "out.mp4"
    previous.write_bytes(b"old")
    job = RenderJob(tmp_path / "in.mp4", previous)
    job.start(SPANS)
    assert _wait_until_finished(job) == "failed"
    assert previous.read_bytes() == b"old"
