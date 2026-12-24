"""Check guesses: saying who it is when the guess is wrong."""

import json

import pytest
from conftest import VIDEO_ID, Match
from playwright.sync_api import Page, expect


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
    guesses.locator(".reviewWho").first.fill("Somebody New")
    guesses.keyboard.press("Enter")
    expect(guesses.locator("#guessCommit")).to_be_focused()
    _confirm(guesses)
    assert _clips_of(match, "Somebody New") == [track]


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
