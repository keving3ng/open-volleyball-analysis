import pytest

from vball_footage.editor import _valid_payload


@pytest.mark.parametrize(
    ("payload", "valid"),
    [
        pytest.param({"duration": 10.0, "spans": [{"start": 0, "end": 1}]}, True, id="valid"),
        pytest.param({"duration": 10.0, "spans": []}, True, id="no spans"),
        pytest.param({"duration": "10", "spans": []}, False, id="duration not a number"),
        pytest.param({"duration": True, "spans": []}, False, id="bool is not a number"),
        pytest.param({"duration": 10.0, "spans": "x"}, False, id="spans not a list"),
        pytest.param({"duration": 10.0, "spans": [{"start": 0}]}, False, id="span missing end"),
        pytest.param(["not", "a", "dict"], False, id="not an object"),
    ],
)
def test_valid_payload(payload: object, valid: bool) -> None:
    assert _valid_payload(payload) is valid
