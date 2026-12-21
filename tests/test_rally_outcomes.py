import pytest

from vball_footage.ball import BallSample
from vball_footage.rally_outcomes import (
    RallyOutcome,
    first_sightings,
    guess_winners,
    label_for,
    outcomes_from,
    serve_groups,
)


@pytest.mark.parametrize(("payload", "valid"), [
    ({"rallies": [{"start": 1, "end": 5.5, "winner": "near", "how": "kill"}]}, True),
    ({"rallies": []}, True),
    ({"rallies": [{"start": 1, "end": 5, "winner": "left", "how": "kill"}]}, False),
    ({"rallies": [{"start": 1, "end": 5, "winner": "none", "how": "replayed"}]}, True),
    ({"rallies": [{"start": 1, "end": 5, "winner": "none", "how": "kill"}]}, False),
    ({"rallies": [{"start": 1, "end": 5, "winner": "near", "how": "replayed"}]}, False),
    ({"rallies": [{"start": 1, "end": 5, "winner": "far", "how": "smash"}]}, False),
    ({"rallies": [{"start": "1", "end": 5, "winner": "far", "how": "ace"}]}, False),
    ({"rallies": {"start": 1}}, False),
])
def test_outcomes_are_read_or_rejected(payload: object, valid: bool) -> None:
    assert (outcomes_from(payload) is not None) == valid


def test_a_label_stays_with_its_clip_when_the_start_moves_a_little() -> None:
    outcomes = [RallyOutcome(10.0, 20.0, "near", "kill"), RallyOutcome(30.0, 40.0, "far", "ace")]
    assert label_for((10.8, 19.0), outcomes) == outcomes[0]
    assert label_for((25.0, 40.0), outcomes) is None


def test_the_serve_is_where_the_ball_is_first_seen_near_the_clip_start() -> None:
    ball = [BallSample(1.0, 0, 0, False), BallSample(1.5, 100, 200, True), BallSample(1.6, 102, 202, True),
            BallSample(9.0, 900, 50, True)]
    assert first_sightings([(1.0, 10.0), (20.0, 30.0)], ball) == [(101.0, 201.0), None]


def test_serves_from_the_two_ends_fall_into_two_groups_per_camera_position() -> None:
    near, far = (1500.0, 50.0), (500.0, 350.0)
    groups = serve_groups([near, far, None, near, far, near], [0, 0, 0, 1, 1, 1])
    assert groups[0] != groups[1] and groups[2] is None
    assert groups[3] == groups[5] != groups[4]
    assert {groups[0], groups[1]}.isdisjoint({groups[3], groups[4]})


def test_the_winner_is_the_side_that_serves_next_read_from_the_nearest_label() -> None:
    # Ends 0 and 1 serve in turn: 0, 1, 1, 0. Rally 0 was labelled won by the near side, and rally 1 was served
    # from end 1, so end 1 is the near side's serve.
    groups = [0, 1, 1, 0]
    assert guess_winners(groups, {0: "near"}) == ["near", "near", "far", None]


def test_no_guess_before_any_label_or_across_a_camera_move() -> None:
    assert guess_winners([0, 1, 0], {}) == [None, None, None]
    assert guess_winners([0, 1, 2, 3], {0: "near"})[2] is None
