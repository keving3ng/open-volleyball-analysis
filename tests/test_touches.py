import pytest

from vball_footage.ball import BallSample
from vball_footage.touches import (
    TouchLabels,
    likely_touchers,
    propose_touches,
    touches_from,
)


@pytest.mark.parametrize(("payload", "valid"), [
    ({"touches": [{"t": 3.5, "player": "p1"}, {"t": 1.0, "player": None}], "checked": [{"start": 0, "end": 9}]}, True),
    ({"touches": []}, True),
    ({"touches": [{"t": -1, "player": "p1"}]}, False),
    ({"touches": [{"t": 1, "player": ""}]}, False),
    ({"touches": [{"t": 1, "player": "p1"}], "checked": [{"start": 0}]}, False),
    ({"touches": {"t": 1}}, False),
])
def test_touch_labels_are_read_or_rejected(payload: object, valid: bool) -> None:
    labels = touches_from(payload)
    assert (labels is not None) == valid
    if labels is not None and labels.touches:
        assert [touch.t for touch in labels.touches] == [1.0, 3.5]


def _path(points: list[tuple[float, float, float]]) -> list[BallSample]:
    return [BallSample(time, x, y, True) for time, x, y in points]


def test_a_sharp_bend_is_a_touch_and_the_top_of_an_arc_is_not() -> None:
    # The ball falls fast, is hit back up (a touch at t=1.2), then slows to the top of its arc and falls gently.
    serve = [(0.0, 50, 50)]
    falling = [(1.0, 100, 100), (1.1, 100, 200), (1.2, 100, 300)]
    rising = [(1.3, 110, 200), (1.4, 120, 120), (1.5, 130, 60), (1.6, 140, 30)]
    arc_top = [(1.7, 150, 20), (1.8, 160, 30), (1.9, 170, 60)]
    times = propose_touches(_path(serve + falling + rising + arc_top), 0.0, 5.0)
    assert times == [0.0, 1.2]  # the serve (first sighting) and the hit


def test_the_likeliest_toucher_has_their_upper_body_nearest_the_ball() -> None:
    near_feet = {"id": 1, "samples": [{"t": 2.0, "box": [0, 100, 50, 200]}]}  # ball at their feet
    hands = {"id": 2, "samples": [{"t": 2.0, "box": [200, 100, 250, 200]}]}  # ball at their hands
    ball = (225.0, 110.0)
    assert likely_touchers([("p1", near_feet), ("p2", hands)], ball, 2.0) == ["p2", "p1"]


def test_an_empty_file_has_no_labels() -> None:
    assert touches_from({"touches": []}) == TouchLabels([], [])
