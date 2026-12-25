import json
from pathlib import Path

import pytest

from vball_footage.net_side import NET_SIDE_SETTING, read_margin, side_by_ball


@pytest.mark.parametrize(("past_net", "our_side", "margin", "expected"), [
    (3.0, "near", 1.0, "theirs"),
    (-3.0, "near", 1.0, "ours"),
    (3.0, "far", 1.0, "ours"),
    (-3.0, "far", 1.0, "theirs"),
    (0.5, "near", 1.0, None),
    (None, "near", 1.0, None),
    (3.0, None, 1.0, None),
    (3.0, "near", None, None),
])
def test_only_a_touch_well_to_one_side_is_called(past_net: float | None, our_side: str | None, margin: float | None,
                                                 expected: str | None) -> None:
    assert side_by_ball(past_net, our_side, margin) == expected


def test_the_distance_comes_from_a_private_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(NET_SIDE_SETTING, raising=False)
    assert read_margin() is None
    saved = tmp_path / "net_side.json"
    saved.write_text(json.dumps({"margin_metres": 1.25}))
    monkeypatch.setenv(NET_SIDE_SETTING, str(saved))
    assert read_margin() == 1.25
    saved.write_text("{}")
    with pytest.raises(ValueError, match="doesn't hold"):
        read_margin()
