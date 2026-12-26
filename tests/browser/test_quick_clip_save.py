"""Edit rally closes as soon as its save is in, while the guesses are still being worked out again."""

import json
import time
from typing import TYPE_CHECKING

import pytest

pytest.importorskip("playwright")
from conftest import BLOCKED, LONG, SHORT, Match
from playwright.sync_api import expect

from vball_footage import editor
from vball_footage.touch_guesses import TouchGuesser

if TYPE_CHECKING:
    from playwright.sync_api import Page, Route

GUESSES = ("**/api/outcomes", "**/api/touches")


def _open(page: "Page", match: Match) -> None:
    page.goto(match.rallies_page)
    page.wait_for_url("**/rallies?*step=rallies*")
    page.wait_for_function("rallies.length > 0 && items.length > 0 && video.readyState >= 2")


def _hold(page: "Page", *patterns: str, method: str = "GET") -> "list[Route]":
    held: list[Route] = []
    for pattern in patterns:
        page.route(pattern, lambda route: held.append(route) if route.request.method == method else route.fallback())
    return held


def _edit(page: "Page") -> None:
    page.keyboard.press("x")
    page.wait_for_function("trimDialog.open && trimVideo.readyState >= 2")


def _trim_end(page: "Page", time: float) -> None:
    _edit(page)
    page.evaluate("(time) => moveTrim(trim.parts[0], 'end', time)", time)
    page.keyboard.press("Enter")


def _let_go(page: "Page", held: "list[Route]") -> None:
    for route in list(held):
        route.continue_()
    page.wait_for_function("!guessingAfterClips")


def _wait_until_held(page: "Page", held: "list[Route]", count: int) -> None:
    for _ in range(100):
        if len(held) >= count:
            return
        page.wait_for_timeout(20)
    pytest.fail(f"only {len(held)} of {count} requests were made")


@pytest.mark.parametrize(("key", "rallies"), [("Enter", 3), ("x", 2)])
def test_the_editor_closes_while_the_guesses_are_still_being_made(page: "Page", match: Match, key: str, rallies: int) -> None:
    _open(page, match)
    held = _hold(page, *GUESSES)
    _edit(page)
    page.keyboard.press("ArrowLeft")
    page.keyboard.press(key)
    expect(page.locator("#trimDialog")).to_be_hidden()
    expect(page.locator("main")).to_have_class("guessing")
    assert page.evaluate("""() => {  // the line that says so was once under the step bar, where nobody could see it
      const main = document.querySelector("main"), bar = document.querySelector(".guide");
      return main.getBoundingClientRect().top + parseFloat(getComputedStyle(main, "::before").top) >= bar.getBoundingClientRect().bottom;
    }""")
    assert page.evaluate("rallies.length") == rallies
    assert len(json.loads((match.review / "spans.json").read_text())["spans"]) == rallies
    _wait_until_held(page, held, 2)
    _let_go(page, held)
    expect(page.locator("main")).not_to_have_class("guessing")


@pytest.mark.parametrize(("key", "button", "says"), [("Enter", "#trimSave", "Saving…"), ("x", "#notAClip", "Removing…")])
def test_it_says_at_once_that_it_is_saving_and_nothing_else_is_heard_meanwhile(page: "Page", match: Match, key: str, button: str, says: str) -> None:
    _open(page, match)
    before = (match.review / "spans.json").read_text()
    held = _hold(page, "**/api/rallies", method="PUT")
    _edit(page)
    page.keyboard.press("ArrowLeft")
    page.keyboard.press(key)
    expect(page.locator(button)).to_contain_text(says)
    for _ in range(3):
        page.keyboard.press("Escape")
        page.keyboard.press(key)
    expect(page.locator("#trimDialog")).to_be_visible()
    expect(page.locator("#trimCancel")).to_be_disabled()
    _wait_until_held(page, held, 1)
    assert len(held) == 1
    held.pop().abort()
    expect(page.locator("#trimNote")).to_contain_text("Not saved")
    expect(page.locator("#trimCancel")).to_be_enabled()
    expect(page.locator("#trimSave")).to_have_text("Save ↵")
    assert (match.review / "spans.json").read_text() == before
    assert page.evaluate("[rallies.length, undoSteps.length, rallies[0].end]") == [3, 0, LONG[1]]
    page.unroute("**/api/rallies")
    page.keyboard.press("Enter")
    expect(page.locator("#trimDialog")).to_be_hidden()


def test_a_touch_named_before_the_guesses_come_is_kept(page: "Page", match: Match) -> None:
    _open(page, match)
    held = _hold(page, *GUESSES)
    _trim_end(page, 35.0)
    expect(page.locator("#trimDialog")).to_be_hidden()
    _wait_until_held(page, held, 2)
    stale = [route.fetch() for route in held]
    with page.expect_response(lambda response: response.request.method == "PUT"):
        page.keyboard.press("3")
    at = page.evaluate("items[focus].t")
    for route, answer in zip(held, stale, strict=True):
        route.fulfill(response=answer)
    page.wait_for_function("!guessingAfterClips")
    assert page.evaluate("[items[0].player, items[focus].t, rallies[0].touches.length]") == ["p3", at, 1]
    assert [touch["player"] for touch in match.saved_touches()["touches"]] == ["p3"]


def test_undo_before_the_guesses_come_is_not_overwritten_by_them(page: "Page", match: Match) -> None:
    _open(page, match)
    held = _hold(page, *GUESSES)
    _trim_end(page, 35.0)
    expect(page.locator("#trimDialog")).to_be_hidden()
    _wait_until_held(page, held, 2)
    first = [(route, route.fetch()) for route in held]
    page.keyboard.press("ControlOrMeta+z")
    page.wait_for_function(f"!finishing && rallies[0].end === {LONG[1]}")
    _wait_until_held(page, held, 4)
    for route, answer in first:
        route.fulfill(response=answer)
    page.wait_for_timeout(100)
    assert page.evaluate("Boolean(guessingAfterClips)")  # the old answer doesn't end the wait for the new one
    del held[:2]
    _let_go(page, held)
    spans = json.loads((match.review / "spans.json").read_text())["spans"]
    assert [(span["start"], span["end"]) for span in spans] == [LONG, BLOCKED, SHORT]
    assert page.evaluate("items.map(({ t }) => Math.round(t))") == [6, 9, 12, 20, 30, 40]


def test_a_touch_named_and_undone_meanwhile_is_not_left_out(page: "Page", match: Match) -> None:
    # The answer was made while it had a name, so it lists that touch as no longer left to name.
    _open(page, match)
    held = _hold(page, "**/api/touches")
    page.evaluate("void refreshTouchers()")
    _wait_until_held(page, held, 1)
    page.keyboard.press("3")
    page.wait_for_function("savesLeft === 0")
    page.evaluate("stepBack(undoSteps, redoSteps)")
    page.wait_for_function("savesLeft === 0")
    times = page.evaluate("items.map(({ t }) => t)")
    answer = held[0].fetch().json()
    answer["rallies"][0]["left"] = [{"t": time, "choices": []} for time in times[1:]]
    held[0].fulfill(json=answer)
    page.evaluate("newestTouchers.done")
    assert page.evaluate("items.map(({ t }) => t)") == times
    assert page.evaluate("[rallies[0].left, rallies[0].touches]") == [None, []]


def test_a_longer_rally_gets_its_new_touches_and_a_key_pressed_just_then_names_nothing(page: "Page", match: Match) -> None:
    clips = [{"start": 8.0, "end": 45.0}, *({"start": start, "end": end} for start, end in (BLOCKED, SHORT))]
    (match.review / "spans.json").write_text(json.dumps({"duration": 70, "spans": clips, "reviewed": clips}))
    _open(page, match)
    assert page.evaluate("Math.round(items[focus].t)") == 9
    held = _hold(page, *GUESSES)
    _edit(page)
    page.evaluate("moveTrim(trim.parts[0], 'start', 5)")
    page.keyboard.press("Enter")
    expect(page.locator("#trimDialog")).to_be_hidden()
    _wait_until_held(page, held, 2)
    page.evaluate("""() => {
      const shown = showNewGuesses;
      showNewGuesses = (rally) => { shown(rally); document.body.dispatchEvent(new KeyboardEvent("keydown", { key: "2", bubbles: true })); };
    }""")
    _let_go(page, held)
    assert page.evaluate("[Math.round(items[focus].t), focus, items.filter(({ player }) => player !== undefined).length]") == [6, 0, 0]
    page.wait_for_function("!isSettling()")
    page.keyboard.press("2")
    assert page.evaluate("items[0].player") == "p2"


def test_the_ending_guess_never_comes_from_before_the_last_touch(page: "Page", match: Match) -> None:
    _open(page, match)
    held = _hold(page, "**/api/outcomes")
    _trim_end(page, 35.0)
    expect(page.locator("#trimDialog")).to_be_hidden()
    _wait_until_held(page, held, 1)
    old = held[0].fetch().json()
    old["rallies"][0]["winner_by_how"] = {"kill": "far"}
    old["rallies"][0]["guess"] = "old"
    page.evaluate("name('p1')")
    page.keyboard.press("d")
    _wait_until_held(page, held, 2)
    held[0].fulfill(json=old)
    page.wait_for_timeout(100)
    assert page.evaluate("rallies[0].winnerByHow") is None
    held[1].continue_()
    page.wait_for_function("rallies[0].winnerByHow !== null")
    assert page.evaluate("rallies[0].guess") != "old"


def test_nothing_is_filled_in_by_itself_until_the_guesses_fit_the_clip(page: "Page", match: Match) -> None:
    page.add_init_script("localStorage.setItem('fillSureTouches', 'on')")
    _open(page, match)
    held = _hold(page, *GUESSES)
    _trim_end(page, 35.0)
    expect(page.locator("#trimDialog")).to_be_hidden()
    assert page.evaluate("isFilling && !isPassing")
    _wait_until_held(page, held, 2)
    page.evaluate("window.starts = 0; const start = startPassing; startPassing = () => { window.starts += 1; start(); }")
    _let_go(page, held)
    assert page.evaluate("window.starts") > 0


def test_touches_and_results_asked_for_together_share_the_slow_work(page: "Page", match: Match, monkeypatch: pytest.MonkeyPatch) -> None:
    made: list[list[tuple[float, float]]] = []

    def make(spans: list[tuple[float, float]], *others: object) -> TouchGuesser:
        made.append(spans)
        time.sleep(0.3)
        return TouchGuesser(spans, *others)

    _open(page, match)
    monkeypatch.setattr(editor, "TouchGuesser", make)
    _trim_end(page, 35.0)
    page.wait_for_function("!trimDialog.open && !guessingAfterClips")
    assert made == [[(LONG[0], 35.0), BLOCKED, SHORT]]
