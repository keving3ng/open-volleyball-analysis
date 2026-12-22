import cv2
import numpy as np
import pytest

from vball_footage.camera_file import camera_from

NUMBERS = [1.7, 0.1, 0.02, 1.5, -0.2, 0.3, 4.0, -1.0, 1.5]


def test_a_place_on_the_court_shows_where_the_bent_lens_puts_it() -> None:
    camera = camera_from({"p": NUMBERS})
    assert camera is not None
    place = np.array([5.0, 12.0, 0.0])
    x, y, away = cv2.Rodrigues(np.array(NUMBERS[3:6]))[0] @ (place - NUMBERS[6:9])
    x, y = x / away, y / away
    r2 = x * x + y * y
    bend = 1 + 0.1 * r2 + 0.02 * r2 * r2
    shown = np.array([[960 + 960 * 1.7 * x * bend, 540 + 960 * 1.7 * y * bend]])
    straight = camera.matrix() @ [*place, 1.0]
    assert camera.unbent(shown)[0] == pytest.approx(straight[:2] / straight[2], abs=0.1)


@pytest.mark.parametrize("payload", [None, {}, {"p": NUMBERS[:8]}, {"p": [*NUMBERS[:8], "1"]}, {"p": [0, *NUMBERS[1:]]}])
def test_a_broken_camera_file_is_ignored(payload: object) -> None:
    assert camera_from(payload) is None
