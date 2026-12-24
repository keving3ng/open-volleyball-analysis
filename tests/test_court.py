import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from vball_footage.court import (
    CourtMap,
    court_map_from,
    court_maps_from,
    court_payload,
    court_state,
    find_net_top,
    guess_court,
    is_inside,
    map_at,
    read_court_maps,
    side_of_net,
    to_court,
    to_image,
    write_court_maps,
)

# A court seen from behind the near end line: wide at the bottom (below the frame), narrow at the far end.
COURT = CourtMap(corners=((200.0, 1300.0), (1700.0, 1300.0), (1400.0, 500.0), (500.0, 500.0)),
                 net=((560.0, 380.0), (1360.0, 380.0)))
VALID = {"corners": [[200, 1300], [1700, 1300], [1400, 500], [500, 500]], "net": [[560, 380], [1360, 380]]}


@pytest.mark.parametrize(
    ("corner", "expected"),
    [((200.0, 1300.0), (0.0, 0.0)), ((1700.0, 1300.0), (1.0, 0.0)),
     ((1400.0, 500.0), (1.0, 1.0)), ((500.0, 500.0), (0.0, 1.0))],
)
def test_corners_map_to_the_unit_square(corner: tuple[float, float], expected: tuple[float, float]) -> None:
    assert to_court(COURT, corner) == pytest.approx(expected, abs=1e-4)


def test_to_image_undoes_to_court_even_below_the_frame() -> None:
    point = (900.0, 1200.0)
    assert to_image(COURT, to_court(COURT, point)) == pytest.approx(point, abs=0.1)


def test_the_net_line_is_further_up_than_the_middle_of_the_sidelines() -> None:
    # Perspective: the court's middle sits above the midpoint of the image sidelines.
    left_middle = to_image(COURT, (0.0, 0.5))
    assert left_middle[1] < (1300.0 + 500.0) / 2


@pytest.mark.parametrize(
    ("point", "side", "inside"),
    [((0.5, 0.2), "near", True), ((0.5, 0.8), "far", True), ((1.2, 0.3), "near", False), ((0.5, -0.1), "near", False)],
)
def test_side_and_inside(point: tuple[float, float], side: str, inside: bool) -> None:
    assert side_of_net(point) == side
    assert is_inside(point) is inside


def test_map_at_uses_the_map_for_that_camera_position() -> None:
    first = CourtMap(COURT.corners, COURT.net, valid_from=0.0, valid_to=100.0)
    second = CourtMap(COURT.corners, COURT.net, valid_from=100.0)
    assert map_at([first, second], 50.0) is first
    assert map_at([first, second], 100.0) is second
    assert map_at([CourtMap(COURT.corners, COURT.net, valid_from=10.0)], 5.0) is None


@pytest.mark.parametrize(
    ("change", "valid"),
    [
        pytest.param({}, True, id="valid"),
        pytest.param({"length_m": 16.5, "width_m": 8.0, "net_height_m": 2.3}, True, id="any court size"),
        pytest.param({"corners": VALID["corners"][:3]}, False, id="three corners"),
        pytest.param({"corners": [[200, 1300], [1400, 500], [1700, 1300], [500, 500]]}, False, id="crossed corners"),
        pytest.param({"corners": [[True, 1300], [1700, 1300], [1400, 500], [500, 500]]}, False, id="bool coordinate"),
        pytest.param({"corners": [[200, 9000], [1700, 1300], [1400, 500], [500, 500]]}, False, id="far off the frame"),
        pytest.param({"net": [[560, 380]]}, False, id="one net point"),
        pytest.param({"length_m": -1}, False, id="negative size"),
        pytest.param({"source": "robot"}, False, id="unknown source"),
    ],
)
def test_court_map_from(change: dict, valid: bool) -> None:
    assert (court_map_from({**VALID, **change}) is not None) is valid


@pytest.mark.parametrize("payload", [{}, {"maps": []}, {"maps": "x"}, [], {"maps": [VALID, {"corners": []}]}])
def test_court_maps_from_rejects_bad_payloads(payload: object) -> None:
    assert court_maps_from(payload) is None


def test_write_then_read_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "court.json"
    write_court_maps([COURT], path)
    assert read_court_maps(path) == [COURT]


def _frame_with_net() -> np.ndarray:
    frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
    cv2.line(frame, (400, 360), (1500, 370), (255, 255, 255), 6)
    return frame


def test_find_net_top_finds_a_bright_level_line() -> None:
    net = find_net_top(_frame_with_net())
    assert net is not None
    (left_x, left_y), (right_x, _) = net
    assert left_x == pytest.approx(400, abs=10)
    assert right_x == pytest.approx(1500, abs=10)
    assert left_y == pytest.approx(360, abs=10)


def test_find_net_top_ignores_a_steep_line() -> None:
    frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
    cv2.line(frame, (400, 150), (1500, 600), (255, 255, 255), 6)
    assert find_net_top(frame) is None


@pytest.mark.parametrize("frame", [_frame_with_net(), np.zeros((540, 960, 3), dtype=np.uint8)], ids=["net", "blank half size"])
def test_guess_court_is_always_a_usable_map(frame: np.ndarray) -> None:
    guess = guess_court(frame)
    assert court_map_from(court_payload([guess], saved=False)["maps"][0]) == guess
    assert guess.posts is not None
    assert all(foot[1] > top[1] for foot, top in zip(guess.posts, guess.net, strict=True))  # feet below the tops


def test_court_state_prefers_the_saved_court_unless_a_fresh_guess_is_asked(tmp_path: Path) -> None:
    path = tmp_path / "court.json"
    write_court_maps([CourtMap(COURT.corners, COURT.net, source="person")], path)
    missing_video = tmp_path / "none.mp4"
    assert court_state(missing_video, path, 0.0, fresh_guess=False)["saved"] is True
    fresh = court_state(missing_video, path, 0.0, fresh_guess=True)
    assert fresh["saved"] is False
    assert json.loads(json.dumps(fresh))["maps"][0]["source"] == "guess"


@pytest.mark.parametrize(
    ("posts", "valid"),
    [
        pytest.param(None, True, id="no posts (older maps)"),
        pytest.param([[100, 700], [1800, 700]], True, id="two feet"),
        pytest.param([[100, 700]], False, id="one foot"),
        pytest.param([[100, 700], [99999, 700]], False, id="foot far off frame"),
    ],
)
def test_net_post_feet_are_optional_but_checked(posts: object, valid: bool) -> None:
    payload = court_payload([COURT], saved=True)["maps"][0] | {"posts": posts}
    assert (court_map_from(payload) is not None) is valid


def test_places_put_by_hand_are_kept_with_the_court(tmp_path: Path) -> None:
    entry = {"corners": [[0, 900], [1900, 900], [1200, 500], [700, 500]], "net": [[400, 300], [1500, 300]], "valid_from": 0.0}
    [court] = court_maps_from({"maps": [entry | {"placed": [["far left", [701.5, 499.0]]]}]})
    assert court.placed == (("far left", (701.5, 499.0)),)
    write_court_maps([court], tmp_path / "court.json")
    assert read_court_maps(tmp_path / "court.json") == [court]
    for unreadable in ([["nowhere", [1, 2]]], [["far left", [1]]], ["far left"], {"far left": [1, 2]}):
        assert court_maps_from({"maps": [entry | {"placed": unreadable}]}) is None
