import pytest

from vball_footage.ball import (
    BallSample,
    RallySettings,
    background_segments,
    fast_ball_seconds,
    last_fast_ball_times,
    rally_spans,
    tracking_fps,
)
from vball_footage.dead_time import Span

FPS = 30.0


def _flight(start: float, seconds: float, y: float, pixels_per_frame: float) -> list[BallSample]:
    frames = int(seconds * FPS)
    return [BallSample(start + i / FPS, 100.0 + i * pixels_per_frame, y, detected=True) for i in range(frames)]


def _empty(start: float, seconds: float) -> list[BallSample]:
    return [BallSample(start + i / FPS, -1.0, -1.0, detected=False) for i in range(int(seconds * FPS))]


def test_fast_high_ball_makes_one_rally_with_pre_roll() -> None:
    samples = _empty(0.0, 5.0) + _flight(5.0, 4.0, y=200.0, pixels_per_frame=10.0) + _empty(9.0, 5.0)
    spans = rally_spans(samples, FPS, RallySettings())
    assert len(spans) == 1
    assert spans[0].start == pytest.approx(3.0, abs=0.6)
    assert spans[0].end == pytest.approx(12.0, abs=0.6)


@pytest.mark.parametrize(
    ("y", "pixels_per_frame"),
    [
        pytest.param(800.0, 10.0, id="ball low in frame (held or rolling)"),
        pytest.param(200.0, 1.0, id="ball barely moving"),
    ],
)
def test_ignored_ball_movement(y: float, pixels_per_frame: float) -> None:
    samples = _empty(0.0, 2.0) + _flight(2.0, 4.0, y=y, pixels_per_frame=pixels_per_frame)
    assert rally_spans(samples, FPS, RallySettings()) == []


def test_short_gap_is_bridged() -> None:
    samples = _flight(0.0, 2.0, 200.0, 10.0) + _empty(2.0, 1.0) + _flight(3.0, 2.0, 200.0, 10.0)
    assert len(rally_spans(samples, FPS, RallySettings())) == 1


@pytest.mark.parametrize(
    ("window", "expected"),
    [
        pytest.param((0.0, 250.0), [(0.0, 120.0), (120.0, 240.0), (240.0, 250.0)], id="ten second tail kept"),
        pytest.param((0.0, 240.033), [(0.0, 120.0), (120.0, 240.033)], id="sliver joins previous (regression: empty decode)"),
        pytest.param((5.0, 8.0), [(5.0, 8.0)], id="short window"),
    ],
)
def test_background_segments(window: tuple[float, float], expected: list[tuple[float, float]]) -> None:
    assert background_segments(window) == expected


@pytest.mark.parametrize(
    ("video_fps", "expected"),
    [
        pytest.param(59.94, 30000 / 1001, id="60 fps tracked at 30"),
        pytest.param(30000 / 1001, 30000 / 1001, id="30 fps unchanged"),
        pytest.param(25.0, 25.0, id="25 fps unchanged"),
    ],
)
def test_tracking_fps(video_fps: float, expected: float) -> None:
    assert tracking_fps(video_fps) == pytest.approx(expected)


def test_fast_ball_seconds_measures_play_inside_each_span() -> None:
    samples = _empty(0.0, 5.0) + _flight(5.0, 3.0, y=200.0, pixels_per_frame=10.0) + _empty(8.0, 5.0)
    seconds = fast_ball_seconds(samples, [Span(4.0, 9.0), Span(9.0, 13.0)])
    assert seconds[0] == pytest.approx(3.0, abs=0.1)
    assert seconds[1] == 0.0


def test_last_fast_ball_marks_where_play_stops_in_each_span() -> None:
    samples = _empty(0.0, 5.0) + _flight(5.0, 3.0, y=200.0, pixels_per_frame=10.0) + _empty(8.0, 5.0)
    ends = last_fast_ball_times(samples, [Span(4.0, 11.0), Span(11.0, 13.0)])
    assert ends[0] == pytest.approx(8.0, abs=0.1)
    assert ends[1] is None
