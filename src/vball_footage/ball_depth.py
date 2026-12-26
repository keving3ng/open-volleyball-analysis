"""How far from the camera the ball was at a touch, so the player in front of it isn't taken for the one behind them.

In the picture, the ball is often as near to someone close to the camera as to the player who really touched it. Between
two touches it only falls, and how fast it falls in the picture says how far away it is. The court's corners and the net
say where the camera stands. Together they give the spot on the floor the ball was above, to compare with where each
player stood.

The court is taken to be 18 by 9 metres. A fit that is a little off, or a smaller court, puts every ball too near or too
far, so each camera position is corrected by the people seen at the ball, whoever they are. A camera worked out from the
painted lines (camera_file.py) is used instead of the corners when there is one.
"""

import math
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np

from vball_footage.ball import BallSample
from vball_footage.camera_file import SolvedCamera
from vball_footage.court import (
    FRAME_HEIGHT,
    FRAME_WIDTH,
    CourtMap,
    homography,
    map_at,
)
from vball_footage.touches import Box, box_reach, boxes_near

COURT_METRES = np.array([9.0, 18.0])
NET_METRES = 2.35
POST_METRES = 0.6  # a post stands about this far outside its sideline
GRAVITY = 9.81
SEEN_CORNER_PIXELS, GUESSED_CORNER_PIXELS, NET_PIXELS = 8.0, 40.0, 12.0  # how far off each may be
BALL_PIXELS = 6.0
LONGEST_FLIGHT = 2.2  # seconds of path read either side of a touch
SKIPPED_SECONDS = 0.05  # the ball is still in the hands this close to a touch
FEWEST_SIGHTINGS, SHORTEST_FLIGHT = 6, 0.3
SAME_MOMENT = 0.35
USUAL_HEIGHT, HEIGHT_SPREAD, SPEED_SPREAD = 1.8, 3.0, 12.0  # metres, and metres a second: what a ball in play does
DRAG_METRES = 0.15  # left out of the falling: this much more doubt about every place
AT_THE_BALL = 0.35  # box heights
CORRECTIONS = np.arange(0.6, 1.61, 0.02)
FEWEST_TO_CORRECT = 20
MOST_SPREAD = 2.0  # metres: the places can't be trusted when people at the ball are usually further off than this
FARTHEST = 3.0  # metres: further off than this says no more
FARTHEST_JUMP = 4.0  # metres a jump can seem to move someone
ROUNDS = 8
NEAREST_BALL = 2.0  # metres in front of the camera: a fitted ball nearer than this is the fit failing, not the ball
WORST_FIT_PIXELS = 2 * BALL_PIXELS  # a falling ball fitted to a flight passes about this near its sightings, usually

Vector = np.ndarray


@dataclass(frozen=True)
class Camera:
    matrix: np.ndarray  # 3 x 4, from metres on the court (across, along, up) to frame pixels
    centre: Vector


class CourtView:
    """One camera position: turns what is seen into places in metres."""

    def __init__(self, court: CourtMap, solved: SolvedCamera | None) -> None:
        self._solved = solved
        if solved is None:
            self.camera = camera_for(court)
            self._floor = np.diag([*COURT_METRES, 1.0]) @ homography(court)
        else:
            matrix = solved.matrix()
            self.camera = Camera(matrix, np.array(solved.position))
            self._floor = np.linalg.inv(matrix[:, [0, 1, 3]])

    @property
    def is_solved(self) -> bool:
        return self._solved is not None

    def pixels(self, points: list[tuple[float, float]]) -> np.ndarray:
        """These pixels as `camera` would show them, without the bend of the lens when it is known."""
        seen = np.array(points, dtype=float)
        return seen if self._solved is None else self._solved.unbent(seen)

    def feet(self, box: Box) -> Vector:
        """Where someone stands."""
        place = self._floor @ [*self.pixels([((box[0] + box[2]) / 2, box[3])])[0], 1.0]
        return place[:2] / place[2]

    def on_upright(self, points: np.ndarray, along: float) -> np.ndarray:
        """Where these pixels are on an upright wall across the court, this far along it: metres across and up."""
        matrix = self.camera.matrix
        wall = np.column_stack([matrix[:, 0], matrix[:, 2], matrix[:, 1] * along + matrix[:, 3]])
        seen = self.pixels([(float(x), float(y)) for x, y in points])
        places = np.linalg.solve(wall, np.column_stack([seen, np.ones(len(seen))]).T).T
        return places[:, :2] / places[:, 2:]


def _matrix(values: Vector) -> np.ndarray:
    focal = math.exp(values[0])
    lens = np.array([[focal, 0, FRAME_WIDTH / 2], [0, focal, FRAME_HEIGHT / 2], [0, 0, 1.0]])
    return lens @ np.column_stack([cv2.Rodrigues(values[1:4])[0], values[4:7]])


def _known_points(court: CourtMap) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Places on the court, where they are in the picture, and how far off in pixels each may be."""
    width, length = COURT_METRES
    places = np.array([[0, 0, 0], [width, 0, 0], [width, length, 0], [0, length, 0],
                       [-POST_METRES, length / 2, NET_METRES], [width + POST_METRES, length / 2, NET_METRES]])
    seen = np.array([*court.corners, *court.net], dtype=float)
    inside = (seen[:4] >= 0).all(axis=1) & (seen[:4, 0] <= FRAME_WIDTH) & (seen[:4, 1] <= FRAME_HEIGHT)
    return places, seen, np.array([*np.where(inside, SEEN_CORNER_PIXELS, GUESSED_CORNER_PIXELS), NET_PIXELS, NET_PIXELS])


def _least_squares(errors: Callable[[Vector], Vector], start: Vector) -> tuple[Vector, float]:
    """Levenberg-Marquardt with large errors counting less."""
    values, damping = start, 1e-2

    def cost(error: Vector) -> float:
        return float((2 * (np.sqrt(1 + error**2) - 1)).sum())

    error = errors(values)
    for _ in range(200):
        steps = 1e-6 * np.maximum(1.0, np.abs(values))
        slopes = np.column_stack([(errors(values + step * axis) - error) / step
                                  for step, axis in zip(steps, np.eye(len(values)), strict=True)])
        weights = 1 / np.sqrt(1 + error**2)
        square = slopes.T @ (slopes * weights[:, None])
        change = np.linalg.solve(square + damping * np.diag(np.diag(square) + 1e-9), -slopes.T @ (weights * error))
        tried = errors(values + change)
        if cost(tried) < cost(error):
            is_settled = cost(error) - cost(tried) < 1e-7
            values, error, damping = values + change, tried, damping / 5
            if is_settled:
                break
        else:
            damping *= 5
            if damping > 1e9:
                break
    return values, cost(error)


@lru_cache(maxsize=16)
def camera_for(court: CourtMap) -> Camera:
    """The camera that sees this court where it was fitted: the best of a few starts behind the near end line."""
    places, seen, doubt = _known_points(court)

    def errors(values: Vector) -> Vector:
        shown = _matrix(values) @ np.column_stack([places, np.ones(len(places))]).T
        return (((shown[:2] / np.maximum(shown[2], 0.1)).T - seen) / doubt[:, None]).ravel()

    best: tuple[Vector, float] | None = None
    for focal in (900.0, 1300.0, 1900.0):
        for across, up in ((-1.0, 1.5), (4.5, 1.5), (10.0, 1.5), (-1.0, 3.0), (4.5, 3.0), (10.0, 3.0)):
            centre = np.array([across, -4.0, up])
            ahead = np.array([4.5, 9.0, 1.0]) - centre
            ahead /= np.linalg.norm(ahead)
            right = np.cross(ahead, [0, 0, 1.0])
            right /= np.linalg.norm(right)
            turned = np.array([right, np.cross(ahead, right), ahead])
            start = np.concatenate([[math.log(focal)], cv2.Rodrigues(turned)[0].ravel(), -turned @ centre])
            found = _least_squares(errors, start)
            if best is None or found[1] < best[1]:
                best = found
    matrix = _matrix(best[0])
    return Camera(matrix, -np.linalg.solve(matrix[:, :3], matrix[:, 3]))


def place_from(flight: Sequence[BallSample], time: float, view: CourtView) -> tuple[Vector, np.ndarray] | None:
    """Where a falling ball seen along this flight was at `time`, in metres, and how sure that is (a covariance). None when
    no falling ball fits what was seen: the flight held another touch or a misread, or the fit fell back on the camera
    itself, which every sight line passes through."""
    since = np.array([sample.time - time for sample in flight])
    fallen = np.column_stack([np.zeros((len(since), 2)), -GRAVITY * since**2 / 2])
    matrix, seen = view.camera.matrix, view.pixels([(sample.x, sample.y) for sample in flight])
    rows, wanted = [], []
    for axis, place in enumerate(seen.T):
        sight = matrix[axis, :3] - place[:, None] * matrix[2, :3]
        rows.append(np.hstack([sight, sight * since[:, None]]))
        wanted.append(-(sight * fallen).sum(axis=1) - (matrix[axis, 3] - place * matrix[2, 3]))
    lines, right = np.vstack(rows), np.concatenate(wanted)
    usual = np.diag([0, 0, 1 / HEIGHT_SPREAD, *[1 / SPEED_SPREAD] * 3])
    usual_right = np.array([0, 0, USUAL_HEIGHT / HEIGHT_SPREAD, 0, 0, 0])
    weights = np.full(len(lines), 1 / (10 * BALL_PIXELS))  # as if ten metres away, until it is known better
    for _ in range(ROUNDS):
        weighted = np.vstack([lines * weights[:, None], usual])
        found = np.linalg.lstsq(weighted, np.concatenate([right * weights, usual_right]), rcond=None)[0]
        where = found[:3] + since[:, None] * found[3:] + fallen
        away = np.tile(np.maximum(where @ matrix[2, :3] + matrix[2, 3], 1.0), 2) * BALL_PIXELS
        weights = 1 / away / np.sqrt(1 + ((lines @ found - right) / away)**2)
    if not _is_falling_ball(found[:3] + since[:, None] * found[3:] + fallen, seen, matrix):
        return None
    return found[:3], np.linalg.pinv(weighted.T @ weighted)[:3, :3]


def _is_falling_ball(where: np.ndarray, seen: np.ndarray, matrix: np.ndarray) -> bool:
    """True when the fitted path stays well in front of the camera and passes near most of the sightings."""
    shown = matrix @ np.column_stack([where, np.ones(len(where))]).T
    if shown[2].min() < NEAREST_BALL:
        return False
    misses = np.linalg.norm(shown[:2].T / shown[2][:, None] - seen, axis=1)
    return float(np.median(misses)) <= WORST_FIT_PIXELS


def _stood_at(view: CourtView, box: Box, lately: list[Box]) -> Vector:
    """Where someone stood on the floor. In a jump their feet are higher in the picture, as if they were further away, so
    the nearest place around then is the true one, unless it is too far off to be the same person."""
    now = view.feet(box)
    nearest = min([now, *(view.feet(other) for other in lately)], key=lambda feet: float(feet[1]))
    return nearest if np.linalg.norm(nearest - now) < FARTHEST_JUMP else now


@dataclass(frozen=True)
class _Correction:
    scale: float  # of the ball's distance from the camera
    spread: float  # metres between the ball and whoever is nearest it, usually


class BallDepth:
    """Where on the floor the ball was at any touch of one video. `moments` are the touches proposed in it, and `solved`
    the camera worked out for one of the maps, if any."""

    def __init__(self, ball: list[BallSample], maps: list[CourtMap], moments: list[float], everyone: dict[int, list[Box]],
                 solved: SolvedCamera | None = None) -> None:
        self._ball = [sample for sample in ball if sample.detected]
        self._maps = maps
        self._moments = sorted(moments)
        self._views = {court: CourtView(court, solved if solved is not None and solved.valid_from == court.valid_from else None)
                       for court in maps}
        self._corrections = {court: self._correction(court, everyone) for court in maps}

    def flight(self, start: float, end: float) -> list[BallSample]:
        """The sightings of the ball between two moments; none when there are too few to fit a fall to."""
        first = bisect_left(self._ball, start, key=lambda sample: sample.time)
        flight = self._ball[first:bisect_right(self._ball, end, key=lambda sample: sample.time)]
        is_enough = len(flight) >= FEWEST_SIGHTINGS and flight[-1].time - flight[0].time >= SHORTEST_FLIGHT
        return flight if is_enough else []

    def _above(self, time: float, view: CourtView) -> Vector | None:
        """The spot on the floor under the ball, from its flights into and out of this touch."""
        before = max((moment for moment in self._moments if moment < time - SAME_MOMENT), default=time - LONGEST_FLIGHT)
        after = min((moment for moment in self._moments if moment > time + SAME_MOMENT), default=time + LONGEST_FLIGHT)
        flights = [self.flight(max(before, time - LONGEST_FLIGHT) + SKIPPED_SECONDS, time - SKIPPED_SECONDS),
                   self.flight(time + SKIPPED_SECONDS, min(after, time + LONGEST_FLIGHT) - SKIPPED_SECONDS)]
        found = [fit for fit in (place_from(flight, time, view) for flight in flights if flight) if fit is not None]
        if not found:
            return None
        trust = [np.linalg.inv(doubt + np.eye(3) * DRAG_METRES**2) for _, doubt in found]
        together = sum(sure @ place for sure, (place, _) in zip(trust, found, strict=True))
        return np.linalg.solve(sum(trust), together)[:2]

    def _correction(self, court: CourtMap, everyone: dict[int, list[Box]]) -> _Correction | None:
        """Tried without labels: at each proposed touch, the ball should be above someone it is near in the picture."""
        view = self._views[court]
        centre = view.camera.centre[:2]
        pairs = []
        for time in self._moments:
            seen = self._seen_at(time)
            if map_at(self._maps, time) != court or seen is None:
                continue
            feet = [view.feet(box) for box in boxes_near(everyone, time) if box_reach(box, seen) < AT_THE_BALL]
            spot = self._above(time, view) if feet else None
            if spot is not None:
                pairs.append((spot - centre, np.array(feet) - centre))
        if len(pairs) < FEWEST_TO_CORRECT:
            return None
        spreads = [float(np.median([np.linalg.norm(feet - scale * spot, axis=1).min() for spot, feet in pairs])) for scale in CORRECTIONS]
        best = int(np.argmin(spreads))
        return _Correction(float(CORRECTIONS[best]), spreads[best]) if spreads[best] <= MOST_SPREAD else None

    def _seen_at(self, time: float) -> tuple[float, float] | None:
        index = bisect_left(self._ball, time, key=lambda sample: sample.time)
        near = min(self._ball[max(index - 1, 0):index + 1], key=lambda sample: abs(sample.time - time), default=None)
        return None if near is None or abs(near.time - time) > SKIPPED_SECONDS else (near.x, near.y)

    def is_trusted(self, time: float) -> bool:
        """True when this camera position's places could be checked against people, so far_from usually has an answer."""
        court = map_at(self._maps, time)
        return court is not None and self._corrections.get(court) is not None

    def is_solved(self, time: float) -> bool:
        """True when this camera position came from the painted lines."""
        court = map_at(self._maps, time)
        return court is not None and self._views[court].is_solved

    def view_at(self, time: float) -> CourtView | None:
        """The camera position at this moment; None before any court was fitted."""
        court = map_at(self._maps, time)
        return self._views[court] if court is not None else None

    def past_net(self, time: float) -> float | None:
        """Metres the ball was beyond the net, seen from the near end; less than none when short of it. None when its
        place can't be told."""
        court = map_at(self._maps, time)
        correction = self._corrections.get(court) if court is not None else None
        if court is None or correction is None:
            return None
        view = self._views[court]
        spot = self._above(time, view)
        if spot is None:
            return None
        centre = view.camera.centre[:2]
        return float((centre + (spot - centre) * correction.scale)[1]) - COURT_METRES[1] / 2

    def far_from(self, boxes: dict[str, Box | None], time: float,
                 lately: dict[str, list[Box]] | None = None) -> dict[str, float] | None:
        """How far each person stood from under the ball: 0 right there, more the further, up to a limit, and less the
        less this video's places can be trusted. Someone not seen counts as far. None when the ball's place can't be told.
        `lately` has each person's other boxes just before and after, for where a jumper stood."""
        court = map_at(self._maps, time)
        correction = self._corrections.get(court) if court is not None else None
        if court is None or correction is None:
            return None
        view = self._views[court]
        spot = self._above(time, view)
        if spot is None:
            return None
        centre = view.camera.centre[:2]
        under = centre + (spot - centre) * correction.scale
        return {person: (FARTHEST if box is None else min(float(np.linalg.norm(_stood_at(view, box, (lately or {}).get(person, [])) - under)), FARTHEST)) / correction.spread**2
                for person, box in boxes.items()}
