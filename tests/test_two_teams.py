"""Opponents known by name count as the other team everywhere sides matter."""

from pathlib import Path

import pytest

from vball_footage.ball import BallSample
from vball_footage.match_stats import played_rallies, player_numbers, team_numbers
from vball_footage.rally_outcomes import RallyOutcome
from vball_footage.roster import Player, Roster
from vball_footage.touch_guesses import TouchGuesser, touches_state
from vball_footage.touches import OTHER_TEAM, Touch, TouchLabels
from vball_footage.two_teams import (
    TeamSheet,
    by_side,
    keep_sides_of_renamed,
    only_our_team,
    opponents_in,
    read_sheet,
    sheet_from,
    write_sheet,
)

ROSTER = Roster([Player("sam", "Sam", tracks=[1]), Player("lee", "Lee", tracks=[2]), Player("max", "Max", tracks=[3])], [])
THEM = frozenset({"lee", "max"})
SPANS = [(10.0, 18.0), (20.0, 28.0), (30.0, 38.0), (40.0, 48.0)]
TOUCHERS = [["sam", "lee", "max", "lee"], ["sam", "lee", "sam"], ["sam"], ["max", "sam"]]
OUTCOMES = [RallyOutcome(*span, winner, how) for span, (winner, how) in zip(
    SPANS, [("near", "attack_error"), ("near", "kill"), ("far", "serve_error"), ("far", "ace")], strict=True)]
LABELS = TouchLabels([Touch(start + place, player) for (start, _), players in zip(SPANS, TOUCHERS, strict=True)
                      for place, player in enumerate(players)], SPANS)


def test_the_teams_are_remembered(tmp_path: Path) -> None:
    assert read_sheet(tmp_path) is None
    write_sheet(tmp_path, TeamSheet(["Sam"], ["lee"]))
    assert read_sheet(tmp_path) == TeamSheet(["Sam"], ["lee"])
    assert opponents_in(tmp_path, ROSTER) == {"lee"}


def test_a_team_saved_before_opponents_could_be_named(tmp_path: Path) -> None:
    (tmp_path / "team.json").write_text('{"team": ["Sam"]}')
    assert read_sheet(tmp_path) == TeamSheet(["Sam"], [])
    assert opponents_in(tmp_path, ROSTER) == frozenset()


@pytest.mark.parametrize(("payload", "sheet"), [
    ({"team": [" Ana ", "Bo", "Ana"]}, TeamSheet(["Ana", "Bo"])),
    ({"team": [], "opponents": ["Cy"]}, TeamSheet([], ["Cy"])),
    ({"team": ["Ana"], "positions": {"Ana": "setter", "Gone": "middle"}}, TeamSheet(["Ana"], [], {"Ana": "setter"})),
    ({"team": ["Ana"], "positions": {"Ana": "goalkeeper"}}, None),
    ({"team": ["Ana"], "opponents": ["ana"]}, None),  # nobody plays for both
    ({"team": ["Ana"], "opponents": "Cy"}, None),
    ({"team": "Ana"}, None),
    ({"team": [""]}, None),
    ({"team": [1]}, None),
    ({"team": ["x" * 61]}, None),
    (["Ana"], None),
])
def test_the_teams_in_a_request(payload: object, sheet: TeamSheet | None) -> None:
    assert sheet_from(payload) == sheet


def test_someone_renamed_stays_on_their_team(tmp_path: Path) -> None:
    write_sheet(tmp_path, TeamSheet(["Sam"], ["Lee"]))
    renamed = Roster([Player("sam", "Sam"), Player("lee", "Lee Park"), Player("max", "Max")], [])
    keep_sides_of_renamed(tmp_path, ROSTER, renamed)
    assert read_sheet(tmp_path) == TeamSheet(["Sam"], ["Lee Park"])


def test_naming_opponents_changes_no_number_of_ours() -> None:
    named = played_rallies(SPANS, LABELS, OUTCOMES, THEM)
    unnamed = played_rallies(SPANS, by_side(LABELS, THEM), OUTCOMES)
    assert team_numbers(named) == team_numbers(unnamed)
    ours, theirs = player_numbers(named), player_numbers(unnamed)[OTHER_TEAM]
    assert ours["sam"] == player_numbers(unnamed)["sam"]
    assert ours["max"]["aces"] == 1
    assert {name: ours["lee"][name] + ours["max"][name] for name in theirs} == theirs


def _track(track_id: int, left: float) -> dict[str, object]:
    return {"id": track_id, "group": None, "samples": [{"t": step / 4, "box": [left, 100, left + 50, 300]} for step in range(200)]}


def test_opponents_are_guessed_apart_from_our_team() -> None:
    ball = [BallSample(step / 10, 325, 150, True) for step in range(480)]  # beside Lee throughout
    tracks = [_track(1, 100), _track(2, 300), _track(3, 700)]
    named = TouchGuesser(SPANS, ball, tracks, ROSTER, None, opponents=THEM)
    unnamed = TouchGuesser(SPANS, ball, tracks, only_our_team(ROSTER, THEM), None)
    guess = named.at(12.0)
    assert guess.pop("their_choices") == ["lee", "max"]
    assert guess == unnamed.at(12.0)


@pytest.mark.parametrize(("clip", "servers"), [
    (3, ["max"]),  # they won the rally before, and Max is out of the picture
    (4, ["max"]),  # Max served and they won: Max serves again, though in the picture
])
def test_the_opponent_who_likely_serves_comes_first(clip: int, servers: list[str]) -> None:
    max_seen = _track(3, 700)
    max_seen["samples"] = [sample for sample in max_seen["samples"] if not 39 < sample["t"] < 42]
    spans = [*SPANS, (48.5, 49.5)]
    labels = TouchLabels([*LABELS.touches, Touch(49.0, "max")], spans)
    guesser = TouchGuesser(spans, [], [_track(1, 100), _track(2, 300), max_seen], ROSTER, None, opponents=THEM)
    state = touches_state(spans, guesser, ROSTER, labels, OUTCOMES)
    assert state["opponents"] == ["lee", "max"]
    serve = state["rallies"][clip]["touches"][0]
    assert serve["choices"] == [*servers, OTHER_TEAM]
    assert serve["chance"] is None
