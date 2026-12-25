"""Labels being saved can be read at any moment, and are never cut short."""

import threading
from collections.abc import Callable
from pathlib import Path

import pytest

from vball_footage.rally_checks import answer_doubt, read_right_as_is
from vball_footage.rally_outcomes import RallyOutcome, read_outcomes, write_outcomes
from vball_footage.touches import Touch, TouchLabels, read_touches, write_touches
from vball_footage.whole_file import all_or_none, write_whole

MANY = 600
SAVES = 200
TOUCHES = TouchLabels([Touch(float(time), "p1") for time in range(MANY)], [])
OUTCOMES = [RallyOutcome(float(time), time + 0.5, "near", "kill") for time in range(MANY)]


@pytest.mark.parametrize(("save", "read"), [
    pytest.param(lambda review: write_touches(TOUCHES, review / "touches.json"),
                 lambda review: read_touches(review / "touches.json"), id="touches"),
    pytest.param(lambda review: write_outcomes(OUTCOMES, review / "outcomes.json"),
                 lambda review: read_outcomes(review / "outcomes.json"), id="outcomes"),
    pytest.param(lambda review: answer_doubt(review, "a doubt", True), read_right_as_is, id="final check"),
])
def test_labels_can_be_read_while_they_are_saved(tmp_path: Path, save: Callable[[Path], None], read: Callable[[Path], object]) -> None:
    # Bug: a page opened during a save found half a file and could not load; a crash then lost every label.
    save(tmp_path)
    expected = read(tmp_path)
    is_saved = threading.Event()
    wrong: list[object] = []

    def keep_reading() -> None:
        while not is_saved.is_set():
            try:
                found = read(tmp_path)
            except ValueError as error:
                wrong.append(error)
            else:
                wrong.extend([] if found == expected else [found])

    reader = threading.Thread(target=keep_reading)
    reader.start()
    for _ in range(SAVES):
        save(tmp_path)
    is_saved.set()
    reader.join()
    assert wrong == []


def test_files_saved_together_are_all_put_back_when_one_fails(tmp_path: Path) -> None:
    clips, results = tmp_path / "clips.json", tmp_path / "results.json"
    clips.write_text("before")

    def save_both() -> None:
        with all_or_none(clips, results):
            write_whole(clips, "after")
            write_whole(results, "after")
            raise OSError("disk full")

    with pytest.raises(OSError, match="disk full"):
        save_both()
    assert clips.read_text() == "before"
    assert not results.exists()
