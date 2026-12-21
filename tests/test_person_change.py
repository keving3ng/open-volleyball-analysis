import numpy as np
import pytest

from vball_footage.person_change import (
    BAND_BINS,
    body_colours,
    change_points,
    cut_at_changes,
)
from vball_footage.tracking import Detection, Track, TrackSample

ANN, BEA, CAT = np.eye(3)
BOX = (0.0, 0.0, 50.0, 100.0)


@pytest.mark.parametrize(("people", "changes"), [
    ([ANN] * 8, []),
    ([ANN] * 5 + [BEA] * 5, [5]),
    ([ANN] * 5 + [BEA] * 6 + [ANN] * 5, [5, 11]),
])
def test_a_change_is_where_the_person_changes(people: list[np.ndarray], changes: list[int]) -> None:
    assert change_points(np.stack(people)) == changes


def _colours(band_bin: int) -> np.ndarray:
    return np.eye(BAND_BINS, dtype=np.float32)[band_bin]


def test_a_track_that_moved_to_someone_else_is_cut_there() -> None:
    someone_far_away = Detection((500.0, 0.0, 550.0, 100.0), 0.9, None, CAT, _colours(20))
    frames = [(index * 0.25, [Detection(BOX, 0.9, None, ANN if index < 6 else BEA, _colours(0 if index < 6 else 9)),
                              someone_far_away]) for index in range(12)]
    track = Track(1, [TrackSample(time, BOX) for time, _ in frames])
    pieces = cut_at_changes([track], frames)
    assert [(piece.track_id, len(piece.samples)) for piece in pieces] == [(1, 6), (2, 6)]


def test_shoes_change_the_colours_low_on_the_body_only() -> None:
    dark = np.zeros((100, 50, 3), dtype=np.uint8)
    white_shoes = dark.copy()
    white_shoes[89:] = 255
    differs = np.flatnonzero(body_colours(dark, BOX) != body_colours(white_shoes, BOX))
    assert len(differs)
    assert differs.min() >= BAND_BINS * 5 // 6
