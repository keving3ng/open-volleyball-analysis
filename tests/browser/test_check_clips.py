"""Check clips: the timeline looks closely at one part of the match, and a thin bar shows the whole of it."""

import json

import pytest
from conftest import VIDEO_ID, Match, open_other_video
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
        clips.keyboard.press("x")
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


def _fast_forward_from_the_first_clip(page: Page, match: Match) -> None:
    """All three clips left to check, fast-forward on, and the first one, which ends at 45 s, marked right."""
    match.forget("roster.json")
    _nothing_reviewed(match)
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=clips")
    expect(page.locator("#clipListTitle")).to_contain_text("3 to check")
    page.keyboard.press("g")
    page.keyboard.press("l")
    expect(page.locator("#clipText")).to_contain_text("2 of 3")


def test_looks_right_skips_to_the_next_clip_until_fast_forward_is_on(page: Page, match: Match) -> None:
    match.forget("roster.json")
    _nothing_reviewed(match)
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=clips")
    expect(page.locator("#clipListTitle")).to_contain_text("3 to check")
    page.keyboard.press("l")
    page.wait_for_function("Math.abs(video.currentTime - autoSpans[1].start) < 0.1")
    assert page.evaluate("video.paused")


def test_looks_right_plays_up_to_the_next_clip_fast_then_normally(page: Page, match: Match) -> None:
    _fast_forward_from_the_first_clip(page, match)
    page.wait_for_function("video.playbackRate === 4 && video.currentTime >= 45 && video.currentTime < autoSpans[1].start")
    assert page.evaluate("video.muted")
    page.wait_for_function("video.playbackRate === 1 && video.currentTime >= autoSpans[1].start")
    assert not page.evaluate("video.paused || video.muted")


def test_the_clip_being_fast_forwarded_to_stays_picked(page: Page, match: Match) -> None:
    # Bug: with an earlier seek still under way, the clip just left was picked again.
    match.forget("roster.json")
    _nothing_reviewed(match)
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=clips")
    expect(page.locator("#clipListTitle")).to_contain_text("3 to check")
    page.keyboard.press("g")
    page.evaluate("requestSeek(20); document.getElementById('confirmClip').click(); "
                  "video.dispatchEvent(new Event('timeupdate'))")
    page.wait_for_function("video.playbackRate === 4 && video.currentTime > 46")
    assert page.evaluate("selected") == 1


def test_not_a_clip_fast_forwards_from_where_that_clip_ended(page: Page, match: Match) -> None:
    _fast_forward_from_the_first_clip(page, match)
    page.wait_for_function("video.currentTime >= autoSpans[1].start")
    page.keyboard.press("x")
    page.wait_for_function("video.currentTime >= 54 && video.currentTime < 58 && video.playbackRate === 4")


@pytest.mark.parametrize("key", ["l", "x", "u"])
def test_a_clip_on_its_way_is_gone_to_not_judged(page: Page, match: Match, key: str) -> None:
    _fast_forward_from_the_first_clip(page, match)
    page.keyboard.press(" ")
    page.keyboard.press(key)
    page.wait_for_function("video.currentTime >= autoSpans[1].start - 0.05")
    expect(page.locator("#clipText")).to_contain_text("2 of 3")
    expect(page.locator("#clipListTitle")).to_contain_text("2 to check")


def _seek(page: Page, time: float) -> None:
    # A seek waits for the one before it, and keys go by the moment showing.
    page.evaluate("(time) => requestSeek(time)", time)
    page.wait_for_function("(time) => !seekInFlight && pendingSeek === null && Math.abs(video.currentTime - time) < 0.05", arg=time)


def test_a_missed_rally_can_be_added_on_the_way(page: Page, match: Match) -> None:
    _fast_forward_from_the_first_clip(page, match)
    page.keyboard.press(" ")
    _seek(page, 46)
    page.keyboard.press(",")
    page.wait_for_function("!seekInFlight && pendingSeek === null && video.currentTime < 46")
    with page.expect_response("**/api/spans"):
        page.keyboard.press("n")
    _seek(page, 46.8)
    with page.expect_response("**/api/spans"):
        page.keyboard.press("o")
    assert [round(span["end"], 1) for span in _spans(match)] == [45.0, 46.8, 54.0, 62.0]
    page.keyboard.press(" ")
    page.wait_for_function("video.currentTime > 47")
    assert page.evaluate("video.playbackRate") == 1  # what follows it may belong to it
    page.keyboard.press("l")
    page.wait_for_function("video.playbackRate === 4 && video.currentTime < autoSpans[2].start")
    expect(page.locator("#clipText")).to_contain_text("3 of 4")


def test_fast_forward_stays_on_for_the_next_video(page: Page, match: Match) -> None:
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=clips")
    page.keyboard.press("g")
    open_other_video(match)
    page.goto(f"{match.address}/edit?video=other&step=clips")
    expect(page.locator("#ffwdToggle")).to_be_checked()


@pytest.fixture
def unchecked(page: Page, match: Match) -> Page:
    match.forget("roster.json")
    _nothing_reviewed(match)
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=clips")
    expect(page.locator("#clipListTitle")).to_contain_text("3 to check")
    page.locator("#clipList [data-index]").nth(2).click()  # the short one, 58 to 62 s
    page.wait_for_function("video.currentTime > 57.9 && !seekInFlight")
    return page


def _reviewed(match: Match) -> list[float]:
    return [span["start"] for span in json.loads((match.review / "spans.json").read_text())["reviewed"]]


@pytest.mark.parametrize("key", [" ", "c"])
def test_a_clip_played_to_its_end_looks_right(unchecked: Page, match: Match, key: str) -> None:
    with unchecked.expect_response("**/api/spans"):
        unchecked.keyboard.press(key)
    assert _reviewed(match) == [58.0]
    expect(unchecked.locator("#clipListTitle")).to_contain_text("2 to check")


def test_a_clip_skipped_through_is_still_to_check(unchecked: Page, match: Match) -> None:
    unchecked.evaluate("requestSeek(61)")
    unchecked.keyboard.press(" ")
    unchecked.wait_for_function("video.currentTime > 62.5")
    assert _reviewed(match) == []


def test_undoing_a_watched_mark_keeps_it_off(unchecked: Page, match: Match) -> None:
    with unchecked.expect_response("**/api/spans"):
        unchecked.keyboard.press(" ")
    with unchecked.expect_response("**/api/spans"):
        unchecked.keyboard.press("z")
    assert _reviewed(match) == []
    unchecked.wait_for_function("video.currentTime < 59")
    unchecked.wait_for_function("video.currentTime > 62.5")
    assert _reviewed(match) == []


def test_looks_right_after_watching_only_moves_on(unchecked: Page, match: Match) -> None:
    with unchecked.expect_response("**/api/spans"):
        unchecked.keyboard.press(" ")
    unchecked.keyboard.press("l")
    expect(unchecked.locator("#clipText")).to_contain_text("1 of 3")
    with unchecked.expect_response("**/api/spans"):
        unchecked.keyboard.press("z")
    assert _reviewed(match) == []


def test_watching_a_finished_match_saves_nothing(clips: Page, match: Match) -> None:
    before = (match.review / "spans.json").read_text()
    clips.locator("#clipList [data-index]").nth(2).click()
    clips.keyboard.press(" ")
    clips.wait_for_function("video.currentTime > 62.5")
    assert (match.review / "spans.json").read_text() == before


def _seek(page: Page, time: float) -> None:
    page.evaluate("async (time) => { video.pause(); video.currentTime = time;"
                  " while (video.seeking) await new Promise((next) => setTimeout(next, 10)); }", time)


def test_a_clip_splits_at_the_playhead_with_its_labels_and_undo_joins_it_again(clips: Page, match: Match) -> None:
    whole = _spans(match)[0]
    touches = {"touches": [{"t": time, "player": "p1"} for time in (6.0, 20.0, 40.0)], "checked": [whole], "unfinished": []}
    results = {"rallies": [{**whole, "winner": "near", "how": "kill"}]}
    paths = (match.review / "touches.json", match.review / "rally_outcomes.json")
    for path, labels in zip(paths, (touches, results), strict=True):
        path.write_text(json.dumps(labels))
    _seek(clips, 20.0)
    with clips.expect_response("**/api/spans"):
        clips.get_by_role("button", name="Split here").click()
    first, second, *_ = _spans(match)
    assert (first["start"], first["end"], second["end"]) == (whole["start"], pytest.approx(20.0), whole["end"])
    assert first["end"] < second["start"] < first["end"] + 0.01  # the touch at 20 s is in one of them only
    saved_touches, saved_results = (json.loads(path.read_text()) for path in paths)
    assert (saved_touches["touches"], saved_touches["checked"]) == (touches["touches"], [first, second])
    assert saved_results == {"rallies": [{**second, "winner": "near", "how": "kill"}]}
    with clips.expect_response("**/api/spans"):
        clips.keyboard.press("z")
    assert _spans(match)[0] == whole
    assert [json.loads(path.read_text()) for path in paths] == [touches, results]


@pytest.mark.parametrize("time", [6.5, 43.5, 47.0])
def test_a_split_near_an_end_or_between_clips_is_refused(clips: Page, match: Match, time: float) -> None:
    # Two clips starting within 1.5 seconds of each other would share their labels.
    before = _spans(match)
    _seek(clips, time)
    clips.keyboard.press("s")
    expect(clips.locator("#snackbar")).to_contain_text("split")
    assert _spans(match) == before


@pytest.mark.parametrize("key", ["l", "x"])
def test_undo_goes_back_to_the_clip_that_was_answered(match: Match, page: Page, key: str) -> None:
    _nothing_reviewed(match)
    match.forget("roster.json")
    (match.review / "guide.json").write_text(json.dumps({"finished": ["trim"]}))
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=clips")
    expect(page.locator("#clipText")).to_contain_text("1 of 3")
    page.locator("#ffwdToggle").uncheck()
    with page.expect_response("**/api/spans"):
        page.keyboard.press("l")
    expect(page.locator("#clipText")).to_contain_text("2 of 3")
    with page.expect_response("**/api/spans"):
        page.keyboard.press(key)
    with page.expect_response("**/api/spans"):
        page.keyboard.press("z")
    expect(page.locator("#clipText")).to_contain_text("2 of 3")


def test_a_clip_marked_not_a_clip_can_still_be_brought_back_after_a_reload(clips: Page, match: Match) -> None:
    before = _spans(match)
    with clips.expect_response("**/api/spans"):
        clips.keyboard.press("x")
    clips.reload()
    expect(clips.locator("#undo")).to_be_enabled()
    with clips.expect_response("**/api/spans"):
        clips.keyboard.press("z")
    assert _spans(match) == before


@pytest.fixture
def one_unsure(page: Page, match: Match) -> Page:
    """Four clips to check. No ball was seen in the last, so it is orange."""
    match.forget("roster.json")
    path = match.review / "spans.json"
    saved = json.loads(path.read_text())
    path.write_text(json.dumps(saved | {"spans": [*saved["spans"], {"start": 65.0, "end": 69.0}], "reviewed": []}))
    (match.review / "guide.json").write_text(json.dumps({"finished": ["trim"]}))
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=clips")
    expect(page.locator("#clipListTitle")).to_contain_text("4 to check")
    return page


def test_the_sure_clips_are_taken_as_right_at_once_and_never_as_reviewed(one_unsure: Page, match: Match) -> None:
    before = _spans(match)
    with one_unsure.expect_response("**/api/spans"):
        one_unsure.get_by_role("button", name="3 sure clips look right").click()
    saved = json.loads((match.review / "spans.json").read_text())
    assert (saved["reviewed"], saved["assumed"]) == ([], before[:3])
    expect(one_unsure.locator("#clipText")).to_contain_text("4 of 4")
    expect(one_unsure.locator("#clipList li.assumed")).to_have_count(3)
    expect(one_unsure.locator("#clipList li.reviewed")).to_have_count(0)
    expect(one_unsure.locator("#assumeClips")).to_be_hidden()
    expect(one_unsure.locator("#nextStep")).to_be_disabled()
    one_unsure.keyboard.press("l")
    expect(one_unsure.locator("#nextStep")).to_be_enabled(timeout=2000)
    expect(one_unsure.locator(".guide .left")).to_contain_text("3 not looked at")


@pytest.mark.parametrize("is_reloaded", [False, True])
def test_one_undo_takes_back_every_clip_taken_as_right(one_unsure: Page, match: Match, is_reloaded: bool) -> None:
    with one_unsure.expect_response("**/api/spans"):
        one_unsure.keyboard.press("Shift+L")
    if is_reloaded:
        one_unsure.reload()
        expect(one_unsure.locator("#clipListTitle")).to_contain_text("1 to check")
        expect(one_unsure.locator("#clipList li.assumed")).to_have_count(3)
    with one_unsure.expect_response("**/api/spans"):
        one_unsure.keyboard.press("z")
    expect(one_unsure.locator("#clipListTitle")).to_contain_text("4 to check")
    assert "assumed" not in json.loads((match.review / "spans.json").read_text())


def test_a_clip_taken_as_right_counts_as_reviewed_once_it_is_looked_at(one_unsure: Page, match: Match) -> None:
    with one_unsure.expect_response("**/api/spans"):
        one_unsure.keyboard.press("Shift+L")
    one_unsure.locator("#clipList [data-index]").nth(2).click()
    with one_unsure.expect_response("**/api/spans"):
        one_unsure.keyboard.press("l")
    saved = json.loads((match.review / "spans.json").read_text())
    assert _reviewed(match) == [58.0]
    assert [clip["start"] for clip in saved["assumed"]] == [5.0, 48.3454]


def test_the_player_and_the_list_tell_the_same_time_after_trimming(page: Page, match: Match) -> None:
    (match.review / "trim.json").write_text(json.dumps({"duration": 70, "trim_start": 3.0, "trim_end": 66.0}))
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=clips")
    page.locator("#clipList [data-index]").nth(2).click()
    expect(page.locator("#clipList li.selected")).to_contain_text("0:58.0")
    expect(page.locator("#overlayTime")).to_have_text("0:58.0 / 1:06.0")


WEAK = {"start": 65.0, "end": 69.0}


@pytest.fixture
def one_weak(page: Page, match: Match) -> Page:
    """Three clips to check, and a fourth the cutter left out as too weak."""
    match.forget("roster.json")
    _nothing_reviewed(match)
    (match.review / "guide.json").write_text(json.dumps({"finished": ["trim"]}))
    path = match.review / "spans.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | {"weak": [WEAK]}))
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=clips")
    expect(page.locator("#clipList li.weak")).to_have_count(1)
    return page


def test_a_weak_clip_is_not_taken_as_right_with_the_sure_ones_nor_by_playing_it(one_weak: Page, match: Match) -> None:
    before = _spans(match)
    with one_weak.expect_response("**/api/spans"):
        one_weak.get_by_role("button", name="3 sure clips look right").click()
    one_weak.evaluate("markWatched(3)")
    assert _spans(match) == before
    expect(one_weak.locator("#clipListTitle")).to_contain_text("1 to check")
    expect(one_weak.locator("#nextStep")).to_be_disabled()
    assert one_weak.evaluate("getComputedStyle(document.querySelector('#clipList li.weak .length'), '::before').content") == '"weak"'


@pytest.mark.parametrize("is_reloaded", [False, True])
def test_a_weak_clip_joins_the_clips_and_the_export_only_once_kept(one_weak: Page, match: Match, is_reloaded: bool) -> None:
    before = _spans(match)
    options = "{dead_time: 'remove', padding_seconds: 0, speed: 4, highlight_minutes: 0}"
    length = one_weak.evaluate(f"estimateSeconds({options})")
    one_weak.locator("#clipList li.weak").click()
    with one_weak.expect_response("**/api/spans"):
        one_weak.keyboard.press("l")
    assert _spans(match) == [*before, WEAK]
    assert one_weak.evaluate(f"estimateSeconds({options})") == pytest.approx(length + 4)
    expect(one_weak.locator("#clipList li.weak")).to_have_count(0)
    if is_reloaded:
        one_weak.reload()
        expect(one_weak.locator("#clipListTitle")).to_contain_text("3 to check")
        expect(one_weak.locator("#clipList li.weak")).to_have_count(0)
    with one_weak.expect_response("**/api/spans"):
        one_weak.keyboard.press("z")
    assert _spans(match) == before
    expect(one_weak.locator("#clipList li.weak")).to_have_count(1)


def test_a_rejected_weak_clip_does_not_come_back(one_weak: Page, match: Match) -> None:
    before = _spans(match)
    one_weak.locator("#clipList li.weak").click()
    with one_weak.expect_response("**/api/spans"):
        one_weak.keyboard.press("x")
    one_weak.reload()
    expect(one_weak.locator("#clipListTitle")).to_contain_text("Clips (3)")
    assert _spans(match) == before


def test_trimming_a_weak_clip_and_widening_again_leaves_it_weak(one_weak: Page, match: Match) -> None:
    before = _spans(match)
    for end, weak in ((67, [65, 67]), (64, None), (70, [65, 69])):
        with one_weak.expect_response("**/api/spans"):
            one_weak.evaluate(f"trim.end = {end}; saveTrim()")
        one_weak.reload()
        expect(one_weak.locator("#clipListTitle")).to_contain_text("to check")
        shown = one_weak.evaluate("autoSpans.filter(isWeak).map((span) => [span.start, span.end])")
        assert shown == ([weak] if weak else [])
        assert _spans(match) == before
