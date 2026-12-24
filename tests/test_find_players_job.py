import time
from pathlib import Path

import pytest

from vball_footage import find_players_job
from vball_footage.find_players_job import FindPlayersJob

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
    program.write_text('#!/bin/sh\necho "Step 1 of 3"\nwhile [ ! -e "$5/end" ]; do sleep 0.05; done\n')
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
    assert restarted.status(stand_in).message == "Step 1 of 3"
    assert not restarted.start(stand_in)
    (stand_in / "end").touch()
    _wait_for(before, stand_in, "done")
    assert restarted.status(stand_in).state == "idle"
    assert restarted.start(stand_in)
    _wait_for(restarted, stand_in, "done")
