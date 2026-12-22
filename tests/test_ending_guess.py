import pytest

from vball_footage.ending_guess import guess_ending, guess_endings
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
    guesses = guess_endings(rallies, {0: "near", 1: "near", 2: "near"})
    assert guesses[2] == {"near": "ace", "far": "serve_error"}
    assert guess_endings(rallies, {}) == [{"near": None, "far": None}] * len(rallies)
