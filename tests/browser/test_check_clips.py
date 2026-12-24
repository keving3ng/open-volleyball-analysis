"""Check clips: the timeline looks closely at one part of the match, and a thin bar shows the whole of it."""

import json

import pytest
from conftest import VIDEO_ID, Match
from playwright.sync_api import Locator, Page, expect


@pytest.fixture
def clips(page: Page, match: Match) -> Page:
    page.set_viewport_size({"width": 1500, "height": 800})
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=clips")
    expect(page.locator("#clipText")).to_contain_text("1 of 3")
    page.click("#zoomIn")
    page.click("#zoomIn")
    return page


def _middle(target: Locator) -> tuple[float, float]:
    box = target.bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def _drag(page: Page, target: Locator, pixels: float) -> None:
    x, y = _middle(target)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + pixels, y, steps=5)
    page.mouse.up()


def _shown_seconds(page: Page) -> tuple[float, float]:
    start, end = page.evaluate("[view.start, view.end]")
    return start, end


def _nothing_reviewed(match: Match) -> None:
    path = match.review / "spans.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | {"reviewed": []}))


def _spans(match: Match) -> list[dict[str, float]]:
    return json.loads((match.review / "spans.json").read_text())["spans"]


def test_picking_a_clip_brings_it_into_view(clips: Page) -> None:
    for index in (3, 1):
        clips.locator("#clipList [data-index]").nth(index - 1).click()
        bar, clip = clips.locator("#timeline").bounding_box(), clips.locator("#timeline .clip.selected").bounding_box()
        assert clip["x"] > bar["x"]
        assert clip["x"] + clip["width"] < bar["x"] + bar["width"]


def test_letting_go_of_a_clip_end_saves_it(clips: Page, match: Match) -> None:
    clips.locator("#clipList [data-index]").nth(2).click()
    before = _spans(match)
    with clips.expect_response("**/api/spans"):
        _drag(clips, clips.locator("#clipHandleStart"), 20)
    after = _spans(match)
    assert after[2]["start"] > before[2]["start"]
    assert after[2]["end"] == before[2]["end"]
    assert after[:2] == before[:2]
    with clips.expect_response("**/api/spans"):
        clips.click("#undo")
    assert _spans(match) == before


def test_dragging_the_whole_match_bar_looks_along_without_moving_the_video(clips: Page) -> None:
    time = clips.evaluate("video.currentTime")
    start, end = _shown_seconds(clips)
    _drag(clips, clips.locator("#wholeMatch"), 300)
    moved_start, moved_end = _shown_seconds(clips)
    assert moved_start > start
    assert moved_end - moved_start == pytest.approx(end - start, abs=0.01)
    assert clips.evaluate("video.currentTime") == time


def test_clicking_the_whole_match_bar_goes_there(clips: Page) -> None:
    clips.mouse.click(*_middle(clips.locator("#wholeMatch")))
    clips.wait_for_function("Math.abs(video.currentTime - (trim.start + trim.end) / 2) < 0.5")
    expect(clips.locator("#playhead")).to_be_visible()


def test_whole_match_and_back_again(clips: Page) -> None:
    clips.click("#zoomFit")
    assert _shown_seconds(clips) == pytest.approx(tuple(clips.evaluate("[trim.start, trim.end]")))
    clips.get_by_role("button", name="Back to the clip").click()
    start, end = _shown_seconds(clips)
    assert end - start == pytest.approx(60)


def test_a_reload_keeps_the_part_being_looked_at(clips: Page) -> None:
    clips.locator("#clipList [data-index]").nth(2).click()
    shown = _shown_seconds(clips)
    clips.wait_for_url(f"**view={shown[0]:.1f}-{shown[1]:.1f}*")
    clips.reload()
    clips.wait_for_function(f"Math.abs(view.start - {shown[0]}) < 0.1 && Math.abs(view.end - {shown[1]}) < 0.1")


def test_the_clip_tools_are_only_on_the_clips_step(page: Page, match: Match) -> None:
    # Regression: they also showed while trimming, taking room from the video.
    page.goto(f"{match.rallies_page}&step=clips")
    expect(page.locator("#zoomOut")).to_be_visible()
    expect(page.locator("#wholeMatch")).to_be_visible()
    page.goto(f"{match.rallies_page}&step=trim")
    expect(page.locator("#video")).to_be_visible()
    expect(page.locator("#zoomOut")).to_be_hidden()
    expect(page.locator("#wholeMatch")).to_be_hidden()


def test_undoing_the_first_change_keeps_the_trim(clips: Page, match: Match) -> None:
    # Bug: the state before it was noted before the trim had loaded, so undoing it saved a trim of nothing.
    before = json.loads((match.review / "spans.json").read_text())
    trim = clips.evaluate("({...trim})")
    with clips.expect_response("**/api/spans"):
        clips.keyboard.press("l")
    with clips.expect_response("**/api/spans"):
        clips.keyboard.press("z")
    assert clips.evaluate("({...trim})") == trim
    assert trim["end"] > trim["start"]
    assert _spans(match) == before["spans"]
    assert clips.evaluate("selected") >= 0


def test_not_a_clip_goes_on_to_the_next_one_to_check(clips: Page) -> None:
    # Bug: it stopped on the clip after, which needed nothing, and the next key changed that one.
    clips.evaluate("checkKeys = new Set([autoSpans[0], autoSpans[2]].map(spanKey)); reviewedKeys.clear(); selectClip(0, true)")
    third = clips.evaluate("spanKey(autoSpans[2])")
    with clips.expect_response("**/api/spans"):
        clips.keyboard.press("x")
    assert clips.evaluate("spanKey(autoSpans[selected])") == third


def test_every_clip_of_a_new_video_is_gone_through_in_order(page: Page, match: Match) -> None:
    # Only the clips the cutter was unsure of used to be asked about, and it is wrong about others too.
    match.forget("roster.json")
    (match.review / "guide.json").write_text(json.dumps({"finished": ["trim"]}))
    _nothing_reviewed(match)
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=clips")
    onward = page.get_by_role("button", name="Next: ")
    for number in (1, 2, 3):
        expect(page.locator("#clipText")).to_contain_text(f"{number} of 3")
        expect(page.locator("#clipListTitle")).to_contain_text(f"{4 - number} to check")
        expect(onward).to_be_disabled()
        page.keyboard.press("l")
    expect(page.locator("#clipList li.reviewed")).to_have_count(3)
    expect(page.locator("#clipListTitle")).to_have_text("Clips (3)")
    expect(onward).to_be_enabled(timeout=2000)


def test_a_video_with_names_does_not_ask_for_its_clips_again(page: Page, match: Match) -> None:
    _nothing_reviewed(match)
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=clips")
    expect(page.locator("#clipListTitle")).to_have_text("Clips (3)")
