import cv2
import numpy as np
import pytest

from vball_footage.ball import BallSample
from vball_footage.ball_depth import BallDepth, camera_for
from vball_footage.camera_file import SolvedCamera
from vball_footage.court import CourtMap
from vball_footage.touches import Box

FPS = 30
SECONDS_BETWEEN = 1.4
GRAVITY = np.array([0, 0, -9.81])
NEAR, FAR = np.array([3.0, 4.0]), np.array([5.0, 13.0])  # where the ball is hit, by turns, in metres
HANDS = 2.0
CENTRE = np.array([1.0, -6.0, 2.0])


def _camera() -> np.ndarray:
    ahead = np.array([4.5, 9.0, 1.0]) - CENTRE
    ahead /= np.linalg.norm(ahead)
    right = np.cross(ahead, [0, 0, 1.0])
    right /= np.linalg.norm(right)
    turned = np.array([right, np.cross(ahead, right), ahead])
    return np.array([[1400, 0, 960], [0, 1400, 540], [0, 0, 1.0]]) @ np.column_stack([turned, -turned @ CENTRE])


def _seen(place: np.ndarray) -> tuple[float, float]:
    x, y, away = _camera() @ [*place, 1.0]
    return float(x / away), float(y / away)


def _person(floor: np.ndarray) -> Box:
    (x, bottom), (_, top) = _seen([*floor, 0.0]), _seen([*floor, HANDS])
    return [x - (bottom - top) / 6, top, x + (bottom - top) / 6, bottom]


COURT = CourtMap(tuple(_seen([x, y, 0.0]) for x, y in ((0, 0), (9, 0), (9, 18), (0, 18))),
                 (_seen([-0.6, 9, 2.35]), _seen([9.6, 9, 2.35])))
HITS = [SECONDS_BETWEEN * (index + 1) for index in range(24)]


def _rally() -> list[BallSample]:
    """The ball hit back and forth between the two places, falling freely in between."""
    ball = []
    for index, start in enumerate(HITS[:-1]):
        here, there = (np.array([*place, HANDS]) for place in ((NEAR, FAR) if index % 2 == 0 else (FAR, NEAR)))
        speed = (there - here) / SECONDS_BETWEEN - GRAVITY * SECONDS_BETWEEN / 2
        for frame in range(round(SECONDS_BETWEEN * FPS)):
            since = frame / FPS
            ball.append(BallSample(start + since, *_seen(here + speed * since + GRAVITY * since**2 / 2), True))
    return ball


def _depth(maps: list[CourtMap], people: list[Box]) -> BallDepth:
    everyone = {tenth: people for tenth in range(round(HITS[-1] * 10) + 10)}
    return BallDepth(_rally(), maps, HITS[:-1], everyone)


def test_the_camera_is_found_from_the_court_and_the_net() -> None:
    assert camera_for(COURT).centre == pytest.approx(CENTRE, abs=0.3)


def test_someone_in_front_of_the_toucher_is_told_from_them() -> None:
    # In line with the camera and the far hitter, so just as near the ball in the picture.
    in_front = CENTRE[:2] + (FAR - CENTRE[:2]) * 0.5
    depth = _depth([COURT], [_person(NEAR), _person(FAR)])
    far = depth.far_from({"toucher": _person(FAR), "in front": _person(in_front), "unseen": None}, HITS[3])
    assert far is not None
    assert far["toucher"] < far["in front"] <= far["unseen"]


def _told_apart(depth: BallDepth) -> bool:
    in_front = CENTRE[:2] + (FAR - CENTRE[:2]) * 0.5
    far = depth.far_from({"toucher": _person(FAR), "in front": _person(in_front)}, HITS[3])
    return far is not None and far["toucher"] < far["in front"]


def test_a_flight_running_on_past_a_touch_nobody_proposed_is_left_out() -> None:
    # Regression: two arcs fitted as one falling ball put it on the camera, as sure as could be, so everyone was as far.
    people = [_person(NEAR), _person(FAR)]
    everyone = {tenth: people for tenth in range(round(HITS[-1] * 10) + 10)}
    unproposed = HITS[4]
    assert _told_apart(BallDepth(_rally(), [COURT], [hit for hit in HITS[:-1] if hit != unproposed], everyone))


def test_a_flight_of_misreads_is_left_out() -> None:
    # Regression: something bright at the top of the frame taken for the ball after a touch outweighed the true flight before it.
    misread_from, misread_to = HITS[3] + 0.3, HITS[4]
    ball = [BallSample(sample.time, sample.x + 300, 10.0, True) if misread_from < sample.time < misread_to else sample
            for sample in _rally()]
    people = [_person(NEAR), _person(FAR)]
    everyone = {tenth: people for tenth in range(round(HITS[-1] * 10) + 10)}
    assert _told_apart(BallDepth(ball, [COURT], HITS[:-1], everyone))


def test_nothing_is_said_when_nobody_was_ever_where_the_ball_was() -> None:
    assert _depth([COURT], []).far_from({"p1": _person(FAR)}, HITS[3]) is None


def test_a_solved_camera_is_used_instead_of_corners_nobody_could_see() -> None:
    # Video 2: the near corners were out of the picture and fitted far too close, so everyone near the camera was misplaced.
    turn = cv2.Rodrigues(np.linalg.solve(np.array([[1400, 0, 960], [0, 1400, 540], [0, 0, 1.0]]), _camera()[:, :3]))[0].ravel()
    solved = SolvedCamera(1400.0, (0.0, 0.0), tuple(turn), tuple(CENTRE))
    guessed = CourtMap(((-500.0, 900.0), (2400.0, 900.0), *COURT.corners[2:]), COURT.net)
    people = [_person(NEAR), _person(FAR)]
    everyone = {tenth: people for tenth in range(round(HITS[-1] * 10) + 10)}
    seen = {"toucher": _person(FAR), "two metres off": _person(FAR + [0.0, -2.0])}
    far = BallDepth(_rally(), [guessed], HITS[:-1], everyone, solved).far_from(seen, HITS[3])
    assert far is not None
    assert far["toucher"] < 0.1 * far["two metres off"]


def test_a_jumper_is_placed_where_they_stood() -> None:
    # Seen in S2: blockers in the air were put over the net, since their feet were higher in the picture.
    depth = _depth([COURT], [_person(NEAR), _person(FAR)])
    standing = _person(NEAR)
    in_the_air = [standing[0], standing[1] - 60, standing[2], standing[3] - 60]
    far = depth.far_from({"alone": in_the_air, "jumper": in_the_air}, HITS[2], {"jumper": [standing]})
    assert far is not None
    assert far["jumper"] < 0.2 * far["alone"]


@pytest.mark.parametrize(("hit", "expected"), [(2, NEAR), (3, FAR)])
def test_how_far_past_the_net_a_touch_was(hit: int, expected: np.ndarray) -> None:
    past = _depth([COURT], [_person(NEAR), _person(FAR)]).past_net(HITS[hit])
    assert past == pytest.approx(expected[1] - 9, abs=1.0)
