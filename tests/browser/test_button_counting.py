"""Counting which buttons and shortcuts get used."""

import json

import pytest
from conftest import VIDEO_ID, Match
from playwright.sync_api import Page, expect

from vball_footage.button_use import COUNTING_SETTING, USE_FILE_NAME, Use, read_uses


def _counted(match: Match) -> dict[str, Use]:
    return {use.control: use for use in read_uses(match.review.parent.parent / USE_FILE_NAME)[1]}


def test_clicks_and_shortcuts_are_counted_apart_without_names(page: Page, match: Match, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(COUNTING_SETTING, "1")
    page.goto(f"{match.address}/rallies?video={VIDEO_ID}&step=rallies")
    expect(page.locator("#choices button").first).to_be_visible()
    page.wait_for_timeout(2500)
    page.locator("#zoomIn").click()
    page.keyboard.press("-")
    page.keyboard.press("BracketRight")
    page.locator("#choices button").first.click()
    page.evaluate("document.getElementById('zoomFit').click()")
    page.wait_for_timeout(200)
    with page.expect_response("**/api/button_use"):
        page.evaluate("window.dispatchEvent(new Event('pagehide'))")
    counted = _counted(match)
    assert (counted["#zoomIn"].clicks, counted["#zoomIn"].keys) == (1, 0)
    assert (counted["#zoomOut"].clicks, counted["#zoomOut"].keys) == (0, 1)
    assert counted["key ]"].keys == 1
    assert counted["a player's button"].clicks == 1
    assert counted["#zoomFit"].clicks == 0 and counted["#zoomFit"].seconds > 0
    saved = json.dumps(json.loads((match.review.parent.parent / USE_FILE_NAME).read_text()))
    assert not any(name in saved for name in ("Ana", "Bo Chen", "Cy Dunn"))
    page.goto(f"{match.address}/buttons")
    expect(page.locator("h1")).to_have_text("Button use")


def test_a_key_counts_for_the_button_it_presses_even_folded_away(page: Page, match: Match, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(COUNTING_SETTING, "1")
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=clips")
    expect(page.locator("#clipList li").first).to_be_visible()
    page.locator("#clipList li").first.click()
    expect(page.locator("#extendStart")).to_be_hidden()
    page.keyboard.press("q")
    page.wait_for_timeout(200)
    with page.expect_response("**/api/button_use"):
        page.evaluate("window.dispatchEvent(new Event('pagehide'))")
    counted = _counted(match)
    assert counted["#extendStart"].keys == 1
    assert "key q" not in counted


def test_nothing_is_added_or_kept_unless_asked_for(page: Page, match: Match, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(COUNTING_SETTING, raising=False)
    page.goto(f"{match.address}/")
    assert page.locator("script[src='/button_use.js']").count() == 0
    assert page.request.get(f"{match.address}/buttons").status != 200
