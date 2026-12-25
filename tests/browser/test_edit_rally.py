"""Edit rally: moving a rally's ends or splitting it in two, and what happens to its labels."""

import json
from urllib.request import urlopen

import pytest
from conftest import BLOCKED, LONG, SHORT, VIDEO_ID, Match
from playwright.sync_api import Page, expect

FILES = ("spans.json", "touches.json", "rally_outcomes.json")
NAMED = [(6.0, "p1"), (9.0, "p2"), (12.0, "p3"), (30.0, "p2"), (40.0, "p1")]
SPLIT_AT = 20.0


def _clips(*spans: tuple[float, float]) -> list[dict[str, float]]:
    return [{"start": start, "end": end} for start, end in spans]


def _label(match: Match, touches: list[tuple[float, str]], checked: bool = True) -> None:
    """The long rally gone through, won by the near side; the two after it won by the far side."""
    others = _clips(BLOCKED, SHORT)
    touches = [*touches, (49.0, "p1"), (58.5, "p2")]
    (match.review / "touches.json").write_text(json.dumps(
        {"touches": [{"t": t, "player": player} for t, player in touches], "checked": [*(_clips(LONG) if checked else []), *others],
         "unfinished": [] if checked else [{**_clips(LONG)[0], "left": [20.0, 30.0]}]}))
    results = [{**clip, "winner": "far", "how": "kill"} for clip in others]
    if checked:
        results.insert(0, {**_clips(LONG)[0], "winner": "near", "how": "kill"})
    (match.review / "rally_outcomes.json").write_text(json.dumps({"rallies": results}))


def _open(page: Page, match: Match) -> None:
    with urlopen(match.rallies_page) as response:  # opens the video; a finished match would go to its next step
        response.read()
    page.goto(f"{match.address}/rallies?video={VIDEO_ID}&step=rallies&rally=1")
    page.wait_for_function("rallies.length > 0 && items.length > 0 && video.readyState >= 2")


def _saved(match: Match) -> dict[str, object]:
    return {name: json.loads((match.review / name).read_text()) for name in FILES}


def _edit(page: Page) -> None:
    page.get_by_role("button", name="Edit rally").click()
    page.wait_for_function("trimVideo.readyState >= 2")


def _split(page: Page, time: float) -> None:
    _edit(page)
    page.evaluate("(time) => pauseTrimAt(time)", time)
    page.wait_for_function("!trimVideo.seeking")
    page.keyboard.press("s")


def _save(page: Page, key: str = "Enter") -> None:
    with page.expect_response(lambda response: response.request.method == "PUT" and response.url.endswith("/api/rallies")):
        page.keyboard.press(key)
    page.wait_for_function("!finishing && !trimDialog.open")


def _count(page: Page) -> int:
    return page.evaluate("rallies.length")


def test_a_split_gives_each_rally_its_own_touches_and_the_result_to_the_last_touch(page: Page, match: Match) -> None:
    _label(match, NAMED)
    _open(page, match)
    _split(page, SPLIT_AT)
    expect(page.locator("#trimTitle")).to_have_text("Edit rally 1: split into 1 and 2")
    expect(page.locator("#trimNote")).to_contain_text("The result goes with rally 2.")
    page.locator("#splitStart").focus()
    for _ in range(10):
        page.keyboard.press("ArrowRight")
    _save(page)
    first, second, *others = _saved(match)["spans.json"]["spans"]
    assert (first, others) == ({"start": LONG[0], "end": SPLIT_AT}, _clips(BLOCKED, SHORT))
    assert (second["start"], second["end"]) == (pytest.approx(SPLIT_AT + 1.01), LONG[1])
    assert _saved(match)["spans.json"]["reviewed"] == _saved(match)["spans.json"]["spans"]
    assert _saved(match)["rally_outcomes.json"]["rallies"][0] == {**second, "winner": "near", "how": "kill"}
    assert [touch["t"] for touch in match.saved_touches()["touches"]] == [6.0, 9.0, 12.0, 30.0, 40.0, 49.0, 58.5]
    page.reload()
    page.wait_for_function("rallies.length === 4")
    assert page.evaluate("rallies.map(({ touches, winner, checked }) => [touches.map(({ t }) => t), winner, checked])") == [
        [[6.0, 9.0, 12.0], None, True], [[30.0, 40.0], "near", True], [[49.0], "far", True], [[58.5], "far", True]]
    expect(page.locator("#progress")).to_have_text("Rally 1 of 4 · 3 done")  # the first still needs its result


def test_a_rally_split_off_with_nothing_named_in_it_is_guessed_afresh(page: Page, match: Match) -> None:
    _label(match, NAMED[:3])
    _open(page, match)
    _split(page, SPLIT_AT - 1)
    expect(page.locator("#trimNote")).to_contain_text("The result goes with rally 1.")
    _save(page)
    assert page.evaluate("current") == 1
    assert page.evaluate("rallies.slice(0, 2).map(({ winner, checked }) => [winner, checked])") == [["near", True], [None, False]]
    assert page.evaluate("items.map(({ t, player }) => [Math.round(t), player ?? null])") == [[20, None], [30, None], [40, None]]


def test_a_split_keeps_what_is_left_to_name_in_each_rally(page: Page, match: Match) -> None:
    _label(match, NAMED[:2] + NAMED[4:], checked=False)
    _open(page, match)
    _split(page, 25.0)
    _save(page)
    unfinished = match.saved_touches()["unfinished"]
    assert [clip["left"] for clip in unfinished] == [[20.0], [30.0]]


@pytest.mark.parametrize("at", [12.0, 11.995])
def test_a_touch_right_at_the_split_is_in_one_rally_only(page: Page, match: Match, at: float) -> None:
    _label(match, NAMED)
    _open(page, match)
    _split(page, at)
    _save(page)
    assert page.evaluate("rallies.slice(0, 2).flatMap(({ touches }) => touches.map(({ t }) => t))") == [t for t, _ in NAMED]
    assert [touch["t"] for touch in match.saved_touches()["touches"]] == [6.0, 9.0, 12.0, 30.0, 40.0, 49.0, 58.5]


def test_undo_takes_back_a_split_even_after_later_changes_and_redo_splits_again(page: Page, match: Match) -> None:
    _label(match, NAMED)
    path = match.review / "spans.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | {"reviewed": _clips(BLOCKED, SHORT)}))
    _open(page, match)
    _edit(page)
    page.keyboard.press("Escape")
    before = _saved(match)
    _split(page, SPLIT_AT)
    _save(page)
    split = _saved(match)
    page.evaluate("showRally(3)")
    _edit(page)
    page.keyboard.press("ArrowLeft")
    _save(page)
    page.evaluate("showRally(0)")
    with page.expect_response("**/api/touches"):
        page.evaluate("name('p2')")
    trimmed = _saved(match)
    assert trimmed != split
    with page.expect_response("**/api/touches"):
        page.keyboard.press("ControlOrMeta+z")
    _save(page, "ControlOrMeta+z")
    assert _saved(match) == split
    _save(page, "ControlOrMeta+z")
    after = _saved(match)
    assert after["touches.json"] == before["touches.json"]
    assert after["rally_outcomes.json"] == before["rally_outcomes.json"]
    assert {key: after["spans.json"][key] for key in ("spans", "reviewed")} == {key: before["spans.json"][key] for key in ("spans", "reviewed")}
    _save(page, "ControlOrMeta+Shift+z")
    assert _saved(match) == split


@pytest.mark.parametrize("at", [LONG[0] + 1.5, LONG[1] - 1.5])
def test_a_split_too_near_an_end_is_refused(page: Page, match: Match, at: float) -> None:
    # Labels belong to the rally starting nearest: two starting within 1.5 seconds would share them.
    _label(match, NAMED)
    _open(page, match)
    _split(page, at)
    expect(page.locator("#trimNote")).to_contain_text("Each needs at least 2 seconds")
    assert page.evaluate("trim.parts.length") == 1


def test_s_again_takes_the_split_away_before_saving(page: Page, match: Match) -> None:
    _label(match, NAMED)
    _open(page, match)
    before = _saved(match)
    _split(page, SPLIT_AT)
    expect(page.locator("#splitStart")).to_be_visible()
    page.keyboard.press("s")
    expect(page.locator("#splitStart")).to_be_hidden()
    page.keyboard.press("Enter")
    page.wait_for_function("!trimDialog.open")
    assert _saved(match) == before


@pytest.mark.parametrize("name", FILES)
def test_nothing_is_split_when_any_labels_changed_in_another_tab(page: Page, match: Match, name: str) -> None:
    _label(match, NAMED)
    _open(page, match)
    _split(page, SPLIT_AT)
    path = match.review / name
    if name == "spans.json":
        page.route("**/api/spans", lambda route: (route.fulfill(response=route.fetch()), path.write_text(path.read_text() + "\n")))
    else:
        path.write_text(path.read_text() + "\n")
    before = _saved(match)
    with page.expect_response("**/api/rallies") as answer:
        page.keyboard.press("Enter")
    assert answer.value.status == 412
    expect(page.locator("#trimNote")).to_contain_text("changed in another tab")
    assert _saved(match) == before
    assert _count(page) == 3


def test_a_split_opened_from_final_check_does_not_mix_up_the_rallies_after_it(page: Page, match: Match) -> None:
    _label(match, NAMED)
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=check")
    doubts = page.evaluate("fetch('/api/doubts').then((response) => response.json())")["doubts"]
    doubt = next(each for each in doubts if each["rally"] == 0)
    page.goto(f"{match.address}/rallies?video={VIDEO_ID}&step=rallies&rally=1&touch=1&from=check&doubt={doubt['key']}")
    page.wait_for_function("doubtOpened !== null")
    _split(page, SPLIT_AT)
    _save(page)
    page.wait_for_function("doubtOpened === null")
    expect(page.locator("#fixText")).to_have_text("Fixing a problem from Final check")


def test_a_rally_that_is_not_a_clip_is_taken_out_and_brought_back_with_its_labels(page: Page, match: Match) -> None:
    _label(match, NAMED)
    _open(page, match)
    before = _saved(match)
    page.keyboard.press("x")
    page.wait_for_function("trimVideo.readyState >= 2")
    _save(page, "x")
    out = _saved(match)
    assert out["spans.json"]["spans"] == _clips(BLOCKED, SHORT)
    assert out["spans.json"]["rejected"] == _clips(LONG)
    assert out["touches.json"]["touches"] == before["touches.json"]["touches"]
    expect(page.locator("#takenOut")).to_contain_text("Rally 1 taken out")
    with page.expect_response(lambda response: response.request.method == "PUT" and response.url.endswith("/api/rallies")):
        page.get_by_role("button", name="Bring it back").click()
    page.wait_for_function("!finishing && rallies.length === 3")
    expect(page.locator("#takenOut")).to_be_hidden()
    after = _saved(match)
    assert after["spans.json"]["spans"] == before["spans.json"]["spans"]
    assert after["spans.json"]["rejected"] == []
    assert after["touches.json"]["touches"] == before["touches.json"]["touches"]
    assert sorted(after["touches.json"]["checked"], key=lambda clip: clip["start"]) == before["touches.json"]["checked"]
    by_start = sorted(after["rally_outcomes.json"]["rallies"], key=lambda rally: rally["start"])
    assert by_start == before["rally_outcomes.json"]["rallies"]
    _save(page, "ControlOrMeta+Shift+z")
    assert _saved(match) == out


def test_the_last_rally_left_cannot_be_taken_out(page: Page, match: Match) -> None:
    (match.review / "spans.json").write_text(json.dumps({"duration": 70, "spans": _clips(LONG), "reviewed": _clips(LONG)}))
    _open(page, match)
    before = _saved_spans(match)
    _edit(page)
    page.keyboard.press("x")
    expect(page.locator("#trimNote")).to_contain_text("only rally left")
    assert _saved_spans(match) == before


def _saved_spans(match: Match) -> dict[str, object]:
    return json.loads((match.review / "spans.json").read_text())
