"""Which end a rally was served from, read off the ball alone.

A serve from the camera's end is first seen high in the picture, already well above the net. One from the far end starts
about level with the net's top. On five games this told the end of 182 of 189 serves.
"""

from bisect import bisect_left
from collections.abc import Sequence
from itertools import pairwise

import numpy as np

from vball_footage.ball import BallSample
from vball_footage.court import CourtMap, map_at

BEFORE_CLIP, SERVE_WITHIN = 0.2, 4.0  # seconds around the clip's start to look for the serve
FEWEST_SIGHTINGS = 8
SERVE_SPEED = 0.25  # net widths a second: a ball carried or bounced before the serve is slower
LONGEST_STEP = 0.1  # seconds between two sightings that still tell a speed
ABOVE_NET = 0.03  # net widths. Anything from 0 to 0.06 did as well


def serving_sides(starts: Sequence[float], ball: Sequence[BallSample], maps: list[CourtMap]) -> list[str | None]:
    """"near" or "far" for each clip, by when it starts. None without a fitted court or enough of the ball."""
    times = [sample.time for sample in ball]
    sides = []
    for start in starts:
        court = map_at(maps, start)
        seen = ball[bisect_left(times, start - BEFORE_CLIP):bisect_left(times, start + SERVE_WITHIN)]
        sides.append(_served_from(seen, court) if court is not None and len(seen) >= FEWEST_SIGHTINGS else None)
    return sides


def _served_from(seen: Sequence[BallSample], court: CourtMap) -> str:
    (left, left_height), (right, right_height) = sorted(court.net)
    width = right - left
    served = _first_fast(seen, SERVE_SPEED * width)
    net_height = float(np.interp(served.x, [left, right], [left_height, right_height]))
    return "near" if net_height - served.y > ABOVE_NET * width else "far"


def _first_fast(seen: Sequence[BallSample], speed: float) -> BallSample:
    """The ball as it first goes at the pace of a serve, or its first sighting if it never does."""
    for before, after in pairwise(seen):
        seconds = after.time - before.time
        if 0 < seconds < LONGEST_STEP and np.hypot(after.x - before.x, after.y - before.y) > speed * seconds:
            return before
    return seen[0]
