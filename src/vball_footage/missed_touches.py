"""Where a touch was probably missed: between two proposed touches, the ball's flight turns as only a touch could turn it.

Between touches the ball only falls, so the fall fitted to the start of a gap and the fall fitted to its end should put
the ball in the same place at the same moment. When they disagree by far more than their own doubt, something played the
ball in between. This is only a hint for the person labelling: it was measured on too few rallies of one game to be
more, so it is never a touch, never filled in, and never counted anywhere. The hint is put halfway between the two touches, as the
rule cannot say where in the gap the touch was. Placing the ball needs a camera, worked out from the fitted court or from
the painted lines (ball_depth.py), so a video without a court gets no hints.

Some of the rule's numbers have to be fitted to labelled videos, and those aren't part of this project. Set
OPEN_VOLLEYBALL_MISSED_TOUCHES to a JSON file with the fields of HintNumbers; without it there are no hints. Sightings
within EDGE_SECONDS of either touch are left out, as the ball is still at the hands; each end's fit reads its own part of
the gap, and both place the ball PLACED_SECONDS after the first touch.

review/missed_touches.json holds the hints a person said no to, by their times:
    {"dismissed": [41.27]}
"""

import json
import math
import os
from collections.abc import Sequence
from dataclasses import dataclass, fields
from itertools import pairwise
from pathlib import Path

import numpy as np

from vball_footage.ball_depth import BallDepth, place_from
from vball_footage.whole_file import write_whole

NUMBERS_SETTING = "OPEN_VOLLEYBALL_MISSED_TOUCHES"
DISMISSED_FILE_NAME = "missed_touches.json"
EDGE_SECONDS = 0.08
PLACED_SECONDS = 0.1
FEWEST_SIGHTINGS = 10
SAME_HINT_SECONDS = 0.05
PLACES = 3


@dataclass(frozen=True)
class HintNumbers:
    most_turn: float
    part_share: float
    drag_squared: float


@dataclass(frozen=True)
class MissedTouch:
    t: float
    after: float
    before: float


def read_hint_numbers() -> HintNumbers | None:
    path = os.environ.get(NUMBERS_SETTING)
    if not path or not Path(path).is_file():
        return None
    saved = json.loads(Path(path).read_text())
    names = [field.name for field in fields(HintNumbers)]
    if not isinstance(saved, dict) or sorted(saved) != sorted(names) or not all(_is_time(saved[name]) for name in names):
        raise ValueError(f"{path} doesn't hold the numbers for a missed touch")
    return HintNumbers(**{name: float(saved[name]) for name in names})


def _turn(depth: BallDepth, after: float, before: float, numbers: HintNumbers) -> float:
    """How far apart the two ends of this gap put the ball, in their own doubts; 0 when it can't be told."""
    view = depth.view_at(after)
    if view is None or len(depth.flight(after + EDGE_SECONDS, before - EDGE_SECONDS)) < FEWEST_SIGHTINGS:
        return 0.0
    part = numbers.part_share * (before - after - 2 * EDGE_SECONDS)
    first = depth.flight(after + EDGE_SECONDS, after + EDGE_SECONDS + part)
    last = depth.flight(before - EDGE_SECONDS - part, before - EDGE_SECONDS)
    one = place_from(first, after + PLACED_SECONDS, view) if first else None
    two = place_from(last, after + PLACED_SECONDS, view) if last else None
    if one is None or two is None:
        return 0.0
    apart = one[0] - two[0]
    return float(np.sqrt(apart @ np.linalg.solve(one[1] + two[1] + np.eye(PLACES) * numbers.drag_squared, apart)))


def missed_touches(depth: BallDepth, proposed: Sequence[float]) -> list[MissedTouch]:
    """The gaps between one rally's proposed touches, in order, that likely hold a touch nobody proposed."""
    numbers = read_hint_numbers()
    if numbers is None:
        return []
    return [MissedTouch(round((after + before) / 2, 3), after, before)
            for after, before in pairwise(proposed) if _turn(depth, after, before, numbers) > numbers.most_turn]


def read_dismissed(review: Path) -> list[float]:
    """The times of the hints a person said no to; none without a file. A malformed file is a ValueError."""
    path = review / DISMISSED_FILE_NAME
    if not path.exists():
        return []
    payload = json.loads(path.read_text())
    times = payload.get("dismissed") if isinstance(payload, dict) else None
    if not isinstance(times, list) or not all(_is_time(time) for time in times):
        raise ValueError(f"{path} is not a list of times")
    return [float(time) for time in times]


def is_dismissed(time: float, dismissed: Sequence[float]) -> bool:
    return any(abs(time - other) <= SAME_HINT_SECONDS for other in dismissed)


def dismissal_from(payload: object) -> tuple[float, bool] | None:
    """The hint's time and whether it is dismissed, from a {"t", "dismissed"} payload; None when it isn't one."""
    if not isinstance(payload, dict):
        return None
    time, dismissed = payload.get("t"), payload.get("dismissed")
    if not _is_time(time) or not isinstance(dismissed, bool):
        return None
    return float(time), dismissed


def dismiss(review: Path, time: float, dismissed: bool) -> None:
    """Remember that a person said no to the hint at this time, or take that back."""
    kept = [other for other in read_dismissed(review) if not is_dismissed(time, [other])]
    write_whole(review / DISMISSED_FILE_NAME, json.dumps({"dismissed": sorted([*kept, time] if dismissed else kept)}) + "\n")


def _is_time(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value) and value >= 0
