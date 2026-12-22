"""A camera worked out from the lines painted on the floor, for videos where the near corners are out of the picture.

review/camera.json, when there is one, is made outside this app and only read here:
    {"p": [focal length / 960, k1, k2, turn (3), position (3)], "valid_from": 0.0, ...}
for a 1920 x 1080 frame. The turn is a rotation vector; the position is in metres across from the left sideline, along
from the near end line, and up. The lens bends the picture: a place seen at x, y from its middle, in focal lengths, shows
at (1 + k1 r^2 + k2 r^4) times that. It is used to tell players apart at a touch; court.json stays what a person fitted.
"""

import json
import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from vball_footage.court import FRAME_HEIGHT, FRAME_WIDTH

CAMERA_FILE_NAME = "camera.json"
NUMBERS = 9


@dataclass(frozen=True)
class SolvedCamera:
    focal: float  # pixels
    bend: tuple[float, float]
    turn: tuple[float, float, float]
    position: tuple[float, float, float]
    valid_from: float = 0.0  # when the camera came to stand here, as in court.json

    @property
    def lens(self) -> np.ndarray:
        return np.array([[self.focal, 0, FRAME_WIDTH / 2], [0, self.focal, FRAME_HEIGHT / 2], [0, 0, 1.0]])

    def matrix(self) -> np.ndarray:
        """3 x 4, from metres to pixels, in a picture the lens hasn't bent."""
        turned = cv2.Rodrigues(np.array(self.turn))[0]
        return self.lens @ np.column_stack([turned, -turned @ np.array(self.position)])

    def unbent(self, points: np.ndarray) -> np.ndarray:
        """Where these pixels would be had the lens not bent the picture."""
        bend = np.array([*self.bend, 0.0, 0.0])
        return cv2.undistortPoints(points.reshape(-1, 1, 2).astype(float), self.lens, bend, P=self.lens)[:, 0]

    def bent(self, points: np.ndarray) -> np.ndarray:
        """The other way: the pixels these show at, through the lens."""
        middle = self.lens[:2, 2]
        places = (points - middle) / self.focal
        squared = (places**2).sum(axis=1, keepdims=True)
        return middle + self.focal * places * (1 + self.bend[0] * squared + self.bend[1] * squared**2)


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def camera_from(payload: object) -> SolvedCamera | None:
    """The camera in a camera.json payload, or None when it isn't one."""
    if not isinstance(payload, dict):
        return None
    numbers, valid_from = payload.get("p"), payload.get("valid_from", 0.0)
    if not isinstance(numbers, list) or len(numbers) != NUMBERS or not all(_is_number(value) for value in [*numbers, valid_from]):
        return None
    focal, k1, k2, *place = (float(value) for value in numbers)
    if focal <= 0:
        return None
    return SolvedCamera(focal * FRAME_WIDTH / 2, (k1, k2), (place[0], place[1], place[2]), (place[3], place[4], place[5]), float(valid_from))


def read_camera(path: Path) -> SolvedCamera | None:
    return camera_from(json.loads(path.read_text())) if path.exists() else None
