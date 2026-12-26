"""A guess at who serves, for when the server stands outside the picture and no box can be nearest the ball.

Three things are known without seeing them: the team that wins a rally serves the next one; a server keeps serving
until their team loses a rally, and then doesn't serve again until the others have; and the one missing from the
picture at the serve, who then walks into it, is likely the one who served. Someone seen well inside the court moments
before or after was only hidden, and can't be the server.
"""

from dataclasses import dataclass
from itertools import pairwise

from vball_footage.court import CourtMap, to_court
from vball_footage.rally_outcomes import SIDES
from vball_footage.touches import OTHER_TEAM, Box, Sightings, sightings_between

MISSING_SECONDS = 0.5  # not seen from this long before the serve until it: not in the picture
RETURNS_SECONDS = 6.0  # a server is back in the picture by about this long after
NEAR_SERVE_SECONDS = 1.5  # nobody gets from the end line to well inside the court in this time
# This far from both end lines isn't serving. A fitted court can be nearly 3 m out there; 3.5 to 5 m did equally well.
WELL_INSIDE_METRES = 4.0
COURT_LENGTH_METRES = 18.0
SAME_SIDE_RALLIES = 10  # how far back to look for which side is ours
SURE_CHANCE = 0.97  # how often the first of likely_servers was right when is_sure_server: 75 of 77 hand-labelled serves,
UNSURE_CHANCE = 0.69  # and when it was not: 11 of 16
OTHERS_IN_ROTATION = 5  # serve turns before a player's comes round again, with six on court


@dataclass(frozen=True)
class PastRally:
    """What a person said about a rally: who served (a player, OTHER_TEAM, or None if unknown) and which side won."""

    server: str | None
    winner: str | None


def _our_side(past: list[PastRally]) -> str | None:
    """The side of the net the named players' wins are labelled with, from who served after each win.

    Only the latest rallies count: teams swap sides between games."""
    votes = dict.fromkeys(SIDES, 0)
    for before, after in pairwise(past[-SAME_SIDE_RALLIES:]):
        if before.winner not in SIDES or after.server is None:
            continue
        other = SIDES[1 - SIDES.index(before.winner)]
        votes[other if after.server == OTHER_TEAM else before.winner] += 1
    if votes[SIDES[0]] == votes[SIDES[1]]:
        return None
    return max(votes, key=votes.__getitem__)


def _recent_servers(past: list[PastRally]) -> list[str]:
    """Our players' serve turns, latest first, without repeats."""
    ours = [rally.server for rally in reversed(past) if rally.server not in (None, OTHER_TEAM)]
    return list(dict.fromkeys(server for server in ours if server is not None))


def _returns_after(sightings: Sightings, player: str, time: float) -> float | None:
    """How long after the serve this player is first seen, or None if they are in the picture at it."""
    times = [seen for seen, _ in sightings_between(sightings[player], time - 2 * MISSING_SECONDS, time + 2 * RETURNS_SECONDS)]
    if any(time - MISSING_SECONDS <= seen <= time for seen in times):
        return None
    return min((seen - time for seen in times if time < seen <= time + RETURNS_SECONDS), default=RETURNS_SECONDS)


def _is_well_inside(box: Box, court: CourtMap) -> bool:
    left, _, right, bottom = box
    along = to_court(court, ((left + right) / 2, bottom))[1]
    return min(along, 1 - along) * (court.length_m or COURT_LENGTH_METRES) > WELL_INSIDE_METRES


def _missing(sightings: Sightings, time: float, court: CourtMap | None) -> dict[str, float]:
    """Our players not in the picture at the serve, with how long after it each is seen again. Without a fitted court,
    or when it would leave nobody, those only hidden on it are among them."""
    missing = {player: after for player in sightings if (after := _returns_after(sightings, player, time)) is not None}
    if court is None:
        return missing
    could_serve = {player: after for player, after in missing.items() if not any(
        abs(seen - time) <= NEAR_SERVE_SECONDS and _is_well_inside(box, court) for seen, box in sightings_between(sightings[player], time - 2 * NEAR_SERVE_SECONDS, time + 2 * NEAR_SERVE_SECONDS))}
    return could_serve or missing


def is_sure_server(past: list[PastRally], sightings: Sightings, time: float, court: CourtMap | None = None) -> bool:
    """Whether the first of likely_servers can be relied on (see SURE_CHANCE).

    It can when the rules say who it is: the other team won the last rally; or we did, and either its server is ours and
    out of the picture, or only one of us is."""
    last = past[-1] if past else None
    side = _our_side(past)
    if last is None or last.winner not in SIDES or last.server is None or side is None:
        return False
    if last.winner != side:
        return True
    missing = _missing(sightings, time, court)
    return len(missing) == 1 if last.server == OTHER_TEAM else last.server in missing


def likely_servers(past: list[PastRally], sightings: Sightings, time: float, court: CourtMap | None = None) -> list[str]:
    """Who likely served at this moment, likeliest first; OTHER_TEAM leads when the last rally says it is theirs."""
    missing = _missing(sightings, time, court)
    recent = _recent_servers(past)
    due_later = set(recent[:OTHERS_IN_ROTATION])
    last = past[-1] if past else None
    still_serving = last.server if last is not None else None

    def order(player: str) -> tuple[bool, bool, float]:
        return player != still_serving, player in due_later, missing[player]

    ours = sorted(missing, key=order)
    side = _our_side(past)
    if last is None or last.winner not in SIDES or side is None or last.winner == side:
        return ours
    return [OTHER_TEAM, *ours]
