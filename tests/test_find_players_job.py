import json
import time
from pathlib import Path

import pytest

from vball_footage import find_players_job
from vball_footage.find_players_job import FINISHED, LINE_FILE_NAME, FindPlayersJob

PATIENCE_SECONDS = 10.0


def _wait_for(job: FindPlayersJob, work_dir: Path, state: str) -> None:
    deadline = time.monotonic() + PATIENCE_SECONDS
    while job.status(work_dir).state != state:
        assert time.monotonic() < deadline, f"still {job.status(work_dir).state}, not {state}"
        time.sleep(0.02)


@pytest.fixture
def stand_in(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A search that says how far it is, and ends once the file `end` is there."""
    program = tmp_path / "search.sh"
    program.write_text(f'#!/bin/sh\necho "Looking for people"\nwhile [ ! -e "$5/end" ]; do sleep 0.05; done\necho "{FINISHED}"\n')
    program.chmod(0o755)
    monkeypatch.setattr(find_players_job.sys, "executable", str(program))
    return tmp_path


def test_a_search_still_going_after_a_restart_is_not_started_again(stand_in: Path) -> None:
    # Bug: restarting the app during a search let a second one start on the same video, which replaced the players
    # found by the first after people had been named on them.
    before = FindPlayersJob()
    assert before.start(stand_in)
    _wait_for(before, stand_in, "running")
    while not before.status(stand_in).message:
        time.sleep(0.02)
    restarted = FindPlayersJob()
    assert restarted.status(stand_in).state == "running"
    assert restarted.status(stand_in).message == "Looking for people"
    assert not restarted.start(stand_in)
    (stand_in / "end").touch()
    _wait_for(before, stand_in, "done")
    assert restarted.status(stand_in).state == "idle"
    assert restarted.start(stand_in)
    _wait_for(restarted, stand_in, "done")


def _videos(root: Path, *names: str) -> list[Path]:
    for name in names:
        (root / name).mkdir()
    return [root / name for name in names]


def test_a_second_video_waits_and_starts_by_itself(stand_in: Path) -> None:
    first, second = _videos(stand_in, "first", "second")
    job = FindPlayersJob(stand_in)
    assert job.start(first)
    assert job.start(second)
    assert not job.start(second)  # already in line
    assert [(entry.work_dir, entry.status.state) for entry in job.line()] == [(first, "running"), (second, "waiting")]
    (first / "end").touch()
    _wait_for(job, second, "running")
    assert job.status(first).state == "done"
    (second / "end").touch()
    _wait_for(job, second, "done")


def test_a_video_can_leave_the_line_but_not_a_search_under_way(stand_in: Path) -> None:
    first, second = _videos(stand_in, "first", "second")
    job = FindPlayersJob(stand_in)
    job.start(first)
    job.start(second)
    assert job.leave_line(second)
    assert not job.leave_line(first)
    (first / "end").touch()
    _wait_for(job, first, "done")
    assert job.status(second).state == "idle"


def test_the_line_carries_on_after_a_restart(stand_in: Path) -> None:
    first, second = _videos(stand_in, "first", "second")
    before = FindPlayersJob(stand_in)
    before.start(first)
    before.start(second)
    _wait_for(before, first, "running")
    while not before.status(first).message:
        time.sleep(0.02)
    before.leave_line(second)  # the app that is gone starts nothing more
    (stand_in / LINE_FILE_NAME).write_text(json.dumps({"searching": "first", "waiting": ["second"]}))
    restarted = FindPlayersJob(stand_in)
    assert restarted.status(first).state == "running"
    assert restarted.status(second).state == "waiting"
    (first / "end").touch()
    (second / "end").touch()
    _wait_for(restarted, second, "done")
    assert restarted.status(first).state == "done"


def test_a_search_that_ended_while_the_app_was_off_is_not_run_again(stand_in: Path) -> None:
    # Running it again would replace the players people may have been named on.
    finished, cut_off = _videos(stand_in, "finished", "cut_off")
    for video, last_words, state in [(finished, FINISHED, "done"), (cut_off, "Looking for people: 40%", "failed")]:
        (video / "find_players.log").write_text(last_words + "\n")
        (stand_in / LINE_FILE_NAME).write_text(json.dumps({"searching": video.name, "waiting": []}))
        restarted = FindPlayersJob(stand_in)
        _wait_for(restarted, video, state)
        assert restarted.status(video).message == last_words
