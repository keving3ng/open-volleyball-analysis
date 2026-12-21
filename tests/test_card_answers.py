import pytest

from vball_footage.card_answers import CardAnswer, answer_from, apply_answer
from vball_footage.roster import Player, Roster


def test_naming_a_card_checks_its_pictures_and_accepts_the_rest() -> None:
    roster = apply_answer(Roster([Player("p1", "Sam", tracks=[1])], []), CardAnswer([2, 3], [2], "sam", None))
    assert [(player.name, player.tracks) for player in roster.players] == [("Sam", [1, 2, 3])]
    assert (roster.batch_checked, roster.accepted) == ([2], [3])


def test_changing_an_answer_moves_the_clips() -> None:
    named = apply_answer(Roster([], []), CardAnswer([2, 3], [2], "Sam", None))
    aside = apply_answer(named, CardAnswer([2, 3], [2], None, "other_team"))
    assert aside.other_team == [2, 3]
    assert aside.players[0].tracks == []
    assert aside.accepted == aside.batch_checked == []


@pytest.mark.parametrize("payload", [
    {"tracks": [], "pictured": [], "name": "Sam"},
    {"tracks": [1], "pictured": [1], "name": " "},
    {"tracks": [1], "pictured": [1], "aside": "players"},
    {"tracks": [1], "pictured": [1], "name": "Sam", "aside": "other_team"},
    {"tracks": ["1"], "pictured": [], "name": "Sam"},
])
def test_a_malformed_answer_is_refused(payload: object) -> None:
    assert answer_from(payload) is None
