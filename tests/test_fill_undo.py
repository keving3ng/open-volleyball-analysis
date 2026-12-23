from pathlib import Path

import pytest

from vball_footage import editor
from vball_footage.editor import EditorFiles
from vball_footage.roster import ROSTER_FILE_NAME, Player, Roster, write_roster


def test_filling_in_tells_of_every_clip_it_named(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Bug: undoing Fill in the rest left the names on clips that had been guessed, then unnamed, before.
    write_roster(Roster([Player("p1", "Sam", tracks=[1])], [], accepted=[3]), tmp_path / ROSTER_FILE_NAME)
    monkeypatch.setattr(editor, "_people_found", lambda _: editor._PeopleFound([], {1: "Sam"}, set()))
    monkeypatch.setattr(editor, "names_to_fill", lambda *_: {2: "Sam", 3: "Sam"})
    monkeypatch.setattr(editor, "write_named_boxes", lambda *_: None)
    video = tmp_path / "p.mp4"
    assert editor._fill_in_names(EditorFiles(video, video, 60.0, tmp_path / "spans.json", tmp_path / "trim.json")) == [2, 3]
