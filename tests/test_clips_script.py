"""clips.sh, run with stand-ins for every tool it calls, so nothing is installed or downloaded."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ("uv", "ffmpeg", "ffprobe", "yt-dlp")


def _run(tmp_path: Path, *args: str) -> tuple[subprocess.CompletedProcess[str], str]:
    repo, tools, log = tmp_path / "repo", tmp_path / "tools", tmp_path / "calls.log"
    repo.mkdir(exist_ok=True)
    tools.mkdir(exist_ok=True)
    shutil.copy(ROOT / "clips.sh", repo / "clips.sh")
    for tool in TOOLS:
        stand_in = tools / tool
        stand_in.write_text(f'#!/bin/sh\necho "{tool} $*" >> "{log}"\n')
        stand_in.chmod(0o755)
    environment = {**os.environ, "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}", "HOME": str(tmp_path)}
    result = subprocess.run(["bash", str(repo / "clips.sh"), *args], cwd=tmp_path, env=environment,
                            capture_output=True, text=True, check=False)
    return result, log.read_text() if log.exists() else ""


@pytest.mark.skipif(os.name == "nt", reason="needs bash")
def test_a_video_given_by_a_relative_path_is_cut_into_its_own_folder(tmp_path: Path) -> None:
    (tmp_path / "match.mp4").write_bytes(b"video")
    result, calls = _run(tmp_path, "match.mp4", "friday")
    assert result.returncode == 0, result.stderr
    assert f"open-volleyball {tmp_path / 'match.mp4'} --work-dir work/friday" in calls


@pytest.mark.skipif(os.name == "nt", reason="needs bash")
def test_a_video_already_cut_is_not_cut_again(tmp_path: Path) -> None:
    (tmp_path / "match.mp4").write_bytes(b"video")
    review = tmp_path / "repo" / "work" / "friday" / "review"
    review.mkdir(parents=True)
    (review / "spans.json").write_text("{}")
    result, calls = _run(tmp_path, "match.mp4", "friday")
    assert result.returncode == 0, result.stderr
    assert "--work-dir" not in calls
    assert "already cut" in result.stdout


@pytest.mark.skipif(os.name == "nt", reason="needs bash")
def test_the_editor_opens_on_the_chosen_port_without_cutting(tmp_path: Path) -> None:
    result, calls = _run(tmp_path, "--editor", "9000")
    assert result.returncode == 0, result.stderr
    assert "open-volleyball --library work --port 9000" in calls
    assert "--work-dir" not in calls
