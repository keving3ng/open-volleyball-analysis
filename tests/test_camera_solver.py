import json
import shlex
import sys
import time
from pathlib import Path

import pytest

from vball_footage.camera_file import SolvedCamera
from vball_footage.camera_solver import (
    SOLVER_SETTING,
    CameraJob,
    court_lines_of,
    use_found_camera,
)

NUMBERS = [1.5, 0.0, 0.0, 1.57, 0.0, 0.0, 4.5, -6.0, 2.0]  # behind the middle of the end line, looking along the court
STAND_IN = """
import json, sys
video, court, out = sys.argv[1:4]
json.load(open(court))
json.dump({{"p": {numbers}, "trust": "{trust}"}}, open(out, "w"))
"""


def _solver(folder: Path, monkeypatch: pytest.MonkeyPatch, script: str) -> None:
    path = folder / "stand_in.py"
    path.write_text(script)
    monkeypatch.setenv(SOLVER_SETTING, shlex.join([sys.executable, str(path)]))


def _review(folder: Path) -> Path:
    review = folder / "review"
    review.mkdir()
    (review / "court.json").write_text('{"maps": []}')
    return review


def _finished(job: CameraJob, review: Path) -> dict[str, object]:
    for _ in range(200):
        state = job.state(review)
        if state["state"] != "running":
            return state
        time.sleep(0.05)
    raise AssertionError("the stand-in never finished")


@pytest.mark.parametrize(("trust", "used"), [("good", True), ("check", False), ("poor", False)])
def test_only_a_trusted_camera_is_used_without_asking(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, trust: str, used: bool) -> None:
    _solver(tmp_path, monkeypatch, STAND_IN.format(numbers=NUMBERS, trust=trust))
    review, job = _review(tmp_path), CameraJob()
    assert job.start(review, tmp_path / "video.mp4", 0.0)
    state = _finished(job, review)
    assert (state["state"], state["trust"], state["used"]) == ("done", trust, used)
    assert state["lines"]
    assert (review / "camera.json").exists() == used
    assert not job.start(review, tmp_path / "video.mp4", 0.0)  # the same court isn't tried twice


@pytest.mark.parametrize("script", ["raise SystemExit(1)", "", STAND_IN.format(numbers=[1], trust="good")])
def test_a_solver_that_fails_leaves_the_fitted_court_in_use(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, script: str) -> None:
    _solver(tmp_path, monkeypatch, script)
    review, job = _review(tmp_path), CameraJob()
    assert job.start(review, tmp_path / "video.mp4", 0.0)
    state = _finished(job, review)
    assert (state["state"], state["used"], state["lines"]) == ("failed", False, [])


def test_nothing_runs_without_a_solver(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(SOLVER_SETTING, raising=False)
    review, job = _review(tmp_path), CameraJob()
    assert not job.start(review, tmp_path / "video.mp4", 0.0)
    assert job.state(review)["has_solver"] is False


def test_a_camera_turned_off_can_be_turned_on_again(tmp_path: Path) -> None:
    review = _review(tmp_path)
    (review / "camera.json").write_text(json.dumps({"p": NUMBERS}))
    assert use_found_camera(review, wanted=False)
    assert not (review / "camera.json").exists()
    assert use_found_camera(review, wanted=True)
    assert (review / "camera.json").exists()


def test_there_is_no_camera_to_turn_on_before_one_is_found(tmp_path: Path) -> None:
    assert not use_found_camera(_review(tmp_path), wanted=True)


def test_the_far_end_line_is_drawn_level_and_whole() -> None:
    camera = SolvedCamera(1440.0, (0.0, 0.0), (1.5707963, 0.0, 0.0), (4.5, -6.0, 2.0))
    far_end = court_lines_of(camera)[4]
    assert far_end[0] == pytest.approx([960 - 1440 * 4.5 / 24, 540 + 1440 * 2 / 24], abs=0.2)
    assert far_end[-1] == pytest.approx([960 + 1440 * 4.5 / 24, 540 + 1440 * 2 / 24], abs=0.2)


def test_turning_an_old_camera_off_keeps_the_newer_one_found_since(tmp_path: Path) -> None:
    # Bug: after a refit, the older camera in use replaced the one found from the new court.
    review = _review(tmp_path)
    (review / "camera.json").write_text(json.dumps({"p": NUMBERS, "trust": "good"}))
    (review / "camera_found").mkdir()
    (review / "camera_found" / "camera.json").write_text(json.dumps({"p": NUMBERS, "trust": "check"}))
    assert use_found_camera(review, wanted=False)
    assert CameraJob().state(review)["trust"] == "check"


MOVES_COURT_ONCE = """
import json, pathlib, sys
court = pathlib.Path(sys.argv[2]).parent.parent / "court.json"
tried = court.read_text()
if "moved" not in tried:
    court.write_text('{{"maps": [], "moved": true}}')
json.dump({{"p": {numbers} if "moved" in tried else {numbers_before}, "trust": "good"}}, open(sys.argv[3], "w"))
"""


def test_a_court_changed_during_the_search_is_searched_from_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Bug: the camera found from the court as it was before was put to use over the change.
    _solver(tmp_path, monkeypatch, MOVES_COURT_ONCE.format(numbers=NUMBERS, numbers_before=[2 * number for number in NUMBERS]))
    review, job = _review(tmp_path), CameraJob()
    assert job.start(review, tmp_path / "video.mp4", 0.0)
    assert _finished(job, review)["used"]
    assert json.loads((review / "camera.json").read_text())["p"] == NUMBERS


def test_a_camera_turned_off_stays_off_when_the_court_is_changed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _solver(tmp_path, monkeypatch, STAND_IN.format(numbers=NUMBERS, trust="good"))
    review, job = _review(tmp_path), CameraJob()
    job.start(review, tmp_path / "video.mp4", 0.0)
    _finished(job, review)
    use_found_camera(review, wanted=False)
    (review / "court.json").write_text('{"maps": [], "moved": true}')
    assert job.start(review, tmp_path / "video.mp4", 0.0)
    state = _finished(job, review)
    assert (state["trust"], state["used"]) == ("good", False)
