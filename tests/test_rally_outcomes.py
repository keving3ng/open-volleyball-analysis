import pytest

from vball_footage.rally_outcomes import (
    RallyOutcome,
    label_for,
    outcomes_from,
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
