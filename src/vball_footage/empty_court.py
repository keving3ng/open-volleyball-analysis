"""The court with nobody on it, for fitting it: people stand on the lines, but not on the same spot all match.

Each pixel takes its usual colour over moments spread over the match, which leaves the floor, the net and the walls.
Someone who stays put, such as a referee, stays in the picture. Only moments when the camera stood as it does at the time
asked about are used, or the court would show twice.
"""

from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from vball_footage.court import frame_at
from vball_footage.court_frame import (
    candidate_times,
    filmed_like_rallies,
    video_duration,
)

Part = tuple[float, float]

MOMENTS = 21
MIN_MOMENTS = 7  # with fewer, whoever stands still for a while is left in
MIN_SECONDS = 20.0
MOVE_MARGIN = 4.0  # seconds: when exactly the camera moved is only known to within a few
JPEG_QUALITY = 95


def steady_part(whole: Part, moves: list[Part], time: float) -> Part | None:
    """The stretch around `time` in which the camera didn't move; None while it is moving, or for a very short one."""
    start, end = whole
    for move_start, move_end in moves:
        if move_end <= time:
            start = max(start, move_end + MOVE_MARGIN)
        elif move_start >= time:
            end = min(end, move_start - MOVE_MARGIN)
        else:
            return None
    return (start, end) if end - start >= MIN_SECONDS else None


def _within(part: Part, trim: Part | None) -> Part:
    """The part of the match in it, when there is enough of that; else all of it."""
    if trim is None:
        return part
    start, end = max(part[0], trim[0]), min(part[1], trim[1])
    return (start, end) if end - start >= MIN_SECONDS else part


@lru_cache(maxsize=4)
def _usual_picture(video: Path, part: Part, spans: tuple[Part, ...]) -> bytes | None:
    times = filmed_like_rallies(video, candidate_times([part], MOMENTS), list(spans))
    frames = [frame for time in times if (frame := frame_at(video, time)) is not None]
    if len(frames) < MIN_MOMENTS:
        return None
    usual = np.median(np.stack(frames), axis=0).astype(np.uint8)
    is_made, picture = cv2.imencode(".jpg", usual, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
    return picture.tobytes() if is_made else None


def empty_court(video: Path, time: float, trim: Part | None, spans: list[Part], moves: list[Part]) -> bytes | None:
    """A JPEG of the court as the camera shows it at `time`, without the people; None when it can't be made."""
    steady = steady_part((0.0, video_duration(video)), moves, time)
    if steady is None:
        return None
    part = _within(steady, trim)
    during = tuple(span for span in spans if part[0] <= span[0] < part[1])
    return _usual_picture(video, part, during)
