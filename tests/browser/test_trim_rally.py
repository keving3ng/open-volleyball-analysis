"""Moving where a rally starts or ends, from Label rallies."""

import json
from typing import TYPE_CHECKING

import pytest

pytest.importorskip("playwright")
from conftest import BLOCKED, LONG, SHORT, VIDEO_ID, Match
from playwright.sync_api import expect

from vball_footage.rally_outcomes import RallyOutcome, read_outcomes, write_outcomes
from vball_footage.touches import Touch, TouchLabels, read_touches, write_touches

if TYPE_CHECKING:
    from playwright.sync_api import Page, Route

HALF_A_SECOND = 0.5


def _spans(match: Match) -> dict:
    return json.loads((match.review / "spans.json").read_text())


def _open_trim(page: "Page", match: Match, rally: int) -> None:
    page.goto(match.rallies_page)
    page.wait_for_url("**/rallies?*step=rallies*")
    page.wait_for_function("rallies.length > 0 && video.readyState >= 2")
    page.evaluate("(index) => showRally(index)", rally - 1)  # a finished one isn't opened by itself
    page.keyboard.press("x")
    expect(page.locator("#trimDialog")).to_be_visible()


def _drag(page: "Page", handle: str, time: float) -> None:
    box = page.locator(handle).bounding_box()
    assert box
    x = page.evaluate("(time) => { const box = trimBar.getBoundingClientRect();"
                      " return box.left + (time - trim.from) / (trim.to - trim.from) * box.width; }", time)
    middle = box["y"] + box["height"] / 2
    page.mouse.move(box["x"] + box["width"] / 2, middle)
    page.mouse.down()
    page.mouse.move(x, middle, steps=5)
    page.mouse.up()


def _label(match: Match, *touches: float) -> None:
    write_touches(TouchLabels([Touch(time, "p1") for time in touches], [LONG], []), match.review / "touches.json")
    write_outcomes([RallyOutcome(*LONG, "near", "kill")], match.review / "rally_outcomes.json")


def test_the_trim_key_does_nothing_until_the_rally_is_shown(page: "Page", match: Match) -> None:
    # Bug: pressed while the nicknames were being read, it opened the trim window, and the rally then played on behind it.
    held: list[Route] = []
    page.route("**/api/roster", held.append)
    with page.expect_request("**/api/roster"):
        page.goto(f"{match.address}/rallies?video={VIDEO_ID}&step=rallies")
    page.keyboard.press("x")
    expect(page.locator("#trimDialog")).to_be_hidden()
    held.pop().continue_()
    page.wait_for_function("items.length > 0 && !video.paused")
    page.keyboard.press("x")
    expect(page.locator("#trimDialog")).to_be_visible()
    assert page.evaluate("video.paused")


def test_a_long_tail_is_dragged_off(page: "Page", match: Match) -> None:
    _open_trim(page, match, rally=1)
    _drag(page, "#trimEnd", 25.0)
    expect(page.locator("#trimNote")).to_contain_text("2 guessed touches are left out")
    page.click("#trimSave")
    expect(page.locator("#trimDialog")).to_be_hidden()
    page.wait_for_function("rallies[0].end < 26 && items.length === 4")
    saved = _spans(match)
    first = saved["spans"][0]
    assert (first["start"], first["end"]) == (LONG[0], pytest.approx(25.0, abs=HALF_A_SECOND))
    assert [(span["start"], span["end"]) for span in saved["spans"][1:]] == [BLOCKED, SHORT]
    assert first in saved["reviewed"]


def test_a_new_start_keeps_the_result_and_touches(page: "Page", match: Match) -> None:
    _label(match, 12.0, 20.0)
    _open_trim(page, match, rally=1)
    _drag(page, "#trimStart", 10.0)
    page.keyboard.press("Enter")
    expect(page.locator("#trimDialog")).to_be_hidden()
    page.wait_for_function("rallies[0].start > 9 && rallies[0].checked && savesLeft === 0")
    start = _spans(match)["spans"][0]["start"]
    assert start == pytest.approx(10.0, abs=HALF_A_SECOND)
    labels = read_touches(match.review / "touches.json")
    assert ([touch.t for touch in labels.touches], [clip[0] for clip in labels.checked]) == ([12.0, 20.0], [start])
    assert [(outcome.start, outcome.winner, outcome.how) for outcome in read_outcomes(match.review / "rally_outcomes.json")] == [
        (start, "near", "kill")]


def test_a_named_touch_is_never_cut_off(page: "Page", match: Match) -> None:
    _label(match, 12.0, 20.0)
    _open_trim(page, match, rally=1)
    _drag(page, "#trimEnd", 15.0)
    expect(page.locator("#trimNote")).to_contain_text("A named touch is there")
    assert page.evaluate("trim.parts[0].end") == 20.0


def test_a_rally_cannot_grow_into_the_next_and_cancel_changes_nothing(page: "Page", match: Match) -> None:
    before = _spans(match)
    _open_trim(page, match, rally=1)
    _drag(page, "#trimEnd", 60.0)
    assert page.evaluate("trim.parts[0].end") == BLOCKED[0]
    page.keyboard.press("Escape")
    expect(page.locator("#trimDialog")).to_be_hidden()
    assert _spans(match) == before


def test_clips_changed_meanwhile_are_not_overwritten(page: "Page", match: Match) -> None:
    _open_trim(page, match, rally=1)
    changed = _spans(match)
    changed["spans"][0]["end"] = 44.0
    (match.review / "spans.json").write_text(json.dumps(changed))
    _drag(page, "#trimEnd", 42.0)
    page.click("#trimSave")
    expect(page.locator("#trimNote")).to_contain_text("changed in another tab")
    assert _spans(match) == changed
