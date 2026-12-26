import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from test_ball_depth import CENTRE, COURT, HITS, _camera, _rally

from vball_footage.ball_depth import BallDepth
from vball_footage.camera_file import SolvedCamera
from vball_footage.missed_touches import (
    DISMISSED_FILE_NAME,
    NUMBERS_SETTING,
    MissedTouch,
    dismiss,
    dismissal_from,
    is_dismissed,
    missed_touches,
    read_dismissed,
)

LENS = np.array([[1400, 0, 960], [0, 1400, 540], [0, 0, 1.0]])
SOLVED = SolvedCamera(1400.0, (0.0, 0.0), tuple(cv2.Rodrigues(np.linalg.solve(LENS, _camera()[:, :3]))[0].ravel()), tuple(CENTRE))
ALL_BUT_THE_THIRD = [*HITS[:2], *HITS[3:6]]


def _depth(solved: SolvedCamera | None) -> BallDepth:
    return BallDepth(_rally(), [COURT], HITS[:-1], {}, solved)


@pytest.fixture(autouse=True)
def numbers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "numbers.json").write_text('{"most_turn": 5, "part_share": 0.4, "drag_squared": 0.05}')
    monkeypatch.setenv(NUMBERS_SETTING, str(tmp_path / "numbers.json"))


@pytest.mark.parametrize("named", [None, "absent.json"])
def test_without_the_numbers_there_are_no_hints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, named: str | None) -> None:
    monkeypatch.delenv(NUMBERS_SETTING)
    if named:
        monkeypatch.setenv(NUMBERS_SETTING, str(tmp_path / named))
    assert missed_touches(_depth(SOLVED), ALL_BUT_THE_THIRD) == []


@pytest.mark.parametrize("solved", [SOLVED, None])
def test_a_gap_where_the_ball_was_hit_is_hinted_at_halfway_and_a_plain_fall_is_not(solved: SolvedCamera | None) -> None:
    hint = MissedTouch(round((HITS[1] + HITS[3]) / 2, 3), HITS[1], HITS[3])
    assert missed_touches(_depth(solved), ALL_BUT_THE_THIRD) == [hint]
    assert missed_touches(_depth(solved), HITS[:6]) == []


def test_a_video_without_a_fitted_court_gets_no_hints() -> None:
    assert missed_touches(BallDepth(_rally(), [], HITS[:-1], {}), ALL_BUT_THE_THIRD) == []


def test_a_gap_with_too_few_sightings_is_not_judged() -> None:
    seen = [sample for sample in _rally() if not HITS[1] + 0.25 < sample.time < HITS[3] - 0.05]
    assert missed_touches(BallDepth(seen, [COURT], HITS[:-1], {}, SOLVED), ALL_BUT_THE_THIRD) == []


def test_a_dismissed_hint_is_remembered_until_that_is_taken_back(tmp_path: Path) -> None:
    dismiss(tmp_path, 41.27, True)
    dismiss(tmp_path, 12.5, True)
    assert read_dismissed(tmp_path) == [12.5, 41.27]
    assert is_dismissed(41.3, read_dismissed(tmp_path))
    assert not is_dismissed(41.5, read_dismissed(tmp_path))
    dismiss(tmp_path, 41.27, False)
    assert read_dismissed(tmp_path) == [12.5]


@pytest.mark.parametrize(("payload", "answer"), [
    ({"t": 12, "dismissed": True}, (12.0, True)),
    ({"t": 12.5, "dismissed": False}, (12.5, False)),
    ({"t": "12", "dismissed": True}, None),
    ({"t": True, "dismissed": True}, None),
    ({"t": -1.0, "dismissed": True}, None),
    ({"t": float("nan"), "dismissed": True}, None),
    ({"t": 12.0, "dismissed": "yes"}, None),
    ({"t": 12.0}, None),
    ([12.0, True], None),
])
def test_only_a_time_and_a_yes_or_no_is_a_dismissal(payload: object, answer: tuple[float, bool] | None) -> None:
    assert dismissal_from(payload) == answer


@pytest.mark.parametrize("content", ["[]", '{"dismissed": ["soon"]}', '{"dismissed": 4}'])
def test_a_malformed_file_is_an_error_not_silently_empty(tmp_path: Path, content: str) -> None:
    (tmp_path / DISMISSED_FILE_NAME).write_text(content)
    with pytest.raises(ValueError, match="not a list of times"):
        read_dismissed(tmp_path)


def test_the_file_is_what_the_docstring_says(tmp_path: Path) -> None:
    dismiss(tmp_path, 41.27, True)
    assert json.loads((tmp_path / DISMISSED_FILE_NAME).read_text()) == {"dismissed": [41.27]}
