import json
from dataclasses import asdict
from pathlib import Path

import pytest

from vball_footage.ball import BallSample, RallySettings
from vball_footage.dead_time import Span
from vball_footage.pipeline import FACTORS, cut_with_weak
from vball_footage.rally_spacing import (
    SPACING_SETTING,
    SURE,
    Candidate,
    SpacingNumbers,
    likeliest,
    spaced_like_rallies,
)

FPS = 30.0
SHORT = 3.0  # what a short clip with some fast ball gets
WEAK = 0.3
# Made up for these tests, not fitted to anything.
NUMBERS = SpacingNumbers(10.0, 0.5, 0.05, 9.0, 3.0, 1.0, 0.5, -2.5, RallySettings(max_y=700.0, min_density=0.1, min_length_seconds=0.5))


@pytest.fixture
def with_numbers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "spacing.json"
    path.write_text(json.dumps(asdict(NUMBERS)))
    monkeypatch.setenv(SPACING_SETTING, str(path))
    return path


def _flight(length: float, times: list[tuple[float, float, float]]) -> list[BallSample]:
    """A ball lying still, except in each (start, seconds, height), where it moves fast at that height."""
    samples = []
    for index in range(int(length * FPS)):
        time = index / FPS
        height = next((y for start, seconds, y in times if start <= time < start + seconds), None)
        samples.append(BallSample(time, 500.0 if height is None else 100.0 + (index % 2) * 40.0, 900.0 if height is None else height, True))
    return samples


def test_a_short_clip_squeezed_in_before_the_next_rally_is_dropped() -> None:
    # Bug: the ball being passed back to the server was kept as a clip of its own, right before the next rally.
    rally, passed_back, following = Span(0.0, 12.0), Span(13.0, 19.0), Span(20.0, 32.0)
    kept = likeliest([Candidate(rally, SURE), Candidate(passed_back, SHORT), Candidate(following, SURE)], NUMBERS)
    assert kept == [rally, following]


def test_a_short_clip_with_room_around_it_stays() -> None:
    clips = [Span(0.0, 12.0), Span(20.0, 26.0), Span(35.0, 47.0)]
    assert likeliest([Candidate(clips[0], SURE), Candidate(clips[1], SHORT), Candidate(clips[2], SURE)], NUMBERS) == clips


def test_long_rallies_stay_however_close_they_are() -> None:
    clips = [Span(0.0, 12.0), Span(12.5, 24.0), Span(24.2, 40.0)]
    assert likeliest([Candidate(clip, SURE) for clip in clips], NUMBERS) == clips


@pytest.mark.parametrize(("next_start", "is_kept"), [(33.0, True), (21.0, False)])
def test_a_weak_clip_is_kept_only_where_a_rally_is_missing(next_start: float, is_kept: bool) -> None:
    # Bug: a missed serve left a gap far too long between two rallies.
    weak = Span(18.0, 24.0) if is_kept else Span(13.5, 19.5)
    kept = likeliest([Candidate(Span(0.0, 10.0), SURE), Candidate(weak, WEAK), Candidate(Span(next_start, next_start + 12), SURE)], NUMBERS)
    assert (weak in kept) == is_kept


@pytest.mark.usefixtures("with_numbers")
def test_a_low_flat_serve_in_a_long_gap_is_found() -> None:
    samples = _flight(60.0, [(5.0, 8.0, 200.0), (25.0, 1.5, 650.0), (43.0, 8.0, 200.0)])
    rallies = [Span(3.0, 16.0), Span(41.0, 54.0)]
    found = spaced_like_rallies(samples, rallies)
    assert len(found) == 3
    assert found[1].start < 25.0 < found[1].end


@pytest.mark.usefixtures("with_numbers")
def test_a_long_rally_still_in_pieces_is_not_cut_down() -> None:
    assert spaced_like_rallies(_flight(20.0, []), [Span(0.0, 6.0), Span(4.0, 11.0)]) == [Span(0.0, 11.0)]


@pytest.mark.usefixtures("with_numbers")
def test_no_clips_stay_no_clips() -> None:
    assert spaced_like_rallies(_flight(20.0, []), []) == []


def test_without_numbers_clips_are_left_as_they_are(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(SPACING_SETTING, raising=False)
    clips = [Span(0.0, 12.0), Span(12.5, 18.5), Span(18.6, 30.0)]
    assert spaced_like_rallies(_flight(30.0, []), clips) == clips


# A rally, the ball passed back or a short missed serve, and the next rally right after it.
SQUEEZED = [(5.0, 9.0, 200.0), (30.0, 1.5, 200.0), (38.5, 9.0, 200.0)]


@pytest.mark.usefixtures("with_numbers")
def test_a_clip_squeezed_out_is_kept_as_weak() -> None:
    # Bug: a short missed serve just before the next rally vanished, with nothing left to bring it back from.
    cut = cut_with_weak(_flight(60.0, SQUEEZED), (0.0, 60.0), RallySettings(), FACTORS)
    assert len(cut.clips) == 2
    assert len(cut.weak) == 1
    assert cut.clips[0].end <= cut.weak[0].start < 30.0 < cut.weak[0].end <= cut.clips[1].start


def test_without_numbers_no_clip_is_weak(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(SPACING_SETTING, raising=False)
    cut = cut_with_weak(_flight(60.0, SQUEEZED), (0.0, 60.0), RallySettings(), FACTORS)
    assert (len(cut.clips), cut.weak) == (3, [])


def test_a_file_with_a_number_missing_says_so(with_numbers: Path) -> None:
    with_numbers.write_text(json.dumps({"weak_candidates": {}}))
    with pytest.raises(ValueError, match=r"spacing\.json"):
        spaced_like_rallies(_flight(5.0, []), [])
