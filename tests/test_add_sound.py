"""Adding the original's sound to a copy leaves its pictures alone."""

import shutil
import subprocess
from pathlib import Path

import pytest

from vball_footage.add_sound import add_sound_to_library, picture_times
from vball_footage.export import has_audio
from vball_footage.review import render_scrub_proxy

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
SECONDS = 2


def _make(path: Path, *, with_sound: bool, starts_at: float = 0.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    sound = ["-f", "lavfi", "-i", f"sine=duration={SECONDS}", "-c:a", "aac"] if with_sound else []
    subprocess.run(["ffmpeg", "-v", "error", "-itsoffset", str(starts_at), "-f", "lavfi", "-i", f"testsrc=size=320x180:rate=30:duration={SECONDS}",
                    *sound, "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def _add_video(library: Path, name: str, *, original_has_sound: bool) -> Path:
    copy = _make(library / name / "review" / "scrub_proxy.mp4", with_sound=False, starts_at=1 / 30)
    (copy.parent / "spans.json").write_text('{"spans": []}')
    _make(library / name / "downloads" / "original.mp4", with_sound=original_has_sound)
    return copy


def test_sound_is_added_without_moving_a_picture(tmp_path: Path) -> None:
    copy = _add_video(tmp_path, "match", original_has_sound=True)
    silent = _add_video(tmp_path, "silent", original_has_sound=False)
    before = picture_times(copy)
    assert not before.startswith("0.000000")
    assert add_sound_to_library(tmp_path) == ["match"]
    assert has_audio(copy)
    assert picture_times(copy) == before
    assert not has_audio(silent)
    assert add_sound_to_library(tmp_path) == []


@pytest.mark.parametrize("with_sound", [True, False])
def test_a_new_copy_has_the_sound_of_its_original(tmp_path: Path, with_sound: bool) -> None:
    original = _make(tmp_path / "original.mp4", with_sound=with_sound)
    render_scrub_proxy(original, tmp_path / "copy.mp4")
    assert has_audio(tmp_path / "copy.mp4") is with_sound
