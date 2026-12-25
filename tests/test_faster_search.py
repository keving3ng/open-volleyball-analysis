from pathlib import Path

import numpy as np

from vball_footage.body_outline import saved_outlines_first
from vball_footage.reid import ForwardReader
from vball_footage.tracking import Detection, save_frames

BOX = (1.0, 2.0, 30.0, 40.0)


class _Outliner:
    def outline(self, frame: np.ndarray, time: float, box: tuple) -> list:
        return [(9, 9)]


class _Video:
    def __init__(self) -> None:
        self.at = 0

    def get(self, prop: int) -> float:
        return 30.0

    def set(self, prop: int, value: int) -> None:
        self.at = value

    def grab(self) -> None:
        self.at += 1

    def read(self) -> tuple[bool, int]:
        self.at += 1
        return True, self.at - 1


def test_a_saved_outline_is_used_and_a_missing_one_is_drawn(tmp_path: Path) -> None:
    kept = Detection(BOX, 0.9, np.zeros(15, np.float32), outline=np.array([[1, 2], [3, 4]], np.int32))
    save_frames([(0.0, [kept])], tmp_path / "person_detections.npz")
    outline = saved_outlines_first(tmp_path, _Outliner())
    assert outline(np.zeros(1), 0.0, BOX) == [(1, 2), (3, 4)]
    assert outline(np.zeros(1), 5.0, BOX) == [(9, 9)]


def test_a_search_saved_without_outlines_still_works(tmp_path: Path) -> None:
    np.savez(tmp_path / "person_detections.npz", times=np.zeros(1), boxes=np.array([BOX]))
    assert saved_outlines_first(tmp_path, _Outliner())(np.zeros(1), 0.0, BOX) == [(9, 9)]


def test_reading_forward_gives_the_frame_at_each_time() -> None:
    reader = ForwardReader(_Video())
    assert [reader.read(time)[1] for time in (0.0, 0.5, 20.0, 1.0)] == [0, 15, 600, 30]
