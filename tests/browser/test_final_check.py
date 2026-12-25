"""Final check: odd rallies are described and shown, and fixed, called right or opened from there."""

import json
from collections.abc import Iterator

import pytest
from conftest import BLOCKED, HITS, LONG, SHORT, VIDEO_ID, Match, open_other_video
from playwright.sync_api import Browser, Page, expect

SPANS = [{"start": start, "end": end} for start, end in (LONG, BLOCKED, SHORT)]


@pytest.fixture
def check(page: Page, match: Match) -> Page:
    return _open_check(page, match)


def _open_check(page: Page, match: Match) -> Page:
    """Two endings that do not fit: a kill on a serve the receiver never controlled, and an ace the server lost."""
    players = ["p1", "other_team", "p2", "other_team", "other_team", "p3"]  # we attack last and win
    touches = [{"t": time, "player": player} for time, player in zip(HITS[LONG], players, strict=True)]
    touches += [{"t": 49.0, "player": "p1"}, {"t": 51.0, "player": "other_team"}, {"t": 58.5, "player": "other_team"}]
    (match.review / "touches.json").write_text(json.dumps({"touches": touches, "checked": SPANS}))
    results = [("near", "kill"), ("near", "kill"), ("far", "ace")]
    (match.review / "rally_outcomes.json").write_text(json.dumps(
        {"rallies": [span | {"winner": winner, "how": how} for span, (winner, how) in zip(SPANS, results, strict=True)]}))
    page.goto(f"{match.address}/edit?video={VIDEO_ID}")
    page.wait_for_url("**/check?*step=check*")  # the first step left to do
    return page


@pytest.fixture
def going_back(browser: Browser) -> Iterator[Page]:
    """A tab whose Back button shows a page as it was left, as Chrome does unless Playwright turns that off."""
    chrome = browser.browser_type.launch(channel="chrome", ignore_default_args=["--disable-back-forward-cache"])
    yield chrome.new_page()
    chrome.close()


def _answer(page: Page, key: str) -> None:
    with page.expect_response(lambda response: response.request.method == "PUT"):
        page.keyboard.press(key)


def _open(page: Page, title: str) -> None:
    page.locator("#list button", has_text=title).click()
    expect(page.locator("#title")).to_contain_text(title)


def test_an_ending_is_fixed_and_undone_from_the_page(check: Page, match: Match) -> None:
    def saved() -> str:
        return json.loads((match.review / "rally_outcomes.json").read_text())["rallies"][1]["how"]

    _open(check, "“Kill” doesn’t fit")
    expect(check.locator("#endings button").first).to_contain_text("Change to Ace")
    _answer(check, "1")
    expect(check.locator("#list button", has_text="“Kill” doesn’t fit")).to_have_count(0)
    assert saved() == "ace"
    _answer(check, "z")
    expect(check.locator("#title")).to_contain_text("“Kill” doesn’t fit")
    assert saved() == "kill"


def test_the_step_is_done_once_every_doubt_is_answered(check: Page) -> None:
    onward = check.get_by_role("button", name="Next: Match view")
    count = check.locator("#list button").count()
    assert count > 1
    for left in range(count, 0, -1):
        expect(check.locator("#progress")).to_have_text(f"{left} left to look at")
        expect(onward).to_be_disabled()
        _answer(check, "r")
    expect(check.locator("#title")).to_have_text("All looked at")
    expect(onward).to_be_enabled()


def test_the_picture_zooms_in_on_the_ball_and_back_out(check: Page) -> None:
    _open(check, "“Kill” doesn’t fit")
    check.wait_for_function("document.getElementById('picture').style.transform.startsWith('scale(')")
    check.keyboard.press("q")
    check.wait_for_function("document.getElementById('picture').style.transform === 'none'")


def test_a_rally_opens_at_the_doubtful_touch_and_comes_back(check: Page) -> None:
    _open(check, "“Kill” doesn’t fit")
    check.keyboard.press("f")
    check.wait_for_url("**/rallies?*from=check*")
    check.wait_for_function("items.length === 2 && current === 1 && focus === 1 && !choosingResult")
    check.click("#touchesDone")
    check.keyboard.press("n")
    _answer(check, "1")  # the same ending again: nothing is fixed, and it doesn't go on to another rally
    check.wait_for_function("!finishing")
    expect(check.locator("#fixText")).to_contain_text("left). Rally 2: “Kill” doesn’t fit")
    assert check.evaluate("current") == 1
    check.click("#backToCheck")
    check.wait_for_url("**/check?*step=check*")


def _open_kill_to_fix(check: Page) -> None:
    _open(check, "“Kill” doesn’t fit")
    check.keyboard.press("f")
    check.wait_for_url("**/rallies?*from=check*")
    expect(check.locator("#fixText")).to_contain_text("left). Rally 2: “Kill” doesn’t fit")
    expect(check.locator("#fixNote")).not_to_have_class("fixNote fixed")


def test_a_fixed_problem_says_so_and_leads_back(check: Page) -> None:
    left = check.locator("#list button").count() - 1
    _open_kill_to_fix(check)
    check.keyboard.press("d")
    check.keyboard.press("n")
    check.keyboard.press("2")  # an ace, which is what it was
    expect(check.locator("#fixText")).to_contain_text("✓ Fixed. Rally 2")
    expect(check.locator("#fixText")).to_contain_text(f"{left} left to look at")
    expect(check.locator("#fixNote")).to_have_class("fixNote fixed")
    check.get_by_role("link", name="All problems").click()
    check.wait_for_url("**/check?*step=check*")
    expect(check.locator("#list button", has_text="“Kill” doesn’t fit")).to_have_count(0)


def test_a_fix_that_makes_another_problem_is_not_called_fixed(check: Page) -> None:
    _open_kill_to_fix(check)
    check.keyboard.press("d")
    check.keyboard.press("n")
    check.keyboard.press("4")  # we served, and won on a serve error
    expect(check.locator("#fixText")).to_contain_text("but now this looks odd")
    expect(check.locator("#fixNote")).not_to_have_class("fixNote fixed")


def test_a_rally_opened_from_the_list_has_no_note_about_a_fix(page: Page, match: Match) -> None:
    page.goto(f"{match.address}/rallies?video={VIDEO_ID}&step=rallies")
    page.wait_for_function("items.length > 0")
    expect(page.locator("#fixNote")).to_be_hidden()


def test_the_doubtful_touch_is_opened_when_another_is_still_unnamed(check: Page, match: Match) -> None:
    # Bug: Final check counts only named touches, so an unnamed one before it opened the wrong touch.
    labels = match.saved_touches() | {"unfinished": [{**SPANS[1], "left": [50.0]}]}
    (match.review / "touches.json").write_text(json.dumps(labels))
    _open(check, "“Kill” doesn’t fit")
    check.keyboard.press("f")
    check.wait_for_url("**/rallies?*from=check*")
    check.wait_for_function("items.length === 3")
    assert check.evaluate("items[focus].t") == 51.0


def test_the_back_button_does_not_bring_back_labels_changed_since(going_back: Page, match: Match) -> None:
    # Bug: Label rallies came back as it was left, and its next save undid the ending fixed on Final check.
    page = _open_check(going_back, match)
    _open(page, "“Kill” doesn’t fit")
    page.keyboard.press("f")
    page.wait_for_url("**/rallies?*from=check*")
    page.wait_for_function("rallies.length === 3 && rallies[1].how === 'kill'")
    page.click("#backToCheck")
    page.wait_for_url("**/check?*step=check*")
    _open(page, "“Kill” doesn’t fit")
    _answer(page, "1")
    page.evaluate("history.back()")
    page.wait_for_url("**/rallies?*from=check*", wait_until="commit")
    page.wait_for_function("rallies.length === 3 && rallies[1].how === 'ace'")


def test_the_back_button_does_not_bring_back_a_doubt_already_fixed(going_back: Page, match: Match) -> None:
    # Bug: Final check came back as it was left, still listing what had just been fixed.
    page = _open_check(going_back, match)
    _open(page, "“Kill” doesn’t fit")
    page.keyboard.press("f")
    page.wait_for_url("**/rallies?*from=check*")
    page.wait_for_function("rallies.length === 3")
    page.keyboard.press("d")
    with page.expect_response(lambda response: response.request.method == "PUT"):
        page.evaluate("Object.assign(rallies[1], { how: 'ace' }); saveResults()")
    page.evaluate("history.back()")
    page.wait_for_url("**/check?*step=check*", wait_until="commit")
    expect(page.locator("#list button").first).to_be_visible()
    expect(page.locator("#list button", has_text="“Kill” doesn’t fit")).to_have_count(0)


def test_an_ending_is_not_changed_in_another_video_opened_since(check: Page, match: Match) -> None:
    # Bug: opening another video in a second tab made this page change that one's rally.
    _open(check, "“Kill” doesn’t fit")
    other = open_other_video(match)
    before = (other / "rally_outcomes.json").read_text()
    _answer(check, "1")
    expect(check.locator("#problem")).to_contain_text("another video")
    assert (other / "rally_outcomes.json").read_text() == before


def test_every_problem_is_answered_without_going_back_to_the_list(check: Page, match: Match) -> None:
    # Bug: each problem meant going back to Final check and opening the next one from there.
    problems = check.evaluate("doubts.map((doubt) => `Rally ${doubt.rally + 1}: ${doubt.title}`)")
    assert len(problems) > 1
    check.keyboard.press("f")
    note = check.locator("#fixText")
    expect(note).to_contain_text(problems[0])
    for left, problem in reversed(list(enumerate(reversed(problems[1:]), start=1))):
        _answer(check, "k")
        expect(note).to_have_text(f"To fix ({left} left). {problem}")
        rally = int(problem.split(":")[0].removeprefix("Rally ")) - 1
        assert check.evaluate("current") == rally
    _answer(check, "k")
    check.wait_for_url("**/check?*step=check*")
    expect(check.locator("#title")).to_have_text("All looked at")


def test_an_ending_is_changed_beside_the_rally_and_the_next_problem_opens(check: Page, match: Match) -> None:
    _open_kill_to_fix(check)
    others = check.evaluate("stillOpen.length") - 1
    with check.expect_response(lambda response: response.request.method == "PUT"):
        check.get_by_role("button", name="Change to Ace").click()
    expect(check.locator("#fixText")).to_contain_text("✓ Fixed. Rally 2")
    assert json.loads((match.review / "rally_outcomes.json").read_text())["rallies"][1]["how"] == "ace"
    assert others > 0
    check.keyboard.press("c")
    expect(check.locator("#fixText")).to_contain_text("To fix")
    expect(check.locator("#fixText")).not_to_contain_text("“Kill” doesn’t fit")
    assert "/rallies" in check.url


def test_a_problem_can_be_left_for_later(check: Page) -> None:
    _open_kill_to_fix(check)
    left = check.evaluate("stillOpen.length")
    check.keyboard.press("c")
    expect(check.locator("#fixText")).not_to_contain_text("“Kill” doesn’t fit")
    assert check.evaluate("stillOpen.length") == left


def test_a_problem_about_two_rallies_goes_back_and_forth(check: Page, match: Match) -> None:
    labels = match.saved_touches()
    next(touch for touch in labels["touches"] if touch["t"] == 49.0)["player"] = "p2"  # after p1 served and won
    (match.review / "touches.json").write_text(json.dumps(labels))
    check.reload()
    check.wait_for_function("doubts.length > 0")
    problem = check.evaluate("doubts.find((doubt) => doubt.clips.length > 1).title")
    _open(check, problem)
    check.keyboard.press("f")
    check.wait_for_url("**/rallies?*from=check*")
    expect(check.locator("#fixText")).to_contain_text(problem)
    here = check.evaluate("current")
    check.get_by_role("button", name=f"Look at rally {here}").click()
    assert check.evaluate("current") == here - 1
    check.get_by_role("button", name=f"Look at rally {here + 1}").click()
    assert check.evaluate("current") == here


def test_cmd_z_takes_back_an_answer_and_the_end_says_what_was_called_right(check: Page) -> None:
    count = check.locator("#list button").count()
    for left in range(count, 0, -1):
        expect(check.locator("#progress")).to_have_text(f"{left} left to look at")
        _answer(check, "r")
    expect(check.locator("#detail")).to_contain_text("What you called right as it is")
    _answer(check, "ControlOrMeta+z")
    expect(check.locator("#progress")).to_have_text("1 left to look at")
