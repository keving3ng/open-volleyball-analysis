"""What the app does by itself is shown while someone waits, says when it fails, and never undoes what they did meanwhile."""

import json
import time

import pytest
from conftest import STEPS_BEFORE_RALLIES, VIDEO_ID, Match, boxes_of
from playwright.sync_api import Page, Route, expect

SLOW_SECONDS = 1.0
FOUND = {"time": 30.0, "people": 0}
WAITS = [
    pytest.param("/edit?video={video}&step=trim", "/api/spans", "Opening the video", "The video could not be opened", id="video"),
    pytest.param("/edit?video={video}&step=court&t=20", "/api/court", "Getting the court ready", "The court could not be loaded", id="court"),
    pytest.param("/edit?video={video}&step=guesses", "/api/suggestions*", "Loading the guesses", "The guesses could not be loaded", id="guesses"),
    pytest.param("/people?video={video}&step=names", "/api/people", "Finding everyone", "The people could not be loaded", id="people"),
    pytest.param("/rallies?video={video}&step=rallies", "/api/touches", "Getting the rallies ready", "The rallies could not be loaded", id="rallies"),
    pytest.param("/check?video={video}&step=check", "/api/doubts", "Looking through the rallies", "The rallies could not be looked through", id="check"),
    pytest.param("/stats?video={video}&step=stats", "/api/match", "Getting the match ready", "The match could not be loaded", id="match"),
    pytest.param("/stats?video={video}&step=stats&tab=stats", "/api/stats", "Working out where everyone played", "could not be worked out", id="places"),
    pytest.param("/players", "/api/players", "Putting everyone’s games together", "The players could not be loaded", id="players"),
    pytest.param("/collections", "/api/collections", "Loading the collections", "The collections could not be loaded", id="collections"),
    pytest.param("/", "/api/library", "Loading your videos", "The videos could not be loaded", id="library"),
]


@pytest.mark.parametrize(("path", "asks", "says", "failure"), WAITS)
def test_a_wait_is_shown_and_a_failure_can_be_tried_again(page: Page, match: Match, path: str, asks: str, says: str, failure: str) -> None:
    (match.review / "guide.json").write_text(json.dumps({"finished": [*STEPS_BEFORE_RALLIES, "rallies"]}))  # Final check opens after them
    is_up = [False]

    def answer(route: Route) -> None:
        time.sleep(SLOW_SECONDS)
        if is_up[0]:
            route.continue_()
        else:
            route.abort()

    page.route(f"**{asks}", answer)
    page.goto(match.address + path.format(video=VIDEO_ID), wait_until="commit")
    expect(page.locator(".selfWork:not(.hasFailed)", has_text=says)).to_be_visible()
    failed = page.locator(".selfWork.hasFailed", has_text=failure)
    expect(failed).to_be_visible()
    is_up[0] = True
    failed.get_by_role("button", name="Try again").click()
    expect(failed).to_have_count(0)
    expect(page.locator(".selfWork", has_text=says)).to_have_count(0)


def _person(track: int, left: int, side: str) -> dict[str, object]:
    return {"track": track, "box": [left, 400, left + 80, 800], "side": side, "name": None}


STILLS = {"stills": [{"t": 6.0, "people": [_person(1, 200, "near"), _person(2, 600, "far")]}]}
CARDS = [{"shirt": None, "name": None, "pictures": [{"track": track, "t": 6.0, "box": [500, 500, 620, 900], "clips": [track], "seconds": 20}]}
         for track in (1, 2)]
PEOPLE = {"ready": True, "named": 0, "filled": 0, "names": [], "video": VIDEO_ID, "team": None, "newcomers": [], "cards": CARDS}


def _open_naming(page: Page, match: Match, held: str) -> list[Route]:
    """Name everyone, with what it asks for at `held` left without an answer."""
    match.forget("guide.json", "roster.json")
    waiting: list[Route] = []
    page.route("**/api/people", lambda route: route.fulfill(json=PEOPLE))
    page.route("**/api/people/stills", lambda route: route.fulfill(json=STILLS))
    page.route(held, waiting.append)
    page.goto(f"{match.address}/people?video={VIDEO_ID}&step=names")
    return waiting


def _places(page: Page) -> list[dict[str, float]]:
    return [boxes_of(page, selector)[0] for selector in ("#lineupPicture", ".lineup .turn", "#lineupOurs > :first-child")]


def test_the_picture_of_everyone_shows_first_and_nothing_moves_when_the_names_arrive(page: Page, match: Match) -> None:
    held = _open_naming(page, match, "**/api/people")
    expect(page.locator("#lineupPicture")).to_contain_text("Finding everyone")
    page.wait_for_function("document.querySelector('#lineupPicture.hasPicture')")
    expect(page.locator(".card")).to_have_count(0)
    before = [place["y"] for place in _places(page)]
    held[0].fulfill(json=PEOPLE)
    expect(page.get_by_label("Name of person 1")).to_be_focused()
    expect(page.locator(".card")).to_have_count(2)
    expect(page.locator("#waiting")).to_be_empty()
    assert [place["y"] for place in _places(page)] == before


def test_the_boxes_wait_for_their_picture_which_can_be_tried_again(page: Page, match: Match) -> None:
    held = _open_naming(page, match, "**/api/people/still?*")
    picture, box = page.locator("#lineupPicture"), page.locator(".lineup .person").first
    expect(picture).to_contain_text("Loading the picture")
    expect(page.get_by_label("Name of person 1")).to_be_focused()
    expect(box).to_be_hidden()
    held[0].abort()
    expect(picture).to_contain_text("The picture could not be loaded")
    picture.get_by_role("button", name="Try again").click()
    expect(picture).to_contain_text("Loading the picture")
    held[1].continue_()
    expect(page.locator("#waiting")).to_be_empty()
    expect(box).to_be_visible()


def test_the_cards_show_without_the_picture_which_can_be_looked_for_again(page: Page, match: Match) -> None:
    held = _open_naming(page, match, "**/api/people/stills")
    page.wait_for_timeout(300)
    held[0].abort()
    expect(page.locator("#lineup")).to_contain_text("The picture of everyone could not be loaded")
    expect(page.locator(".card input").first).to_be_focused()
    page.locator("#lineup").get_by_role("button", name="Try again").click()
    expect(page.locator("#lineup")).to_contain_text("Finding everyone")
    held[1].fulfill(json=STILLS)
    expect(page.get_by_label("Name of person 1")).to_be_focused()


def _open_court_while_looking(page: Page, match: Match, held: list[Route]) -> None:
    page.route("**/api/court/frame", held.append)
    page.goto(f"{match.rallies_page}&step=court")
    expect(page.locator("#stageWait")).to_contain_text("Finding a moment")
    page.wait_for_timeout(300)  # the picture settles


def test_the_clearest_moment_is_shown_once_found(page: Page, match: Match) -> None:
    held: list[Route] = []
    _open_court_while_looking(page, match, held)
    held[0].fulfill(json=FOUND)
    page.wait_for_function("video.currentTime === 30")
    expect(page.locator("#stageWait")).to_be_empty()


@pytest.mark.parametrize(
    "begin",
    [
        pytest.param("courtShield.dispatchEvent(new MouseEvent('click', { clientX: 700, clientY: 300 }))", id="first spot placed"),
        pytest.param("document.getElementById('courtSkip').click()", id="spot skipped"),
        pytest.param("video.currentTime += 1", id="moved in the video"),
        pytest.param("document.querySelector('#stageWait button').click()", id="asked to stay"),
    ],
)
def test_the_picture_stays_once_somebody_has_begun(page: Page, match: Match, begin: str) -> None:
    match.forget("court.json", "guide.json")
    held: list[Route] = []
    _open_court_while_looking(page, match, held)
    page.evaluate(f"() => {{ {begin}; }}")
    expect(page.locator("#stageWait")).to_be_empty()
    here = page.evaluate("video.currentTime")
    with page.expect_response("**/api/court/frame"):
        held[0].fulfill(json=FOUND)
    page.wait_for_timeout(300)
    assert page.evaluate("video.currentTime") == here


def test_a_moment_that_is_not_found_says_so(page: Page, match: Match) -> None:
    held: list[Route] = []
    _open_court_while_looking(page, match, held)
    held[0].fulfill(status=500)
    expect(page.locator("#stageWait")).to_contain_text("Couldn’t find a clear moment")
    page.get_by_role("button", name="Try again").click()
    expect(page.locator("#stageWait")).to_contain_text("Finding a moment")
    held[1].fulfill(json=FOUND)
    page.wait_for_function("video.currentTime === 30")


def test_the_teams_window_opens_at_once_and_can_be_closed_while_it_loads(page: Page, match: Match) -> None:
    held: list[Route] = []
    page.route("**/api/teams", held.append)
    page.goto(f"{match.address}/rallies?video={VIDEO_ID}&step=rallies")
    page.get_by_role("button", name="Teams").click()
    window = page.locator("dialog.teams")
    expect(window).to_contain_text("Sorting everyone into two teams")
    held[0].abort()
    expect(window).to_contain_text("The teams could not be opened")
    window.get_by_role("button", name="Try again").click()
    window.get_by_role("button", name="Cancel").click()
    held[1].continue_()
    page.wait_for_timeout(300)
    expect(window).to_be_hidden()


def test_an_answer_to_an_earlier_search_does_not_end_the_next(page: Page, match: Match) -> None:
    held: list[Route] = []
    _open_court_while_looking(page, match, held)
    page.evaluate("async () => { await toggleCourt(); toggleCourt(); }")
    expect(page.locator("#stageWait")).to_contain_text("Finding a moment")
    page.wait_for_timeout(300)
    held[0].fulfill(json={"time": 40.0, "people": 0})
    page.wait_for_timeout(300)
    expect(page.locator("#stageWait")).to_contain_text("Finding a moment")
    held[1].fulfill(json=FOUND)
    page.wait_for_function("video.currentTime === 30")


@pytest.mark.parametrize("has_failed", [False, True])
def test_names_not_loaded_yet_are_never_saved_over(page: Page, match: Match, has_failed: bool) -> None:
    held: list[Route] = []
    before = (match.review / "roster.json").read_bytes()
    page.route("**/api/roster", held.append)
    with page.expect_request("**/api/roster"):
        page.goto(f"{match.rallies_page}&step=guesses")
    expect(page.locator("#reviewTitle")).to_contain_text("Loading everyone’s names")
    page.wait_for_timeout(200)
    if has_failed:
        held[0].abort()
        expect(page.locator("#reviewTitle")).to_contain_text("could not be loaded")
    for key in ("Enter", "Delete", "Backspace", "z", "1", "x"):
        page.keyboard.press(key)
    page.evaluate("() => { for (const button of document.querySelectorAll('#stepTools button, #guessDialog .guessButtons button')) if (button.offsetParent) button.click(); }")
    page.wait_for_timeout(500)
    assert [route.request.method for route in held] == ["GET"]
    assert (match.review / "roster.json").read_bytes() == before
