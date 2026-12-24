from pathlib import Path

import cv2
import numpy as np
import pytest

from vball_footage.court_frame import (
    candidate_times,
    clearest_time,
    filmed_like_rallies,
    search_parts,
)


@pytest.mark.parametrize(
    ("trim", "spans", "parts"),
    [
        pytest.param((60.0, 500.0), [(70.0, 80.0)], [(0.0, 60.0), (500.0, 600.0)], id="trimmed-off parts first"),
        pytest.param((0.0, 600.0), [(10.0, 20.0), (30.0, 600.0)], [(0.0, 10.0), (20.0, 30.0)], id="else gaps between rallies"),
        pytest.param((0.0, 600.0), [(0.0, 600.0)], [(0.0, 600.0)], id="else the whole video"),
        pytest.param((1.0, 599.0), [(1.0, 599.0)], [(0.0, 600.0)], id="slivers under 2 s are skipped"),
    ],
)
def test_search_parts(trim: tuple[float, float], spans: list[tuple[float, float]], parts: list[tuple[float, float]]) -> None:
    assert search_parts(600.0, trim, spans) == parts


def test_candidate_times_spread_over_parts_by_length() -> None:
    assert candidate_times([(0.0, 10.0), (100.0, 130.0)], count=4) == [5.0, 105.0, 115.0, 125.0]


def _video_with_people(path: Path, people_per_second: list[int]) -> None:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (64, 36))
    for people in people_per_second:
        for _ in range(10):
            writer.write(np.full((36, 64, 3), people * 20, dtype=np.uint8))
    writer.release()


def test_clearest_time_picks_the_frame_with_fewest_people(tmp_path: Path) -> None:
    video = tmp_path / "v.mp4"
    _video_with_people(video, [5, 3, 1, 4])

    def count(frame: np.ndarray) -> int:
        return round(float(frame.mean()) / 20)

    assert clearest_time(video, [0.5, 1.5, 2.5, 3.5], count) == {"time": 2.5, "people": 1}


def test_clearest_time_without_a_detector_takes_the_first_candidate(tmp_path: Path) -> None:
    assert clearest_time(tmp_path / "none.mp4", [7.0, 9.0], None) == {"time": 7.0, "people": None}


RALLIES = [(0.0, 1.0), (2.0, 3.0), (4.0, 5.0)]


@pytest.mark.parametrize(
    ("brightness", "times", "kept"),
    [
        pytest.param([5, 5, 5, 0, 5, 5], [1.5, 3.5, 5.5], [1.5, 5.5], id="a replay between rallies is left out"),
        pytest.param([5, 0, 5, 0, 5, 0], [1.5, 3.5, 5.5], [0.0, 2.0, 4.0], id="rally starts when nothing else shows the court"),
    ],
)
def test_only_moments_filmed_like_the_rallies_are_offered(
    tmp_path: Path, brightness: list[int], times: list[float], kept: list[float],
) -> None:
    video = tmp_path / "v.mp4"
    _video_with_people(video, brightness)
    assert filmed_like_rallies(video, times, RALLIES) == kept


def test_every_moment_is_offered_before_there_are_rallies(tmp_path: Path) -> None:
    assert filmed_like_rallies(tmp_path / "none.mp4", [1.5, 3.5], []) == [1.5, 3.5]
