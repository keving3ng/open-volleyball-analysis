from dataclasses import replace
from pathlib import Path

import pytest

from vball_footage import editor
from vball_footage.card_answers import CardAnswer, apply_answer, fill_in, undo_fill
from vball_footage.editor import EditorFiles
from vball_footage.roster import (
    ROSTER_FILE_NAME,
    NotThem,
    Player,
    Roster,
    player_for,
    read_roster,
    write_roster,
)


def test_filling_in_remembers_every_clip_it_named(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Bug: undoing Fill in the rest left the names on clips that had been guessed, then unnamed, before.
    path = tmp_path / ROSTER_FILE_NAME
    write_roster(Roster([Player("p1", "Sam", tracks=[1])], [], accepted=[3]), path)
    monkeypatch.setattr(editor, "_people_found", lambda _: editor._PeopleFound([], {1: "Sam"}, set()))
    monkeypatch.setattr(editor, "names_to_fill", lambda *_: {2: "Sam", 3: "Sam"})
    monkeypatch.setattr(editor, "write_named_boxes", lambda *_: None)
    video = tmp_path / "p.mp4"
    assert editor._fill_in_names(EditorFiles(video, video, 60.0, tmp_path / "spans.json", tmp_path / "trim.json")) == 2
    assert undo_fill(read_roster(path)).players[0].tracks == [1]


def test_undoing_a_fill_keeps_what_a_person_has_said_since() -> None:
    # Bug: a card answered from a page opened before the fill lost its unpictured clips to the undo.
    named = Roster([Player("p1", "Sam", tracks=[1]), Player("p2", "Alex", tracks=[9])], [])
    filled = fill_in(named, {2: "Sam", 3: "Alex", 4: "Alex"})
    answered = apply_answer(filled, CardAnswer([3, 4, 9], [3], "Zoe", None))
    undone = undo_fill(answered)
    assert [(player.name, player.tracks) for player in undone.players] == [("Sam", [1]), ("Zoe", [3, 4, 9])]
    assert undone.filled == []


def test_undoing_covers_every_fill_and_names_joined_into_another_player() -> None:
    named = Roster([Player("p1", "Sam", tracks=[1]), Player("p2", "Alex", tracks=[9])], [])
    twice = fill_in(fill_in(named, {2: "Alex"}), {3: "Sam"})
    joined = replace(twice, players=[Player("p1", "Sam", tracks=[1, 3, 9, 2]), Player("p2", "Someone new", tracks=[7])])
    assert [player.tracks for player in undo_fill(joined).players] == [[1, 9], [7]]


def test_a_new_player_never_gets_the_id_of_one_joined_away() -> None:
    # Bug: the touches of someone joined into another player became the next new player's.
    roster = Roster([Player("p1", "Sam", tracks=[1])], [], not_them=[NotThem(5, "p2")])
    named = apply_answer(roster, CardAnswer([2], [2], "Alex", None), frozenset({"p3"}))
    assert named.players[-1].id == "p4"


def test_undoing_a_fill_does_not_give_a_clip_its_groups_name() -> None:
    # Bug: a clip taken out of a named group, filled in as someone else and then undone, got the group's name.
    roster = Roster([Player("p1", "Sam", groups=[4]), Player("p2", "Alex", tracks=[2])], [], not_named=[3])
    filled = fill_in(roster, {3: "Alex"})
    clip = {"id": 3, "group": 4, "samples": []}
    assert player_for(clip, filled) == "p2"
    assert player_for(clip, undo_fill(filled)) is None
