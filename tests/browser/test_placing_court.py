"""Placing a court from the net above the sidelines, then pulling its lines onto the paint."""

import json
import math
from dataclasses import replace

import pytest
from conftest import VIDEO_ID, Match, boxes_of
from playwright.sync_api import Page, expect

from vball_footage.court import CourtMap, court_maps_from, write_court_maps

SAVED = CourtMap(((-400.0, 1500.0), (2400.0, 1450.0), (1300.0, 560.0), (600.0, 550.0)), ((400.0, 300.0), (1500.0, 300.0)),
                 source="person", posts=((400.0, 700.0), (1500.0, 700.0)))
NET = ("tape left", "tape right")
PAINTED = ("near 3 m left", "near 3 m right", "far 3 m left", "far 3 m right")  # asked in this order
# The numbers court_camera.js works out: focal length, turn, tilt, roll, where the camera stands, and the net.
BEHIND_THE_END_LINE = [math.log(1600), 0.12, -0.05, 0.01, 3.5, -3.0, math.log(1.8), 2.35, 0.8, 0.8, 0, 0]
ON_THE_END_LINE = [math.log(1300), -0.1, -0.1, 0.0, 5.0, 0.3, math.log(1.7), 2.35, 0.8, 0.8, 0, 0]


def _seen_by(page: Page, camera: list[float], *places: str) -> list[list[float]]:
    return page.evaluate("([camera, places]) => places.map((place) => CourtCamera.project(camera, CourtCamera.placeOf(place, camera, CourtCamera.COURT)))",
                         [camera, list(places)])


def _shown(page: Page, *places: str) -> list[list[float]]:
    return page.evaluate("(places) => places.map((place) => shownPlaces(courtMap)[place])", list(places))


def _on_screen(page: Page, point: list[float]) -> tuple[float, float]:
    picture = page.locator("#courtStill").bounding_box()
    scale = picture["width"] / 1920
    return picture["x"] + point[0] * scale, picture["y"] + point[1] * scale


def _click(page: Page, point: list[float]) -> None:
    page.mouse.click(*_on_screen(page, point))


def _drag(page: Page, start: list[float], end: list[float]) -> None:
    page.mouse.move(*_on_screen(page, start))
    page.mouse.down()
    page.mouse.move(*_on_screen(page, end), steps=6)
    page.mouse.up()
    page.wait_for_function("courtSaved")


def _saved(match: Match) -> dict[str, list[list[float]]]:
    return json.loads((match.review / "court.json").read_text())["maps"][0]


def _open(page: Page, match: Match) -> None:
    page.goto(f"{match.rallies_page}&step=court&t=20")
    page.wait_for_function("typeof cameraFound !== 'undefined' && cameraFound !== null && courtMap !== null")
    page.evaluate("document.getElementById('courtSnap').checked = false")
    page.wait_for_timeout(300)  # the bar settles its height, and the picture with it


@pytest.fixture
def new_court(page: Page, match: Match) -> Page:
    match.forget("court.json", "guide.json")
    _open(page, match)
    return page


@pytest.fixture
def saved_court(page: Page, match: Match) -> Page:
    write_court_maps([SAVED], match.review / "court.json")
    _open(page, match)
    return page


def _place(page: Page, camera: list[float], *spots: str) -> None:
    """The top of the net and these spots, in the order asked, and no more."""
    for point in _seen_by(page, camera, *NET, *spots):
        _click(page, point)
    if len(spots) < len(PAINTED):
        page.click("#courtEnough")
    page.wait_for_function("courtSaved")
    _settle(page)


def _settle(page: Page) -> None:
    """The picture grows as the small court goes: wait until it has stopped moving."""
    page.evaluate("""async () => {
        let before = null;
        const top = () => JSON.stringify(courtStill.getBoundingClientRect());
        while (before !== top()) { before = top(); await new Promise((next) => setTimeout(next, 60)); }
    }""")


def test_the_net_and_four_painted_spots_fit_the_court(new_court: Page, match: Match) -> None:
    page = new_court
    expect(page.locator("#courtNote")).to_contain_text("1 of 6")
    _place(page, BEHIND_THE_END_LINE, *PAINTED)
    places = ("near 3 m left", "centre left", "centre right", "far left", "far right")
    for shown, real in zip(_shown(page, *places), _seen_by(page, BEHIND_THE_END_LINE, *places), strict=True):
        assert math.dist(shown, real) < 12
    for saved, real in zip(_saved(match)["net"], _seen_by(page, BEHIND_THE_END_LINE, "net left", "net right"), strict=True):
        assert math.dist(saved, real) < 12  # the posts are worked out, not clicked
    assert set(_saved(match)) == {"corners", "net", "posts", "valid_from", "valid_to", "length_m", "width_m", "net_height_m", "source", "placed"}


def test_a_court_seen_from_its_own_end_line_can_be_saved(new_court: Page, match: Match) -> None:
    # Its near corners are beside the camera or behind it, where no picture could show them.
    _place(new_court, ON_THE_END_LINE)
    for place in ("far left", "far right", "centre left"):
        _drag(new_court, *_shown(new_court, place), *_seen_by(new_court, ON_THE_END_LINE, place))
    assert court_maps_from(json.loads((match.review / "court.json").read_text())) is not None
    assert math.dist(*_shown(new_court, "far left"), *_seen_by(new_court, ON_THE_END_LINE, "far left")) < 12


def test_places_that_cannot_be_seen_are_skipped(new_court: Page, match: Match) -> None:
    for point in _seen_by(new_court, BEHIND_THE_END_LINE, "tape left", "tape right"):
        _click(new_court, point)
    note = new_court.locator("#courtNote")
    expect(note).to_contain_text("near 3 m line meets the left sideline")
    new_court.click("#courtSkip")
    expect(note).to_contain_text("near 3 m line meets the right sideline")
    for place in ("near 3 m right", "far 3 m left", "far 3 m right", "far left"):
        _click(new_court, *_seen_by(new_court, BEHIND_THE_END_LINE, place))
    new_court.wait_for_function("courtSaved")
    assert math.dist(*_shown(new_court, "near 3 m left"), *_seen_by(new_court, BEHIND_THE_END_LINE, "near 3 m left")) < 8  # clicks land on whole pixels of a smaller picture
    left, right = _saved(match)["posts"]
    assert left[1] > _saved(match)["net"][0][1]
    assert right[1] > _saved(match)["net"][1][1]


def test_a_half_placed_court_is_not_saved_and_not_dropped(new_court: Page, match: Match) -> None:
    _click(new_court, _seen_by(new_court, BEHIND_THE_END_LINE, "tape left")[0])
    expect(new_court.locator("#courtNote")).to_contain_text("2 of 6")
    assert new_court.evaluate("window.hasWorkInHand()")
    assert not new_court.evaluate("window.saveCourtForGuide()")
    assert not (match.review / "court.json").exists()
    new_court.keyboard.press("z")
    expect(new_court.locator("#courtNote")).to_contain_text("1 of 6")
    assert not new_court.evaluate("window.hasWorkInHand()")


def test_opening_a_saved_court_shows_it_and_writes_nothing(saved_court: Page, match: Match) -> None:
    before = (match.review / "court.json").read_bytes()
    assert saved_court.evaluate("courtMap.corners") == [list(corner) for corner in SAVED.corners]
    saved_court.reload()
    saved_court.wait_for_function("typeof cameraFound !== 'undefined' && cameraFound !== null")
    assert (match.review / "court.json").read_bytes() == before


@pytest.mark.parametrize("key", ["Escape", None])
def test_starting_over_can_be_called_off(saved_court: Page, match: Match, key: str | None) -> None:
    before = (match.review / "court.json").read_bytes()
    saved_court.click("#courtRestart")
    _click(saved_court, [300, 300])
    if key:
        saved_court.keyboard.press(key)
    else:
        saved_court.click("#courtCancel")
    expect(saved_court.locator("#courtNote")).to_contain_text("Court saved")
    assert saved_court.evaluate("courtMap.corners") == [list(corner) for corner in SAVED.corners]
    assert (match.review / "court.json").read_bytes() == before


def test_starting_over_is_undone_in_one_go(saved_court: Page, match: Match) -> None:
    saved_court.click("#courtRestart")
    _place(saved_court, BEHIND_THE_END_LINE)
    assert _saved(match)["corners"] != [list(corner) for corner in SAVED.corners]
    saved_court.keyboard.press("z")
    saved_court.wait_for_function("courtSaved")
    assert _saved(match)["corners"] == [list(corner) for corner in SAVED.corners]


def test_undoing_a_camera_move_also_stops_placing_its_court(saved_court: Page, match: Match) -> None:
    saved_court.click("#cameraMoved")
    expect(saved_court.locator("#courtNote")).to_contain_text("1 of 6")
    saved_court.keyboard.press("z")
    expect(saved_court.locator("#courtNote")).to_contain_text("Court saved")
    assert len(json.loads((match.review / "court.json").read_text())["maps"]) == 1


def test_a_court_half_placed_is_still_there_after_another_step(new_court: Page, match: Match) -> None:
    # Bug: the clicks so far were lost without a word when another step was looked at.
    note = new_court.locator("#courtNote")
    _click(new_court, [300, 400])
    _click(new_court, [1500, 410])
    expect(note).to_contain_text("3 of 6")
    clicked = new_court.evaluate("placing.answers")
    address = new_court.url
    new_court.goto(f"{match.address}/")
    new_court.goto(address)
    expect(note).to_contain_text("3 of 6")
    assert new_court.evaluate("placing.answers") == clicked
    new_court.keyboard.press("z")
    new_court.keyboard.press("z")
    expect(note).to_contain_text("1 of 6")
    new_court.goto(address)
    new_court.wait_for_function("typeof placing !== 'undefined' && placing !== null")
    assert new_court.evaluate("placing.answers") == []


def test_before_three_are_placed_the_rest_follows(new_court: Page) -> None:
    _place(new_court, BEHIND_THE_END_LINE)
    left, right, before = _shown(new_court, "far 3 m left", "far 3 m right", "centre left")
    grabbed = [(left[0] + right[0]) / 2, (left[1] + right[1]) / 2]
    _drag(new_court, grabbed, [grabbed[0], grabbed[1] + 20])
    assert new_court.evaluate("floorPinsNow()[0].line") == ["far 3 m left", "far 3 m right"]
    assert math.dist(*_shown(new_court, "centre left"), before) > 5


IN_THE_PICTURE = ("far left", "far right", "far 3 m left", "far 3 m right", "centre left", "centre right", "near 3 m left", "near 3 m right")
# A person's own places in a real gym, which no court of the right size goes through: the best is 6 pixels off.
REAL_PLACES = [(613.6, 587.5), (1253.9, 586.5), (476.0, 627.0), (1424.2, 629.0), (347.4, 680.4), (1569.7, 665.6), (108.9, 767.5), (1815.1, 728.9)]


def test_a_placed_dot_never_moves_when_another_is_placed(new_court: Page, match: Match) -> None:
    # Bug: getting one dot right moved others that were right already.
    _place(new_court, BEHIND_THE_END_LINE)
    for place, spot in zip(IN_THE_PICTURE, REAL_PLACES, strict=True):
        is_settled = new_court.evaluate("courtMap.placed !== null")
        if place == "near 3 m left":  # the foot of the net post lies on it here
            foot = new_court.evaluate("courtMap.posts[0]")
            _drag(new_court, foot, [foot[0], foot[1] - 60])
        others = [other for other in IN_THE_PICTURE if other != place]
        before = _shown(new_court, *others)
        _drag(new_court, _shown(new_court, place)[0], list(spot))
        if is_settled:
            assert _shown(new_court, *others) == before
    for shown, spot in zip(_shown(new_court, *IN_THE_PICTURE), REAL_PLACES, strict=True):
        assert math.dist(shown, spot) < 3
    assert "red" not in new_court.locator("#courtNote").text_content()
    shown = _shown(new_court, *IN_THE_PICTURE)
    corners = _saved(match)["corners"]
    assert all(math.dist(corner, REAL_PLACES[index]) < 12 for corner, index in ((corners[3], 0), (corners[2], 1)))
    new_court.reload()
    new_court.wait_for_function("typeof courtMap !== 'undefined' && courtMap !== null")
    assert _shown(new_court, *IN_THE_PICTURE) == shown


def test_a_line_takes_only_its_own_ends_along(saved_court: Page) -> None:
    others = [place for place in IN_THE_PICTURE if "far 3 m" not in place]
    left, right, *before = _shown(saved_court, "far 3 m left", "far 3 m right", *others)
    grabbed = [(left[0] + right[0]) / 2, (left[1] + right[1]) / 2]
    _drag(saved_court, grabbed, [grabbed[0], grabbed[1] + 14])
    new_left, new_right, *after = _shown(saved_court, "far 3 m left", "far 3 m right", *others)
    assert after == before
    assert (new_left[1] + new_right[1]) / 2 == pytest.approx(grabbed[1] + 14, abs=1.5)


def test_a_line_that_leaves_the_picture_turns_about_its_last_dot(saved_court: Page) -> None:
    dot, corner, *before = _shown(saved_court, "near 3 m left", "near left", *IN_THE_PICTURE)
    share = 0.25
    grabbed = [dot[0] + (corner[0] - dot[0]) * share, dot[1] + (corner[1] - dot[1]) * share]
    assert 0 < grabbed[0] < 1920
    _drag(saved_court, grabbed, [grabbed[0] + 20, grabbed[1] + 20])
    assert _shown(saved_court, *IN_THE_PICTURE) == before
    moved = _shown(saved_court, "near left")[0]
    assert math.dist(moved, corner) > 20


def test_only_what_is_in_the_picture_can_be_dragged(saved_court: Page) -> None:
    picture = saved_court.locator("#courtStill").bounding_box()
    names = saved_court.evaluate("[...document.querySelectorAll('#courtLayer [data-place]')].map((part) => part.dataset.place)")
    assert "near left corner" not in names
    assert "left end of the near 3 m line" in names
    handles = boxes_of(saved_court, "#courtLayer circle.shown")
    assert handles
    for box in handles:
        assert picture["x"] <= box["x"] + box["width"] / 2 <= picture["x"] + picture["width"]
        assert picture["y"] <= box["y"] + box["height"] / 2 <= picture["y"] + picture["height"]


def test_a_dot_that_cannot_be_right_is_red_and_two_clicks_put_it_back(saved_court: Page) -> None:
    centre = _shown(saved_court, "centre left")[0]
    _drag(saved_court, centre, [centre[0] - 90, centre[1] + 70])
    expect(saved_court.locator("#courtNote")).to_contain_text("red dot")
    saved_court.keyboard.press("Escape")
    _click(saved_court, [centre[0] - 90, centre[1] + 70])
    assert saved_court.evaluate("heldNow().some(disagrees)")  # one click only selects it
    _click(saved_court, [centre[0] - 90, centre[1] + 70])
    saved_court.wait_for_function("courtSaved && !heldNow().some(disagrees)")
    assert math.dist(*_shown(saved_court, "centre left"), centre) < 6


def test_moving_a_net_post_leaves_a_fitted_floor_alone(saved_court: Page, match: Match) -> None:
    _drag(saved_court, [400, 300], [430, 320])
    assert _saved(match)["net"][0] == pytest.approx([430, 320], abs=3)
    assert _saved(match)["corners"] == [list(corner) for corner in SAVED.corners]


def test_a_redraw_between_pressing_and_moving_keeps_hold(saved_court: Page) -> None:
    # Bug: when the painted lines arrived just then, the corner stayed put and the drag was saved as no change.
    start = _shown(saved_court, "far left")[0]
    saved_court.mouse.move(*_on_screen(saved_court, start))
    saved_court.mouse.down()
    saved_court.evaluate("drawCourt()")
    saved_court.mouse.move(*_on_screen(saved_court, [start[0] + 60, start[1] + 20]), steps=3)
    saved_court.mouse.up()
    saved_court.wait_for_function("courtSaved")
    assert math.dist(*_shown(saved_court, "far left"), [start[0] + 60, start[1] + 20]) < 3


def test_a_guess_nobody_placed_is_never_saved(new_court: Page, match: Match) -> None:
    # Bug: typing a size, or skipping every click, saved our first guess as the person's court.
    new_court.evaluate("document.querySelector('.courtMore').open = true")
    new_court.fill("#courtLength", "16")
    new_court.keyboard.press("Tab")
    new_court.click("#courtSkip")
    new_court.click("#courtEnough")
    new_court.evaluate("saveCourt()")
    expect(new_court.locator("#courtNote")).to_contain_text("Not saved yet")
    assert not (match.review / "court.json").exists()
    assert new_court.evaluate("courtMap.length_m") == 16


def test_a_court_with_no_posts_in_view_is_dragged_from_the_guess(new_court: Page, match: Match) -> None:
    new_court.click("#courtSkip")
    new_court.click("#courtEnough")
    _settle(new_court)
    start = new_court.evaluate("placesNow()[0].point")
    _drag(new_court, start, [start[0] + 30, start[1] + 10])
    assert _saved(match)["source"] == "person"


@pytest.mark.parametrize(("clicks", "says"), [
    ([[400, 300]], "At least two"),
    ([[1500, 300], [400, 300]], "Left and right are swapped"),
    ([[400, 300], [1500, 300], [800, 400], [820, 400], [300, 1000], [1700, 1000]], "No court fits"),
], ids=["one click", "left and right swapped", "near and far swapped"])
def test_clicks_that_give_no_court_are_not_saved(new_court: Page, match: Match, clicks: list[list[float]], says: str) -> None:
    for point in clicks:
        _click(new_court, point)
    if not new_court.evaluate("placing.problem"):
        new_court.click("#courtEnough")
    expect(new_court.locator("#courtNote")).to_contain_text(says)
    assert not (match.review / "court.json").exists()


def test_one_post_in_view_still_places_a_court(new_court: Page, match: Match) -> None:
    # Bug: these clicks could give a mirrored court, seen from the other side of the net.
    _click(new_court, [160, 300])
    new_court.click("#courtSkip")
    _click(new_court, [160, 800])
    new_court.click("#courtEnough")
    new_court.wait_for_function("courtSaved")
    assert court_maps_from({"maps": [_saved(match)]}) is not None
    near_left, near_right, _, far_left = _saved(match)["corners"]
    assert near_left[0] < near_right[0]
    assert far_left[1] < near_left[1]


@pytest.mark.parametrize("leave", ["Escape", "ArrowLeft", "Next"])
def test_a_moved_camera_gets_no_fit_until_it_is_placed(saved_court: Page, match: Match, leave: str) -> None:
    # Bug: a copy of the old court was saved as a finished fit before the first click.
    saved_court.click("#cameraMoved")
    _click(saved_court, [300, 300])
    if leave == "Next":
        saved_court.get_by_role("button", name="Next: Trim start and end").click()
        expect(saved_court.locator("#courtNote")).to_contain_text("2 of 6")
    else:
        saved_court.keyboard.press(leave)
        expect(saved_court.locator("#courtNote")).to_contain_text("Court saved")
    assert "step=court" in saved_court.url
    assert len(json.loads((match.review / "court.json").read_text())["maps"]) == 1


def test_undo_after_start_over_only_ends_it(saved_court: Page, match: Match) -> None:
    # Bug: the second undo also took back the change before Start over.
    corner = _shown(saved_court, "far left")[0]
    _drag(saved_court, corner, [corner[0] + 30, corner[1]])
    dragged = _saved(match)
    saved_court.click("#courtRestart")
    _click(saved_court, [300, 300])
    saved_court.keyboard.press("z")
    saved_court.keyboard.press("z")
    expect(saved_court.locator("#courtNote")).to_contain_text("Court saved")
    assert _saved(match) == dragged


def test_a_size_no_court_has_is_refused(saved_court: Page, match: Match) -> None:
    before = _saved(match)
    saved_court.evaluate("document.querySelector('.courtMore').open = true")
    saved_court.fill("#courtLength", "1000")
    saved_court.keyboard.press("Tab")
    expect(saved_court.locator("#courtLength")).to_have_value("")
    assert _saved(match) == before


def test_the_net_height_keeps_what_was_placed(saved_court: Page) -> None:
    corner = _shown(saved_court, "far left")[0]
    _drag(saved_court, corner, [corner[0] + 20, corner[1] + 8])
    saved_court.evaluate("document.querySelector('.courtMore').open = true")
    saved_court.fill("#netHeight", "2.43")
    saved_court.keyboard.press("Tab")
    assert math.dist(*_shown(saved_court, "far left"), [corner[0] + 20, corner[1] + 8]) < 3


def test_any_spot_can_be_picked_on_the_small_court_and_clicked_again(new_court: Page) -> None:
    for point in _seen_by(new_court, BEHIND_THE_END_LINE, *NET, "near 3 m left"):
        _click(new_court, point)
    note = new_court.locator("#courtNote")
    new_court.click("[data-spot='far right'] .grip")
    expect(note).to_contain_text("Click the far right corner")
    _click(new_court, *_seen_by(new_court, BEHIND_THE_END_LINE, "far right"))
    expect(note).to_contain_text("near 3 m line meets the right sideline")  # back to the usual order
    new_court.click("[data-spot='near 3 m left'] .grip")
    _click(new_court, [200, 800])
    pins = new_court.evaluate("placedPins().map((pin) => [pin.place, pin.point.map(Math.round)])")
    assert [place for place, _ in pins] == ["tape left", "tape right", "far right", "near 3 m left"]
    assert math.dist(pins[-1][1], [200, 800]) < 3


def test_left_and_right_swapped_is_said_at_once_and_can_be_put_right(new_court: Page) -> None:
    for point in _seen_by(new_court, BEHIND_THE_END_LINE, "tape right", "tape left"):
        _click(new_court, point)
    note = new_court.locator("#courtNote")
    expect(note).to_contain_text("Left and right are swapped")
    for place in NET:
        new_court.click(f"[data-spot='{place}'] .grip")
        _click(new_court, *_seen_by(new_court, BEHIND_THE_END_LINE, place))
    expect(note).to_contain_text("3 of 6 · Click where the near 3 m line meets the left sideline.")


def test_a_wrong_spot_can_be_clicked_again_without_losing_the_others(new_court: Page) -> None:
    right = _seen_by(new_court, BEHIND_THE_END_LINE, *NET, *PAINTED)
    wrong = [right[4][0], right[4][1] - 250]
    for point in [*right[:4], wrong, right[5]]:
        _click(new_court, point)
    expect(new_court.locator("#courtNote")).to_contain_text("No court fits")
    new_court.click("[data-spot='far 3 m left'] .grip")
    _click(new_court, right[4])
    new_court.wait_for_function("placing === null && courtSaved")
    assert math.dist(*_shown(new_court, "far 3 m left"), right[4]) < 3


def test_every_spot_can_be_reached_on_the_small_court(new_court: Page) -> None:
    around = new_court.locator("#courtSpots").bounding_box()
    spots = [spot.bounding_box() for spot in new_court.locator("#courtSpots .spot").all()]
    assert len(spots) == 12
    for spot in spots:
        assert around["x"] <= spot["x"] and spot["x"] + spot["width"] <= around["x"] + around["width"]
        assert around["y"] <= spot["y"] and spot["y"] + spot["height"] <= around["y"] + around["height"]


def test_a_court_without_attack_lines_is_placed_from_its_corners_and_under_the_net(new_court: Page) -> None:
    expect(new_court.get_by_role("button", name="No 3 m lines here")).to_be_hidden()  # the net is asked first
    for _ in NET:
        new_court.click("#courtSkip")
    new_court.get_by_role("button", name="No 3 m lines here").click()
    asked = []
    for _ in range(4):
        asked.append(new_court.evaluate("askedPlace()"))
        new_court.click("#courtSkip")
    assert asked == ["far left", "far right", "centre left", "centre right"]


def test_attack_line_spots_already_placed_are_kept(new_court: Page) -> None:
    new_court.evaluate("""() => {
        placing.answers = [{ place: "tape left", point: [400, 300] }, { place: "tape right", point: [1500, 300] },
                           { place: "near 3 m left", point: [100, 800] }];
        showPlacing();
    }""")
    new_court.get_by_role("button", name="No 3 m lines here").click()
    assert new_court.evaluate("placedPins().map((pin) => pin.place)") == ["tape left", "tape right", "near 3 m left"]
    assert new_court.evaluate("askedPlace()") == "far left"


def test_a_court_known_from_another_video_only_needs_a_look(page: Page, match: Match, monkeypatch: pytest.MonkeyPatch) -> None:
    match.forget("court.json", "guide.json")
    monkeypatch.setattr("vball_footage.editor.known_court", lambda *_: (replace(SAVED, source="guess"), "Game 4"))
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=court")
    expect(page.locator("#courtNote")).to_contain_text("Your court from Game 4")
    expect(page.locator(".guide .what")).to_contain_text("then press Next")
    assert not (match.review / "court.json").exists()
    page.locator(".guide button", has_text="Next").click()
    page.wait_for_url("**step=trim**")
    [saved] = court_maps_from(json.loads((match.review / "court.json").read_text()))
    assert saved.corners == SAVED.corners
    assert saved.source == "person"


@pytest.mark.parametrize("place", ["centre left", "tape right"])
def test_wasd_moves_the_dot_clicked_last(saved_court: Page, match: Match, place: str) -> None:
    where = "[...courtMap.net][1]" if place == "tape right" else f"shownPlaces(courtMap)['{place}']"
    before, time = saved_court.evaluate(where), saved_court.evaluate("video.currentTime")
    others = _shown(saved_court, "centre right", "far left")
    _click(saved_court, before)
    expect(saved_court.locator("#courtNote")).to_contain_text("W, A, S and D move the")
    for key in ("d", "d", "Shift+W"):
        saved_court.keyboard.press(key)
    saved_court.wait_for_function("courtSaved")
    assert saved_court.evaluate(where) == pytest.approx([before[0] + 2, before[1] - 10], abs=0.11)
    assert _shown(saved_court, "centre right", "far left") == others
    assert saved_court.evaluate("video.currentTime") == time
    [saved] = court_maps_from(json.loads((match.review / "court.json").read_text()))
    kept = saved.net[1] if place == "tape right" else dict(saved.placed)[place]
    assert list(kept) == pytest.approx([before[0] + 2, before[1] - 10], abs=0.11)


def test_holding_a_key_is_one_step_to_undo(saved_court: Page) -> None:
    before = _shown(saved_court, "centre left")
    _click(saved_court, before[0])
    for _ in range(4):
        saved_court.keyboard.down("d")
    saved_court.keyboard.up("d")
    assert _shown(saved_court, "centre left")[0][0] == pytest.approx(before[0][0] + 4, abs=0.11)
    saved_court.keyboard.press("ControlOrMeta+z")
    assert _shown(saved_court, "centre left")[0] == pytest.approx(before[0], abs=0.11)


@pytest.mark.parametrize("leave", ["Escape", "a click beside it"])
def test_wasd_moves_nothing_once_no_dot_is_selected(saved_court: Page, leave: str) -> None:
    before = _shown(saved_court, "centre left")
    _click(saved_court, before[0])
    if leave == "Escape":
        saved_court.keyboard.press("Escape")
    else:
        _click(saved_court, [960, 200])
    expect(saved_court.locator("#courtLayer .selected")).to_have_count(0)
    saved_court.keyboard.press("d")
    assert _shown(saved_court, "centre left") == before


def test_the_arrow_keys_move_the_video_while_a_dot_is_selected(saved_court: Page) -> None:
    before, time = _shown(saved_court, "centre left"), saved_court.evaluate("video.currentTime")
    _click(saved_court, before[0])
    saved_court.keyboard.press("ArrowRight")
    saved_court.wait_for_function("(time) => video.currentTime > time", arg=time)
    assert _shown(saved_court, "centre left") == before
