"""Label rallies, filling in: the rally plays on through the touches we're sure of and names them, and stops at the rest."""

import pytest
from conftest import Match
from playwright.sync_api import Page, expect

SURE, UNSURE = 0.96, 0.3
WAIT_MS = 15000


@pytest.fixture
def rally(page: Page, match: Match) -> Page:
    page.goto(match.rallies_page)
    page.wait_for_url("**/rallies?*step=rallies*")
    page.wait_for_function("items.length > 0 && video.readyState >= 2")
    return page


def _guess(page: Page, chances: list[float]) -> None:
    """Our two players take turns at these touches, each guessed with this chance."""
    page.evaluate("""(chances) => {
        const rally = rallies[current];
        rally.proposed = chances.map((chance, index) => ({ t: rally.start + 0.5 + index, chance, chance_of_second: chance,
                                                           choices: index % 2 ? ['p2', 'p1'] : ['p1', 'p2'] }));
        rally.end = rally.start + 0.5 + chances.length;
        isTheirTurn = () => false;
        showRally(current);
        stopPlaying();
    }""", chances)


def _fill(page: Page) -> None:
    page.keyboard.press("p")
    page.evaluate("focusOn(0)")


def _named(page: Page) -> list[str]:
    return page.evaluate("items.map((item) => item.player === undefined ? item.expected ? `${item.expected}?` : '' : item.player)")


def test_it_is_off_until_asked_for_and_then_stays_on(rally: Page) -> None:
    toggle = rally.locator("#fillToggle")
    expect(toggle).to_have_attribute("aria-pressed", "false")
    rally.keyboard.press("p")
    expect(toggle).to_have_attribute("aria-pressed", "true")
    rally.reload()
    expect(toggle).to_have_attribute("aria-pressed", "true")


def test_it_fills_in_sure_touches_and_stops_at_one_it_is_not_sure_of(rally: Page, match: Match) -> None:
    _guess(rally, [SURE, SURE, UNSURE, SURE])
    _fill(rally)
    rally.wait_for_function("focus === 2 && video.currentTime > items[2].t", timeout=WAIT_MS)
    assert _named(rally) == ["p1?", "p2?", "", ""]
    assert not match.saved_touches().get("touches")  # not labels yet
    expect(rally.locator("#touchTitle")).to_contain_text("Touch 3 of 4")


def test_what_was_filled_in_is_saved_once_the_touches_are_done(rally: Page, match: Match) -> None:
    _guess(rally, [SURE, SURE])
    _fill(rally)
    rally.wait_for_function("choosingResult && savesLeft === 0", timeout=WAIT_MS)
    assert [touch["player"] for touch in match.saved_touches()["touches"]] == ["p1", "p2"]
    rally.keyboard.press("ControlOrMeta+z")
    rally.wait_for_function("!choosingResult && savesLeft === 0")
    assert match.saved_touches()["touches"] == []
    assert _named(rally) == ["p1?", "p2?"]


def test_a_key_just_after_a_touch_went_by_corrects_that_touch(rally: Page) -> None:
    _guess(rally, [SURE, SURE, UNSURE])
    _fill(rally)
    rally.wait_for_function("lastPassed === items[1]", timeout=WAIT_MS)
    rally.keyboard.press("1")
    assert _named(rally) == ["p1?", "p1", ""]


def test_a_key_while_a_touch_loops_names_that_touch(rally: Page) -> None:
    # A loop starts well before its touch, which must not pass for the moment after the touch before.
    _guess(rally, [SURE, UNSURE, UNSURE])
    _fill(rally)
    rally.wait_for_function("focus === 1 && video.currentTime > items[1].t", timeout=WAIT_MS)
    rally.wait_for_function("video.currentTime < items[1].t - 0.5", timeout=WAIT_MS)
    rally.keyboard.press("1")
    assert _named(rally) == ["p1?", "p1", ""]


def test_done_leaves_out_touches_after_the_ball_was_dead(rally: Page, match: Match) -> None:
    _guess(rally, [SURE, SURE, SURE, SURE])
    _fill(rally)
    rally.wait_for_function("lastPassed === items[1]", timeout=WAIT_MS)
    rally.keyboard.press("d")
    rally.wait_for_function("choosingResult && savesLeft === 0")
    assert [touch["player"] for touch in match.saved_touches()["touches"]] == ["p1", "p2"]


def test_with_it_off_a_sure_touch_still_waits(rally: Page) -> None:
    _guess(rally, [SURE, SURE])
    rally.evaluate("focusOn(0)")
    rally.wait_for_function("video.currentTime > items[0].t + 0.5", timeout=WAIT_MS)
    assert _named(rally) == ["", ""]


def test_l_loops_a_touch_that_would_have_gone_by(rally: Page) -> None:
    _guess(rally, [SURE, SURE])
    _fill(rally)
    rally.wait_for_function("focus === 1 && lastPassed === null", timeout=WAIT_MS)
    rally.keyboard.press("l")
    expect(rally.locator("#loopToggle")).to_contain_text("Looping touch 2")
    rally.wait_for_function("video.currentTime < items[1].t - 0.5", timeout=WAIT_MS)
    assert _named(rally) == ["p1?", ""]


def test_a_touch_added_while_playing_on_waits_for_its_name_without_looping(rally: Page) -> None:
    _guess(rally, [SURE, SURE])
    _fill(rally)
    rally.wait_for_function("lastPassed === items[0]", timeout=WAIT_MS)
    rally.keyboard.press("a")
    rally.wait_for_function("savesLeft === 0 && !isPassing && focus === 1 && items.length === 3")
    expect(rally.locator("#loopToggle")).to_contain_text("Loop touch 2")
    rally.keyboard.press("2")
    rally.wait_for_function("choosingResult", timeout=WAIT_MS)
    assert _named(rally) == ["p1", "p2", "p1"]  # the last guess was p2, who has just touched it


def test_a_touch_right_after_another_is_never_filled_in(rally: Page) -> None:
    _guess(rally, [SURE, SURE, SURE])
    rally.evaluate("rallies[current].proposed[1].t = rallies[current].proposed[0].t + 0.4; showRally(current)")
    _fill(rally)
    rally.wait_for_function("focus === 1 && video.currentTime > items[1].t + 0.5", timeout=WAIT_MS)
    assert _named(rally) == ["p1?", "", ""]


def test_it_stops_where_the_ball_says_the_other_side_and_says_so(rally: Page) -> None:
    _guess(rally, [SURE, SURE, SURE])
    rally.evaluate("items[0].ball_says = 'theirs'; items[2].ball_says = 'theirs'")  # never said of the serve
    _fill(rally)
    rally.wait_for_function("focus === 2 && video.currentTime > items[2].t", timeout=WAIT_MS)
    assert _named(rally) == ["p1?", "p2?", ""]
    rally.evaluate("drawBallName()")  # the label sits on the ball ring, which this made-up match may not show at this moment
    expect(rally.locator("#ballName")).to_contain_text("ball on their side")


def test_with_filling_off_the_ball_says_nothing(rally: Page) -> None:
    _guess(rally, [SURE, SURE])
    rally.evaluate("items[1].ball_says = 'theirs'; focusOn(1)")
    expect(rally.locator("#ballName")).not_to_contain_text("side")


def _mark_over(page: Page, index: int) -> None:
    page.evaluate("(index) => { items[index].over = 0.9; focusOn(0); }", index)


def test_it_stops_where_the_ball_may_be_dead_and_asks_who_touched_it_like_anywhere_else(rally: Page) -> None:
    _guess(rally, [SURE, SURE, SURE])
    _mark_over(rally, 2)
    _fill(rally)
    rally.wait_for_function("focus === 2 && video.currentTime > items[2].t", timeout=WAIT_MS)
    assert _named(rally) == ["p1?", "p2?", ""]
    expect(rally.locator("#touchTitle")).to_have_text("Touch 3 of 3: who touched it?")
    expect(rally.locator("#choices button.guess")).to_have_count(1)
    rally.keyboard.press("Enter")
    rally.wait_for_function("items[2].player === 'p1'")


def _filled_three(page: Page) -> None:
    """Three sure touches filled in, stopped at a fourth."""
    _guess(page, [SURE, SURE, SURE, UNSURE])
    _fill(page)
    page.wait_for_function("focus === 3 && video.currentTime > items[3].t", timeout=WAIT_MS)
    assert _named(page) == ["p1?", "p2?", "p1?", ""]


def test_correcting_a_touch_works_the_later_filled_names_out_again_and_one_undo_puts_them_back(rally: Page) -> None:
    _filled_three(rally)
    rally.evaluate("focusOn(1)")
    rally.keyboard.press("1")
    assert _named(rally) == ["p1?", "p1", "p2?", ""]
    rally.keyboard.press("ControlOrMeta+z")
    rally.wait_for_function("savesLeft === 0")
    assert _named(rally) == ["p1?", "p2?", "p1?", ""]
    rally.keyboard.press("ControlOrMeta+Shift+z")
    rally.wait_for_function("savesLeft === 0")
    assert _named(rally) == ["p1?", "p1", "p2?", ""]


def test_removing_a_touch_works_the_later_filled_names_out_again(rally: Page) -> None:
    _filled_three(rally)
    rally.evaluate("focusOn(1); removeTouch()")
    assert _named(rally) == ["p1?", "p2?", ""]


def test_a_correction_never_changes_a_name_a_person_gave(rally: Page) -> None:
    _filled_three(rally)
    rally.evaluate("focusOn(2)")
    rally.keyboard.press("1")
    rally.evaluate("focusOn(1)")
    rally.keyboard.press("1")
    assert _named(rally) == ["p1?", "p1", "p1", ""]


def test_a_correction_asks_again_at_a_name_it_is_no_longer_sure_of(rally: Page) -> None:
    _filled_three(rally)
    rally.evaluate("items[2].chance_of_second = 0.3; focusOn(1)")
    rally.keyboard.press("1")
    assert _named(rally) == ["p1?", "p1", "", ""]
    rally.wait_for_function("focus === 2")


def test_names_left_while_guesses_were_coming_are_worked_out_again_as_filling_passes(rally: Page) -> None:
    _filled_three(rally)
    rally.evaluate("guessingAfterClips = {}; focusOn(0)")
    rally.keyboard.press("2")
    assert _named(rally) == ["p2", "", "p1?", ""]
    rally.evaluate("guessingAfterClips = null; focusOn(1)")
    rally.wait_for_function("focus === 3", timeout=WAIT_MS)
    assert _named(rally) == ["p2", "p1?", "p2?", ""]
