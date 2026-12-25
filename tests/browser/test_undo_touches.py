"""Label rallies: Cmd+Z takes back the last change to a touch or a result, and Shift+Cmd+Z puts it back."""

import json
from collections.abc import Callable

import pytest
from conftest import Match
from playwright.sync_api import Page, expect

Labels = dict[str, object]


@pytest.fixture
def rally(page: Page, match: Match) -> Page:
    page.goto(match.rallies_page)
    page.wait_for_url("**/rallies?*step=rallies*")
    page.wait_for_function("items.length > 0 && video.readyState >= 2")
    page.wait_for_selector(".guide .now")
    return page


def _labels(page: Page) -> Labels:
    return page.evaluate("({ rally: current, focus, times: items.map((item) => item.t),"
                         " players: items.map((item) => item.player ?? 'unnamed'), winner: rallies[current].winner })")


def _settled(page: Page) -> None:
    page.wait_for_function("savesLeft === 0 && !finishing")


def _press(page: Page, key: str) -> None:
    page.keyboard.press(key)
    _settled(page)


def _seek(page: Page, time: float) -> None:
    page.evaluate("async (time) => { stopPlaying(); video.currentTime = time;"
                  " while (video.seeking) await new Promise((next) => setTimeout(next, 10)); }", time)


def _add(page: Page) -> None:
    _seek(page, 20.5)
    _press(page, "a")


def _move(page: Page) -> None:
    _seek(page, 20.5)
    _press(page, "m")


@pytest.mark.parametrize("change", [lambda page: _press(page, "1"), lambda page: _press(page, "Delete"), _add, _move],
                         ids=["name", "remove", "add", "move"])
def test_undo_and_redo_a_change_to_a_touch(rally: Page, change: Callable[[Page], None]) -> None:
    rally.evaluate("focusOn(2)")
    before = _labels(rally)
    change(rally)
    changed = _labels(rally)
    assert changed != before
    _press(rally, "ControlOrMeta+z")
    assert _labels(rally) == before
    _press(rally, "ControlOrMeta+Shift+z")
    assert (_labels(rally)["times"], _labels(rally)["players"]) == (changed["times"], changed["players"])


def test_undo_goes_back_one_change_at_a_time_and_is_saved(rally: Page) -> None:
    start = _labels(rally)
    _press(rally, "1")
    named = _labels(rally)
    _press(rally, "Delete")
    _press(rally, "ControlOrMeta+z")
    assert _labels(rally) == named
    _press(rally, "ControlOrMeta+z")
    assert _labels(rally) == start
    _press(rally, "ControlOrMeta+z")
    expect(rally.locator("#touchTitle")).to_have_text("Nothing to undo.")
    rally.reload()
    rally.wait_for_function("items.length > 0")
    assert _labels(rally)["players"] == start["players"]


def test_undo_opens_the_rally_just_finished_with_its_touches_and_no_result(rally: Page, match: Match) -> None:
    _press(rally, "1")
    named = _labels(rally)
    _press(rally, "d")
    _press(rally, "n")
    rally.locator("#howChoices button").first.click()
    rally.wait_for_function("current === 1 && !finishing")
    _press(rally, "ControlOrMeta+z")
    undone = _labels(rally)
    assert (undone["rally"], undone["times"], undone["players"], undone["winner"]) == (0, named["times"], named["players"], None)
    assert rally.evaluate("choosingResult && pickedWinner") == "near"
    assert not rally.evaluate("rallies[0].checked")
    rally.wait_for_function("savesLeft === 0")
    saved = [json.loads((match.review / name).read_text()) for name in ("rally_outcomes.json", "touches.json")]
    assert saved[0]["rallies"] == []
    assert saved[1]["checked"] == []


def test_undo_pressed_while_a_finished_rally_is_being_saved_still_counts(rally: Page) -> None:
    _press(rally, "d")
    _press(rally, "n")
    rally.locator("#howChoices button").first.click()
    assert rally.evaluate("finishing")
    rally.keyboard.press("ControlOrMeta+z")
    rally.wait_for_function("!finishing && savesLeft === 0 && current === 0 && !rallies[0].winner")


def test_a_new_change_forgets_what_was_undone(rally: Page) -> None:
    _press(rally, "1")
    _press(rally, "ControlOrMeta+z")
    _press(rally, "2")
    changed = _labels(rally)
    _press(rally, "ControlOrMeta+Shift+z")
    assert _labels(rally) == changed


def test_a_removed_touch_can_still_be_taken_back_after_a_reload(rally: Page) -> None:
    rally.evaluate("focusOn(2)")
    before = _labels(rally)["players"]
    _press(rally, "1")
    named = _labels(rally)["players"]
    _press(rally, "Delete")
    rally.reload()
    rally.wait_for_function("items.length > 0 && video.readyState >= 2")
    _press(rally, "ControlOrMeta+z")
    assert _labels(rally)["players"] == named
    _press(rally, "ControlOrMeta+z")
    assert _labels(rally)["players"] == before


def test_undo_kept_over_a_reload_leaves_labels_changed_elsewhere_alone(rally: Page, match: Match) -> None:
    _press(rally, "1")
    path = match.review / "touches.json"
    changed = json.loads(path.read_text())
    changed["touches"][0]["player"] = "p2"
    rally.goto("about:blank")
    path.write_text(json.dumps(changed))
    rally.goto(match.rallies_page)
    rally.wait_for_url("**/rallies?*step=rallies*")
    rally.wait_for_function("items.length > 0 && video.readyState >= 2")
    _press(rally, "ControlOrMeta+z")
    assert json.loads(path.read_text()) == changed


def test_the_words_for_adding_a_touch_name_its_key(rally: Page) -> None:
    for _ in range(rally.evaluate("items.length")):
        _press(rally, "1")
    expect(rally.locator("#touchTitle")).to_contain_text("Press A at any that was missed")
