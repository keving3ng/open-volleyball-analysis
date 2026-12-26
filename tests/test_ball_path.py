from collections.abc import Callable

import pytest

from vball_footage.ball import BallSample
from vball_footage.ball_path import (
    Contact,
    bend_times,
    contact_at,
    gentle_bends,
    hidden_stretches,
    serve_time,
    smoothed,
    without_misreads,
)

APART = 0.35
FRAME = 1 / 30


def _flight(points: list[tuple[float, float]]) -> list[BallSample]:
    return [BallSample(index * FRAME, x, y, True) for index, (x, y) in enumerate(points)]


def _down_and_up(at_the_bottom: int) -> list[BallSample]:
    """A ball that falls to a setter's hands, stays there for some frames, and is pushed back up."""
    fall = [(500.0, 200.0 + 25 * step) for step in range(12)]
    held = [(500.0, 475.0)] * at_the_bottom
    rise = [(500.0 + 10 * step, 475.0 - 25 * step) for step in range(1, 12)]
    return _flight(fall + held + rise)


def test_a_misread_sighting_is_dropped_and_the_real_path_kept() -> None:
    path = _flight([(100.0 + 10 * step, 300.0) for step in range(20)])
    misread = BallSample(path[10].time, 900.0, 1000.0, True)
    assert without_misreads([*path[:10], misread, *path[11:]]) == [*path[:10], *path[11:]]


@pytest.mark.parametrize("frames_held", [0, 1, 2])
def test_a_soft_set_is_a_bend_even_when_the_ball_almost_stops(frames_held: int) -> None:
    # Bug: comparing one frame with the next missed sets, because the ball nearly stops in the hands.
    bends = bend_times(_down_and_up(frames_held), APART)
    assert bends == [pytest.approx(11 * FRAME, abs=0.1)]


def test_the_top_of_an_arc_is_not_a_bend() -> None:
    gravity = 1500.0
    arc = _flight([(100.0 + 8 * step, 300 + gravity * ((step - 15) * FRAME) ** 2 / 2) for step in range(31)])
    assert bend_times(arc, APART) == []


def test_smoothing_steadies_the_wobble_and_leaves_the_bend_where_it_was() -> None:
    path = _down_and_up(0)
    wobbly = [BallSample(sample.time, sample.x + (4 if index % 2 else -4), sample.y, True) for index, sample in enumerate(path)]
    bends = [path[11].time]
    steadied = smoothed(wobbly, bends)
    assert steadied[11] == wobbly[11]
    assert abs(steadied[5].x - path[5].x) < 2


def test_a_hidden_touch_is_where_the_paths_either_side_meet() -> None:
    def height(since: float, speed: float) -> float:
        return 475.0 + speed * since + 1500.0 * since**2 / 2  # falling at the pull of gravity in the picture

    times = [(step - 11) * FRAME for step in range(23)]
    path = _flight([(500.0, height(since, 500.0 if since <= 0 else -700.0)) for since in times])
    touch = path[11]
    seen = [sample for sample in path if abs(sample.time - touch.time) > 0.1]
    contact = contact_at(seen, touch.time)
    assert contact is not None
    assert contact.is_estimate
    assert (contact.x, contact.y) == (pytest.approx(touch.x, abs=25), pytest.approx(touch.y, abs=25))


def test_a_touch_in_plain_sight_is_where_it_was_seen_and_one_long_after_is_unknown() -> None:
    path = _down_and_up(0)
    assert contact_at(path, path[11].time) == Contact(path[11].x, path[11].y, False)
    assert contact_at(path, path[-1].time + 1) is None


def _soft_pass(kick: float) -> list[BallSample]:
    """A ball that keeps going the same way but is slowed at 1 second, with a little wobble."""
    times = [frame / 30 for frame in range(61)]
    return [BallSample(t, 1000 * t - kick * max(t - 1, 0) + 3 * (-1) ** round(t * 30), 300 + 750 * (t - 1) ** 2, True) for t in times]


def test_a_soft_pass_that_hardly_turns_the_ball_is_a_gentle_bend() -> None:
    seen = _soft_pass(kick=630)
    assert bend_times(seen, APART) == []
    assert gentle_bends(seen, APART, []) == [pytest.approx(1.0, abs=0.1)]


def test_wobble_alone_is_no_gentle_bend() -> None:
    assert gentle_bends(_soft_pass(kick=0), APART, []) == []


def test_a_gentle_bend_beside_a_time_already_taken_is_left_out() -> None:
    assert gentle_bends(_soft_pass(kick=630), APART, [1.1]) == []


def _serve(toss_seconds: float) -> list[BallSample]:
    """A ball tossed straight up from 2.0 seconds, hit as it comes down to where it left, then away to the side."""
    frames = round(toss_seconds * 30)
    toss = [BallSample(2 + n / 30, 500, 600 - 400 * (n / frames) * (1 - n / frames), True) for n in range(frames)]
    hit = 2 + toss_seconds
    return toss + [BallSample(hit + n / 30, 500 + 900 * n / 30, 600 - 300 * n / 30, True) for n in range(20)]


def test_a_serve_seen_from_the_toss_is_timed_at_the_hit() -> None:
    assert serve_time(_serve(toss_seconds=1.0)) == pytest.approx(3.0, abs=0.05)


def test_a_serve_first_seen_in_flight_is_timed_at_its_first_sighting() -> None:
    assert serve_time(_serve(toss_seconds=1.0)[30:]) == pytest.approx(3.0)


def _bounce(time: float) -> tuple[float, float]:
    """Falls onto the floor at (590, 612) after 0.6 seconds and comes back up slower."""
    since = time - 0.6
    speed = 1100.0 if since < 0 else -700.0
    return 590 + 150 * since, 612 + speed * since + 1500.0 * since**2 / 2


def _seen_but_for(place: Callable[[float], tuple[float, float]], lost: float, found: float) -> list[BallSample]:
    return [sample for sample in _flight([place(index * FRAME) for index in range(36)]) if not lost < sample.time < found]


def test_a_bounce_behind_a_player_goes_down_to_the_floor_and_back_up() -> None:
    # Bug: Label rallies joined the two sides with a level line, where no ball can fly.
    [stretch] = hidden_stretches(_seen_but_for(_bounce, 0.45, 0.75))
    assert max(sample.y for sample in stretch) == pytest.approx(612, abs=10)
    for sample in stretch:
        assert (sample.x, sample.y) == pytest.approx(_bounce(sample.time), abs=15)


def test_a_flight_behind_a_player_follows_its_arc() -> None:
    def arc(time: float) -> tuple[float, float]:
        return 100 + 240 * time, 300 + 1500.0 * (time - 0.6) ** 2 / 2

    [stretch] = hidden_stretches(_seen_but_for(arc, 0.45, 0.75))
    for sample in stretch:
        assert (sample.x, sample.y) == pytest.approx(arc(sample.time), abs=2)


@pytest.mark.parametrize(("lost", "found", "shift"), [
    (0.45, 0.75, 200.0),  # comes out where no single bounce could have sent it
    (0.35, 0.85, 0.0),  # hidden for too long
    (0.45, 1.12, 0.0),  # seen too little afterwards
])
def test_a_hidden_stretch_that_can_not_be_told_is_left_open(lost: float, found: float, shift: float) -> None:
    def place(time: float) -> tuple[float, float]:
        x, y = _bounce(time)
        return x + (shift if time > 0.6 else 0), y

    assert hidden_stretches(_seen_but_for(place, lost, found)) == []
