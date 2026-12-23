from pathlib import Path

import pytest

from vball_footage import editor
from vball_footage.card_answers import CardAnswer, apply_answer, undo_fill
from vball_footage.editor import EditorFiles
from vball_footage.roster import ROSTER_FILE_NAME, NotThem, Player, Roster, write_roster


def test_filling_in_tells_of_every_clip_it_named(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Bug: undoing Fill in the rest left the names on clips that had been guessed, then unnamed, before.
    write_roster(Roster([Player("p1", "Sam", tracks=[1])], [], accepted=[3]), tmp_path / ROSTER_FILE_NAME)
    monkeypatch.setattr(editor, "_people_found", lambda _: editor._PeopleFound([], {1: "Sam"}, set()))
    monkeypatch.setattr(editor, "names_to_fill", lambda *_: {2: "Sam", 3: "Sam"})
    monkeypatch.setattr(editor, "write_named_boxes", lambda *_: None)
    video = tmp_path / "p.mp4"
    assert editor._fill_in_names(EditorFiles(video, video, 60.0, tmp_path / "spans.json", tmp_path / "trim.json")) == {"p1": [2, 3]}


def test_undoing_a_fill_keeps_what_a_person_has_said_since() -> None:
    players = [Player("p1", "Sam", tracks=[1, 2, 3]), Player("p2", "Alex", tracks=[4])]
    confirmed_and_changed = Roster(players, [], accepted=[2], batch_checked=[3, 4])
    undone = undo_fill(confirmed_and_changed, {"p1": [2, 3, 4]})
    assert [player.tracks for player in undone.players] == [[1, 3], [4]]
    assert (undone.accepted, undone.batch_checked) == ([], [3, 4])


def test_a_new_player_never_gets_the_id_of_one_joined_away() -> None:
    # Bug: the touches of someone joined into another player became the next new player's.
    roster = Roster([Player("p1", "Sam", tracks=[1])], [], not_them=[NotThem(5, "p2")])
    named = apply_answer(roster, CardAnswer([2], [2], "Alex", None), frozenset({"p3"}))
    assert named.players[-1].id == "p4"
