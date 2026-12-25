import pytest

from vball_footage.ending_guess import (
    guess_ending,
    guess_endings,
    guess_winners_by_how,
    winner_from,
)
from vball_footage.touches import OTHER_TEAM

US, THEM = "p1", OTHER_TEAM


@pytest.mark.parametrize(("touchers", "winner", "ending"), [
    ([US], "near", "ace"),
    ([US], "far", "serve_error"),
    ([US, THEM], "near", "ace"),  # passed badly
    ([US, THEM, THEM, THEM], "far", "kill"),
    ([US, THEM, THEM, THEM], "near", "attack_error"),
    ([THEM, US, US, US, THEM], "near", "kill"),  # off a digger
    ([US, THEM, None], "near", None),  # nobody could tell who touched it last
    ([], "near", None),
])
def test_guess_ending_with_us_on_the_near_side(touchers: list[str | None], winner: str, ending: str | None) -> None:
    assert guess_ending(touchers, "near", winner) == ending


def test_the_side_we_are_on_comes_from_who_serves_after_a_point() -> None:
    rallies = [[THEM], [US], [US], [THEM]]
    # Near won the first two and we served next both times; the wrong label at the end is outvoted.
    guesses = guess_endings(rallies, {0: "near", 1: "near", 2: "near"}, [None] * len(rallies))
    assert guesses[2] == {"near": "ace", "far": "serve_error"}
    assert guess_endings(rallies, {}, [None] * len(rallies)) == [{"near": None, "far": None}] * len(rallies)


@pytest.mark.parametrize(("touchers", "winner", "gap", "ending"), [
    ([US, THEM, THEM, US], "near", 0.07, "block"),
    ([US, THEM, THEM, US], "near", 0.6, "kill"),  # dug and dropped over
    ([US, THEM, THEM, US], "far", 0.07, "kill"),  # off the block and out
    ([THEM, US, US], "near", 0.07, "kill"),  # two of the same side
    ([US, THEM, None, US], "near", 0.07, "kill"),  # nobody could tell who hit it
])
def test_a_ball_straight_back_off_the_other_side_was_blocked(touchers: list[str | None], winner: str, gap: float, ending: str) -> None:
    assert guess_ending(touchers, "near", winner, gap) == ending


@pytest.mark.parametrize(("how", "touchers", "winner"), [
    ("ace", [US, THEM], "near"),  # passed badly
    ("serve_error", [US], "far"),
    ("kill", [THEM, US, US, US], "near"),
    ("kill", [THEM, US, US, US, THEM], "near"),  # off a digger
    ("block", [US, THEM, THEM, US], "near"),
    ("attack_error", [US, THEM, THEM, THEM], "near"),
    ("other_error", [THEM, US, US], "far"),
    ("kill", [THEM, None], None),  # nobody could tell who touched it last
    ("ace", [], None),
])
def test_how_it_ended_says_who_won(how: str, touchers: list[str | None], winner: str | None) -> None:
    assert winner_from(how, touchers, "near") == winner


def test_who_won_is_left_open_until_our_side_is_known() -> None:
    assert guess_winners_by_how([[US]], {}) == [{}]
    after_a_point = guess_winners_by_how([[US], [US]], {0: "near"})[1]
    assert (after_a_point["ace"], after_a_point["serve_error"]) == ("near", "far")
    assert "unsure" not in after_a_point


def test_where_people_stand_beats_a_wrong_winner() -> None:
    # Bug: one rally saved for the wrong side swapped the teams, so a kill was filled in for the far side.
    rallies = [[THEM], [US, US, US]]
    wrong = {0: "far"}
    assert guess_winners_by_how(rallies, wrong)[1]["kill"] == "far"
    assert guess_winners_by_how(rallies, wrong, ["near", "near"])[1]["kill"] == "near"
    assert guess_endings(rallies, wrong, [None, None], ["near", "near"])[1]["near"] == "kill"
