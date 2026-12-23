"""What the rules of the game add to a guess at who touched the ball: whose turn it is, and that nobody plays it twice
in a row.

The Label rallies page works these out itself, to answer at once as each touch is named (isTheirTurn and guessesFor in
static/rallies.html). tests/browser/test_turn_rules.py holds the two to the same answers.
"""

from collections.abc import Sequence
from itertools import takewhile

from vball_footage.touches import OTHER_TEAM

TOUCHES_A_TURN = 3

Touchers = Sequence[str | None]  # who made each touch so far, None where nobody could tell


def is_their_turn(before: Touchers) -> bool | None:
    """Whether the other team should touch it next: a serve goes to the other side, and a side then has three touches.
    None when the last toucher isn't known."""
    if not before or before[-1] is None:
        return None
    is_theirs = before[-1] == OTHER_TEAM
    run = sum(1 for _ in takewhile(lambda each: each is not None and (each == OTHER_TEAM) == is_theirs, reversed(before)))
    is_turn_over = run == len(before) or run >= TOUCHES_A_TURN  # all one side's so far: that was the serve
    return not is_theirs if is_turn_over else is_theirs


def shown_guesses(before: Touchers, choices: Sequence[str]) -> list[str]:
    """The guesses as the page shows them, likeliest first, once the touches before are named. `choices` are our own
    players, nearest the ball first."""
    guesses = list(choices)
    if before and guesses and before[-1] == guesses[0]:
        guesses.append(guesses.pop(0))
    return [OTHER_TEAM, *guesses] if is_their_turn(before) else guesses
