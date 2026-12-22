from pathlib import Path

from vball_footage.ball import BallSample
from vball_footage.roster import Roster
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
