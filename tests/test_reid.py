import numpy as np

from vball_footage.reid import CROP_HEIGHT, CROP_WIDTH, _crop, spread_picks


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
