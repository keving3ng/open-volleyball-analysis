"""Label rallies: a hint where a touch was probably missed can be added as a touch or taken away, and is never a touch itself."""

import json
from collections.abc import Sequence

import pytest
from conftest import Match
from playwright.sync_api import Page, expect

from vball_footage.ball_depth import BallDepth
from vball_footage.button_use import COUNTING_SETTING, USE_FILE_NAME, read_uses
from vball_footage.missed_touches import DISMISSED_FILE_NAME, MissedTouch

FIRST_RALLY_ENDS = 45.0


def _one_hint(depth: BallDepth, proposed: Sequence[float]) -> list[MissedTouch]:  # noqa: ARG001
    is_first_rally = len(proposed) > 1 and proposed[1] < FIRST_RALLY_ENDS
    return [MissedTouch(round((proposed[0] + proposed[1]) / 2, 3), proposed[0], proposed[1])] if is_first_rally else []


@pytest.fixture
def hinted(page: Page, match: Match, monkeypatch: pytest.MonkeyPatch) -> Page:
    monkeypatch.setattr("vball_footage.touch_guesses.missed_touches", _one_hint)
    page.goto(f"{match.address}/rallies?video=made-up-match&step=rallies")
    page.wait_for_function("items.length > 0 && video.readyState >= 2")
    return page


def _times(page: Page) -> list[float]:
    return page.evaluate("items.map((item) => item.t)")


def _settled(page: Page) -> None:
    page.wait_for_function("savesLeft === 0 && !finishing")


def test_a_hint_is_no_touch_until_it_is_added_and_undo_brings_it_back(hinted: Page, match: Match) -> None:
    page = hinted
    proposed = _times(page)
    halfway = round((proposed[0] + proposed[1]) / 2, 3)
    expect(page.locator("#bar .hint")).to_have_count(1)
    expect(page.locator("#bar .marker")).to_have_count(len(proposed))
    expect(page.locator("#hintAdd")).to_be_disabled()
    page.keyboard.press("Enter")
    _settled(page)
    assert _times(page) == proposed and match.saved_touches()["touches"][0]["t"] == proposed[0]
    page.keyboard.press("h")
    expect(page.locator("#bar .hint.shown")).to_have_count(1)
    page.keyboard.press("Enter")
    _settled(page)
    assert _times(page) == [proposed[0], halfway, *proposed[1:]]
    assert page.evaluate("({ focus, player: items[1].player ?? null })") == {"focus": 1, "player": None}
    expect(page.locator("#bar .hint")).to_have_count(0)
    expect(page.locator("#hintRow")).to_be_hidden()
    assert halfway in match.saved_touches()["unfinished"][0]["left"]
    assert [touch["t"] for touch in match.saved_touches()["touches"]] == [proposed[0]]
    page.keyboard.press("ControlOrMeta+z")
    _settled(page)
    assert _times(page) == proposed
    expect(page.locator("#bar .hint")).to_have_count(1)


def test_a_hint_taken_away_stays_away_and_changes_no_label(hinted: Page, match: Match) -> None:
    page = hinted
    proposed = _times(page)
    page.locator("#bar .hint").click()
    expect(page.locator("#hintNo")).to_be_enabled()
    with page.expect_response("**/api/touches/hints"):
        page.locator("#hintNo").click()
    expect(page.locator("#bar .hint")).to_have_count(0)
    assert json.loads((match.review / DISMISSED_FILE_NAME).read_text()) == {"dismissed": [round((proposed[0] + proposed[1]) / 2, 3)]}
    assert match.saved_touches() == {}
    page.reload()
    page.wait_for_function("items.length > 0")
    expect(page.locator("#bar .marker")).to_have_count(len(proposed))
    expect(page.locator("#bar .hint")).to_have_count(0)
    assert _times(page) == proposed


@pytest.mark.parametrize("answer", [{"t": "soon", "dismissed": True}, {"t": 7.5}, [7.5]])
def test_an_answer_that_is_not_a_time_and_a_yes_or_no_is_refused(hinted: Page, match: Match, answer: object) -> None:
    refused = hinted.request.put(f"{match.address}/api/touches/hints", data=json.dumps(answer), headers={"Content-Type": "application/json"})
    assert refused.status == 400
    assert not (match.review / DISMISSED_FILE_NAME).exists()


def test_the_hint_keys_count_for_their_buttons(page: Page, match: Match, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(COUNTING_SETTING, "1")
    monkeypatch.setattr("vball_footage.touch_guesses.missed_touches", _one_hint)
    page.goto(f"{match.address}/rallies?video=made-up-match&step=rallies")
    page.wait_for_function("items.length > 0 && video.readyState >= 2")
    page.keyboard.press("h")
    page.keyboard.press("Enter")
    _settled(page)
    page.keyboard.press("ControlOrMeta+z")
    _settled(page)
    page.keyboard.press("h")
    with page.expect_response("**/api/touches/hints"):
        page.keyboard.press("j")
    page.wait_for_timeout(200)
    with page.expect_response("**/api/button_use"):
        page.evaluate("window.dispatchEvent(new Event('pagehide'))")
    counted = {use.control: use.keys for use in read_uses(match.review.parent.parent / USE_FILE_NAME)[1]}
    assert (counted["#hintLook"], counted["#hintAdd"], counted["#hintNo"]) == (2, 1, 1)
