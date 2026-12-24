"""What kind of touch each one was, from the rules: serve, receive, dig, pass, set, attack or block.

A side has three contacts, and a block isn't one of them. The first is a receive after a serve and a dig after an attack,
the last sends the ball over as an attack, and what comes between is the set. A ball played over gently on the last
contact counts as an attack too: the order of the touches can't tell the two apart.
"""

from collections.abc import Collection, Sequence
from itertools import groupby

MOST_CONTACTS = 3
# Between a hit and the block that meets it. In five games almost every reply this soon was the side's only touch, or
# the first of four, as only a block's can be. Digs came later.
BLOCK_SECONDS = 0.4
SURELY_BLOCK_SECONDS = 0.2  # so soon after the hit nobody could have dug it

Side = bool | None  # whether the other team touched it, None when nobody could tell who did


def _runs(sides: Sequence[Side]) -> list[tuple[int, int]]:
    """Where each side's turn starts and ends, the end not included."""
    runs = []
    start = 0
    for _, run in groupby(sides):
        end = start + len(list(run))
        runs.append((start, end))
        start = end
    return runs


def _starts_with_block(start: int, end: int, times: Sequence[float], sides: Sequence[Side], stayed_down: Collection[int]) -> bool:
    if start <= 1 or sides[start - 1] is None:  # nobody may block a serve
        return False
    since_hit = times[start] - times[start - 1]
    is_only_block_fits = end - start in (1, MOST_CONTACTS + 1)
    return since_hit <= SURELY_BLOCK_SECONDS or (since_hit <= BLOCK_SECONDS and is_only_block_fits and start not in stayed_down)


def _first_contact(start: int, types: Sequence[str | None]) -> str:
    before = types[start - 1]
    if before == "serve":
        return "receive"
    return "dig" if before in ("attack", "block") else "pass"


def touch_types(times: Sequence[float], sides: Sequence[Side], ended_by: str | None,
                stayed_down: Collection[int] = ()) -> list[str | None]:
    """One type for each touch, None where the rules can't tell. `ended_by` is what the last touch of the rally was when
    the result says so: an attack or a block. `stayed_down` are the touches whose player was seen not to go up."""
    types: list[str | None] = [None] * len(sides)
    for start, end in _runs(sides):
        if sides[start] is None:
            continue
        if start == 0:
            types[0] = "serve"
            continue
        first = start
        if _starts_with_block(start, end, times, sides, stayed_down):
            types[start] = "block"
            first = start + 1
        is_last_run = end == len(sides)
        for place in range(first, end):
            types[place] = _first_contact(first, types) if place == first else "set"
        goes_over = not is_last_run and sides[end] is not None
        if goes_over and end - first > 1:
            types[end - 1] = "attack"
        if is_last_run and ended_by is not None:
            types[end - 1] = ended_by
    return types
