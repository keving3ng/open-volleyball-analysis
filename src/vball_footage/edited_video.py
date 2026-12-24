"""Clips of a video somebody already edited: the time between rallies is gone, so each piece between two edits is one.

An edit from a camera that stands still shows as everyone being somewhere else from one frame to the next, many times
the change of the frames around it. The ball can't tell those rallies apart, as it hardly ever rests.
"""

from collections.abc import Iterator
from itertools import pairwise
from pathlib import Path

import numpy as np

from vball_footage.dead_time import Span
from vball_footage.gray_frames import gray_frames

FPS = 30
FRAME_SIZE = (160, 90)
CHANGED_BRIGHTNESS = 25
MIN_CHANGED_SHARE = 0.012  # of the picture
MIN_TIMES_USUAL = 6.0
STILL_SHARE = 0.0008  # added to the usual change, so that noise in a still picture is no edit
FRAMES_AROUND = 15
MIN_CLIP_SECONDS = 3.0  # shorter pieces are title cards and transitions
EDGE_SECONDS = 0.1  # kept clear of the edit itself, and apart from the next clip
MIN_CLIPS = 5
MAX_MEAN_CLIP_SECONDS = 45.0  # a camera that is knocked or moved a few times is no edited video


def _changed_shares(frames: Iterator[np.ndarray]) -> np.ndarray:
    """For each frame after the first, the share of the picture that differs from the one before."""
    shares = []
    previous = next(frames, None)
    for frame in frames:
        shares.append(float(np.mean(np.abs(frame.astype(np.int16) - previous) > CHANGED_BRIGHTNESS)))
        previous = frame
    return np.array(shares)


def edit_times(shares: np.ndarray, fps: float) -> list[float]:
    """When the picture changes at once by far more than it does just before and after."""
    times = []
    for index in np.flatnonzero(shares > MIN_CHANGED_SHARE):
        usual = float(np.median(shares[max(0, index - FRAMES_AROUND):index + FRAMES_AROUND + 1]))
        if shares[index] > MIN_TIMES_USUAL * (usual + STILL_SHARE):
            times.append(float(index + 1) / fps)
    return times


def clips_between(edits: list[float], window: tuple[float, float]) -> list[Span] | None:
    """The pieces between edits, or None when there are too few for the video to have been edited down to its rallies."""
    start, end = window
    borders = [start, *(time for time in edits if start < time < end), end]
    clips = [Span(before + EDGE_SECONDS, after - EDGE_SECONDS) for before, after in pairwise(borders) if after - before >= MIN_CLIP_SECONDS]
    if len(clips) < MIN_CLIPS or (end - start) / len(clips) > MAX_MEAN_CLIP_SECONDS:
        return None
    return clips


def edited_clips(video: Path, window: tuple[float, float]) -> list[Span] | None:
    """None for a video that wasn't edited."""
    return clips_between(edit_times(_changed_shares(gray_frames(video, FPS, FRAME_SIZE)), FPS), window)
