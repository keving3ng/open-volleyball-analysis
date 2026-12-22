import pytest

from vball_footage.ball import BallSample
from vball_footage.touches import (
    CHANCE_WITH_NO_FLIGHT,
    TouchLabels,
    beside_someone,
    boxes_by_tenth,
    chance_of_nearest,
    nearest_first,
    propose_touches,
    toucher_distances,
    touches_from,
)


@pytest.mark.parametrize(("payload", "valid"), [
    ({"touches": [{"t": 3.5, "player": "p1"}, {"t": 1.0, "player": None}], "checked": [{"start": 0, "end": 9}]}, True),
    ({"touches": []}, True),
    ({"touches": [{"t": -1, "player": "p1"}]}, False),
    ({"touches": [{"t": 1, "player": ""}]}, False),
    ({"touches": [{"t": 1, "player": "p1"}], "checked": [{"start": 0}]}, False),
    ({"touches": {"t": 1}}, False),
    ({"touches": [], "unfinished": [{"start": 0, "end": 9, "left": [2.5]}]}, True),
    ({"touches": [], "unfinished": [{"start": 0, "end": 9, "left": ["2.5"]}]}, False),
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
    sightings = {"feet": [(2.0, [0, 100, 50, 200])], "hands": [(2.0, [200, 100, 250, 200])]}
    ball = (225.0, 110.0)
    assert nearest_first(toucher_distances(sightings, ball, 2.0)) == ["hands", "feet"]


@pytest.mark.parametrize(("seen_at", "offered"), [
    ((1.2, 2.8), True),  # lost for a jump: halfway between, right at the ball
    ((0.0, 5.0), False),  # gone too long to say
    ((2.4,), True),  # about to be found
])
def test_a_player_lost_for_a_moment_can_still_be_the_toucher(seen_at: tuple[float, ...], offered: bool) -> None:
    sightings = {"p1": [(time, [100 * time, 100, 100 * time + 50, 200]) for time in seen_at]}
    assert nearest_first(toucher_distances(sightings, (225.0, 110.0), 2.0)) == (["p1"] if offered else [])


def test_an_empty_file_has_no_labels() -> None:
    assert touches_from({"touches": []}) == TouchLabels([], [])


def test_a_bend_with_nobody_near_the_ball_is_not_a_touch() -> None:
    ball = [BallSample(time, 1000.0, 400.0, True) for time in (1.0, 5.0, 9.0)]
    beside, far = [1010.0, 300.0, 1110.0, 700.0], [1700.0, 300.0, 1800.0, 700.0]
    tracks = [{"id": 1, "samples": [{"t": 1.0, "box": far}, {"t": 5.1, "box": beside}, {"t": 9.0, "box": far}]}]
    assert beside_someone([1.0, 5.0, 9.0], ball, boxes_by_tenth(tracks)) == [1.0, 5.0]  # the serve always stays
    assert beside_someone([1.0, 5.0, 9.0], ball, {}) == [1.0, 5.0, 9.0]  # people not looked for yet


@pytest.mark.parametrize(("someone_unnamed_at_the_ball", "expected"), [
    ([[220.0, 100.0, 250.0, 200.0]], ["lost", "elsewhere"]),
    ([], ["elsewhere"]),
])
def test_someone_unnamed_at_the_ball_may_be_the_player_seen_nowhere_else(
        someone_unnamed_at_the_ball: list[list[float]], expected: list[str]) -> None:
    # Bug: a player lost by the tracking as they reached the ball was never offered.
    sightings = {"elsewhere": [(9.0, [600.0, 100.0, 650.0, 200.0])], "lost": [(6.0, [180.0, 100.0, 230.0, 200.0])]}
    assert nearest_first(toucher_distances(sightings, (225.0, 110.0), 9.0, someone_unnamed_at_the_ball)) == expected


@pytest.mark.parametrize(("ball_height", "kept"), [
    (150.0, True),  # at the waist
    (190.0, False),  # a bounce by their feet
])
def test_a_bounce_by_someones_feet_is_not_proposed(ball_height: float, kept: bool) -> None:
    tracks = [{"samples": [{"t": 5.0, "box": [100.0, 100.0, 150.0, 200.0]}]}]
    ball = _path([(1.0, 900.0, 100.0), (5.0, 160.0, ball_height)])
    assert (5.0 in beside_someone([1.0, 5.0], ball, boxes_by_tenth(tracks))) == kept


def test_a_clearer_lead_gives_the_nearest_player_a_better_chance() -> None:
    level, ahead, far_ahead, alone = (chance_of_nearest(distances) for distances in ([0.2, 0.1], [0.3, 0.1], [0.9, 0.1], [0.1]))
    assert level < ahead < far_ahead == alone
    assert chance_of_nearest([]) is None
    assert chance_of_nearest([0.9, 0.1], CHANCE_WITH_NO_FLIGHT) < level
