"""The ball's path cleaned up, and where it bends sharply: what touches are worked out from.

The tracker sometimes takes something else for the ball for a frame or two, so the path jumps away and straight back;
sightings the ball would have to fly impossibly fast to reach are left out. A bend is then judged from the path over
several frames either side, not from one frame to the next: a ball almost stops in a setter's hands for a frame, and a
single position is always a little off. Gravity bends every path a little all the time, so it is taken out first.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise
from pathlib import Path

import numpy as np

from vball_footage.ball import BallSample, read_ball_track
from vball_footage.ball_spots import SPOTS_FILE_NAME, likeliest_path, read_spots

MAX_GAP_SECONDS = 0.4  # sightings further apart than this are separate stretches of path
MAX_SPEED = 6000.0  # pixels per second: faster than any spike seen, so not the same ball
MISREAD_SIGHTINGS = 3  # a stretch this short, off the path, is a misread
MISREAD_BESIDE_SECONDS = 0.2  # when the path carries on this soon before or after it
BEND_SECONDS = 0.3  # of path either side of a bend
GRAVITY = 1500.0  # pixels per second squared; anything from 1000 to 1500 found touches equally well
MIN_KICK = 650.0  # pixels per second of velocity change
MIN_TURN_DEGREES = 20.0
MIN_BESIDE = 2  # sightings either side, counting the bend's own
GENTLE_SECONDS = 0.5  # of path either side of a gentle bend
GENTLE_BESIDE = 3  # sightings needed either side of one
CLEAR_KICK = 12.0  # how many times over its own uncertainty a gentle bend's velocity change must be
WOBBLE = 5.0  # pixels a sighting is usually off by
WOBBLE_ALLOWED = 3.0  # times that, before a sighting counts for less
FIT_ROUNDS = 4  # each round trusts the sightings furthest off the path less
STEADY = np.diag([1e-9, 1e-9, 1e-4, 1e-9])  # keeps a fit to a few sightings from running away
TOSS_DRIFT = 40.0  # pixels: a ball that stays this near to where it was first seen, sideways,
TOSS_SECONDS = 0.6  # for this long, is being tossed up for a serve
TOSS_SIGHTINGS = 2  # seen there at least this often: one odd sighting well before the serve is no toss
HIT_SECONDS = 0.35  # it was hit within this long before it left there
SMOOTH_SECONDS = 0.1
SEEN_SECONDS = 0.02  # a sighting this near a moment is that moment's own frame
MEET_SECONDS = 0.3  # the ball seen this soon before and after a moment tells where it was then
MEET_FROM_SECONDS = 0.2  # of path read either side for that
UNSEEN_SECONDS = 0.1  # longer than this between sightings, the ball was out of sight
MEET_PIXELS = 20.0  # the two sides of a hidden stretch must come this near each other to be one flight or one bounce
STEP_SECONDS = 0.01  # between the places worked out for a ball out of sight

Velocity = tuple[float, float]


@dataclass(frozen=True)
class Contact:
    x: float
    y: float
    is_estimate: bool  # worked out from the path either side, not seen


def _speed(before: BallSample, after: BallSample) -> float:
    return math.hypot(after.x - before.x, after.y - before.y) / max(after.time - before.time, 1e-6)


def _stretches(seen: Sequence[BallSample]) -> list[list[BallSample]]:
    """The sightings split wherever the ball was lost or would have had to move impossibly fast."""
    stretches: list[list[BallSample]] = []
    for sample in seen:
        last = stretches[-1][-1] if stretches else None
        if last is not None and sample.time - last.time <= MAX_GAP_SECONDS and _speed(last, sample) <= MAX_SPEED:
            stretches[-1].append(sample)
        else:
            stretches.append([sample])
    return stretches


def without_misreads(ball: Sequence[BallSample]) -> list[BallSample]:
    """The ball's sightings, less the moments it was mistaken for something else."""
    stretches = _stretches([sample for sample in ball if sample.detected])
    kept: list[BallSample] = []
    for index, stretch in enumerate(stretches):
        is_beside_path = (
            (index > 0 and stretch[0].time - stretches[index - 1][-1].time < MISREAD_BESIDE_SECONDS)
            or (0 < index < len(stretches) - 1 and stretches[index + 1][0].time - stretch[-1].time < MISREAD_BESIDE_SECONDS))
        if len(stretch) > MISREAD_SIGHTINGS or not is_beside_path:
            kept.extend(stretch)
    return kept


def read_ball_path(ball_track: Path) -> list[BallSample]:
    """The ball's sightings along its likeliest path. A video tracked before every spot was kept has only its first choices."""
    spots_file = ball_track.with_name(SPOTS_FILE_NAME)
    source = spots_file if spots_file.exists() else ball_track
    return list(_path_as_of(source, source.stat().st_mtime_ns))


@lru_cache(maxsize=4)
def _path_as_of(source: Path, changed: int) -> list[BallSample]:  # noqa: ARG001 - only tells versions apart
    if source.name != SPOTS_FILE_NAME:
        return without_misreads(read_ball_track(source))
    return [BallSample(spot.time, spot.x, spot.y, detected=True) for spot in likeliest_path(read_spots(source))]


class _Path:
    """Velocities read off straight lines fitted to the sightings, with gravity taken out."""

    def __init__(self, seen: Sequence[BallSample]) -> None:
        self.times = np.array([sample.time for sample in seen])
        self._x = np.array([sample.x for sample in seen])
        self._y = np.array([sample.y for sample in seen])

    def _velocity(self, first: int, last: int, at: float) -> Velocity:
        since = self.times[first:last] - at
        x, y = self._x[first:last], self._y[first:last] - GRAVITY * since**2 / 2
        centred = since - since.mean()
        spread = float((centred**2).sum())
        return float((centred * x).sum()) / spread, float((centred * y).sum()) / spread

    def around(self, index: int, seconds: float) -> tuple[Velocity, Velocity] | None:
        """The ball's velocity coming into a sighting and leaving it; None with too few sightings to tell."""
        at = float(self.times[index])
        first = int(np.searchsorted(self.times, at - seconds))
        last = int(np.searchsorted(self.times, at + seconds, side="right"))
        if index + 1 - first < MIN_BESIDE or last - index < MIN_BESIDE:
            return None
        return self._velocity(first, index + 1, at), self._velocity(index, last, at)


def _kick(before: Velocity, after: Velocity) -> float:
    return math.hypot(after[0] - before[0], after[1] - before[1])


def _turn_degrees(before: Velocity, after: Velocity) -> float:
    angle = abs(math.atan2(after[1], after[0]) - math.atan2(before[1], before[0]))
    return math.degrees(min(angle, 2 * math.pi - angle))


def bend_times(seen: Sequence[BallSample], apart: float) -> list[float]:
    """When the path turns sharply, sharpest first choice, no two closer than `apart` seconds; in time order."""
    path = _Path(seen)
    bends = []
    for index in range(len(seen)):
        velocities = path.around(index, BEND_SECONDS)
        if velocities is None or _kick(*velocities) < MIN_KICK or _turn_degrees(*velocities) < MIN_TURN_DEGREES:
            continue
        bends.append((_kick(*velocities), index))
    chosen: list[int] = []
    for _, index in sorted(bends, reverse=True):
        if all(abs(seen[index].time - seen[other].time) >= apart for other in chosen):
            chosen.append(index)
    return sorted(seen[index].time for index in chosen)


def _clearness(since: np.ndarray, places: np.ndarray) -> float:
    """How clearly the ball's velocity changed at time 0: the change over its uncertainty. One smooth fall is fitted to
    the path either side with a sudden change of velocity in the middle, and the size of that change is compared with
    how well the sightings pin it down."""
    shape = np.column_stack([np.ones(len(since)), since, since**2, np.maximum(since, 0.0)])
    trust = np.ones(len(since))
    for _ in range(FIT_ROUNDS):
        trusted = shape * trust[:, None]
        spread = np.linalg.inv(trusted.T @ trusted + STEADY)
        fit = spread @ (trusted.T @ (places * trust[:, None]))
        off = np.linalg.norm(places - shape @ fit, axis=1)
        trust = 1 / np.sqrt(1 + (off / (WOBBLE_ALLOWED * WOBBLE)) ** 2)
    spare = max(1, len(since) - shape.shape[1])
    variance = max(WOBBLE**2, float((trust**2 * off**2).sum()) / spare / places.shape[1])
    return float(np.hypot(*fit[-1])) / math.sqrt(variance * float(spread[-1, -1]))


def gentle_bends(seen: Sequence[BallSample], apart: float, taken: Sequence[float]) -> list[float]:
    """When the path changes too little for bend_times but too clearly to be wobble: a soft pass that hardly turns, or a
    tip. Clearest first choice, none within `apart` seconds of another or of a time already taken; in time order."""
    times = np.array([sample.time for sample in seen])
    places = np.array([[sample.x, sample.y] for sample in seen])
    bends = []
    for index, time in enumerate(times):
        first = int(np.searchsorted(times, time - GENTLE_SECONDS))
        last = int(np.searchsorted(times, time + GENTLE_SECONDS, side="right"))
        if index - first < GENTLE_BESIDE or last - index - 1 < GENTLE_BESIDE:
            continue
        clearness = _clearness(times[first:last] - time, places[first:last])
        if clearness > CLEAR_KICK:
            bends.append((clearness, float(time)))
    chosen: list[float] = []
    for _, time in sorted(bends, reverse=True):
        if all(abs(time - other) >= apart for other in [*taken, *chosen]):
            chosen.append(time)
    return sorted(chosen)


def serve_time(seen: Sequence[BallSample]) -> float:
    """When the serve was hit. Usually that is the first sighting, the server being out of the picture or the ball too
    fast to see before. When it is first seen going up and down in one place, that was the toss, and the hit is where
    it was lowest just before it flew off."""
    first = seen[0]
    away = next((index for index, sample in enumerate(seen) if abs(sample.x - first.x) > TOSS_DRIFT), 0)
    left = seen[away].time
    if away < TOSS_SIGHTINGS or left - first.time < TOSS_SECONDS:
        return first.time
    return max((sample for sample in seen if left - HIT_SECONDS <= sample.time <= left), key=lambda sample: sample.y).time


def smoothed(seen: Sequence[BallSample], bends: list[float]) -> list[BallSample]:
    """The path with its frame-to-frame wobble averaged out, but never across a bend, which would round it off."""
    edges = [-math.inf, *bends, math.inf]
    result = []
    for sample in seen:
        if sample.time in bends:
            result.append(sample)
            continue
        start, end = next((start, end) for start, end in pairwise(edges) if start < sample.time < end)
        near = [other for other in seen if start <= other.time <= end and abs(other.time - sample.time) <= SMOOTH_SECONDS]
        since = np.array([other.time - sample.time for other in near])
        if len(near) <= 2 or since.min() == 0 or since.max() == 0:  # a line can't be steadied at its own end
            result.append(sample)
            continue
        x, y = (float(np.polyfit(since, [getattr(other, axis) for other in near], 1)[1]) for axis in ("x", "y"))
        result.append(BallSample(sample.time, x, y, True))
    return result


def _carried_to(time: float, stretch: Sequence[BallSample]) -> tuple[float, float]:
    """Where a stretch of path leads, or came from, at a time beyond its end, falling as a ball does."""
    since = np.array([sample.time - time for sample in stretch])
    straight = [sample.y - GRAVITY * after**2 / 2 for sample, after in zip(stretch, since, strict=True)]
    x, y = (float(np.polyfit(since, values, 1)[1]) for values in ([sample.x for sample in stretch], straight))
    return x, y


def contact_at(ball: Sequence[BallSample], time: float) -> Contact | None:
    """Where the ball was at a touch. Hands and bodies often hide it just then, so when it wasn't seen, the path before
    and the path after are followed to the touch. Tried on touches where the ball was seen, by hiding it for up to
    0.2 seconds either side, half the estimates came within about its own width and a half. None when it can't be said."""
    near = [sample for sample in ball if sample.detected and abs(sample.time - time) <= MEET_SECONDS + MEET_FROM_SECONDS]
    nearest = min(near, key=lambda sample: abs(sample.time - time), default=None)
    if nearest is None:
        return None
    if abs(nearest.time - time) <= SEEN_SECONDS:
        return Contact(nearest.x, nearest.y, False)
    before = [sample for sample in near if sample.time < time]
    after = [sample for sample in near if sample.time > time]
    before = [sample for sample in before if before[-1].time - sample.time <= MEET_FROM_SECONDS]
    after = [sample for sample in after if sample.time - after[0].time <= MEET_FROM_SECONDS]
    if min(len(before), len(after)) <= MIN_BESIDE:
        return None
    gap_before, gap_after = time - before[-1].time, after[0].time - time
    if max(gap_before, gap_after) > MEET_SECONDS:
        return None
    (x, y), (other_x, other_y) = _carried_to(time, before), _carried_to(time, after)
    share = gap_before / (gap_before + gap_after)  # the side seen nearer the touch says more
    return Contact(x + (other_x - x) * share, y + (other_y - y) * share, True)


def _is_flight(stretch: Sequence[BallSample]) -> bool:
    """Whether some sightings are enough, and lie well enough on one fall, to say where the ball went on to."""
    return len(stretch) > MIN_BESIDE and all(
        math.dist((sample.x, sample.y), _carried_to(sample.time, stretch)) <= WOBBLE_ALLOWED * WOBBLE for sample in stretch)


def _hidden_stretch(before: Sequence[BallSample], after: Sequence[BallSample]) -> list[BallSample] | None:
    """Where the ball went between the last sighting before it was hidden and the first one after. None when unclear."""
    if not (_is_flight(before) and _is_flight(after)):
        return None
    lost, found = before[-1], after[0]
    times = np.linspace(lost.time, found.time, round((found.time - lost.time) / STEP_SECONDS) + 1)[1:-1]
    onward = np.array([_carried_to(time, before) for time in times])
    back = np.array([_carried_to(time, after) for time in times])
    apart = np.linalg.norm(back - onward, axis=1)
    meet = int(np.argmin(apart))
    if apart[meet] > MEET_PIXELS:
        return None
    middle = (onward[meet] + back[meet]) / 2
    share = (times - lost.time) / (times[meet] - lost.time)
    share_back = (found.time - times) / (found.time - times[meet])
    onward += np.outer(share, middle - onward[meet])  # eased together, so that the two sides join
    back += np.outer(share_back, middle - back[meet])
    places = np.where((np.arange(len(times)) <= meet)[:, None], onward, back)
    return [lost, *(BallSample(float(time), float(x), float(y), False) for time, (x, y) in zip(times, places, strict=True)), found]


def hidden_stretches(seen: Sequence[BallSample]) -> list[list[BallSample]]:
    """The ball's way through each short stretch it was out of sight for, from the last sighting to the next, where the
    path either side fits one flight or one bounce off the floor or a player. A stretch that fits neither is left out: a
    straight line there would show the ball going where no ball can."""
    stretches = []
    for index, (lost, found) in enumerate(pairwise(seen), start=1):
        if not UNSEEN_SECONDS < found.time - lost.time <= MAX_GAP_SECONDS:
            continue
        before = [sample for sample in seen[:index] if lost.time - sample.time <= MEET_FROM_SECONDS]
        after = [sample for sample in seen[index:] if sample.time - found.time <= MEET_FROM_SECONDS]
        stretch = _hidden_stretch(before, after)
        if stretch is not None:
            stretches.append(stretch)
    return stretches
