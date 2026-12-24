import json
from pathlib import Path

import pytest

from vball_footage.ball import BallSample
from vball_footage.court import CourtMap
from vball_footage.rally_over import (
    OVER_SETTING,
    OverNumbers,
    Sign,
    chances_over,
    read_over_numbers,
)

NUMBERS = OverNumbers(base=0.0, lowest=Sign(2.0, 1.0), speed_after=Sign(-0.5, 2.0), rise_after=Sign(-0.5, 1.0), seconds_left=Sign(-0.5, 4.0))
COURT = CourtMap(corners=((0, 900), (1900, 900), (1500, 500), (400, 500)), net=((400, 300), (1500, 300)), posts=((400, 500), (1500, 500)))
FRAME_SECONDS = 0.05
SECOND_TOUCH = 1.0


def _ball(height_before: float, speed_after: float) -> list[BallSample]:
    """Level until the second touch, then up at this many pixels a second."""
    times = [step * FRAME_SECONDS for step in range(41)]
    return [BallSample(time, 900.0, height_before - max(0.0, time - SECOND_TOUCH) * speed_after, True) for time in times]


def test_a_ball_lying_low_near_the_end_is_likelier_dead_than_one_hit_hard() -> None:
    on_the_floor = chances_over(_ball(700, 10), [0.0, SECOND_TOUCH], 2.0, [COURT], NUMBERS)
    in_play = chances_over(_ball(250, 900), [0.0, SECOND_TOUCH], 9.0, [COURT], NUMBERS)
    assert list(on_the_floor) == list(in_play) == [SECOND_TOUCH]  # the serve is never judged
    assert on_the_floor[SECOND_TOUCH] > 0.8
    assert in_play[SECOND_TOUCH] < 0.2


@pytest.mark.parametrize(
    ("ball", "maps", "numbers"),
    [
        pytest.param(_ball(700, 10), [], NUMBERS, id="no court"),
        pytest.param(_ball(700, 10), [COURT], None, id="no numbers"),
    ],
)
def test_nothing_is_said_when_it_cannot_be_told(ball: list[BallSample], maps: list[CourtMap], numbers: OverNumbers | None) -> None:
    assert chances_over(ball, [0.0, SECOND_TOUCH], 2.0, maps, numbers) == {}


def test_a_ball_not_seen_leaves_only_the_time_left_to_go_by() -> None:
    (chance,) = chances_over([], [0.0, SECOND_TOUCH], SECOND_TOUCH + 4.0, [COURT], NUMBERS).values()
    assert chance == pytest.approx(0.5)


def test_a_file_without_all_the_numbers_is_an_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "over.json"
    path.write_text(json.dumps({"base": 1.0}))
    monkeypatch.setenv(OVER_SETTING, str(path))
    with pytest.raises(ValueError, match="rally is over"):
        read_over_numbers()
