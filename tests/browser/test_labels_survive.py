"""A person's labels survive clip edges and the trim moving, and keys don't change a finished rally's ending."""

import json
from typing import TYPE_CHECKING
from urllib.request import Request, urlopen

import pytest
from conftest import BLOCKED, LONG, SHORT, Match

if TYPE_CHECKING:
    from playwright.sync_api import Page

RESULTS = [{"start": start, "end": end, "winner": "near", "how": "kill"} for start, end in (LONG, BLOCKED, SHORT)]
TOUCHES = {"touches": [{"t": 6.0, "player": "p1"}, {"t": 9.0, "player": "p2"}, {"t": 49.0, "player": "p1"}, {"t": 58.5, "player": "p3"}],
           "checked": [{"start": start, "end": end} for start, end in (LONG, BLOCKED, SHORT)], "unfinished": []}


def _label(match: Match) -> None:
    (match.review / "rally_outcomes.json").write_text(json.dumps({"rallies": RESULTS}))
    (match.review / "touches.json").write_text(json.dumps(TOUCHES))


def _put(match: Match, path: str, payload: object) -> None:
    urlopen(match.rallies_page).close()  # opens the video, as the pages do
    request = Request(match.address + path, json.dumps(payload).encode(), {"Content-Type": "application/json"}, method="PUT")
    urlopen(request).close()


def _put_clips(match: Match, clips: list[tuple[float, float]]) -> None:
    spans = [{"start": start, "end": end} for start, end in clips]
    _put(match, "/api/spans", {"duration": 70, "trim_start": 0, "trim_end": 70, "spans": spans, "rejected": [], "reviewed": spans})


def _saved(match: Match, name: str) -> dict:
    return json.loads((match.review / name).read_text())


def test_results_follow_a_clip_moved_a_little_at_a_time(match: Match) -> None:
    _label(match)
    for start in (4.0, 3.0, 2.0):
        _put_clips(match, [(start, LONG[1]), BLOCKED, SHORT])
    assert _saved(match, "rally_outcomes.json")["rallies"][0] == RESULTS[0] | {"start": 2.0}
    assert _saved(match, "touches.json")["checked"][0] == {"start": 2.0, "end": LONG[1]}


def test_labels_of_a_removed_clip_outlast_other_saves(match: Match) -> None:
    _label(match)
    _put_clips(match, [BLOCKED, SHORT])
    _put(match, "/api/outcomes", {"rallies": RESULTS[1:]})
    _put(match, "/api/touches", {"touches": TOUCHES["touches"][2:], "checked": TOUCHES["checked"][1:], "unfinished": []})
    assert sorted(_saved(match, "rally_outcomes.json")["rallies"], key=lambda each: each["start"]) == RESULTS
    assert _saved(match, "touches.json")["touches"] == TOUCHES["touches"]
    assert len(_saved(match, "touches.json")["checked"]) == len(TOUCHES["checked"])


def test_a_result_and_touch_taken_back_on_a_clip_stay_taken_back(match: Match) -> None:
    _label(match)
    _put(match, "/api/outcomes", {"rallies": RESULTS[1:]})
    _put(match, "/api/touches", TOUCHES | {"touches": TOUCHES["touches"][1:]})
    assert _saved(match, "rally_outcomes.json")["rallies"] == RESULTS[1:]
    assert _saved(match, "touches.json")["touches"] == TOUCHES["touches"][1:]


@pytest.mark.parametrize("agrees", [False, True])
def test_trimming_over_labelled_rallies_asks_and_widening_brings_them_back(page: "Page", match: Match, agrees: bool) -> None:
    _label(match)
    asked: list[str] = []

    def answer(dialog: object) -> None:
        asked.append(dialog.message)
        dialog.accept() if agrees else dialog.dismiss()

    page.on("dialog", answer)
    page.goto(f"{match.rallies_page}&step=trim")
    page.wait_for_function("duration > 0 && inTrimMode && autoSpans.length === 3")
    page.evaluate("trim.start = 55")
    assert page.evaluate("saveTrimForGuide()") is agrees
    assert len(asked) == 1
    assert len(_saved(match, "spans.json")["spans"]) == (1 if agrees else 3)
    page.evaluate("trim.start = 0")
    assert page.evaluate("saveTrimForGuide()")
    assert len(_saved(match, "spans.json")["spans"]) == 3
    assert _saved(match, "rally_outcomes.json")["rallies"] == RESULTS


@pytest.mark.parametrize("keys", [["2", "3"], ["r"]])
def test_keys_on_a_finished_rally_leave_its_ending(page: "Page", match: Match, keys: list[str]) -> None:
    _label(match)
    page.goto(f"{match.rallies_page.replace('/edit?', '/rallies?')}&rally=1")
    page.wait_for_function("rallies.length === 3 && items.length > 0")
    for key in keys:
        page.keyboard.press(key)
    page.wait_for_function("savesLeft === 0")
    assert page.evaluate("[current, rallies[0].winner, rallies[0].how]") == [0, "near", "kill"]


@pytest.mark.parametrize("keys", [["r"], ["d", "r"]])
def test_r_in_a_rally_opened_from_final_check_keeps_its_result(page: "Page", match: Match, keys: list[str]) -> None:
    _label(match)
    page.goto(f"{match.rallies_page.replace('/edit?', '/rallies?')}&rally=1&from=check")
    page.wait_for_function("rallies.length === 3 && items.length > 0")
    for key in keys:
        page.keyboard.press(key)
    page.wait_for_function("savesLeft === 0")
    assert page.evaluate("[current, rallies[0].winner, rallies[0].how]") == [0, "near", "kill"]


def test_widening_the_trim_restores_a_cut_clip_but_not_a_rejected_one(page: "Page", match: Match) -> None:
    _label(match)
    false_clip = {"start": 64.0, "end": 66.0}
    saved = _saved(match, "spans.json")
    (match.review / "spans.json").write_text(json.dumps(saved | {"rejected": [false_clip]}))
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto(f"{match.rallies_page}&step=trim")
    page.wait_for_function("duration > 0 && inTrimMode && autoSpans.length === 3")
    page.evaluate("trim.start = 20; trim.end = 63")
    assert page.evaluate("saveTrimForGuide()")
    page.reload()
    page.wait_for_function("duration > 0 && inTrimMode && autoSpans.length === 3")
    page.evaluate("trim.start = 0; trim.end = 70")
    assert page.evaluate("saveTrimForGuide()")
    spans = _saved(match, "spans.json")
    assert [(span["start"], span["end"]) for span in spans["spans"]] == [LONG, BLOCKED, SHORT]
    assert spans["rejected"] == [false_clip]
    assert _saved(match, "rally_outcomes.json")["rallies"] == RESULTS
