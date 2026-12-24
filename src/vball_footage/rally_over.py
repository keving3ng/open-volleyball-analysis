"""Tell the bounces and pick-ups after a rally from its last touches.

A dead ball has been low since the touch before, comes away slowly, hardly rises again, and is seen near the end of the
clip. None of these settles it alone, so they are weighed together.

How much each counts has to be fitted to labelled videos, and those numbers aren't part of this project. Set
OPEN_VOLLEYBALL_RALLY_OVER to a JSON file with the fields of OverNumbers; without it nothing is said about any touch.
"""

import json
import math
import os
from bisect import bisect_left
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

from vball_footage.ball import BallSample
from vball_footage.court import CourtMap, map_at

OVER_SETTING = "OPEN_VOLLEYBALL_RALLY_OVER"
AT_THE_TOUCH_SECONDS = 0.05
SPEED_SECONDS = 0.2
RISE_SECONDS = 1.0
FEWEST_FOR_A_SPEED = 3


@dataclass(frozen=True)
class Sign:
    """One thing that tells a dead ball. It counts by how far it is from the usual, so one that wasn't seen counts for nothing."""

    weight: float
    usual: float

    def odds(self, seen: float | None) -> float:
        return 0.0 if seen is None else self.weight * (seen - self.usual)


@dataclass(frozen=True)
class OverNumbers:
    """What makes up the log odds that the rally was over. Heights and speeds are in net heights on the picture."""

    base: float  # when everything is as usual
    lowest: Sign  # how far under the net's top the ball was since the touch before
    speed_after: Sign
    rise_after: Sign
    seconds_left: Sign  # to the end of the clip


def read_over_numbers() -> OverNumbers | None:
    path = os.environ.get(OVER_SETTING)
    if not path:
        return None
    try:
        saved = json.loads(Path(path).read_text())
        return OverNumbers(saved.pop("base"), **{name: Sign(**sign) for name, sign in saved.items()})
    except (KeyError, TypeError) as error:
        raise ValueError(f"{path} doesn't hold the numbers for telling when a rally is over: {error}") from error


def _seen_between(ball: list[BallSample], start: float, end: float) -> list[BallSample]:
    """`ball` is in time order."""
    first = bisect_left(ball, start, key=lambda sample: sample.time)
    last = bisect_left(ball, end, key=lambda sample: sample.time)
    return [sample for sample in ball[first:last] if sample.detected]


def _middle(ends: tuple[tuple[float, float], tuple[float, float]]) -> float:
    return (ends[0][1] + ends[1][1]) / 2


def _speed(leaving: list[BallSample]) -> float | None:
    if len(leaving) < FEWEST_FOR_A_SPEED:
        return None
    moved = math.hypot(leaving[-1].x - leaving[0].x, leaving[-1].y - leaving[0].y)
    return moved / (leaving[-1].time - leaving[0].time)


def _rise(here: list[BallSample], after: list[BallSample]) -> float | None:
    if not here or not after:
        return None
    return sum(sample.y for sample in here) / len(here) - min(sample.y for sample in after)


def chance_over(ball: list[BallSample], before: float, time: float, clip_end: float, court: CourtMap,
                numbers: OverNumbers) -> float | None:
    """The chance that the rally was over by this moment, `before` being the touch before it. None without a net to
    measure heights by."""
    if court.posts is None:
        return None
    net_top = _middle(court.net)
    net_height = _middle(court.posts) - net_top
    if net_height <= 0:
        return None

    def in_net_heights(pixels: float | None) -> float | None:
        return None if pixels is None else pixels / net_height

    since = [sample.y - net_top for sample in _seen_between(ball, before, time)]
    here = _seen_between(ball, time - AT_THE_TOUCH_SECONDS, time + AT_THE_TOUCH_SECONDS)
    odds = (numbers.base
            + numbers.lowest.odds(in_net_heights(max(since, default=None)))
            + numbers.speed_after.odds(in_net_heights(_speed(_seen_between(ball, time, time + SPEED_SECONDS))))
            + numbers.rise_after.odds(in_net_heights(_rise(here, _seen_between(ball, time, time + RISE_SECONDS))))
            + numbers.seconds_left.odds(clip_end - time))
    return 1 / (1 + math.exp(-odds))


def chances_over(ball: list[BallSample], touches: list[float], clip_end: float, maps: list[CourtMap],
                 numbers: OverNumbers | None) -> dict[float, float]:
    """The chance that the rally was over by each proposed touch, for those after the first where it can be told."""
    if numbers is None or not maps:
        return {}
    chances = {}
    for before, time in pairwise(touches):
        court = map_at(maps, time)
        chance = chance_over(ball, before, time, clip_end, court, numbers) if court else None
        if chance is not None:
            chances[time] = chance
    return chances
