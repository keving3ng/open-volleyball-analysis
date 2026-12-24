from pathlib import Path

import numpy as np
import pytest

from vball_footage.ball import BallSample, write_ball_track
from vball_footage.ball_path import read_ball_path
from vball_footage.ball_spots import (
    Spot,
    likeliest_path,
    read_spots,
    spots_in,
    write_spots,
)

FRAME = 1 / 30
SHOE = (550.0, 640.0)


def _flight(first: int, last: int, heat: float, across: float = 12.0) -> list[Spot]:
    return [Spot(frame * FRAME, 600.0 + across * frame, 300.0 + 2.0 * frame, heat) for frame in range(first, last)]


def test_a_shoe_that_looks_more_like_the_ball_for_a_moment_is_not_followed() -> None:
    ball = _flight(0, 30, heat=0.45)
    shoe = [Spot(frame * FRAME, *SHOE, 0.55) for frame in range(12, 17)]
    assert likeliest_path(sorted(ball + shoe, key=lambda spot: spot.time)) == ball


def test_a_ball_hit_the_other_way_is_followed() -> None:
    there = _flight(0, 15, heat=0.45)
    back = [Spot(spot.time + 15 * FRAME, there[-1].x - 60.0 * index, spot.y, 0.45) for index, spot in enumerate(there)]
    assert likeliest_path(there + back) == there + back


def test_a_ball_seen_again_after_a_while_may_be_anywhere() -> None:
    before, after = _flight(0, 10, heat=0.45), _flight(40, 50, heat=0.45, across=-10.0)
    assert likeliest_path(before + after) == before + after


def test_no_spots_make_no_path() -> None:
    assert likeliest_path([]) == []


def test_every_clear_spot_of_a_frame_is_kept_and_a_faint_one_is_not() -> None:
    heatmap = np.zeros((288, 512), dtype=np.float32)
    heatmap[100:103, 200:203] = 0.5
    heatmap[50:53, 20:23] = 0.4
    heatmap[200:203, 400:403] = 0.2
    spots = sorted(spots_in(heatmap, 1.5, (3.75, 3.75)), key=lambda spot: spot.heat)
    assert [(spot.time, spot.x, spot.y) for spot in spots] == [(1.5, pytest.approx(21 * 3.75), pytest.approx(51 * 3.75)),
                                                              (1.5, pytest.approx(201 * 3.75), pytest.approx(101 * 3.75))]


def test_the_spots_are_used_when_there_are_any_and_the_first_choices_when_not(tmp_path: Path) -> None:
    track, spots_file = tmp_path / "ball_track.csv", tmp_path / "ball_spots.csv"
    write_ball_track([BallSample(frame / 10, 100.0, 100.0, detected=True) for frame in range(10)], track)
    assert {sample.x for sample in read_ball_path(track)} == {100.0}
    write_spots([Spot(frame / 10, 700.0, 100.0, 0.5) for frame in range(10)], spots_file)
    assert len(read_spots(spots_file)) == 10
    assert {sample.x for sample in read_ball_path(track)} == {700.0}


def test_a_jump_no_ball_could_make_is_never_taken() -> None:
    before = _flight(0, 10, heat=0.45)
    elsewhere = [Spot(frame * FRAME, before[-1].x + 900.0, 300.0, 0.9) for frame in range(10, 13)]  # brighter, but too far
    after = _flight(13, 23, heat=0.45)
    assert likeliest_path(before + elsewhere + after) == before + after
