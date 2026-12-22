import numpy as np
import pytest

from vball_footage.court import CourtMap
from vball_footage.court_heat import MARGIN_CELLS, SIDE_CELLS, court_heat, net_place
from vball_footage.roster import Player, Roster

COURT = CourtMap(corners=[(0, 1000), (1000, 1000), (1000, 0), (0, 0)], net=[(0, 500), (1000, 500)], valid_from=0)


def _stood_at(x: float, y: float) -> dict[str, object]:
    samples = [{"t": step / 4, "box": [x - 20, y - 100, x + 20, y]} for step in range(20)]
    return {"id": 1, "group": None, "samples": samples}


def _busiest(track: dict[str, object]) -> tuple[int, int]:
    heat = court_heat([track], Roster([Player("p1", "Sam", tracks=[1])], []), [(0.0, 9.0)], [COURT])
    row, column = np.unravel_index(np.argmax(heat["players"]["p1"]), (SIDE_CELLS + 2 * MARGIN_CELLS,) * 2)
    return int(row) - MARGIN_CELLS, int(column) - MARGIN_CELLS


@pytest.mark.parametrize(("x", "y", "cell"), [
    (260, 990, (17, 4)),  # by the near end line, on the camera's left
    (740, 10, (17, 4)),  # the same spot for a team on the far side, which faces the camera
    (260, 510, (0, 4)),  # at the net
])
def test_a_place_shows_on_the_teams_own_half_whichever_end_they_play(x: float, y: float, cell: tuple[int, int]) -> None:
    assert _busiest(_stood_at(x, y)) == cell


def test_feet_out_of_the_picture_are_not_placed() -> None:
    heat = court_heat([_stood_at(500, 1080)], Roster([Player("p1", "Sam", tracks=[1])], []), [(0.0, 9.0)], [COURT])
    assert heat["players"] == {}


@pytest.mark.parametrize(("near_reaches", "far_starts", "net"), [
    (0.40, 0.46, 0.43),  # a near end line guessed too close squeezes everyone toward it
    (0.55, 0.30, 0.5),  # the teams overlap, so there is nothing to go by
])
def test_the_net_is_where_the_two_teams_divide(near_reaches: float, far_starts: float, net: float) -> None:
    near = np.linspace(0.0, near_reaches, 2000)
    far = np.linspace(far_starts, 1.0 if far_starts > near_reaches else 0.6, 2000)
    assert net_place(near, far) == pytest.approx(net, abs=0.025)
