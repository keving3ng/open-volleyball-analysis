"""Whose hand was nearest the ball at a touch, from the joints of the people around it.

find_body_poses.py works the joints out once per video and saves them; this reads them. review/body_poses.npz: `times`
(N), `boxes` (N x 4) and `joints` (N x 17 x 3, COCO order: x, y and how sure), one row for each person in each frame.
"""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from vball_footage.ball import BallSample
from vball_footage.touches import Box, ball_at
from vball_footage.tracking import iou
from vball_footage.whole_file import write_whole_arrays

POSES_FILE_NAME = "body_poses.npz"
HAND_SECONDS = 0.12  # a hand is looked for this long before and after a touch
SAME_PERSON = 0.35  # boxes of one person, from two ways of finding people, overlap at least this much
SURE_JOINT = 0.3
PAST_THE_WRIST = 0.35  # the hand is this much of a forearm further on
SHOULDERS, HIPS = [5, 6], [11, 12]
ARMS = ((9, 7), (10, 8))  # wrist and elbow
TORSOS_TALL = 3.3  # a standing person, in shoulder-to-hip lengths
LEAST_OF_BOX, LEAST_PIXELS = 0.5, 40.0  # someone bent over or badly seen is at least this tall
MISSING_HAND, FARTHEST_HAND = 0.3, 0.8  # body heights: when no hand was seen, and further than which says no more


@dataclass(frozen=True)
class BodyPoses:
    times: np.ndarray  # in order
    boxes: np.ndarray
    joints: np.ndarray


def write_body_poses(poses: BodyPoses, path: Path) -> None:
    write_whole_arrays(path, times=poses.times, boxes=poses.boxes, joints=poses.joints)


def read_body_poses(path: Path) -> BodyPoses | None:
    if not path.exists():
        return None
    with np.load(path, allow_pickle=False) as saved:
        return BodyPoses(saved["times"], saved["boxes"], saved["joints"])


def _height(joints: np.ndarray, box: np.ndarray) -> float:
    torso = float(np.linalg.norm(joints[SHOULDERS, :2].mean(axis=0) - joints[HIPS, :2].mean(axis=0)))
    return max(TORSOS_TALL * torso, LEAST_OF_BOX * float(box[3] - box[1]), LEAST_PIXELS)


def _hand_from(ball: tuple[float, float], joints: np.ndarray, box: np.ndarray) -> float | None:
    """How far the nearer hand was from the ball, in body heights."""
    hands = [joints[wrist, :2] + PAST_THE_WRIST * (joints[wrist, :2] - joints[elbow, :2])
             for wrist, elbow in ARMS if joints[wrist, 2] > SURE_JOINT]
    return min((float(np.linalg.norm(hand - ball)) for hand in hands), default=np.inf) / _height(joints, box) if hands else None


def _same_people(boxes: dict[str, Box], found: np.ndarray) -> dict[str, int]:
    """Which found person each player is, best overlaps first, nobody twice."""
    overlaps = sorted(((iou(tuple(box), tuple(person)), player, index) for player, box in boxes.items()
                       for index, person in enumerate(found)), reverse=True)
    matched: dict[str, int] = {}
    for overlap, player, index in overlaps:
        if overlap >= SAME_PERSON and player not in matched and index not in matched.values():
            matched[player] = index
    return matched


def hand_distances(poses: BodyPoses, ball: list[BallSample], boxes: dict[str, Box | None], time: float) -> dict[str, float]:
    """How near each player's hand came to the ball around this moment, in body heights, up to a limit. Someone whose
    hands weren't seen gets a middling distance. Empty when nobody's were."""
    first, last = bisect_left(poses.times, time - HAND_SECONDS), bisect_right(poses.times, time + HAND_SECONDS)
    seen = {player: box for player, box in boxes.items() if box is not None}
    nearest: dict[str, float] = {}
    for at in np.unique(poses.times[first:last]):
        place = ball_at(ball, float(at)) or ball_at(ball, time)
        if place is None:
            continue
        rows = first + np.flatnonzero(poses.times[first:last] == at)
        for player, index in _same_people(seen, poses.boxes[rows]).items():
            distance = _hand_from(place, poses.joints[rows[index]], poses.boxes[rows[index]])
            if distance is not None:
                nearest[player] = min(nearest.get(player, FARTHEST_HAND), distance)
    return {player: nearest.get(player, MISSING_HAND) for player in boxes} if nearest else {}
