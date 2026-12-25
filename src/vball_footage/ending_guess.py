"""A first guess at how a rally ended (kill, ace, error), from who touched the ball and which side won.

The last touch says most of it: a side that wins after touching last put the ball down, and one that loses after
touching last hit it out or into the net, or never controlled the attack before it. Which side of the net the named
team is on is seen from where the named people stand; where that can't be told, it comes from the rallies around it: the
side that wins a point serves the next.

A ball that comes straight back off the other side, faster than anyone could play it, was blocked. In four games this
was so in 3 of the 7 labelled blocks and one kill; the other blocks were touched again or had no block touch named.
Errors other than an attack's look the same as attack errors here, so they are never guessed.
"""

from collections import Counter
from collections.abc import Sequence

from vball_footage.rally_outcomes import SIDES
from vball_footage.touches import OTHER_TEAM

SIDE_VOTES = 5  # nearest rallies asked which side the team is on: one with a serve missed would mislead alone
SERVE_AND_RECEIVE = 2
TELLING_ENDINGS = ("ace", "serve_error", "kill", "block", "attack_error", "other_error")  # those that say who won
BLOCK_SECONDS = 0.15  # between the hit and the hands it came back off

Touchers = list[str | None]  # who made each touch of a rally, in order: a player, OTHER_TEAM, or None for can't tell


def _other(side: str) -> str:
    return SIDES[1 - SIDES.index(side)]


def our_sides(rallies: list[Touchers], winners: dict[int, str]) -> dict[int, str]:
    """The named team's side in each rally whose server is known and whose rally before has a winner."""
    sides = {}
    for index, touchers in enumerate(rallies):
        served_from = winners.get(index - 1)
        if served_from is not None and touchers and touchers[0] is not None:
            sides[index] = _other(served_from) if touchers[0] == OTHER_TEAM else served_from
    return sides


def our_side_at(index: int, sides: dict[int, str]) -> str | None:
    nearest = sorted(sides, key=lambda other: abs(other - index))[:SIDE_VOTES]
    return Counter(sides[other] for other in nearest).most_common(1)[0][0] if nearest else None


def _side_in(index: int, seen: Sequence[str | None], inferred: dict[int, str]) -> str | None:
    """Where people stand beats what the winners imply: one wrong winner would swap the sides."""
    stood = seen[index] if index < len(seen) else None
    return stood or our_side_at(index, inferred)


def guess_ending(touchers: Touchers, our_side: str, winner: str, last_gap: float | None = None) -> str | None:
    """`last_gap` is the seconds between the last two touches, when known."""
    if not touchers or touchers[-1] is None:
        return None
    teams = [None if toucher is None else toucher == OTHER_TEAM for toucher in touchers]
    last_side = _other(our_side) if teams[-1] else our_side
    if len(teams) == 1:
        return "ace" if last_side == winner else "serve_error"
    if last_side == winner:
        came_straight_back = teams[-2] not in (None, teams[-1]) and last_gap is not None and last_gap <= BLOCK_SECONDS
        return "block" if came_straight_back else "kill"
    if len(teams) == SERVE_AND_RECEIVE:
        return "ace"
    # Their one touch was a dig that got away; with more, they had the ball and lost it.
    return "attack_error" if teams[-2] == teams[-1] else "kill"


def guess_endings(rallies: list[Touchers], winners: dict[int, str], last_gaps: list[float | None],
                  seen: Sequence[str | None] = ()) -> list[dict[str, str | None]]:
    """For each rally, the ending to suggest if near won and if far did. `seen` is our side in each rally, where known."""
    sides = our_sides(rallies, winners)
    guesses = []
    for index, touchers in enumerate(rallies):
        our_side = _side_in(index, seen, sides)
        guesses.append({winner: guess_ending(touchers, our_side, winner, last_gaps[index]) if our_side else None for winner in SIDES})
    return guesses


def winner_from(how: str, touchers: Touchers, our_side: str) -> str | None:
    """Which side won, once it is known how the rally ended: right in 128 of 139 labelled rallies, and in all 41 aces and
    serve errors. None when nobody could tell who made the touch it rests on."""
    is_from_serve = how in ("ace", "serve_error")
    decisive = (touchers[0] if is_from_serve else touchers[-1]) if touchers else None
    if decisive is None:
        return None
    side = _other(our_side) if decisive == OTHER_TEAM else our_side
    if how == "kill":
        # Last touched right after the other side: a dig that got away. Otherwise the hitter's own.
        is_a_dig = len(touchers) > 1 and (touchers[-2] == OTHER_TEAM) != (decisive == OTHER_TEAM)
        return _other(side) if is_a_dig else side
    return side if how in ("ace", "block") else _other(side)


def guess_winners_by_how(rallies: list[Touchers], winners: dict[int, str], seen: Sequence[str | None] = ()) -> list[dict[str, str]]:
    """For each rally, the side that won if it ended each way, for the ways that tell."""
    sides = our_sides(rallies, winners)
    guesses = []
    for index, touchers in enumerate(rallies):
        our_side = _side_in(index, seen, sides)
        found = {how: winner_from(how, touchers, our_side) for how in TELLING_ENDINGS} if our_side else {}
        guesses.append({how: winner for how, winner in found.items() if winner is not None})
    return guesses
