import json

import pytest
from conftest import Match
from playwright.sync_api import Page, expect


@pytest.fixture
def court(page: Page, match: Match) -> Page:
    with page.expect_response("**/api/court/lines**"):
        page.goto(f"{match.rallies_page}&step=court&t=20")
    expect(page.locator("#courtNote")).to_contain_text("Court saved")
    page.wait_for_function("cameraFound !== null")
    page.wait_for_timeout(300)  # the bar settles its height, and the picture with it
    return page


def _maps(match: Match) -> list[dict[str, object]]:
    return json.loads((match.review / "court.json").read_text())["maps"]


def _wait_until_saved(page: Page) -> None:
    # What the page says, not the request: Chrome doesn't always report the end of one that may outlive its page.
    page.wait_for_function("courtSaved")
    expect(page.locator("#courtNote")).to_contain_text("Court saved")


def _drag_first_corner(page: Page) -> None:
    place = page.locator("#courtLayer circle.handle").first.bounding_box()
    page.mouse.move(place["x"] + place["width"] / 2, place["y"] + place["height"] / 2)
    page.wait_for_function("document.querySelector('#courtLayer circle.handle').matches(':hover')")
    page.mouse.down()
    page.mouse.move(place["x"] + 40, place["y"] + 30, steps=4)
    expect(page.locator("#courtNote")).not_to_contain_text("Court saved")
    page.mouse.up()
    _wait_until_saved(page)


def _undo(page: Page, key: str) -> None:
    page.keyboard.press(key)
    _wait_until_saved(page)


@pytest.mark.parametrize("key", ["z", "ControlOrMeta+z"])
def test_each_drag_is_undone_in_turn(court: Page, match: Match, key: str) -> None:
    saved = [_maps(match)[0]["corners"]]
    for _ in range(2):
        _drag_first_corner(court)
        saved.append(_maps(match)[0]["corners"])
    assert saved[0] != saved[1] != saved[2]
    _undo(court, key)
    assert _maps(match)[0]["corners"] == saved[1]
    _undo(court, key)
    assert _maps(match)[0]["corners"] == saved[0]
    expect(court.locator("#undoCourt")).to_be_disabled()


def test_a_second_fit_and_a_size_are_undone(court: Page, match: Match) -> None:
    before = _maps(match)
    court.click(".courtMore summary")
    court.fill("#courtLength", "17")
    court.press("#courtLength", "Tab")
    _wait_until_saved(court)
    court.click("#cameraMoved")
    for point in ([450, 330], [1470, 330]):
        court.mouse.click(*court.evaluate("([x, y]) => { const at = new DOMPoint(x, y).matrixTransform(courtLayer.getScreenCTM()); return [at.x, at.y]; }", point))
    court.click("#courtEnough")
    expect(court.locator("#courtNote")).to_contain_text("This fit is for")
    _wait_until_saved(court)
    assert len(_maps(match)) == len(before) + 1
    for _ in range(2):
        court.click("#undoCourt")
        _wait_until_saved(court)
    expect(court.locator("#courtLength")).to_have_value("")
    assert [fit["corners"] for fit in _maps(match)] == [fit["corners"] for fit in before]
    assert _maps(match)[0]["valid_to"] is None
    assert _maps(match)[0]["length_m"] is None
