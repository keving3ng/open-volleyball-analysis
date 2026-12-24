import shutil
import subprocess
from itertools import pairwise
from pathlib import Path

import numpy as np
import pytest

from vball_footage.edited_video import FPS, clips_between, edit_times, edited_clips

WINDOW = (0.0, 100.0)


def _quiet(seconds: float) -> np.ndarray:
    return np.full(int(seconds * FPS), 0.004)


def test_an_edit_is_a_sudden_change_among_quiet_frames() -> None:
    shares = _quiet(20.0)
    shares[299] = 0.05
    assert edit_times(shares, FPS) == [10.0]


def test_someone_walking_past_the_camera_is_no_edit() -> None:
    shares = _quiet(20.0)
    shares[280:330] = 0.3
    assert edit_times(shares, FPS) == []


def test_clips_run_from_one_edit_to_the_next_and_never_touch() -> None:
    # Bug: clips of a video edited down to its rallies came out as four, each minutes long.
    clips = clips_between([12.0, 30.0, 41.0, 60.0, 82.0], WINDOW)
    assert clips is not None
    assert [round(clip.start) for clip in clips] == [0, 12, 30, 41, 60, 82]
    assert all(before.end < after.start for before, after in pairwise(clips))


def test_a_transition_between_two_games_is_no_clip() -> None:
    clips = clips_between([12.0, 30.0, 41.0, 41.3, 41.6, 42.0, 60.0, 82.0], WINDOW)
    assert clips is not None
    assert len(clips) == 6


@pytest.mark.parametrize("edits", [[], [50.0, 50.1, 50.2], [10.0, 20.0, 30.0]])
def test_a_knocked_camera_does_not_make_an_edited_video(edits: list[float]) -> None:
    assert clips_between(edits, WINDOW) is None


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_edits_are_found_in_a_video(tmp_path: Path) -> None:
    video = tmp_path / "edited.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=gray:s=160x90:r=30:d=28",
                    "-vf", r"geq=lum=120+60*mod(floor(T/4)\,2):cb=128:cr=128", str(video)], check=True)
    clips = edited_clips(video, (0.0, 28.0))
    assert clips is not None
    assert [round(clip.start) for clip in clips] == [0, 4, 8, 12, 16, 20, 24]
