from pathlib import Path

import numpy as np
import pytest

from vball_footage.ball import BallSample
from vball_footage.body_poses import (
    FARTHEST_HAND,
    MISSING_HAND,
    BodyPoses,
    hand_distances,
    read_body_poses,
    write_body_poses,
)
from vball_footage.find_body_poses import (
    crop_corner,
    frames_to_look_at,
    nearest_people,
)
from vball_footage.roster import Player, Roster
from vball_footage.touch_guesses import TouchGuesser

TIME = 5.0
BALL = [BallSample(TIME, 500.0, 300.0, True)]
REACHING, STANDING = [440.0, 300.0, 560.0, 700.0], [470.0, 310.0, 590.0, 710.0]


def _joints(box: list[float], wrist: tuple[float, float], sure: float = 0.9) -> np.ndarray:
    """Someone filling the box, with both hands at `wrist` and the elbows a little below."""
    joints = np.full((17, 3), 0.9)
    middle = (box[0] + box[2]) / 2
    joints[[5, 6], :2], joints[[11, 12], :2] = (middle, box[1] + 80), (middle, box[1] + 200)
    joints[[9, 10], :2], joints[[7, 8], :2] = wrist, (wrist[0], wrist[1] + 20)
    joints[[9, 10], 2] = sure
    return joints


def _poses(sure: float = 0.9) -> BodyPoses:
    return BodyPoses(np.array([TIME, TIME]), np.array([STANDING, REACHING]),
                     np.stack([_joints(STANDING, (530, 520)), _joints(REACHING, (500, 310), sure)]))


def test_the_hand_at_the_ball_is_nearer_than_one_hanging_down() -> None:
    near = hand_distances(_poses(), BALL, {"reaching": REACHING, "standing": STANDING, "unseen": None}, TIME)
    assert near["reaching"] < 0.05 < MISSING_HAND < near["standing"] <= FARTHEST_HAND
    assert near["unseen"] == MISSING_HAND


@pytest.mark.parametrize(("time", "sure"), [(TIME + 1.0, 0.9), (TIME, 0.1)])
def test_nothing_is_said_when_no_hand_was_seen(time: float, sure: float) -> None:
    assert hand_distances(_poses(sure), BALL, {"reaching": REACHING}, time) == {}


def test_a_hand_at_the_ball_beats_a_box_a_little_nearer_it() -> None:
    in_front, behind = [440.0, 290.0, 560.0, 690.0], [520.0, 310.0, 640.0, 710.0]
    poses = BodyPoses(np.array([TIME, TIME]), np.array([in_front, behind]),
                      np.stack([_joints(in_front, (500, 560)), _joints(behind, (502, 305))]))
    tracks = [{"id": number, "samples": [{"t": TIME, "box": box}]} for number, box in ((1, in_front), (2, behind))]
    roster = Roster([Player("front", "Ann", tracks=[1]), Player("toucher", "Bea", tracks=[2])], [])
    first = [TouchGuesser([(0.0, 9.0)], BALL, tracks, roster, None, poses=seen).at(TIME)["choices"][0] for seen in (None, poses)]
    assert first == ["front", "toucher"]


def test_an_opponents_hand_counts_like_one_of_ours() -> None:
    in_front, behind = [440.0, 290.0, 560.0, 690.0], [520.0, 310.0, 640.0, 710.0]
    poses = BodyPoses(np.array([TIME, TIME]), np.array([in_front, behind]),
                      np.stack([_joints(in_front, (500, 560)), _joints(behind, (502, 305))]))
    tracks = [{"id": number, "samples": [{"t": TIME, "box": box}]} for number, box in ((1, in_front), (2, behind))]
    roster = Roster([Player("front", "Ann", tracks=[1]), Player("toucher", "Bea", tracks=[2])], [])
    guesser = TouchGuesser([(0.0, 9.0)], BALL, tracks, roster, None, poses=poses, opponents=frozenset({"front", "toucher"}))
    assert guesser.at(TIME)["their_choices"] == ["toucher", "front"]


def test_poses_survive_saving(tmp_path: Path) -> None:
    assert read_body_poses(tmp_path / "none.npz") is None
    write_body_poses(_poses(), tmp_path / "poses.npz")
    saved = read_body_poses(tmp_path / "poses.npz")
    assert saved is not None
    assert (saved.joints == _poses().joints).all()


def test_only_frames_around_the_proposed_touches_are_looked_at() -> None:
    frames = frames_to_look_at([0.1, 10.0], fps=30)
    assert frames == [0, 2, 4, 6, 8, 10, *range(292, 309, 2)]


@pytest.mark.parametrize("ball", [(0.0, 0.0), (1920.0, 1080.0), (960.0, 500.0)])
def test_the_part_looked_at_stays_inside_the_frame(ball: tuple[float, float]) -> None:
    left, top = crop_corner(ball)
    assert 0 <= left <= 720
    assert 0 <= top <= 120


def test_people_nearest_the_ball_come_first_and_small_ones_are_left_out() -> None:
    far, near, small = [900.0, 100, 1000, 400], [480.0, 100, 560, 400], [490.0, 290, 510, 320]
    assert nearest_people(np.array([far, near, small]), (500, 300)).tolist() == [near, far]
