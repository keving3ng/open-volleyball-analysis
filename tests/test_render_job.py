import subprocess
import threading
import time
from pathlib import Path

from vball_footage.render_job import RenderJob


def _wait_until_finished(job: RenderJob) -> str:
    deadline = time.monotonic() + 5
    while job.status().state == "running" and time.monotonic() < deadline:
        time.sleep(0.01)
    return job.status().state


def test_second_start_is_refused_while_running(tmp_path: Path) -> None:
    release = threading.Event()

    def slow_render(partial: Path) -> None:
        release.wait(5)
        partial.write_bytes(b"video")

    job = RenderJob()
    out = tmp_path / "exports" / "out.mp4"
    assert job.start(out, 1, slow_render) is True
    assert job.start(out, 1, slow_render) is False
    release.set()
    assert _wait_until_finished(job) == "done"
    assert out.read_bytes() == b"video"
    assert job.output == out


def test_failed_render_keeps_previous_video(tmp_path: Path) -> None:
    def failing_render(partial: Path) -> None:
        raise subprocess.CalledProcessError(1, "ffmpeg")

    previous = tmp_path / "out.mp4"
    previous.write_bytes(b"old")
    job = RenderJob()
    job.start(previous, 1, failing_render)
    assert _wait_until_finished(job) == "failed"
    assert previous.read_bytes() == b"old"
    assert job.output is None
