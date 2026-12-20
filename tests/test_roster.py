import json
from pathlib import Path

import pytest

from vball_footage.players_report import score_players
from vball_footage.roster import (
    Player,
    Removal,
    Roster,
    Split,
    apply_splits,
    known_names,
    named_boxes,
    player_for,
    read_roster,
    roster_from,
    stretches_of,
    write_roster,
)

VALID = {"players": [{"id": "p1", "name": "Sam", "groups": [3], "tracks": [12]}],
         "splits": [{"track": 5, "at": 10.5, "new_track": 900}]}


@pytest.mark.parametrize(
    ("payload", "valid"),
    [
        pytest.param(VALID, True, id="valid"),
        pytest.param({"players": []}, True, id="empty"),
        pytest.param({"players": [{"id": "p1", "name": " ", "groups": []}]}, False, id="blank name"),
        pytest.param({"players": [{"id": "p1", "name": "x" * 61}]}, False, id="name too long"),
        pytest.param({"players": [{"id": "p1", "name": "A", "groups": [1]}, {"id": "p2", "name": "B", "groups": [1]}]},
                     False, id="group owned twice"),
        pytest.param({"players": [{"id": "p1", "name": "A"}, {"id": "p1", "name": "B"}]}, False, id="duplicate id"),
        pytest.param({"players": [{"id": "p1", "name": "A", "groups": [True]}]}, False, id="bool group"),
        pytest.param({"players": [], "splits": [{"track": 1, "at": -1, "new_track": 2}]}, False, id="negative split time"),
        pytest.param({"players": [], "splits": [{"track": 1, "at": 1, "new_track": 9}, {"track": 2, "at": 1, "new_track": 9}]},
                     False, id="new track used twice"),
        pytest.param({"players": [], "not_named": [3]}, True, id="not named track"),
        pytest.param({"players": [], "not_named": ["3"]}, False, id="not named is not ids"),
        pytest.param({"players": [], "skipped": [3, 4]}, True, id="skipped tracks"),
        pytest.param({"players": [], "skipped": "3"}, False, id="skipped is not a list"),
        pytest.param({"players": "x"}, False, id="players not a list"),
        pytest.param([], False, id="not an object"),
    ],
)
def test_roster_from(payload: object, valid: bool) -> None:
    assert (roster_from(payload) is not None) is valid


def test_write_then_read_round_trips(tmp_path: Path) -> None:
    roster = roster_from(VALID)
    assert roster is not None
    write_roster(roster, tmp_path / "roster.json")
    assert read_roster(tmp_path / "roster.json") == roster


def test_missing_roster_is_empty(tmp_path: Path) -> None:
    assert read_roster(tmp_path / "roster.json") == Roster([], [])


def _track(track_id: int, group: int | None, times: list[float]) -> dict:
    return {"id": track_id, "group": group, "samples": [{"t": t, "box": [0, 0, 10, 20]} for t in times]}


def test_split_moves_later_samples_to_a_new_ungrouped_track() -> None:
    tracks = apply_splits([_track(5, 2, [9.0, 10.0, 11.0])], [Split(5, 10.0, 900)])
    assert [(t["id"], t["group"], [s["t"] for s in t["samples"]]) for t in tracks] == [
        (5, 2, [9.0]), (900, None, [10.0, 11.0])]


def test_a_track_named_directly_wins_over_its_group_and_not_named_removes_the_group_name() -> None:
    roster = Roster([Player("p1", "A", groups=[2]), Player("p2", "B", tracks=[7])], [], not_named=[6])
    assert player_for(_track(7, 2, [0.0]), roster) == "p2"
    assert player_for(_track(8, 2, [0.0]), roster) == "p1"
    assert player_for(_track(6, 2, [0.0]), roster) is None
    assert player_for(_track(9, None, [0.0]), roster) is None


def test_named_boxes_lists_each_named_box_after_splits() -> None:
    roster = Roster([Player("p1", "A", tracks=[1])], [Split(1, 2.0, 10)])
    boxes = named_boxes([_track(1, None, [1.0, 2.0])], roster)
    assert [(box["t"], box["player"]) for box in boxes] == [(1.0, "p1")]


def _label(t: float, x: float, player: str) -> dict:
    return {"t": t, "box": [x, 0, x + 10, 20], "player": player}


def _at(track_id: int, group: int | None, points: list[tuple[float, float]]) -> dict:
    return {"id": track_id, "group": group, "samples": [{"t": t, "box": [x, 0, x + 10, 20]} for t, x in points]}


LABELS = [_label(1.0, 0, "a"), _label(2.0, 0, "a"), _label(1.0, 100, "b"), _label(2.0, 100, "b")]


@pytest.mark.parametrize(
    ("tracks", "corrections", "wrong"),
    [
        pytest.param([_at(1, 1, [(1.0, 0), (2.0, 0)]), _at(2, 2, [(1.0, 100), (2.0, 100)])], 2, 0, id="one group each"),
        pytest.param([_at(1, 1, [(1.0, 0)]), _at(2, 1, [(2.0, 0)]), _at(3, 2, [(1.0, 100), (2.0, 100)])], 2, 0,
                     id="one person in two tracks of one group"),
        pytest.param([_at(1, 1, [(1.0, 0), (2.0, 0)]), _at(2, 1, [(1.0, 100), (2.0, 100)])], 2, 2,
                     id="two people merged into one group"),
        pytest.param([_at(1, None, [(1.0, 0), (2.0, 100)]), _at(2, None, [(1.0, 100), (2.0, 0)])], 4, 2,
                     id="tracks swap people"),
    ],
)
def test_score_counts_naming_actions_against_labelled_boxes(tracks: list[dict], corrections: int, wrong: int) -> None:
    score = score_players(tracks, LABELS)
    assert (score.corrections, score.wrong_group_boxes, score.matched_boxes) == (corrections, wrong, 4)


def test_known_names_puts_names_from_most_videos_first_and_leaves_out_placeholders(tmp_path: Path) -> None:
    first, second = tmp_path / "one.json", tmp_path / "two.json"
    first.write_text(json.dumps({"players": [{"id": "p1", "name": "Sam"}, {"id": "p2", "name": "A"}]}))
    second.write_text(json.dumps({"players": [{"id": "p1", "name": "Ali"}, {"id": "p2", "name": "Sam"}]}))
    assert known_names([first, second, tmp_path / "missing.json"]) == ["Sam", "Ali"]


def test_only_boxes_named_one_by_one_are_marked_verified() -> None:
    tracks = [{"id": 1, "group": None, "samples": [{"t": 0.0, "box": [0, 0, 1, 1]}]},
              {"id": 2, "group": None, "samples": [{"t": 1.0, "box": [0, 0, 1, 1]}]}]
    roster = Roster([Player("p1", "Sam", tracks=[1, 2])], [], accepted=[2])
    assert [box["verified"] for box in named_boxes(tracks, roster)] == [True, False]


def test_roster_keeps_boxes_set_aside_as_several_people() -> None:
    roster = roster_from({"players": [], "mixed": [9]})
    assert roster is not None
    assert roster.mixed == [9]
    assert roster_from({"players": [], "mixed": ["9"]}) is None


def test_roster_keeps_boxes_with_nobody_in_them() -> None:
    roster = roster_from({"players": [], "not_person": [4]})
    assert roster is not None
    assert roster.not_person == [4]


def test_roster_keeps_people_who_are_not_playing() -> None:
    roster = roster_from({"players": [], "not_player": [6]})
    assert roster is not None
    assert roster.not_player == [6]


@pytest.mark.parametrize(("removal", "kept"), [
    (Removal(5, 10.0, 12.0), [9.0, 12.0, 13.0]),  # someone else in the middle: the rest stays one stretch
    (Removal(5, None, 11.0), [11.0, 12.0, 13.0]),  # at the start
    (Removal(5, 12.0, None), [9.0, 10.0, 11.0]),  # at the end
])
def test_a_removed_part_leaves_the_rest_as_one_stretch(removal: Removal, kept: list[float]) -> None:
    roster = Roster([], [], removed=[removal])
    stretches = stretches_of([_track(5, 2, [9.0, 10.0, 11.0, 12.0, 13.0])], roster)
    assert [(t["id"], [s["t"] for s in t["samples"]]) for t in stretches] == [(5, kept)]


def test_roster_keeps_removed_parts() -> None:
    roster = roster_from({"players": [], "removed": [{"track": 5, "start": None, "end": 3.5}]})
    assert roster is not None
    assert roster.removed == [Removal(5, None, 3.5)]
    assert roster_from({"players": [], "removed": [{"track": 5, "start": -1, "end": None}]}) is None


def test_a_removed_part_becomes_the_other_persons_stretch() -> None:
    roster = Roster([], [], removed=[Removal(5, 10.0, 12.0, new_track=901)])
    stretches = stretches_of([_track(5, 2, [9.0, 10.0, 11.0, 12.0])], roster)
    assert [(t["id"], t["group"], [s["t"] for s in t["samples"]]) for t in stretches] == [
        (5, 2, [9.0, 12.0]), (901, None, [10.0, 11.0])]


def test_a_removed_part_cannot_reuse_a_split_id() -> None:
    payload = {"players": [], "splits": [{"track": 1, "at": 2.0, "new_track": 7}],
               "removed": [{"track": 3, "start": 1.0, "end": 2.0, "new_track": 7}]}
    assert roster_from(payload) is None


def test_a_player_keeps_a_nickname() -> None:
    roster = roster_from({"players": [{"id": "p1", "name": "A", "nickname": " purple shorts "}]})
    assert roster is not None
    assert roster.players[0].nickname == "purple shorts"
    assert roster_from({"players": [{"id": "p1", "name": "A", "nickname": 5}]}) is None


def test_a_player_keeps_a_chosen_photo() -> None:
    roster = roster_from({"players": [{"id": "p1", "name": "A", "photo_track": 42, "photo_time": 12.5}]})
    assert roster is not None
    assert (roster.players[0].photo_track, roster.players[0].photo_time) == (42, 12.5)
    assert roster_from({"players": [{"id": "p1", "name": "A", "photo_track": "42"}]}) is None


@pytest.mark.parametrize(("bad_boxes", "valid"), [
    ([{"track": 4, "t": 12.5}], True),
    ([{"track": 4, "t": 12}], True),
    ([{"track": "4", "t": 12.5}], False),
    ([{"track": 4, "t": "soon"}], False),
    ([{"track": 4}], False),
    ({"track": 4, "t": 1.0}, False),
])
def test_bad_boxes_are_read_or_rejected(bad_boxes: object, valid: bool) -> None:
    roster = roster_from({"players": [], "splits": [], "bad_boxes": bad_boxes})
    assert (roster is not None) == valid
    if roster is not None:
        assert roster.bad_boxes[0].track == 4


@pytest.mark.parametrize(("not_them", "valid"), [
    ([{"track": 4, "player": "p2"}], True),
    ([{"track": "4", "player": "p2"}], False),
    ([{"track": 4}], False),
    ([{"track": 4, "player": ""}], False),
    ({"track": 4, "player": "p2"}, False),
])
def test_guesses_taken_out_are_read_or_rejected(not_them: object, valid: bool) -> None:
    roster = roster_from({"players": [], "splits": [], "not_them": not_them, "batch_checked": [4]})
    assert (roster is not None) == valid
    if roster is not None:
        assert (roster.not_them[0].track, roster.not_them[0].player, roster.batch_checked) == (4, "p2", [4])


@pytest.mark.parametrize(("drawn", "valid"), [
    ([{"t": 12.5, "box": [10, 20, 60, 200], "player": "p1"}], True),
    ([{"t": 12.5, "box": [60, 20, 10, 200], "player": "p1"}], False),
    ([{"t": 12.5, "box": [10, 20, 60], "player": "p1"}], False),
    ([{"t": 12.5, "box": [10, 20, 60, 200], "player": ""}], False),
    ([{"t": -1, "box": [10, 20, 60, 200], "player": "p1"}], False),
])
def test_drawn_boxes_are_read_or_rejected(drawn: object, valid: bool) -> None:
    assert (roster_from({"players": [], "splits": [], "drawn": drawn}) is not None) == valid


def test_a_drawn_box_is_a_checked_named_box_without_a_track() -> None:
    roster = roster_from({"players": [{"id": "p1", "name": "Sam"}], "splits": [],
                          "drawn": [{"t": 3.0, "box": [1, 2, 30, 90], "player": "p1"}]})
    assert roster is not None
    assert named_boxes([], roster) == [{"t": 3.0, "box": [1.0, 2.0, 30.0, 90.0], "player": "p1", "verified": True,
                                        "drawn": True}]
