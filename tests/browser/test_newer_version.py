"""Pages opened before an update open again by themselves, where they were, once nothing on them would be lost."""

import json
from urllib.request import Request, urlopen

import pytest
from conftest import VIDEO_ID, Match, open_other_video
from playwright.sync_api import Page

from vball_footage import editor

UNUSED = "03:30"  # longer than a page on screen has to be left alone
SETTLE_MS = 300
NOTE = "The app was updated."
OPENED = "performance.getEntriesByType('navigation')[0].type"
RALLIES_READY = "typeof items !== 'undefined' && items.length > 0"


def _open(page: Page, address: str, ready: str) -> None:
    page.clock.install()
    page.goto(address)
    page.wait_for_function(ready)
    page.evaluate("window.isOldPage = true")


def _update(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(editor, "app_version", lambda: "newer")


def _wait_until_opened_again(page: Page) -> None:
    page.wait_for_function("window.isOldPage === undefined && document.documentElement.dataset.version === 'newer'")


def _rallies(match: Match) -> str:
    return f"{match.address}/rallies?video={VIDEO_ID}&step=rallies"


def test_a_page_left_alone_opens_again_at_the_same_touch(page: Page, match: Match, monkeypatch: pytest.MonkeyPatch) -> None:
    _open(page, _rallies(match), RALLIES_READY)
    page.evaluate("showRally(1); focusOn(items.length - 1)")
    here = page.evaluate("[current, items[focus].t]")
    with page.expect_response("**/api/version"):
        page.clock.fast_forward(UNUSED)
    page.wait_for_timeout(SETTLE_MS)
    assert page.evaluate("window.isOldPage")  # nothing new yet
    _update(monkeypatch)
    page.clock.fast_forward("00:20")
    _wait_until_opened_again(page)
    page.wait_for_function(RALLIES_READY)
    page.wait_for_function("!location.search.includes('at=')")
    assert page.evaluate("[current, items[focus].t]") == here
    assert "rally=" not in page.url  # a later reload goes to the first rally left, as ever


@pytest.mark.parametrize(
    "half_made",
    [
        pytest.param("chooseResult(); pickWinner('near')", id="winner picked, not how"),
        pytest.param("isUnsaved = true", id="last save failed"),
        pytest.param("resultProblem = 'Not saved'", id="result not saved"),
    ],
)
def test_a_half_made_choice_is_kept_and_a_note_shown(page: Page, match: Match, monkeypatch: pytest.MonkeyPatch, half_made: str) -> None:
    _open(page, _rallies(match), RALLIES_READY)
    page.evaluate(f"() => {{ {half_made}; }}")
    _update(monkeypatch)
    page.clock.fast_forward(UNUSED)
    page.get_by_text(NOTE).wait_for()
    page.wait_for_timeout(SETTLE_MS)
    assert page.evaluate("window.isOldPage")
    page.evaluate("() => { isUnsaved = false; resultProblem = ''; showRally(0); }")
    page.clock.fast_forward("00:20")
    _wait_until_opened_again(page)


def test_a_page_in_use_waits_and_its_note_can_be_pressed(page: Page, match: Match, monkeypatch: pytest.MonkeyPatch) -> None:
    _open(page, _rallies(match), RALLIES_READY)
    page.evaluate("focusOn(1)")
    here = page.evaluate("items[focus].t")
    _update(monkeypatch)
    page.clock.fast_forward("02:00")
    page.mouse.move(300, 300)
    page.clock.fast_forward("02:00")
    page.get_by_text(NOTE).wait_for()
    page.wait_for_timeout(SETTLE_MS)
    assert page.evaluate("window.isOldPage")
    page.get_by_role("button", name="Reload").click()
    _wait_until_opened_again(page)
    page.wait_for_function("typeof items !== 'undefined' && items.length > 0 && !location.search.includes('at=')")
    assert page.evaluate("items[focus].t") == here


def test_reload_asks_when_something_is_half_made(page: Page, match: Match, monkeypatch: pytest.MonkeyPatch) -> None:
    # Bug: the note's Reload dropped the very work it was waiting for.
    _open(page, _rallies(match), RALLIES_READY)
    page.evaluate("() => { chooseResult(); pickWinner('near'); }")
    _update(monkeypatch)
    page.clock.fast_forward("00:20")
    asked: list[str] = []
    page.once("dialog", lambda dialog: (asked.append(dialog.message), dialog.dismiss()))
    page.get_by_role("button", name="Reload").click()
    page.wait_for_timeout(SETTLE_MS)
    assert len(asked) == 1
    assert page.evaluate("[window.isOldPage, pickedWinner]") == [True, "near"]


def test_a_rally_asked_for_is_still_the_one_an_ordinary_reload_opens(page: Page, match: Match, monkeypatch: pytest.MonkeyPatch) -> None:
    _open(page, f"{_rallies(match)}&rally=2", RALLIES_READY)
    _update(monkeypatch)
    page.clock.fast_forward(UNUSED)
    _wait_until_opened_again(page)
    page.wait_for_function(f"{RALLIES_READY} && !location.search.includes('at=')")
    assert "rally=2" in page.url
    assert "asked" not in page.url


def test_what_was_just_done_can_still_be_undone(page: Page, match: Match, monkeypatch: pytest.MonkeyPatch) -> None:
    # Bug: a page left alone for three minutes opened again and forgot what Undo would take back.
    _open(page, f"{match.address}/edit?video={VIDEO_ID}&step=clips&t=20", "typeof lastSaved !== 'undefined' && lastSaved !== null")
    with page.expect_response(lambda response: response.request.method == "PUT"):
        page.keyboard.press("x")
    assert page.evaluate("window.canUndo()")
    _update(monkeypatch)
    page.clock.fast_forward(UNUSED)
    page.get_by_text(NOTE).wait_for()
    page.wait_for_timeout(SETTLE_MS)
    assert page.evaluate("window.isOldPage")
    page.clock.fast_forward("30:00")
    _wait_until_opened_again(page)


def test_cleared_names_can_still_be_brought_back(page: Page, match: Match, monkeypatch: pytest.MonkeyPatch) -> None:
    # Bug: the page opened again by itself, and with it went the only way to undo Clear all names.
    _open(page, f"{match.address}/edit?video={VIDEO_ID}&mode=players&step=guesses", "typeof roster !== 'undefined' && roster.players.length === 3 && playerTracks")
    page.once("dialog", lambda dialog: dialog.accept())
    page.evaluate("async () => { clearNames(); await latestSave; }")
    _update(monkeypatch)
    page.clock.fast_forward(UNUSED)
    page.get_by_text(NOTE).wait_for()
    page.wait_for_timeout(SETTLE_MS)
    assert page.evaluate("[window.isOldPage, rosterHistory.length]") == [True, 1]


def test_a_page_of_another_video_does_not_take_the_app_back(page: Page, match: Match, monkeypatch: pytest.MonkeyPatch) -> None:
    _open(page, _rallies(match), RALLIES_READY)
    open_other_video(match)
    _update(monkeypatch)
    with page.expect_response("**/api/version"):
        page.clock.fast_forward(UNUSED)
    page.wait_for_timeout(SETTLE_MS)
    assert page.evaluate("window.isOldPage")
    with urlopen(f"{match.address}/api/version") as response:
        assert json.load(response)["video"] == "other"


def test_pictures_taken_out_are_kept_and_the_same_player_comes_back(page: Page, match: Match, monkeypatch: pytest.MonkeyPatch) -> None:
    (match.review / "guide.json").write_text(json.dumps({"finished": ["trim", "clips", "names"]}))
    ready = "document.querySelector('#reviewTiles .reviewTile') !== null && !restoringAddress"
    _open(page, f"{match.address}/edit?video={VIDEO_ID}&mode=players&step=guesses", ready)
    player = page.evaluate("reviewPlayerId")
    page.locator("#reviewTiles .reviewTile").first.evaluate("(tile) => tile.click()")
    _update(monkeypatch)
    page.clock.fast_forward(UNUSED)
    page.get_by_text(NOTE).wait_for()
    page.wait_for_timeout(SETTLE_MS)
    assert page.evaluate("window.isOldPage")
    page.locator("#reviewTiles .reviewTile").first.evaluate("(tile) => tile.click()")
    page.clock.fast_forward("00:20")
    _wait_until_opened_again(page)
    page.wait_for_function(ready)
    assert page.evaluate("reviewPlayerId") == player


def test_a_name_being_typed_is_kept(page: Page, match: Match, monkeypatch: pytest.MonkeyPatch) -> None:
    picture = {"t": 6.0, "box": [500, 500, 620, 900], "seconds": 57}
    cards = [{"shirt": None, "name": None, "pictures": [picture | {"track": clip, "clips": [clip]}]} for clip in (1, 2)]
    people = {"ready": True, "named": 0, "filled": 0, "names": [], "video": VIDEO_ID, "cards": cards}
    page.route("**/api/people", lambda route: route.fulfill(json=people))
    match.forget("roster.json")
    (match.review / "guide.json").write_text(json.dumps({"finished": ["trim", "clips"]}))
    _open(page, f"{match.address}/people?video={VIDEO_ID}&step=names", "window.nobodyLeftToName && cards.length > 1")
    box = page.get_by_placeholder("Name").nth(1)
    box.fill("Sa")
    clip = page.evaluate("tracksOf(cards[1])[0]")
    _update(monkeypatch)
    page.clock.fast_forward(UNUSED)
    page.get_by_text(NOTE).wait_for()
    page.wait_for_timeout(SETTLE_MS)
    assert page.evaluate("window.isOldPage")
    box.fill("")
    page.evaluate("document.activeElement.blur()")
    page.get_by_placeholder("Name").nth(1).focus()
    page.clock.fast_forward(UNUSED)
    _wait_until_opened_again(page)
    page.wait_for_function("cards.length > 1")
    assert page.evaluate("tracksOf(cards.find((card) => card.element.contains(document.activeElement)))[0]") == clip


@pytest.mark.parametrize("path", ["/", "/players", "/collections", "/stats?step=stats", "/check?step=check"])
def test_every_page_opens_again(page: Page, match: Match, monkeypatch: pytest.MonkeyPatch, path: str) -> None:
    with urlopen(f"{match.address}/edit?video={VIDEO_ID}") as response:
        response.read()
    _open(page, match.address + path, "document.readyState === 'complete'")
    _update(monkeypatch)
    page.clock.fast_forward(UNUSED)
    _wait_until_opened_again(page)


def test_an_older_tab_cannot_name_over_newer_names(match: Match) -> None:
    with urlopen(f"{match.address}/edit?video={VIDEO_ID}") as response:
        response.read()
    with urlopen(f"{match.address}/api/people") as response:
        version = response.headers["X-Version"]

    def answer(name: str, made_from: str) -> int:
        body = json.dumps({"tracks": [4], "pictured": [4], "name": name}).encode()
        headers = {"Content-Type": "application/json", "X-Version": made_from}
        request = Request(f"{match.address}/api/people", data=body, headers=headers, method="PUT")
        try:
            with urlopen(request) as response:
                return response.status
        except OSError as error:
            return error.code

    assert (answer("Zoe", version), answer("Una", version)) == (200, 412)
    names = {player["name"]: player["tracks"] for player in json.loads((match.review / "roster.json").read_text())["players"]}
    assert names["Zoe"] == [4]
    assert "Una" not in names
