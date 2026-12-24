import pytest
from conftest import Match
from playwright.sync_api import Page, expect

NET_TOP = "#courtLayer [data-place='top of the left net post'] .handle"

VISIBLE = """() => {
  const loupe = document.getElementById('courtLoupe');
  const box = loupe.getBoundingClientRect();
  const middle = [box.left + box.width / 2, box.top + box.height / 2];
  loupe.style.pointerEvents = 'auto';  // so that it can be found under a point
  const edges = [0, 45, 90, 135, 180, 225, 270, 315].map((degrees) => degrees * Math.PI / 180)
    .map((turn) => [middle[0] + (box.width / 2 - 3) * Math.cos(turn), middle[1] + (box.width / 2 - 3) * Math.sin(turn)]);
  const isClear = [middle, ...edges].every(([x, y]) => document.elementFromPoint(x, y) === loupe);
  loupe.style.pointerEvents = '';
  return isClear;
}"""


@pytest.fixture
def court(page: Page, match: Match) -> Page:
    page.goto(f"{match.rallies_page}&step=court&t=20")
    expect(page.locator("#courtNote")).to_contain_text("Court saved")
    page.wait_for_function("cameraFound !== null")
    page.wait_for_timeout(300)  # the bar settles its height, and the picture with it
    return page


@pytest.mark.parametrize("across", [0.02, 0.35, 0.65, 0.98])
@pytest.mark.parametrize("down", [0.02, 0.25, 0.4, 0.55, 0.98])
def test_the_magnifier_is_all_in_sight_and_off_the_point(court: Page, across: float, down: float) -> None:
    # Regression: for points about a third of the way down, it was put under the bar at the top.
    picture = court.locator("#courtStill").bounding_box()
    handle = court.locator(NET_TOP).bounding_box()
    court.mouse.move(handle["x"] + handle["width"] / 2, handle["y"] + handle["height"] / 2)
    court.mouse.down()
    x, y = picture["x"] + across * picture["width"], picture["y"] + down * picture["height"]
    court.mouse.move(x, y, steps=3)
    assert court.evaluate(VISIBLE)
    shown = court.locator("#courtLoupe").bounding_box()
    assert not (shown["x"] < x < shown["x"] + shown["width"] and shown["y"] < y < shown["y"] + shown["height"])
    court.mouse.up()
    court.keyboard.press("Escape")
    expect(court.locator("#courtLoupe")).to_be_hidden()


def test_a_painted_line_shows_only_while_the_court_is_dragged_near_it(court: Page) -> None:
    court.evaluate("floorLines = [{ start: [0, 980], end: [1920, 980] }, { start: [0, 300], end: [1920, 300] }]; drawCourt()")
    lines = court.locator("#courtLayer line[stroke='#ff4fd8']")
    assert lines.count() == 0
    corner = court.locator("#courtLayer circle").first.bounding_box()
    court.mouse.move(corner["x"] + corner["width"] / 2, corner["y"] + corner["height"] / 2)
    court.mouse.down()
    court.mouse.move(corner["x"] + 20, corner["y"], steps=3)
    expect(lines).to_have_count(2)  # the painted part and the rest of its line
    court.mouse.up()
    expect(lines).to_have_count(0)


def test_the_magnifier_is_only_shown_over_the_picture(court: Page) -> None:
    picture = court.locator("#courtStill").bounding_box()
    handle = court.locator(NET_TOP).bounding_box()
    court.mouse.move(handle["x"] + handle["width"] / 2, handle["y"] + handle["height"] / 2)
    court.mouse.down()
    middle = picture["x"] + picture["width"] / 2
    court.mouse.move(middle, picture["y"] + picture["height"] / 2, steps=3)
    expect(court.locator("#courtLoupe")).to_be_visible()
    court.mouse.move(middle, picture["y"] + picture["height"] + 12, steps=3)
    expect(court.locator("#courtLoupe")).to_be_hidden()
    court.mouse.up()


def test_lines_through_the_point_cross_the_whole_picture_while_it_is_held(court: Page) -> None:
    picture = court.locator("#courtStill").bounding_box()
    handle = court.locator(NET_TOP).bounding_box()
    court.mouse.move(handle["x"] + handle["width"] / 2, handle["y"] + handle["height"] / 2)
    court.mouse.down()
    x, y = picture["x"] + 0.4 * picture["width"], picture["y"] + 0.3 * picture["height"]
    court.mouse.move(x, y, steps=3)
    lines = court.locator("#courtCross .lines").bounding_box()
    for side in ("x", "y", "width", "height"):
        assert lines[side] == pytest.approx(picture[side], abs=5)  # the lines have a thickness
    court.mouse.up()
    court.keyboard.press("Escape")
    expect(court.locator("#courtCross")).to_be_hidden()


def test_a_line_joins_the_two_ends_of_the_net_while_the_second_is_placed(court: Page) -> None:
    court.evaluate("startPlacing()")
    picture = court.locator("#courtStill").bounding_box()
    left, right = ((picture["x"] + across * picture["width"], picture["y"] + down * picture["height"]) for across, down in [(0.3, 0.3), (0.7, 0.35)])
    court.mouse.move(*left)
    assert court.locator("#courtCross .net").get_attribute("d") == ""
    court.mouse.click(*left)
    court.mouse.move(*right, steps=3)
    net = court.locator("#courtCross .net").bounding_box()
    assert (net["x"], net["y"]) == pytest.approx(left, abs=2)
    assert (net["x"] + net["width"], net["y"] + net["height"]) == pytest.approx(right, abs=2)


def test_the_magnifier_opens_on_a_clicked_dot_and_stays_while_it_is_nudged(court: Page) -> None:
    loupe = court.locator("#courtLoupe")
    court.locator(NET_TOP).click()
    expect(loupe).to_be_visible()
    at_first = loupe.evaluate("(canvas) => canvas.toDataURL()")
    for _ in range(8):
        court.keyboard.press("d")
    court.mouse.move(5, 5)
    court.wait_for_function("courtSaved")
    court.wait_for_timeout(1700)  # it used to close after a second and a half
    expect(loupe).to_be_visible()
    assert loupe.evaluate("(canvas) => canvas.toDataURL()") != at_first
    court.mouse.click(*[side + 300 for side in (court.locator("#courtStill").bounding_box()[key] for key in ("x", "y"))])
    expect(loupe).to_be_hidden()


def test_closing_the_court_closes_the_magnifier(court: Page) -> None:
    court.locator(NET_TOP).click()
    court.evaluate("toggleCourt()")
    expect(court.locator("#courtLoupe")).to_be_hidden()
