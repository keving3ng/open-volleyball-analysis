from pathlib import Path

import cv2
import numpy as np
import pytest

from vball_footage.empty_court import empty_court, steady_part

SECONDS, MOVED_AT = 90, 45
FLOOR, PERSON, MOVED_FLOOR = 200, 0, 90
CLOSE = 25  # in brightness: the video is compressed


@pytest.mark.parametrize(
    ("moves", "time", "part"),
    [
        pytest.param([], 50.0, (0.0, 600.0), id="the whole video when the camera never moves"),
        pytest.param([(300.0, 310.0)], 50.0, (0.0, 296.0), id="before a move"),
        pytest.param([(300.0, 310.0)], 400.0, (314.0, 600.0), id="after a move"),
        pytest.param([(100.0, 100.0), (300.0, 310.0)], 200.0, (104.0, 296.0), id="between two"),
        pytest.param([(300.0, 310.0)], 305.0, None, id="while it moves"),
        pytest.param([(100.0, 100.0), (115.0, 120.0)], 108.0, None, id="too short to have people walk away"),
    ],
)
def test_only_the_time_the_camera_stood_still_is_used(moves: list[tuple[float, float]], time: float, part: tuple[float, float] | None) -> None:
    assert steady_part((0.0, 600.0), moves, time) == part


@pytest.fixture
def video(tmp_path: Path) -> Path:
    """Someone walks across the floor and back; from halfway the camera looks at a darker one."""
    path = tmp_path / "v.mp4"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 1, (192, 108))
    for second in range(SECONDS):
        frame = np.full((108, 192, 3), FLOOR if second < MOVED_AT else MOVED_FLOOR, dtype=np.uint8)
        left = 12 * (second % 15)
        frame[30:100, left:left + 12] = PERSON
        writer.write(frame)
    writer.release()
    return path


@pytest.mark.parametrize(("time", "floor"), [pytest.param(5.0, FLOOR, id="before the camera moved"), pytest.param(80.0, MOVED_FLOOR, id="after")])
def test_the_picture_has_the_floor_and_nobody_on_it(video: Path, time: float, floor: int) -> None:
    picture = empty_court(video, time, None, [], [(MOVED_AT, MOVED_AT)])
    assert picture is not None
    shown = cv2.imdecode(np.frombuffer(picture, np.uint8), cv2.IMREAD_COLOR)
    assert shown.shape == (108, 192, 3)
    assert np.abs(shown.astype(int) - floor).max() < CLOSE


def test_nothing_is_shown_while_the_camera_moves(video: Path) -> None:
    assert empty_court(video, 45.5, None, [], [(MOVED_AT, MOVED_AT + 1)]) is None
