"""Check guesses: saying who it is when the guess is wrong."""

import json
import re
from pathlib import Path

import pytest
from conftest import VIDEO_ID, Match, open_other_video
from playwright.sync_api import Page, Route, expect


@pytest.fixture
def guesses(page: Page, match: Match) -> Page:
    page.route("**/api/stretch*", lambda route: route.abort())
    (match.review / "guide.json").write_text(json.dumps({"finished": ["trim", "clips", "names"]}))
    return page


def _open(page: Page, match: Match) -> int:
    """The clip on the first picture."""
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&mode=players&step=guesses")
    tile = page.locator("#reviewTiles .reviewTile").first
    tile.wait_for()
    return int(tile.get_attribute("data-track") or 0)


def _roster(match: Match) -> dict:
    return json.loads((match.review / "roster.json").read_text())


def _clips_of(match: Match, name: str) -> list[int]:
    return next((player["tracks"] for player in _roster(match)["players"] if player["name"] == name), [])


def _confirm(page: Page) -> None:
    with page.expect_response("**/api/roster"):
        page.keyboard.press("Enter")


def test_typing_who_it_is_names_them_that(guesses: Page, match: Match) -> None:
    track = _open(guesses, match)
    guesses.locator(".reviewWho").first.click()
    guesses.keyboard.type("Somebody New")
    guesses.keyboard.press("Enter")
    expect(guesses.locator("#guessCommit")).to_be_focused()
    _confirm(guesses)
    assert _clips_of(match, "Somebody New") == [track]


def test_the_box_finishes_a_known_name_below_the_picture(guesses: Page, match: Match) -> None:
    _save_players(match.review, ["Quinn Known", "Quincy Known"])
    track = _open(guesses, match)
    tile = guesses.locator("#reviewTiles .reviewTile").first
    tile.locator(".reviewWho").click()
    guesses.keyboard.type("qui")
    offered = tile.locator(".nameMatches li")
    expect(offered).to_have_text(["Quinn Known", "Quincy Known"])
    picture, names = tile.locator("img").bounding_box(), tile.locator(".nameMatches").bounding_box()
    assert picture and names and names["y"] >= picture["y"] + picture["height"]
    guesses.keyboard.press("ArrowDown")
    guesses.keyboard.press("Enter")
    expect(tile.locator(".reviewWho")).to_have_value("Quincy Known")
    expect(guesses.locator("#guessCommit")).to_be_focused()
    _confirm(guesses)
    assert _clips_of(match, "Quincy Known") == [track]


def test_a_name_clicked_in_the_list_is_the_answer(guesses: Page, match: Match) -> None:
    _save_players(match.review, ["Quinn Known", "Quincy Known"])
    track = _open(guesses, match)
    tile = guesses.locator("#reviewTiles .reviewTile").first
    tile.locator(".reviewWho").click()
    guesses.keyboard.type("known")
    tile.locator(".nameMatches li", has_text="Quincy").click()
    expect(tile).to_have_class(re.compile(r"\bother\b"))
    _confirm(guesses)
    assert _clips_of(match, "Quincy Known") == [track]


@pytest.mark.parametrize(("typed", "keys", "saved"), [
    ("quin", ["Enter"], "Quinn Known"),
    ("quin", ["Escape", "Enter"], "quin"),  # a new name that starts like a known one
    ("sam", ["Enter"], "Sam"),  # someone whose whole name another's starts with
])
def test_enter_takes_the_first_name_unless_the_list_was_closed(guesses: Page, match: Match, typed: str, keys: list[str], saved: str) -> None:
    _save_players(match.review, ["Quinn Known", "Samir Known", "Sam"])
    track = _open(guesses, match)
    guesses.locator(".reviewWho").first.click()
    guesses.keyboard.type(typed)
    for key in keys:
        guesses.keyboard.press(key)
    _confirm(guesses)
    assert _clips_of(match, saved) == [track]


def _save_players(review: Path, names: list[str]) -> None:
    roster = json.loads((review / "roster.json").read_text())
    named = {player["name"] for player in roster["players"]}
    roster["players"] += [{"id": f"more{index}", "name": name} for index, name in enumerate(names) if name not in named]
    (review / "roster.json").write_text(json.dumps(roster))


def test_naming_the_last_of_both_teams_stops_offering_people_from_other_runs(guesses: Page, match: Match) -> None:
    _save_players(open_other_video(match), ["Zed From Elsewhere"])
    _save_players(match.review, [f"Player {number}" for number in range(8)])  # eleven with the three there already
    _open(guesses, match)
    elsewhere = guesses.locator("#playerNames option", has_text="Zed From Elsewhere")
    expect(elsewhere).to_have_count(1)
    guesses.locator(".reviewWho").first.fill("Somebody New")
    guesses.keyboard.press("Enter")
    _confirm(guesses)
    expect(elsewhere).to_have_count(0)
    expect(guesses.locator("#playerNames option")).to_have_count(12)


def test_another_mark_takes_the_typed_name_back(guesses: Page, match: Match) -> None:
    track = _open(guesses, match)
    guesses.locator(".reviewWho").first.fill("Somebody New")
    guesses.locator(".reviewNot").first.click()
    expect(guesses.locator(".reviewWho").first).to_have_value("")
    _confirm(guesses)
    assert _clips_of(match, "Somebody New") == []
    assert [pair["track"] for pair in _roster(match)["not_them"]] == [track]


def test_a_picture_guessed_wrong_twice_is_asked_about_once_and_never_named_by_enter(guesses: Page, match: Match) -> None:
    # Bug: the same picture came back under one player after another, seven times in a row.
    track = _open(guesses, match)
    roster = _roster(match)
    roster["not_them"] = [{"track": track, "player": "gone1"}, {"track": track, "player": "gone2"}]
    (match.review / "roster.json").write_text(json.dumps(roster))
    assert _open(guesses, match) == track
    expect(guesses.locator(".reviewTile.unsure")).to_contain_text("Guessed wrong twice")
    _confirm(guesses)
    assert all(track not in player["tracks"] for player in _roster(match)["players"])
    expect(guesses.locator(f"#reviewTiles [data-track='{track}']")).to_have_count(0)


PIXEL = '<svg xmlns="http://www.w3.org/2000/svg" width="6" height="2"/>'


def test_the_bigger_view_shows_boxes_at_once_and_the_outline_when_it_is_ready(guesses: Page, match: Match) -> None:
    held: list[Route] = []
    ahead: list[str] = []

    def answer(route: Route) -> None:
        url = route.request.url
        is_strip = "moments=1" not in url
        if is_strip and "quick=1" in url:
            ahead.append(url)
        if is_strip and "quick=1" not in url:
            held.append(route)
            return
        route.fulfill(body=PIXEL, content_type="image/svg+xml")

    guesses.route("**/api/stretch*", answer)
    track = _open(guesses, match)
    guesses.wait_for_timeout(500)
    assert any(f"track={track}&" in url for url in ahead)  # made ready before anyone asks
    assert held == []  # the slow ones are not
    guesses.locator(".reviewExpand").first.click()
    picture = guesses.locator("#reviewZoomImage")
    expect(picture).to_have_attribute("src", re.compile("quick=1"))
    guesses.wait_for_timeout(200)
    held[0].fulfill(body=PIXEL, content_type="image/svg+xml")
    expect(picture).not_to_have_attribute("src", re.compile("quick=1"))


def test_cleared_names_can_be_brought_back_after_a_reload(guesses: Page, match: Match) -> None:
    _open(guesses, match)
    before = _roster(match)["players"]
    guesses.on("dialog", lambda dialog: dialog.accept())
    guesses.locator("#rosterBar summary").click()
    with guesses.expect_response("**/api/roster"):
        guesses.click("#clearNames")
    assert not _roster(match)["players"]
    guesses.reload()
    expect(guesses.locator("#undoNames")).to_be_enabled()
    with guesses.expect_response(lambda response: response.request.method == "PUT" and "/api/roster" in response.url):
        guesses.click("#undoNames")
    assert _roster(match)["players"] == before


def test_with_every_name_cleared_it_says_to_name_someone_not_that_all_is_checked(guesses: Page, match: Match) -> None:
    _open(guesses, match)
    guesses.on("dialog", lambda dialog: dialog.accept())
    guesses.locator("#rosterBar summary").click()
    guesses.click("#clearNames")
    expect(guesses.locator("#reviewTitle")).to_contain_text("Nobody is named yet")
