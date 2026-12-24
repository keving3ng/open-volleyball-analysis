import json
from dataclasses import replace
from pathlib import Path

import pytest

from vball_footage.guide import (
    Progress,
    finish_step,
    guide_state,
    read_progress,
    steps_for,
)

FRESH = Progress(court_saved=False, trimmed=False, clips=20, clips_to_check=4, players_found=False, share_named=0.0, rallies=0, doubts=0)


def _first_left(progress: Progress, finished: set[str] | None = None) -> str:
    return next(step.name for step in steps_for(progress, finished or set()) if not step.done)


@pytest.mark.parametrize(("done_so_far", "next_step"), [
    ({}, "court"),
    ({"court_saved": True}, "trim"),
    ({"trimmed": True}, "clips"),
    ({"clips_to_check": 0}, "find"),
    ({"players_found": True}, "names"),
    ({"share_named": 0.85}, "guesses"),
])
def test_each_step_leads_to_the_next(done_so_far: dict[str, object], next_step: str) -> None:
    order = [{"court_saved": True}, {"trimmed": True}, {"clips_to_check": 0}, {"players_found": True}, {"share_named": 0.85}]
    progress = FRESH
    for change in order[:order.index(done_so_far) + 1] if done_so_far else []:
        progress = replace(progress, **change)
    assert _first_left(progress) == next_step


def test_checking_guesses_is_done_only_once_its_page_says_no_pictures_are_left() -> None:
    named = replace(FRESH, court_saved=True, trimmed=True, clips_to_check=0, players_found=True, share_named=0.97)
    assert _first_left(named) == "guesses"
    assert _first_left(named, {"guesses"}) == "rallies"
    assert _first_left(replace(named, rallies=20, doubts=2), {"guesses"}) == "check"
    assert _first_left(replace(named, rallies=20), {"guesses"}) == "stats"


def test_names_from_an_older_player_search_do_not_count_until_players_are_found_again() -> None:
    progress = replace(FRESH, court_saved=True, clips_to_check=0, share_named=0.97)
    assert _first_left(progress) == "find"


def test_a_step_called_finished_stays_finished(tmp_path: Path) -> None:
    clip = {"start": 0.0, "end": 5.0}
    (tmp_path / "spans.json").write_text(json.dumps({"spans": [clip], "reviewed": [clip]}))
    assert finish_step(tmp_path, "court")
    assert not finish_step(tmp_path, "nonsense")
    assert [step["name"] for step in guide_state(tmp_path, None) if step["done"]] == ["court", "trim", "clips"]  # checked clips count as trimmed


def test_time_between_rallies_does_not_count_as_left_to_name(tmp_path: Path) -> None:
    def track(track_id: int, times: list[float]) -> dict[str, object]:
        return {"id": track_id, "group": None, "samples": [{"t": time, "box": [0, 0, 50, 100]} for time in times]}

    (tmp_path / "spans.json").write_text(json.dumps({"spans": [{"start": 0.0, "end": 5.0}]}))
    (tmp_path / "tracks.json").write_text(json.dumps({"tracks": [track(1, [1.0, 2.0]), track(2, [8.0, 9.0])]}))
    (tmp_path / "roster.json").write_text(json.dumps({"players": [{"id": "p1", "name": "Ann", "groups": [], "tracks": [1]}]}))
    assert read_progress(tmp_path, None).share_named == 1.0


def test_calling_the_clips_checked_settles_the_trim_too() -> None:
    assert _first_left(replace(FRESH, court_saved=True), {"clips"}) == "find"


def test_a_rally_counts_once_it_has_both_its_touches_and_a_winner(tmp_path: Path) -> None:
    spans = [{"start": 0.0, "end": 5.0}, {"start": 10.0, "end": 15.0}, {"start": 20.0, "end": 25.0}]
    (tmp_path / "spans.json").write_text(json.dumps({"spans": spans}))
    won = [span | {"winner": "near", "how": "kill"} for span in spans[:2]]
    (tmp_path / "rally_outcomes.json").write_text(json.dumps({"rallies": won}))
    (tmp_path / "touches.json").write_text(json.dumps({"touches": [], "checked": spans[1:]}))
    assert read_progress(tmp_path, None).rallies == 1


def test_progress_is_read_again_once_a_file_changes(tmp_path: Path) -> None:
    def save(count: int) -> None:
        (tmp_path / "spans.json").write_text(json.dumps({"spans": [{"start": 10.0 * n, "end": 10.0 * n + 5} for n in range(count)]}))

    save(1)
    assert read_progress(tmp_path, None).clips == 1
    save(2)
    assert read_progress(tmp_path, None).clips == 2
