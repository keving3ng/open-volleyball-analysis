from pathlib import Path

import pytest

from vball_footage import editor
from vball_footage.card_answers import CardAnswer, apply_answer, fill_in, still_filled
from vball_footage.editor import EditorFiles
from vball_footage.roster import (
    ROSTER_FILE_NAME,
    NotThem,
    Player,
    Roster,
    read_roster,
    write_roster,
)


def test_filling_in_remembers_every_clip_it_named(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Bug: clips that had been guessed, then unnamed, before were not counted as filled in.
    path = tmp_path / ROSTER_FILE_NAME
    write_roster(Roster([Player("p1", "Sam", tracks=[1])], [], accepted=[3]), path)
    monkeypatch.setattr(editor, "_people_found", lambda _: editor._PeopleFound([], {1: "Sam"}, set()))
    monkeypatch.setattr(editor, "names_to_fill", lambda *_: {2: "Sam", 3: "Sam"})
    monkeypatch.setattr(editor, "write_named_boxes", lambda *_: None)
    video = tmp_path / "p.mp4"
    assert editor._fill_in_names(EditorFiles(video, video, 60.0, tmp_path / "spans.json", tmp_path / "trim.json")) == 2
    assert still_filled(read_roster(path)) == {2, 3}


def test_a_card_answered_since_the_fill_is_no_longer_filled_in() -> None:
    named = Roster([Player("p1", "Sam", tracks=[1]), Player("p2", "Alex", tracks=[9])], [])
    filled = fill_in(named, {2: "Sam", 3: "Alex", 4: "Alex"})
    answered = apply_answer(filled, CardAnswer([3, 4, 9], [3], "Zoe", None))
    assert [(player.name, player.tracks) for player in answered.players] == [("Sam", [1, 2]), ("Zoe", [3, 4, 9])]
    assert still_filled(answered) == {2}


def test_a_new_player_never_gets_the_id_of_one_joined_away() -> None:
    # Bug: the touches of someone joined into another player became the next new player's.
    roster = Roster([Player("p1", "Sam", tracks=[1])], [], not_them=[NotThem(5, "p2")])
    named = apply_answer(roster, CardAnswer([2], [2], "Alex", None), frozenset({"p3"}))
    assert named.players[-1].id == "p4"
