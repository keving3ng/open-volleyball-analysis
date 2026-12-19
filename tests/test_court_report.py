import json
from pathlib import Path

import pytest

from vball_footage.court import CourtMap, to_image
from vball_footage.court_report import compare_courts, foot_points

PERSON = CourtMap(corners=((200.0, 1300.0), (1700.0, 1300.0), (1400.0, 500.0), (500.0, 500.0)),
                  net=((560.0, 380.0), (1360.0, 380.0)), source="person")


def _shifted(dy: float) -> CourtMap:
    near_left, near_right, far_right, far_left = ((x, y + dy) for x, y in PERSON.corners)
    return CourtMap((near_left, near_right, far_right, far_left), PERSON.net)


def test_identical_courts_score_perfectly() -> None:
    score = compare_courts(PERSON, [PERSON], [(1.0, (950.0, 1000.0)), (2.0, (950.0, 600.0))])
    assert score.mean_corner_error_px == 0.0
    assert (score.feet, score.same_side) == (2, 2)


def test_a_guess_too_low_puts_a_foot_near_the_net_on_the_wrong_side() -> None:
    net_x, net_y = to_image(PERSON, (0.5, 0.5))
    near_net = (net_x, net_y + 50.0)  # just on the near side of the person's net line; the guess is 150 px lower
    score = compare_courts(_shifted(150.0), [PERSON], [(1.0, near_net)])
    assert score.mean_corner_error_px == pytest.approx(150.0)
    assert (score.feet, score.same_side) == (1, 0)


def test_feet_outside_every_fitted_map_are_not_counted() -> None:
    later = CourtMap(PERSON.corners, PERSON.net, valid_from=100.0)
    assert compare_courts(PERSON, [later], [(5.0, (950.0, 1000.0))]).feet == 0


def test_foot_points_are_the_bottom_centre_of_each_box(tmp_path: Path) -> None:
    path = tmp_path / "tracks.json"
    path.write_text(json.dumps({"tracks": [{"id": 1, "group": 0, "samples": [{"t": 3.0, "box": [100, 200, 140, 400]}]}]}))
    assert foot_points(path) == [(3.0, (120.0, 400))]
