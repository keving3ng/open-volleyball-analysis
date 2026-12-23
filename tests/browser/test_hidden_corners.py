"""Placing near corners that are off the picture, by the near 3 m line that is in it."""

import json

import cv2
import numpy as np
import pytest
from conftest import Match
from playwright.sync_api import Page, expect

from vball_footage.court import CourtMap, write_court_maps

CORNERS = ((-400.0, 1500.0), (2400.0, 1450.0), (1300.0, 560.0), (600.0, 550.0))
NET = ((400.0, 300.0), (1500.0, 300.0))
LEFT_END, RIGHT_END = 0, 1  # handles are in the order of the corners


def _on_picture(corners: tuple[tuple[float, float], ...], across: float, along: float) -> tuple[float, float]:
    square = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], np.float32)
    matrix = cv2.getPerspectiveTransform(square, np.array(corners, np.float32))
    x, y = cv2.perspectiveTransform(np.array([[[across, along]]], np.float32), matrix)[0, 0]
    return float(x), float(y)


def _open(page: Page, match: Match, corners: tuple[tuple[float, float], ...]) -> None:
    write_court_maps([CourtMap(corners, NET)], match.review / "court.json")
    page.goto(f"{match.rallies_page}&step=court&t=20")
    expect(page.locator("#courtNote")).to_contain_text("Court saved")
    page.wait_for_function("cameraFound !== null")
    page.uncheck("#courtSnap")
    page.wait_for_timeout(300)  # the bar settles its height, and the picture with it


def _drag(page: Page, handle: int, to: tuple[float, float]) -> None:
    picture = page.locator("#courtStill").bounding_box()
    scale = picture["width"] / 1920
    box = page.locator("#courtLayer circle").nth(handle).bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(picture["x"] + to[0] * scale, picture["y"] + to[1] * scale, steps=6)
    page.mouse.up()
    page.wait_for_function("courtSaved")


def _saved_corners(match: Match) -> list[list[float]]:
    return json.loads((match.review / "court.json").read_text())["maps"][0]["corners"]


def test_lining_up_the_3_m_line_places_the_hidden_corners(page: Page, match: Match) -> None:
    started = ((-700.0, 1300.0), (2700.0, 1300.0), CORNERS[2], CORNERS[3])
    _open(page, match, started)
    expect(page.locator("#courtNote")).to_contain_text("near 3 m line")
    _drag(page, LEFT_END, _on_picture(CORNERS, 0, 1 / 3))
    _drag(page, RIGHT_END, _on_picture(CORNERS, 1, 1 / 3))
    saved = _saved_corners(match)
    # A pixel on the screen is a few in the picture, and more at a corner further out than the line.
    assert np.allclose(saved[:2], CORNERS[:2], atol=40)
    assert np.allclose(saved[2:], CORNERS[2:], atol=0.2)


def test_the_picture_is_not_shrunk_to_fit_hidden_corners(page: Page, match: Match) -> None:
    _open(page, match, CORNERS)
    handles = page.locator("#courtLayer circle")
    picture = page.locator("#courtStill").bounding_box()
    for handle in handles.all():
        box = handle.bounding_box()
        middle = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        assert picture["x"] <= middle[0] <= picture["x"] + picture["width"]
        assert picture["y"] <= middle[1] <= picture["y"] + picture["height"]


def test_a_line_no_court_could_have_is_refused(page: Page, match: Match) -> None:
    _open(page, match, CORNERS)
    _drag(page, LEFT_END, (10.0, 1070.0))
    corners = np.array(_saved_corners(match))
    assert np.all(np.abs(corners) <= [1920 * 6, 1080 * 6])
    assert corners[0][1] > corners[3][1]  # still nearer than the far corner


@pytest.mark.parametrize("corner", [0, 1])
def test_a_near_corner_in_the_picture_is_dragged_itself(page: Page, match: Match, corner: int) -> None:
    visible = ((300.0, 1000.0), (1700.0, 1000.0), CORNERS[2], CORNERS[3])
    _open(page, match, visible)
    expect(page.locator("#courtNote")).not_to_contain_text("near 3 m line")
    _drag(page, corner, (visible[corner][0] + 50, 950.0))
    assert np.allclose(_saved_corners(match)[corner], [visible[corner][0] + 50, 950.0], atol=4)


def test_a_redraw_between_pressing_and_moving_keeps_hold_of_the_corner(page: Page, match: Match) -> None:
    # Bug: when the painted lines arrived just then, the corner stayed put and the drag was saved as no change.
    visible = ((300.0, 1000.0), (1700.0, 1000.0), CORNERS[2], CORNERS[3])
    _open(page, match, visible)
    box = page.locator("#courtLayer circle").first.bounding_box()
    page.mouse.move(box["x"] + 9, box["y"] + 9)
    page.mouse.down()
    page.evaluate("drawCourt()")
    page.mouse.move(box["x"] + 49, box["y"] - 21, steps=3)
    page.mouse.up()
    page.wait_for_function("courtSaved")
    assert _saved_corners(match)[0][0] > visible[0][0] + 20
