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
