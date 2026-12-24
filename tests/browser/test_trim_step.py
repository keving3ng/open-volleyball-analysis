"""Trim start and end: what was dragged can be carried on with, and dragged again."""

import json

import pytest
from conftest import VIDEO_ID, Match
from playwright.sync_api import Page, expect


@pytest.fixture
def trimming(page: Page, match: Match) -> Page:
    match.forget("guide.json", "trim.json")
    page.set_viewport_size({"width": 1500, "height": 800})
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=trim")
    expect(page.get_by_role("button", name="Next: Check clips")).to_be_visible()
    page.wait_for_function("duration > 0 && inTrimMode")
    return page


def _drag_start(page: Page, pixels: float) -> None:
    box = page.locator("#handleStart").bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + pixels, y, steps=5)
    page.mouse.up()


def test_next_saves_a_dragged_trim(trimming: Page, match: Match) -> None:
    # Bug: Next stayed greyed out, and "Nothing to trim" threw the trim away.
    _drag_start(trimming, 100)
    dragged = trimming.evaluate("trim.start")
    assert dragged > 0
    expect(trimming.get_by_role("button", name="Nothing to trim")).to_have_count(0)
    trimming.get_by_role("button", name="Next: Check clips").click()
    trimming.wait_for_url("**step=clips**")
    assert json.loads((match.review / "trim.json").read_text())["trim_start"] == pytest.approx(dragged, abs=0.01)


def test_a_trim_that_cuts_a_clip_can_be_dragged_again(trimming: Page) -> None:
    # Bug: the clip cut to start at the trim lay over its handle and took the drag.
    trimming.evaluate("trim.start = autoSpans[0].start + 1; saveTrim()")
    trimming.wait_for_function("autoSpans[0].start === trim.start")
    trimming.evaluate("selectClip(0, true); showPanel(true); setActive('start')")
    before = trimming.evaluate("trim.start")
    _drag_start(trimming, 60)
    assert trimming.evaluate("trim.start") > before


def test_the_match_is_trimmed_with_two_presses(trimming: Page, match: Match) -> None:
    trimming.evaluate("requestSeek(3)")
    trimming.wait_for_function("Math.abs(video.currentTime - 3) < 0.1 && !video.seeking")
    trimming.keyboard.press("s")
    trimming.evaluate("requestSeek(duration - 4)")
    trimming.wait_for_function("Math.abs(video.currentTime - duration + 4) < 0.1 && !video.seeking")
    trimming.keyboard.press("e")
    end = trimming.evaluate("duration") - 4
    trimming.get_by_role("button", name="Next: Check clips").click()
    trimming.wait_for_url("**step=clips**")
    saved = json.loads((match.review / "trim.json").read_text())
    assert saved["trim_start"] == pytest.approx(3, abs=0.1)
    assert saved["trim_end"] == pytest.approx(end, abs=0.1)
