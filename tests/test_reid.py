from pathlib import Path

import numpy as np

from vball_footage.reid import (
    CROP_HEIGHT,
    CROP_WIDTH,
    OUTLINED,
    WHOLE_BOX,
    _crop,
    embeddings_preparation,
    spread_picks,
    write_track_embeddings,
)


def test_crop_is_resized_to_the_network_input_channels_first() -> None:
    frame = np.full((1080, 1920, 3), 128, dtype=np.uint8)
    crop = _crop(frame, (100.0, 200.0, 180.0, 400.0))
    assert crop is not None
    assert crop.shape == (3, CROP_HEIGHT, CROP_WIDTH)


def test_crop_of_a_box_too_small_or_off_frame_is_none() -> None:
    frame = np.zeros((100, 100, 3), dtype=np.uint8)
    assert _crop(frame, (10.0, 10.0, 12.0, 40.0)) is None
    assert _crop(frame, (150.0, 150.0, 200.0, 220.0)) is None


def test_spread_picks_one_sample_takes_the_middle() -> None:
    # Regression: asking for one picture divided by zero.
    assert spread_picks(9, 1) == [4]


def test_crop_blanks_everything_outside_the_outline() -> None:
    # A bright frame; the outline covers the left half of the box only.
    frame = np.full((100, 100, 3), 255, dtype=np.uint8)
    crop = _crop(frame, (0.0, 0.0, 100.0, 100.0), [(0, 0), (49, 0), (49, 99), (0, 99)])
    assert crop is not None
    assert np.allclose(crop[:, :, -10:], 0.0, atol=1e-5)  # right side: the average colour, zero once normalised
    assert crop[:, :, :10].min() > 1.0  # left side: still the bright frame


def test_embeddings_made_before_outlines_say_so(tmp_path: Path) -> None:
    tracks_path = tmp_path / "tracks.json"
    tracks_path.write_text('{"tracks": []}')
    old = tmp_path / "old.npz"
    np.savez(old, ids=np.zeros(0), vectors=np.zeros((0, 512)), tracks_sha256=np.array("x"))
    new = tmp_path / "new.npz"
    write_track_embeddings({}, tracks_path, new)
    assert embeddings_preparation(old) == WHOLE_BOX
    assert embeddings_preparation(new) == OUTLINED
