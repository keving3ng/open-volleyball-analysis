"""Label rallies: adding, moving, dragging and naming touches, the timeline, and what a reload keeps."""

import json
import re

import pytest
from conftest import BLOCKED, HITS, LONG, SHORT, Match, open_other_video
from playwright.sync_api import Locator, Page, Route, expect

NUDGE = 0.05
FRAME = 1 / 30
PIXELS_PER_SECOND = 80


@pytest.fixture
def rally(page: Page, match: Match) -> Page:
    """The page, on the first (40 second) rally."""
    page.goto(match.rallies_page)
    _wait_for_page(page)
    return page


def _wait_for_page(page: Page) -> None:
    page.wait_for_url("**/rallies?*step=rallies*")
    page.wait_for_function("items.length > 0 && video.readyState >= 2")
    page.wait_for_selector(".guide .now")  # the page moves down to make room for it
    page.wait_for_timeout(100)


def _reload(page: Page) -> None:
    page.reload()
    _wait_for_page(page)


def _show(page: Page, index: int) -> None:
    page.evaluate(f"showRally({index})")


def _times(page: Page) -> list[float]:
    return page.evaluate("items.map((item) => item.t)")


def _named(page: Page) -> list[str]:
    return page.evaluate("items.map((item) => item.player === undefined ? 'unnamed' : item.player)")


def _seek(page: Page, time: float) -> None:
    page.evaluate("async (time) => { stopPlaying(); video.currentTime = time;"
                  " while (video.seeking) await new Promise((next) => setTimeout(next, 10)); }", time)


def _press_and_save(page: Page, key: str) -> None:
    with page.expect_response(lambda response: response.request.method == "PUT"):
        page.keyboard.press(key)


def _hold_first(page: Page, path: str, method: str) -> list[Route]:
    """Keep back the first such request until the test lets it go on; later ones go straight through."""
    held: list[Route] = []

    def keep_back(route: Route) -> None:
        if route.request.method == method and not held:
            held.append(route)
        else:
            route.continue_()

    page.route(path, keep_back)
    return held


def _markers(page: Page) -> Locator:
    return page.locator("#bar .marker")


def _settle(page: Page) -> None:
    """Wait for the timeline to stop scrolling."""
    page.evaluate("""async () => {
        let before = -1;
        while (before !== barView.scrollLeft) { before = barView.scrollLeft; await new Promise((next) => setTimeout(next, 150)); }
    }""")


# ---- Adding, stepping and moving

@pytest.mark.parametrize("away", [0.0, 0.02, 0.2, 1.0])
def test_add_touch_only_ever_adds(rally: Page, away: float) -> None:
    before = _times(rally)
    _seek(rally, before[2] + away)
    _press_and_save(rally, "a")
    after = _times(rally)
    assert len(after) == len(before) + 1
    assert set(before) <= set(after)
    assert after == sorted(after)


def test_a_touch_can_be_added_at_the_very_start_and_end_of_a_rally(rally: Page) -> None:
    _show(rally, 1)
    for time in BLOCKED:
        count = len(_times(rally))
        _seek(rally, time)
        _press_and_save(rally, "a")
        assert len(_times(rally)) == count + 1
    kept = _times(rally)
    _reload(rally)
    _show(rally, 1)
    assert _times(rally) == kept


def test_shift_with_comma_or_dot_moves_the_touch_and_is_undone_as_one(rally: Page) -> None:
    before = _times(rally)
    for key in ("Shift+Period", "Shift+Period", "Shift+Comma", "Shift+Period"):
        rally.keyboard.press(key)
    moved = _times(rally)
    assert moved[0] == pytest.approx(before[0] + 2 * NUDGE, abs=0.001)
    assert moved[1:] == before[1:]
    assert rally.evaluate("video.currentTime") == pytest.approx(moved[0], abs=0.001)
    rally.keyboard.press("Control+z")
    assert _times(rally) == before


def test_earlier_and_later_move_only_the_playhead(rally: Page) -> None:
    before = _times(rally)
    _seek(rally, 15.0)
    rally.keyboard.press(".")
    rally.wait_for_function("!video.seeking")
    assert rally.evaluate("video.currentTime") == pytest.approx(15.0 + NUDGE, abs=0.001)
    rally.click("#earlier")
    rally.wait_for_function("!video.seeking")
    assert rally.evaluate("video.currentTime") == pytest.approx(15.0, abs=0.001)
    assert _times(rally) == before


def test_move_here_moves_the_outlined_touch(rally: Page) -> None:
    before = _times(rally)
    rally.evaluate("focusOn(3)")
    _press_and_save(rally, "1")
    rally.evaluate("focusOn(3)")
    _seek(rally, 22.0)
    _press_and_save(rally, "m")
    assert _times(rally) == [*before[:3], 22.0, *before[4:]]
    assert rally.evaluate("focus") == 3


@pytest.mark.parametrize(("away", "is_another_touch"), [(-0.2, False), (-0.6, True)])
def test_a_guess_moved_far_from_its_bend_leaves_one_there(rally: Page, away: float, is_another_touch: bool) -> None:
    # M pressed at a touch that was missed took the next one's ring away, so a clear bend had none.
    before = _times(rally)
    rally.evaluate("focusOn(2)")
    _seek(rally, before[2] + away)
    _press_and_save(rally, "m")
    after = _times(rally)
    assert len(after) == len(before) + is_another_touch
    assert (before[2] in after) == is_another_touch
    assert rally.evaluate("items[focus].t") == pytest.approx(before[2] + away, abs=0.002)
    _reload(rally)
    assert _times(rally) == after


def test_dragging_a_touch_moves_it_and_keeps_its_name(rally: Page) -> None:
    before = _times(rally)
    rally.evaluate("focusOn(2)")
    _press_and_save(rally, "1")
    rally.evaluate("focusOn(2)")
    _settle(rally)
    box = _markers(rally).nth(2).bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    rally.mouse.move(x, y)
    rally.mouse.down()
    rally.mouse.move(x + PIXELS_PER_SECOND, y, steps=5)
    with rally.expect_response(lambda response: response.request.method == "PUT"):
        rally.mouse.up()
    after = _times(rally)
    assert after[2] == pytest.approx(before[2] + 1, abs=0.05)
    assert after[:2] + after[3:] == before[:2] + before[3:]
    _reload(rally)
    assert _times(rally) == after
    assert _named(rally)[2] == "p1"


def test_a_dragged_touch_stays_between_its_neighbours(rally: Page) -> None:
    before = _times(rally)
    rally.evaluate("focusOn(1)")
    _settle(rally)
    box = _markers(rally).nth(1).bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    rally.mouse.move(x, y)
    rally.mouse.down()
    rally.mouse.move(x + 6 * PIXELS_PER_SECOND, y, steps=5)
    rally.mouse.up()
    assert _times(rally)[1] == pytest.approx(before[2] - NUDGE, abs=0.002)


def test_a_touch_dragged_to_the_very_start_of_a_rally_is_kept(rally: Page) -> None:
    # Bug: rounding put it a hair before the rally, so a reload dropped it.
    _show(rally, 1)
    _settle(rally)
    box = _markers(rally).nth(0).bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    rally.mouse.move(x, y)
    rally.mouse.down()
    rally.mouse.move(x - 4 * PIXELS_PER_SECOND, y, steps=5)
    with rally.expect_response(lambda response: response.request.method == "PUT"):
        rally.mouse.up()
    dragged = _times(rally)
    assert dragged[0] == BLOCKED[0]
    _reload(rally)
    _show(rally, 1)
    assert _times(rally) == dragged


# ---- What a reload keeps

def test_touches_taken_out_moved_or_added_stay_so_after_a_reload(rally: Page) -> None:
    before = _times(rally)
    rally.evaluate("focusOn(1)")
    _press_and_save(rally, "Delete")
    rally.evaluate("focusOn(1)")
    _seek(rally, 14.0)
    _press_and_save(rally, "m")
    _seek(rally, 25.0)
    _press_and_save(rally, "a")
    changed = _times(rally)
    assert changed == [before[0], before[2], 14.0, before[3], 25.0, *before[4:]]  # the moved guess leaves one behind
    _reload(rally)
    assert _times(rally) == changed
    assert _named(rally) == ["unnamed"] * len(changed)


def test_naming_one_touch_does_not_bring_back_one_taken_out(rally: Page) -> None:
    before = _times(rally)
    rally.evaluate("focusOn(3)")
    _press_and_save(rally, "Delete")
    rally.evaluate("focusOn(0)")
    _press_and_save(rally, "o")
    _reload(rally)
    assert _times(rally) == before[:3] + before[4:]
    assert _named(rally)[0] == "other_team"


def test_every_touch_taken_out_stays_out(rally: Page) -> None:
    _show(rally, 2)
    for _ in HITS[SHORT]:
        _press_and_save(rally, "Delete")
    _reload(rally)
    _show(rally, 2)
    assert _times(rally) == []


def test_other_rallies_keep_their_proposals(rally: Page) -> None:
    _press_and_save(rally, "Delete")
    _reload(rally)
    _show(rally, 1)
    assert len(_times(rally)) == len(HITS[BLOCKED])


def test_a_finished_rally_keeps_only_its_named_touches(rally: Page, match: Match) -> None:
    _press_and_save(rally, "2")
    rally.click("#touchesDone")
    rally.keyboard.press("n")
    rally.keyboard.press("1")
    expect(rally.locator("#progress")).to_contain_text("1 done")
    _reload(rally)
    _show(rally, 0)
    assert _named(rally) == ["p2"]
    assert len(match.saved_touches()["touches"]) == 1


def test_the_other_team_is_guessed_when_it_is_their_turn(rally: Page) -> None:
    other_team = rally.locator("#otherTeam")
    # We serve, they take three touches, then it's ours until it goes back over.
    for key, is_theirs_next in [("1", True), ("o", True), ("o", True), ("o", False), ("2", False)]:
        _press_and_save(rally, key)
        expect(rally.locator("#touchTitle")).to_contain_text("who touched it?")
        rally.wait_for_function(f"document.getElementById('otherTeam').classList.contains('guess') === {str(is_theirs_next).lower()}")
    rally.evaluate("focusOn(1)")
    expect(other_team).to_contain_class("picked")
    with rally.expect_response("**/api/touches"):
        rally.evaluate("name(null)")  # nobody could tell who, in older labels: no turn to go by after it
    rally.evaluate("focusOn(2)")
    expect(other_team).not_to_contain_class("guess")


def test_how_it_ended_is_suggested_and_enter_takes_it(rally: Page) -> None:
    # The second rally's winner serves the third, so once it has one the named team's side is known.
    _show(rally, 1)
    rally.click("#touchesDone")
    rally.keyboard.press("n")
    rally.keyboard.press("1")
    expect(rally.locator("#progress")).to_contain_text("Rally 3 of 3 · 1 done")
    for _ in HITS[SHORT][1:]:
        rally.evaluate("focusOn(1)")
        _press_and_save(rally, "Delete")
    rally.evaluate("focusOn(0)")
    _press_and_save(rally, "1")
    rally.wait_for_function("choosingResult")
    rally.keyboard.press("n")
    expect(rally.locator("#howChoices button.guess")).to_contain_text("Ace")
    rally.keyboard.press("f")
    expect(rally.locator("#howChoices button.guess")).to_contain_text("Serve error")
    rally.keyboard.press("Enter")
    rally.wait_for_function("rallies[2].how === 'serve_error' && rallies[2].winner === 'far'")


def test_enter_takes_the_suggested_toucher_and_keeps_a_name_already_given(rally: Page) -> None:
    rally.evaluate("focusOn(0)")
    _press_and_save(rally, "1")
    rally.wait_for_function("focus === 1")
    expect(rally.locator("#toucher button.guess")).to_contain_text("Other team")  # they receive our serve
    _press_and_save(rally, "Enter")
    assert _named(rally)[:3] == ["p1", "other_team", "unnamed"]
    rally.evaluate("focusOn(0)")
    rally.keyboard.press("Enter")
    rally.wait_for_function("focus === 2")
    assert _named(rally)[:3] == ["p1", "other_team", "unnamed"]


def test_a_quick_second_enter_skips_no_touch(rally: Page) -> None:
    rally.evaluate("focusOn(0); items[0].choices = ['p1']")
    rally.evaluate("enter(); enter()")
    rally.wait_for_timeout(500)
    assert rally.evaluate("focus") == 1


def test_the_guess_shows_on_the_ball_with_its_chance(rally: Page) -> None:
    label = rally.locator("#ballName")
    draw = "ballPlace = [900, 500]; stopPlaying(); showBallMark(true)"
    name = rally.evaluate("players.p1")
    rally.evaluate(f"focusOn(0); Object.assign(items[0], {{ choices: ['p1'], chance: 0.33 }}); {draw}")
    expect(label).to_have_text(f"{name} 35%")
    expect(label).to_contain_class("unsure")
    rally.evaluate(f"items[0].chance = 0.96; {draw}")
    expect(label).to_have_text(f"{name} 95% ↵")
    expect(label).not_to_contain_class("unsure")
    _press_and_save(rally, "Enter")  # our serve, so the other team is next
    rally.wait_for_function("focus === 1")
    rally.evaluate(draw)
    expect(label).to_have_text("Other team 85% ↵")
    rally.evaluate(f"items[2].choices = ['p1']; focusOn(2); {draw}")  # nobody named before it: whose turn is unknown
    expect(label).to_have_text(name)
    rally.evaluate(f"focusOn(0); {draw}")
    expect(label).to_have_text(name)
    expect(label).to_contain_class("named")


def test_whoever_just_touched_it_is_not_suggested_again(rally: Page) -> None:
    rally.evaluate("""items[0].player = 'other_team'; items[1].player = 'p1';
        Object.assign(items[2], { choices: ['p1', 'p2'], chance: 0.85, chance_of_second: 0.54 }); focusOn(2);
        ballPlace = [900, 500]; stopPlaying(); showBallMark(true)""")
    expect(rally.locator("#ballName")).to_have_text(f"{rally.evaluate('players.p2')} 55%")


def test_enter_names_nobody_when_there_is_no_suggestion(rally: Page) -> None:
    rally.evaluate("items[0].choices = []; focusOn(0)")
    rally.keyboard.press("Enter")
    expect(rally.locator("#touchTitle")).to_contain_text("No suggestion")
    assert set(_named(rally)) == {"unnamed"}
    assert not rally.evaluate("choosingResult")


def test_holding_a_key_down_changes_one_touch(rally: Page) -> None:
    # Bug: holding X took out touch after touch, and holding a number named them.
    before = _times(rally)
    for _ in range(3):
        rally.keyboard.down("Delete")
        rally.wait_for_timeout(100)
    rally.keyboard.up("Delete")
    assert _times(rally) == before[1:]


def test_a_number_key_on_a_replayed_rally_asks_who_won_and_saves_nothing_yet(rally: Page) -> None:
    # Bug: it tried to save an ending for a point nobody won, and said the editor wasn't running.
    rally.keyboard.press("d")
    rally.keyboard.press("r")
    rally.wait_for_function("current === 1 && !finishing")
    _show(rally, 0)
    rally.keyboard.press("d")  # a finished rally stays on its touches until asked for its ending
    puts = []
    rally.on("request", lambda request: puts.append(request) if request.method == "PUT" else None)
    rally.keyboard.press("1")
    rally.wait_for_timeout(300)
    assert puts == []
    expect(rally.locator("#winnerStep button.guess")).to_have_count(1)
    assert rally.evaluate("[rallies[0].winner, rallies[0].how]") == ["none", "replayed"]


def test_d_is_done_with_the_touches(rally: Page) -> None:
    rally.keyboard.press("d")
    assert rally.evaluate("choosingResult")


def test_the_panel_waits_faded_back_until_the_next_rally_is_ready(rally: Page) -> None:
    waiting = []
    rally.route("**/api/touches", lambda route: waiting.append(route) if route.request.method == "GET" else route.continue_())
    rally.keyboard.press("d")
    rally.keyboard.press("n")
    rally.keyboard.press("1")
    expect(rally.locator("main")).to_contain_class("movingOn")
    expect(rally.locator("#howChoices button.picked")).to_contain_text("Kill")
    rally.keyboard.press("f")  # a key pressed meanwhile must not change the rally just finished
    assert rally.evaluate("[current, pickedWinner]") == [0, "near"]
    rally.wait_for_timeout(300)
    waiting[0].continue_()
    expect(rally.locator("main")).not_to_contain_class("movingOn")
    assert rally.evaluate("[current, choosingResult, rallies[0].winner]") == [1, False, "near"]
    assert rally.evaluate("document.querySelector('.side').scrollTop") == 0


def test_a_failed_save_loses_nothing(rally: Page) -> None:
    _press_and_save(rally, "Delete")
    kept = _times(rally)
    rally.click("#touchesDone")
    rally.keyboard.press("n")
    rally.route("**/api/touches", lambda route: route.abort() if route.request.method == "PUT" else route.continue_())
    rally.keyboard.press("1")
    expect(rally.locator("#touchTitle")).to_contain_text("Not saved")
    rally.unroute("**/api/touches")
    _show(rally, 1)
    _show(rally, 0)
    assert _times(rally) == kept


def test_a_touch_added_while_moving_to_another_rally_stays_in_its_own(rally: Page) -> None:
    before = _times(rally)
    _seek(rally, 25.0)
    with rally.expect_response(lambda response: "choices" in response.url):
        rally.evaluate("addTouch(); showRally(1)")
    rally.wait_for_timeout(300)
    assert len(_times(rally)) == len(HITS[BLOCKED])
    _show(rally, 0)
    assert set(before) <= set(_times(rally))
    assert all(LONG[0] <= time <= LONG[1] for time in _times(rally))


def test_picking_another_rally_while_one_is_saved_finishes_only_the_first(rally: Page, match: Match) -> None:
    # Bug: the rally clicked meanwhile was the one marked done, and its unnamed touches were dropped.
    held = _hold_first(rally, "**/api/outcomes", "PUT")
    rally.keyboard.press("d")
    rally.keyboard.press("n")
    rally.keyboard.press("1")
    rally.wait_for_timeout(100)
    rally.locator("#rallyList li", has_text="Rally 3").click()
    held[0].continue_()
    rally.wait_for_function("!finishing")
    assert [clip["start"] for clip in match.saved_touches()["checked"]] == [LONG[0]]
    assert rally.evaluate("current") == 2
    assert len(_times(rally)) == len(HITS[SHORT])


def test_a_rally_that_could_not_be_saved_is_not_counted_as_done(rally: Page) -> None:
    # Bug: the list went on showing it under Done.
    rally.route("**/api/touches", lambda route: route.abort() if route.request.method == "PUT" else route.continue_())
    rally.keyboard.press("d")
    rally.keyboard.press("n")
    rally.keyboard.press("1")
    expect(rally.locator("#touchTitle")).to_contain_text("Not saved")
    expect(rally.locator("#progress")).to_have_text("Rally 1 of 3 · 0 done")


def test_a_slow_save_does_not_undo_a_newer_one(rally: Page, match: Match) -> None:
    # Bug: each save holds every label, so an older one landing last took the newer labels out of the file.
    held = _hold_first(rally, "**/api/touches", "PUT")
    rally.keyboard.press("1")
    rally.evaluate("focusOn(1)")
    rally.keyboard.press("2")
    rally.wait_for_timeout(300)
    held[0].continue_()
    rally.wait_for_timeout(500)
    assert [touch["player"] for touch in match.saved_touches()["touches"]] == ["p1", "p2"]


@pytest.mark.parametrize("key", ["1", "Delete"])
def test_a_touch_that_could_not_be_saved_says_so_until_one_is(rally: Page, key: str) -> None:
    # Bug: moving on to the next touch wrote over the message at once, so labelling went on unsaved.
    title = rally.locator("#touchTitle")
    rally.route("**/api/touches", lambda route: route.abort() if route.request.method == "PUT" else route.continue_())
    rally.keyboard.press(key)
    rally.wait_for_timeout(300)
    expect(title).to_contain_text("Not saved")
    rally.unroute("**/api/touches")
    rally.keyboard.press("o")
    expect(title).to_contain_text("who touched it?")


def test_a_key_pressed_during_a_slow_save_names_the_next_touch(rally: Page) -> None:
    # Bug: it renamed the touch still being saved.
    held = _hold_first(rally, "**/api/touches", "PUT")
    rally.keyboard.press("1")
    rally.keyboard.press("o")
    held[0].continue_()
    rally.wait_for_timeout(300)
    assert _named(rally)[:3] == ["p1", "other_team", "unnamed"]


def test_a_slow_save_after_taking_a_touch_out_leaves_the_next_rally_alone(rally: Page) -> None:
    # Bug: once saved, it went to the first unnamed touch of whichever rally was open by then.
    held = _hold_first(rally, "**/api/touches", "PUT")
    rally.keyboard.press("Delete")
    _show(rally, 1)
    rally.evaluate("focusOn(2)")
    held[0].continue_()
    rally.wait_for_timeout(300)
    assert rally.evaluate("[current, focus]") == [1, 2]


def test_a_touch_taken_out_while_the_guesses_refresh_stays_out(rally: Page) -> None:
    # Bug: the answer, asked for before the change, put back what was left to name then.
    held = _hold_first(rally, "**/api/touches", "GET")
    rally.keyboard.press("d")
    rally.keyboard.press("n")
    rally.keyboard.press("1")
    rally.wait_for_timeout(500)
    asked_before = held[0].fetch()
    rally.locator("#rallyList li", has_text="Rally 3").click()
    with rally.expect_response(lambda response: response.request.method == "PUT"):
        rally.evaluate("removeTouch()")
    held[0].fulfill(response=asked_before)
    rally.wait_for_function("!finishing")
    _show(rally, 1)
    _show(rally, 2)
    assert len(_times(rally)) == len(HITS[SHORT]) - 1


@pytest.mark.parametrize("is_slow", [True, False])
def test_leaving_with_labels_not_saved_asks_first(rally: Page, is_slow: bool) -> None:
    # Bug: closing or reloading while a save was waiting, or after it failed, lost the labels without a word.
    rally.route("**/api/touches", lambda route: None if is_slow else route.abort())
    rally.keyboard.press("1")
    rally.wait_for_timeout(300)
    asked = []
    rally.on("dialog", lambda dialog: (asked.append(dialog.type), dialog.accept()))
    rally.goto("about:blank")
    assert asked == ["beforeunload"]


def test_labels_are_not_saved_over_another_video_opened_since(rally: Page, match: Match) -> None:
    # Bug: opening another video in a second tab sent this one's labels into that one's files.
    other = open_other_video(match)
    _press_and_save(rally, "1")
    expect(rally.locator("#touchTitle")).to_contain_text("another video")
    assert not (other / "touches.json").exists()
    rally.keyboard.press("d")
    rally.keyboard.press("n")
    _press_and_save(rally, "1")
    expect(rally.locator("#guessNote")).to_contain_text("another video")
    assert not (other / "rally_outcomes.json").exists()
    rally.request.get(match.rallies_page)  # opened again: everything named meanwhile goes in
    _press_and_save(rally, "1")
    rally.wait_for_function("!finishing")
    assert [touch["player"] for touch in match.saved_touches()["touches"]] == ["p1"]


def test_guesses_for_another_video_opened_since_are_left_alone(rally: Page, match: Match) -> None:
    # Bug: the touches proposed for the other video replaced this one's.
    other = open_other_video(match)
    (other / "spans.json").write_text(json.dumps({"spans": [{"start": SHORT[0], "end": SHORT[1]}]}))
    _show(rally, 0)
    before = _times(rally)
    rally.evaluate("Promise.all([refreshGuesses(), refreshTouchers()])")
    _show(rally, 0)
    assert _times(rally) == before


# ---- The loop

def _is_looping(page: Page) -> bool:
    return page.evaluate("loopFrom !== null && !video.paused")


@pytest.mark.parametrize("share", [0.002, 0.25, 0.999])
def test_a_click_anywhere_on_the_timeline_stops_the_loop(rally: Page, share: float) -> None:
    # Bug: a click in the room at either end of the timeline left it looping.
    band = rally.locator("#loopBand")
    expect(band).to_be_visible()
    assert _is_looping(rally)
    rally.wait_for_timeout(600)  # the timeline has scrolled to the touch
    strip = rally.locator("#barView").bounding_box()
    rally.mouse.click(strip["x"] + strip["width"] * share, strip["y"] + 5)
    assert not _is_looping(rally)
    expect(band).to_be_hidden()
    expect(rally.locator("#loopToggle")).to_contain_text("Loop touch 1")


def test_clicking_the_looping_touch_stops_it_and_another_loops_that_one(rally: Page) -> None:
    rally.wait_for_timeout(600)
    _markers(rally).nth(1).click()
    assert _is_looping(rally)
    expect(rally.locator("#loopToggle")).to_contain_text("Looping touch 2")
    _markers(rally).nth(1).click()
    assert not _is_looping(rally)
    rally.wait_for_function("!video.seeking")
    assert rally.evaluate("video.currentTime") == pytest.approx(_times(rally)[1], abs=FRAME)


def test_l_stops_and_starts_the_loop_of_a_touch_and_of_the_rally(rally: Page) -> None:
    rally.keyboard.press("l")
    assert not _is_looping(rally)
    rally.keyboard.press("l")
    assert _is_looping(rally)
    rally.keyboard.press("d")
    expect(rally.locator("#loopToggle")).to_contain_text("Looping the rally")
    rally.keyboard.press("l")
    assert not _is_looping(rally)
    rally.keyboard.press("l")
    assert rally.evaluate("[loopFrom, stopAt]") == list(LONG)


PLAYS_ON = "loopFrom === null && !isPassing && !video.paused && stopAt === rallies[current].end"


@pytest.mark.parametrize("key", ["a", "m"])
def test_a_touch_marked_at_the_playhead_plays_on_and_is_the_one_named_next(rally: Page, key: str) -> None:
    _seek(rally, 10.5)
    rally.keyboard.press(key)
    rally.wait_for_function(PLAYS_ON)
    rally.wait_for_function("video.currentTime > 12.5")  # past the touch at 12, which has no name yet
    marked = rally.evaluate("focus")
    assert _times(rally)[marked] == pytest.approx(10.5, abs=FRAME)
    rally.keyboard.press("1")
    assert _named(rally)[marked] == "p1"
    rally.wait_for_function("isOpen(items[focus]) && loopFrom !== null")


def test_a_named_touch_plays_on_until_l_loops_it(rally: Page) -> None:
    rally.evaluate("() => { for (const item of items) item.player = 'p1'; rallies[0].checked = true; rallies[0].winner = 'near'; rallies[0].how = 'kill'; focusOn(1); }")
    rally.wait_for_function(PLAYS_ON)
    rally.keyboard.press("2")
    rally.wait_for_function(PLAYS_ON)
    assert rally.evaluate("[focus, video.currentTime >= items[1].t - 0.1]") == [1, True]
    rally.keyboard.press("l")
    assert _is_looping(rally)


# ---- The timeline

def test_a_long_rally_scrolls_and_a_short_one_fills_the_timeline(rally: Page) -> None:
    wide = rally.evaluate("[bar.offsetWidth, viewWidth()]")
    assert wide[0] == pytest.approx((LONG[1] - LONG[0]) * PIXELS_PER_SECOND, abs=1)
    assert wide[0] > 2 * wide[1]
    _show(rally, 2)
    short = rally.evaluate("[bar.offsetWidth, viewWidth()]")
    assert short[0] == pytest.approx(short[1], abs=1)


def test_the_timeline_goes_to_the_touch_being_named(rally: Page) -> None:
    rally.evaluate("focusOn(5)")
    _settle(rally)
    expect(_markers(rally).nth(5)).to_be_in_viewport(ratio=1)


def test_zooming_by_button_key_and_pinch(rally: Page) -> None:
    width = "bar.offsetWidth"
    usual = rally.evaluate(width)
    rally.click("#zoomIn")
    assert rally.evaluate(width) > usual
    rally.keyboard.press("-")
    assert rally.evaluate(width) == pytest.approx(usual, rel=0.01)
    rally.hover("#barView")
    rally.keyboard.down("Control")
    rally.mouse.wheel(0, -40)
    rally.keyboard.up("Control")
    rally.wait_for_function(f"{width} > {usual * 1.2}")
    rally.click("#zoomFit")
    assert rally.evaluate(width) == pytest.approx(rally.evaluate("viewWidth()"), abs=1)
    rally.click("#zoomFit")
    assert rally.evaluate(width) == pytest.approx(usual, abs=1)


def test_scrolling_looks_along_the_timeline(rally: Page) -> None:
    _settle(rally)
    rally.evaluate("stopPlaying()")
    before = rally.evaluate("barView.scrollLeft")
    rally.hover("#barView")
    rally.mouse.wheel(0, 500)
    rally.wait_for_function(f"barView.scrollLeft > {before + 400}")


def test_the_timeline_follows_the_video_as_it_plays(rally: Page) -> None:
    rally.evaluate("focusOn(0)")
    _settle(rally)
    edge = rally.evaluate("rallies[0].start + (barView.scrollLeft + viewWidth()) / PIXELS_PER_SECOND")
    _seek(rally, edge - 0.5)
    rally.keyboard.press("Space")
    rally.wait_for_function(f"video.currentTime > {edge + 0.3}")
    assert rally.evaluate("isInView(barX(video.currentTime))")


def test_touches_close_together_stack_and_can_each_be_picked(rally: Page) -> None:
    time = _times(rally)[3]
    rally.evaluate("focusOn(3)")
    _press_and_save(rally, "1")
    _seek(rally, time)
    _press_and_save(rally, "a")
    _press_and_save(rally, "o")
    rally.evaluate("focusOn(3)")
    _settle(rally)
    spike, block = _markers(rally).nth(3).bounding_box(), _markers(rally).nth(4).bounding_box()
    assert spike["y"] + spike["height"] <= block["y"]
    _markers(rally).nth(4).click()
    assert rally.evaluate("focus") == 4
    _markers(rally).nth(3).click()
    assert rally.evaluate("focus") == 3
    alone = _markers(rally).nth(2).evaluate("(node) => node.style.top")
    assert alone == "50%"
    _reload(rally)
    assert _named(rally)[3:5] == ["p1", "other_team"]


# ---- The ball's tail

def test_the_ball_has_a_tail_that_can_be_hidden(rally: Page) -> None:
    has_ink = ("(() => { const c = document.getElementById('ballTail');"
               " return c.getContext('2d').getImageData(0, 0, c.width, c.height).data.some((value) => value > 0); })()")
    rally.wait_for_function("ballPath.length > 0")
    _seek(rally, HITS[LONG][1] + 0.3)
    rally.wait_for_function(has_ink)
    tail = rally.evaluate("tailAt(video.currentTime).map((seen) => seen[1])")
    assert tail[0] > min(tail) < tail[-1]  # there and back: the bend shows
    rally.keyboard.press("b")
    rally.wait_for_function(f"!{has_ink}")
    rally.click("#tailToggle")
    rally.wait_for_function(has_ink)
    _seek(rally, 16.0)  # the ball isn't seen here
    rally.wait_for_function(f"!{has_ink}")


def test_only_a_way_that_was_worked_out_is_drawn_where_the_ball_was_hidden(rally: Page) -> None:
    # Bug: the sightings either side were joined with a level dashed line, though the ball had bounced off the floor.
    ink_between = """([top, bottom]) => {
        const canvas = document.getElementById("ballTail");
        const { scale, left, top: above } = pictureBox();
        const sharpness = canvas.width / video.clientWidth;
        const [x, y, width, height] = [left + 620 * scale, above + top * scale, 60 * scale, (bottom - top) * scale]
            .map((length) => Math.round(length * sharpness));
        return canvas.getContext("2d").getImageData(x, y, width, height).data.some((value) => value > 0);
    }"""
    rally.wait_for_function("ballPath.length > 0")
    _seek(rally, 16.0)
    rally.evaluate("""() => {
        ballPath = [[15.6, 590, 300], [15.63, 600, 330], [15.9, 700, 330], [15.93, 710, 300]];
        hiddenPaths = [];
        tailDrawn = "";
    }""")
    rally.wait_for_function("tailDrawn !== ''")
    assert not rally.evaluate(ink_between, [200, 700])
    rally.evaluate("hiddenPaths = [[[15.63, 600, 330], [15.76, 650, 600], [15.9, 700, 330]]]; tailDrawn = ''")
    rally.wait_for_function("tailDrawn !== ''")
    assert rally.evaluate(ink_between, [500, 700])
    assert not rally.evaluate(ink_between, [200, 340])


# ---- Buttons and layout

def test_buttons_line_up_and_other_team_sits_apart(rally: Page) -> None:
    sizes = rally.evaluate("[...document.querySelectorAll('#touchStep button')].filter((node) => node.offsetWidth)"
                           ".map((node) => ({ width: node.offsetWidth, height: node.offsetHeight, wide: node.classList.contains('wide') }))")
    assert len({size["height"] for size in sizes}) == 1
    assert len({size["width"] for size in sizes if not size["wide"]}) == 1
    assert len({size["width"] for size in sizes if size["wide"]}) == 1
    boxes = [button.bounding_box() for button in rally.locator("#choices button").all()]
    row_gap = boxes[2]["y"] - (boxes[0]["y"] + boxes[0]["height"])
    team_gap = rally.locator("#otherTeam").bounding_box()["y"] - (boxes[-1]["y"] + boxes[-1]["height"])
    assert team_gap > 2 * row_gap


def test_the_next_buttons_slide_up_and_can_be_scrolled_back(rally: Page) -> None:
    rally.set_viewport_size({"width": 1440, "height": 640})
    rally.wait_for_timeout(200)  # the page lays itself out again
    top = "document.getElementById('{}').getBoundingClientRect().top"
    first = rally.evaluate(top.format("touchStep"))
    rally.click("#touchesDone")
    rally.wait_for_function(f"Math.abs({top.format('resultStep')} - {first}) < 3")
    rally.wait_for_timeout(450)
    rally.locator('#howChoices button').first.click()
    rally.wait_for_function(f"Math.abs({top.format('winnerStep')} - {first}) < 3")
    rally.hover(".side")
    rally.mouse.wheel(0, -2000)
    rally.wait_for_function(f"Math.abs({top.format('touchStep')} - {first}) < 3")


@pytest.mark.parametrize("height", [640, 800, 1000])
def test_the_page_fits_the_window(rally: Page, height: int) -> None:
    rally.set_viewport_size({"width": 1440, "height": height})
    rally.wait_for_timeout(200)
    assert rally.evaluate("document.documentElement.scrollHeight") <= height
    for part in ("#video", "#barView", "#zoomFit"):
        expect(rally.locator(part)).to_be_in_viewport(ratio=1)


def test_a_nickname_shows_on_the_button_and_the_ball(rally: Page, match: Match) -> None:
    path = match.review / "roster.json"
    roster = json.loads(path.read_text())
    roster["players"][0]["nickname"] = "purple shorts"
    path.write_text(json.dumps(roster))
    _reload(rally)
    named = f"{roster['players'][0]['name']} (purple shorts)"
    expect(rally.locator("#choices button").first.locator(".label")).to_have_text(named)
    rally.evaluate("focusOn(0)")
    _press_and_save(rally, "1")
    rally.evaluate("focusOn(0)")
    expect(rally.locator("#ballName")).to_have_text(named)


def test_the_other_teams_touches_have_their_own_colour(rally: Page) -> None:
    markers = rally.locator("#bar .marker")
    rally.keyboard.press("1")
    rally.keyboard.press("o")
    expect(markers.nth(0)).not_to_have_class(re.compile("theirs"))
    expect(markers.nth(1)).to_have_class(re.compile("theirs"))
    ours, theirs = (markers.nth(place).evaluate("(marker) => getComputedStyle(marker).backgroundColor") for place in (0, 1))
    assert ours != theirs


def test_the_rally_list_stays_in_order_with_the_current_one_at_the_top(rally: Page) -> None:
    rows = rally.locator("#rallyList li")
    rally.add_style_tag(content="#rallyList { max-height: 40px; }")
    rally.evaluate("() => { rallies[0].checked = true; rallies[0].winner = 'near'; rallies[0].how = 'kill'; showRally(1); }")
    expect(rows).to_have_text([re.compile(f"^Rally {number}") for number in (1, 2, 3)])
    above = "(row) => row.getBoundingClientRect().top - row.parentElement.getBoundingClientRect().top"
    assert abs(rows.nth(1).evaluate(above)) <= 2
    rally.evaluate("() => { document.getElementById('rallyList').scrollTop = 0; drawStrip(); }")
    assert rally.evaluate("document.getElementById('rallyList').scrollTop") == 0  # scrolled by hand: it stays


def _open_the_last_rally_with_a_serve_only(rally: Page) -> None:
    """The second rally's winner serves the third, so by then the named team's side is known."""
    _show(rally, 1)
    rally.click("#touchesDone")
    rally.keyboard.press("n")
    rally.keyboard.press("1")
    expect(rally.locator("#progress")).to_contain_text("Rally 3 of 3 · 1 done")
    for _ in HITS[SHORT][1:]:
        rally.evaluate("focusOn(1)")
        _press_and_save(rally, "Delete")
    rally.evaluate("focusOn(0)")
    _press_and_save(rally, "1")
    rally.wait_for_function("choosingResult")


def test_a_serve_error_is_one_press(rally: Page) -> None:
    _open_the_last_rally_with_a_serve_only(rally)
    rally.keyboard.press("4")
    rally.wait_for_function("rallies[2].how === 'serve_error' && rallies[2].winner === 'far' && !finishing")


@pytest.mark.parametrize(("next_serve", "is_asked"), [("near", False), ("far", True), (None, True)])
def test_who_won_is_asked_unless_the_touches_and_the_next_serve_agree(rally: Page, next_serve: str | None, is_asked: bool) -> None:
    rally.click("#touchesDone")
    rally.evaluate("async (guess) => { await guessesUnderWay; Object.assign(rallies[0], { guess, winnerByHow: { kill: 'near' } }); }", next_serve)
    rally.keyboard.press("1")
    if is_asked:
        expect(rally.locator("#winnerTitle")).to_have_text("Kill: who won the point?")
        expect(rally.locator("#howChoices button.picked")).to_contain_text("Kill")
        assert not rally.evaluate("rallies[0].winner")
        if next_serve:  # they disagree, so neither is suggested
            expect(rally.locator("#winnerStep button.guess")).to_have_count(0)
            rally.keyboard.press("f")
        else:
            expect(rally.locator("#winnerStep button.guess")).to_contain_text("Near side")
            rally.keyboard.press("Enter")
    rally.wait_for_function("winner => rallies[0].how === 'kill' && rallies[0].winner === winner && current === 1", arg=next_serve or "near")


def test_a_winner_worked_out_wrongly_is_asked_for_after_undo(rally: Page) -> None:
    _open_the_last_rally_with_a_serve_only(rally)
    rally.keyboard.press("4")
    rally.wait_for_function("rallies[2].winner === 'far' && !finishing")
    rally.keyboard.press("ControlOrMeta+z")
    rally.wait_for_function("choosingResult && current === 2 && !rallies[2].winner && savesLeft === 0")
    rally.keyboard.press("4")
    expect(rally.locator("#howChoices button.picked")).to_contain_text("Serve error")
    rally.keyboard.press("n")
    rally.wait_for_function("rallies[2].how === 'serve_error' && rallies[2].winner === 'near'")


def _forget_where_people_stand(rally: Page, monkeypatch: pytest.MonkeyPatch) -> None:
    """Which side is ours is then only known from earlier winners."""
    monkeypatch.setattr("vball_footage.editor.our_sides_seen", lambda spans, *_: [None] * len(spans))
    rally.reload()
    _wait_for_page(rally)


def test_s_labels_a_whole_missed_serve(rally: Page, match: Match, monkeypatch: pytest.MonkeyPatch) -> None:
    _forget_where_people_stand(rally, monkeypatch)
    rally.keyboard.press("1")
    rally.keyboard.press("s")
    expect(rally.locator("#winnerTitle")).to_contain_text("Serve error: who won the point?")  # nothing says yet which side is ours
    rally.keyboard.press("f")
    rally.wait_for_function("current === 1 && !finishing && !choosingResult")
    rally.keyboard.press("o")
    rally.keyboard.press("s")  # they served, as the far side won the rally before: this time the point is known to be ours
    rally.wait_for_function("current === 2 && !finishing && savesLeft === 0")
    assert rally.evaluate("[rallies[1].how, rallies[1].winner]") == ["serve_error", "near"]
    saved = json.loads((match.review / "touches.json").read_text())["touches"]
    assert [touch["player"] for touch in saved if touch["t"] < LONG[1]] == ["p1"]
    assert [touch["player"] for touch in saved if touch["t"] > LONG[1]] == ["other_team"]


def test_a_serve_error_is_offered_only_until_someone_else_touches_it(rally: Page) -> None:
    rally.keyboard.press("1")
    expect(rally.locator("#serveError")).to_be_visible()
    rally.keyboard.press("2")
    expect(rally.locator("#serveError")).to_be_hidden()
    rally.keyboard.press("s")
    assert _named(rally)[:3] == ["p1", "p2", "unnamed"]
    assert not rally.evaluate("choosingResult")


def test_one_undo_brings_back_the_touches_a_serve_error_left_out(rally: Page, monkeypatch: pytest.MonkeyPatch) -> None:
    _forget_where_people_stand(rally, monkeypatch)
    rally.keyboard.press("1")
    before = _named(rally)
    rally.keyboard.press("s")
    expect(rally.locator("#winnerTitle")).to_contain_text("Serve error")
    rally.keyboard.press("ControlOrMeta+z")
    rally.wait_for_function("!choosingResult && savesLeft === 0")
    assert _named(rally) == before


def test_an_ending_clicked_before_the_touches_are_done_keeps_them(rally: Page, match: Match) -> None:
    times = _times(rally)
    rally.click("#howChoices button[data-how=kill]")
    expect(rally.locator("#winnerTitle")).to_have_text("Kill: who won the point?")
    rally.keyboard.press("1")  # still names the server
    assert _named(rally) == ["p1"] + ["unnamed"] * (len(times) - 1)
    rally.click("#far")
    rally.wait_for_function("rallies[0].winner === 'far' && savesLeft === 0")
    saved = json.loads((match.review / "rally_outcomes.json").read_text())
    assert [(each["winner"], each["how"]) for each in saved["rallies"]] == [("far", "kill")]
    assert rally.evaluate("[current, choosingResult, rallies[0].checked]") == [0, False, False]
    assert _times(rally) == times
    rally.wait_for_function("document.querySelector('.side').scrollTop === 0")  # back to the touches
    for _ in times[1:]:
        rally.keyboard.press("2")
    rally.wait_for_function("current === 1 && !finishing")
    assert rally.evaluate("[rallies[0].winner, rallies[0].how, rallies[0].checked, rallies[0].touches.length]") == ["far", "kill", True, len(times)]


@pytest.mark.parametrize("picks", [["#near", "#howChoices button[data-how=block]"], ["#howChoices button[data-how=block]", "#near"], ["#replayed"]])
def test_done_takes_the_ending_clicked_before_it(rally: Page, picks: list[str]) -> None:
    for pick in picks:
        rally.click(pick)
    rally.wait_for_function("rallies[0].winner && savesLeft === 0")
    assert rally.evaluate("current") == 0
    rally.keyboard.press("d")
    rally.wait_for_function("current === 1 && !finishing && rallies[0].checked")
    assert rally.evaluate("[rallies[0].winner, rallies[0].how]") == (["none", "replayed"] if picks == ["#replayed"] else ["near", "block"])


def test_how_it_ended_alone_is_kept_until_the_touches_are_done(rally: Page) -> None:
    rally.click("#howChoices button[data-how=ace]")
    rally.keyboard.press("ArrowRight")
    rally.keyboard.press("d")
    expect(rally.locator("#winnerTitle")).to_have_text("Ace: who won the point?")
    rally.keyboard.press("n")
    rally.wait_for_function("current === 1 && rallies[0].how === 'ace' && rallies[0].winner === 'near'")


def test_the_ending_of_a_finished_rally_changes_with_one_click(rally: Page) -> None:
    for key in ("d", "n", "1"):
        rally.keyboard.press(key)
    rally.wait_for_function("current === 1 && !finishing")
    _show(rally, 0)
    rally.click("#howChoices button[data-how=block]")
    rally.wait_for_function("rallies[0].how === 'block' && rallies[0].winner === 'near' && !finishing")


def test_an_early_ending_can_be_undone_and_a_failed_save_is_taken_back(rally: Page) -> None:
    rally.route("**/api/outcomes", lambda route: route.abort() if route.request.method == "PUT" else route.continue_())
    rally.click("#howChoices button[data-how=kill]")
    rally.click("#near")
    expect(rally.locator("#guessNote")).to_contain_text("Not saved")
    expect(rally.locator("#guessNote")).to_be_in_viewport()
    rally.wait_for_function("!rallies[0].winner && !undoSteps.length")
    rally.unroute("**/api/outcomes")
    rally.click("#howChoices button[data-how=kill]")
    rally.wait_for_function("rallies[0].winner === 'near' && savesLeft === 0")
    rally.keyboard.press("ControlOrMeta+z")
    rally.wait_for_function("!rallies[0].winner && !choosingResult && savesLeft === 0")
    expect(rally.locator("#resultStep button.picked")).to_have_count(0)
