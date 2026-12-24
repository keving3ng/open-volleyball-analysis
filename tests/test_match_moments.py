from vball_footage.match_view import match_view
from vball_footage.rally_outcomes import NO_POINT, REPLAYED, RallyOutcome
from vball_footage.roster import Player, Roster
from vball_footage.touches import OTHER_TEAM, Touch, TouchLabels

SPANS = [(10.0, 18.0), (20.0, 28.0), (30.0, 38.0), (40.0, 48.0)]


def _match() -> dict:
    """A kill of ours from a set, a point replayed, their ace, and a rally nobody has labelled."""
    played = [["sam", OTHER_TEAM, "kim", "sam"], ["sam", OTHER_TEAM], [OTHER_TEAM, "kim"]]
    touches = [Touch(start + place, player) for (start, _), players in zip(SPANS, played, strict=False) for place, player in enumerate(players)]
    results = [("near", "kill"), (NO_POINT, REPLAYED), ("far", "ace")]
    outcomes = [RallyOutcome(*span, *result) for span, result in zip(SPANS, results, strict=False)]
    return match_view(SPANS, TouchLabels(touches, SPANS[:3]), outcomes, Roster([Player("sam", "Sam", [], []), Player("kim", "Kim", [], [])], []))


def test_every_rally_is_there_with_its_result_and_the_score() -> None:
    rallies = _match()["rallies"]
    assert [(rally["result"], rally["score"], rally["served"]) for rally in rallies] == [
        ("won", [1, 0], "ours"), ("replayed", None, None), ("lost", [1, 1], "theirs"), (None, None, None)]


def test_touches_carry_what_they_count_as_for_both_teams() -> None:
    rallies = _match()["rallies"]
    assert [touch["credits"] for touch in rallies[0]["touches"]] == [
        ["serves", "serves_won", "touches"], ["receives", "touches"], ["assists", "touches"], ["attacks", "kills", "touches"]]
    assert "aces" in rallies[2]["touches"][0]["credits"]


def test_each_number_is_how_many_touches_carry_it() -> None:
    match = _match()
    touches = [touch for rally in match["rallies"] for touch in rally["touches"]]
    for player, numbers in match["numbers"].items():
        for kind, count in numbers.items():
            assert count == sum(kind in touch["credits"] for touch in touches if touch["player"] == player), (player, kind)
