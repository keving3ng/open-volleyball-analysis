import pytest

from vball_footage.ball import BallSample
from vball_footage.court import CourtMap
from vball_footage.serving_side import serving_sides

NET_TOP = 400.0
COURT = CourtMap(((0, 1000), (1900, 1000), (1300, 600), (600, 600)), ((500, NET_TOP), (1500, NET_TOP)))


def _served(at: float, height: float, carried_for: int = 0) -> list[BallSample]:
    """A ball carried low for a while, then hit from this height in the picture."""
    carried = [BallSample(at + step / 30, 900 + step, 800, True) for step in range(carried_for)]
    hit_at = at + carried_for / 30 + (0.3 if carried_for else 0)  # hidden by the server's body as it is hit
    return carried + [BallSample(hit_at + step / 30, 900 + 20 * step, height + 5 * step, True) for step in range(15)]


@pytest.mark.parametrize(("height", "side"), [(200, "near"), (NET_TOP, "far"), (NET_TOP + 50, "far")])
def test_a_serve_from_the_near_end_starts_well_above_the_net(height: float, side: str) -> None:
    assert serving_sides([10.0], _served(10.5, height), [COURT]) == [side]


def test_a_ball_carried_before_the_serve_does_not_count() -> None:
    assert serving_sides([10.0], _served(10.5, 200, carried_for=30), [COURT]) == ["near"]


def test_nothing_is_said_without_a_court_or_the_ball() -> None:
    assert serving_sides([10.0], _served(10.5, 200), []) == [None]
    assert serving_sides([10.0, 50.0], _served(10.5, 200), [COURT]) == ["near", None]
