from pathlib import Path

import pytest
from test_ball_depth import COURT, HITS, NEAR, _person, _rally

from vball_footage.ball import BallSample
from vball_footage.net_side import NET_SIDE_SETTING
from vball_footage.roster import Player, Roster
from vball_footage.touch_guesses import TouchGuesser, touches_state
from vball_footage.touches import (
    TouchLabels,
    UnfinishedClip,
    read_touches,
    write_touches,
)

CLIPS = [(10.0, 20.0), (30.0, 40.0)]
BALL = [BallSample(12.0, 100, 100, True), BallSample(32.0, 100, 100, True)]  # each clip's serve is proposed


def test_a_proposal_taken_out_or_moved_does_not_come_back(tmp_path: Path) -> None:
    path = tmp_path / "touches.json"
    write_touches(TouchLabels([], [], [UnfinishedClip(10.0, 20.0, [14.5])]), path)
    begun, untouched = touches_state(CLIPS, TouchGuesser(CLIPS, BALL, [], Roster([], []), None), Roster([], []), read_touches(path), [])["rallies"]
    assert [touch["t"] for touch in begun["left"]] == [14.5]
    assert untouched["left"] is None
    assert [touch["t"] for touch in untouched["proposed"]] == [32.0]


@pytest.mark.parametrize(("is_set", "expected"), [(True, ["ours", "theirs"]), (False, [None, None])])
def test_each_guess_carries_the_side_the_ball_puts_it_on(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, is_set: bool,
                                                        expected: list[str | None]) -> None:
    numbers = tmp_path / "net_side.json"
    numbers.write_text('{"margin_metres": 2.0}')
    monkeypatch.delenv(NET_SIDE_SETTING, raising=False)
    if is_set:
        monkeypatch.setenv(NET_SIDE_SETTING, str(numbers))
    span = (HITS[0], HITS[-1])
    samples = [{"t": tenth / 10, "box": _person(NEAR)} for tenth in range(round(HITS[-1] * 10) + 10)]
    roster = Roster([Player("p1", "Ana Lima", tracks=[1])], [])
    guesser = TouchGuesser([span], _rally(), [{"id": 1, "group": 0, "samples": samples}], roster, [COURT])
    assert [guesser.at(HITS[2])["ball_says"], guesser.at(HITS[3])["ball_says"]] == expected
