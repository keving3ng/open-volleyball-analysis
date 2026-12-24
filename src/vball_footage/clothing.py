"""Telling teammates apart by the colours they wear, read at the shirt, shorts, knees and shins.

A jump often loses the name tracking had for someone, and from behind with both arms up nobody looks like their usual
picture. Their clothes stay the same colours, and the joints say where each piece is. On people already named, one frame
gave the right one of six in 82%; for 38 jumps at the net checked by eye, over a few frames each, 35.

review/clothing_colours.npz: `times` and `boxes` as in body_poses.npz, and `colours` (N x 8 x 3, blue, green and red; NaN
where that part wasn't seen).
"""

from collections.abc import Sequence
from pathlib import Path

import cv2
import numpy as np

from vball_footage.body_poses import SURE_JOINT, BodyPoses
from vball_footage.touches import Sightings, sightings_around
from vball_footage.tracking import iou
from vball_footage.whole_file import write_whole_arrays

COLOURS_FILE_NAME = "clothing_colours.npz"
SHOULDERS, HIPS, KNEES, ANKLES = (5, 6), (11, 12), (13, 14), (15, 16)
PARTS = 8  # shirt twice, then each side's thigh, knee and shin
SHIRT_AT, THIGH_AT, SHIN_AT = (0.3, 0.65), 0.35, 0.5  # shares of the way from joint to joint
PATCH = 0.09  # of the torso: half the side of the square a colour is read from
SAME_MOMENT, SAME_BOX = 0.07, 0.55  # seconds, and overlap: someone tracked and someone whose joints were found
FEWEST_FRAMES = 30  # to learn what someone wears
FARTHEST_COLOUR = 60.0  # a difference larger than this is somebody in front, not the clothes
COLOUR_NOISE = 25.0
LEAST_LIKELY = -8.0  # one frame can say no more than this against someone


def _patch(frame_bgr: np.ndarray, place: np.ndarray, half: float) -> np.ndarray:
    x, y = place
    left, top = max(0, int(x - half)), max(0, int(y - half))
    patch = frame_bgr[top:max(0, int(y + half) + 1), left:max(0, int(x + half) + 1)]
    return np.median(patch.reshape(-1, 3), axis=0) if patch.size else np.full(3, np.nan)


def colours_of(frame_bgr: np.ndarray, joints: np.ndarray) -> np.ndarray:
    """The colour of each part of what one person wears, PARTS x 3."""
    neck, waist = joints[SHOULDERS, :2].mean(axis=0), joints[HIPS, :2].mean(axis=0)
    places = [(neck + share * (waist - neck), 1.0) for share in SHIRT_AT]
    for hip, knee, ankle in zip(HIPS, KNEES, ANKLES, strict=True):
        places += [(joints[hip, :2] + THIGH_AT * (joints[knee, :2] - joints[hip, :2]), joints[knee, 2]),
                   (joints[knee, :2], joints[knee, 2]),
                   (joints[knee, :2] + SHIN_AT * (joints[ankle, :2] - joints[knee, :2]), min(joints[knee, 2], joints[ankle, 2]))]
    half = max(2.0, PATCH * float(np.linalg.norm(neck - waist)))
    return np.array([_patch(frame_bgr, place, half) if sure > SURE_JOINT else np.full(3, np.nan) for place, sure in places])


def write_colours(poses: BodyPoses, colours: np.ndarray, path: Path) -> None:
    write_whole_arrays(path, times=poses.times, boxes=poses.boxes, colours=colours.astype(np.float32))


def read_colours(path: Path, poses: BodyPoses) -> np.ndarray | None:
    """None when there are none, or they were read for other joints than these."""
    if not path.exists():
        return None
    with np.load(path, allow_pickle=False) as saved:
        is_same = np.array_equal(saved["times"], poses.times) and np.array_equal(saved["boxes"], poses.boxes)
        return saved["colours"] if is_same else None


def _even_steps(colours: np.ndarray) -> np.ndarray:
    """The same colours with equal steps looking equally different, in one row per person."""
    known = np.nan_to_num(colours).clip(0, 255).astype(np.uint8)
    even = cv2.cvtColor(known.reshape(-1, 1, 3), cv2.COLOR_BGR2LAB).reshape(colours.shape).astype(float)
    return np.where(np.isnan(colours), np.nan, even).reshape(len(colours), -1)


class Wardrobe:
    """What each player of a team wears in one video, learned from where tracking has their name."""

    def __init__(self, poses: BodyPoses, colours: np.ndarray, sightings: Sightings) -> None:
        self._seen = _even_steps(colours)
        rows = {player: _rows_of(poses, seen) for player, seen in sightings.items()}
        rows = {player: found for player, found in rows.items() if len(found) >= FEWEST_FRAMES}
        self.players = sorted(rows)
        if not rows:
            return
        everyone = np.concatenate([rows[player] for player in self.players])
        self._usual = np.nan_to_num(np.nanmedian(self._seen[everyone], axis=0))
        filled = np.where(np.isnan(self._seen), self._usual, self._seen)
        self._worn = np.stack([np.median(filled[rows[player]], axis=0) for player in self.players])
        spread = np.concatenate([(filled[rows[player]] - worn).clip(-FARTHEST_COLOUR, FARTHEST_COLOUR)
                                 for player, worn in zip(self.players, self._worn, strict=True)])
        self._certainty = np.linalg.inv(np.cov(spread.T) + COLOUR_NOISE * np.eye(spread.shape[1]))

    def fits(self, rows: Sequence[int]) -> dict[str, float]:
        """How well each player's clothes fit the person in these rows of the joints, as a log chance: 0 is the best."""
        if not self.players or not len(rows):
            return {}
        seen = self._seen[list(rows)]
        apart = np.nan_to_num(seen[:, None] - self._worn[None])
        chances = -0.5 * np.einsum("rpi,ij,rpj->rp", apart, self._certainty, apart)
        chances = np.maximum(chances - chances.max(axis=1, keepdims=True), LEAST_LIKELY).mean(axis=0)
        return dict(zip(self.players, (chances - chances.max()).tolist(), strict=True))


def _rows_of(poses: BodyPoses, seen: list) -> np.ndarray:
    """The rows of the joints that are this player."""
    return np.array([row for row, (time, box) in enumerate(zip(poses.times, poses.boxes, strict=True))
                     if any(iou(tuple(box), tuple(theirs)) >= SAME_BOX for _, theirs in sightings_around(seen, float(time), SAME_MOMENT))], dtype=int)
