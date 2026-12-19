import pytest

from vball_footage.ball import BallSample, RallySettings, rally_spans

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
    assert spans[0].end == pytest.approx(10.0, abs=0.6)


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
