"""Which side of the net each rally's own team is on, from where the people named on either team stand as it starts."""

from collections.abc import Mapping, Sequence

from vball_footage.court import CourtMap, map_at, side_of_net, to_court

START_SECONDS = 3.0
Box = Sequence[float]
Sightings = Mapping[str, Sequence[tuple[float, Box]]]  # by player, when and where they were seen
OTHER_SIDE = {"near": "far", "far": "near"}


def _side(court: CourtMap, box: Box) -> str:
    left, _, right, bottom = box
    return side_of_net(to_court(court, ((left + right) / 2, bottom)))


def our_sides_seen(spans: list[tuple[float, float]], sightings: Sightings, opponents: frozenset[str],
                   maps: list[CourtMap] | None) -> list[str | None]:
    """Per rally "near" or "far"; None without a court, or when nobody named is seen or they are split evenly."""
    return [_our_side(start, sightings, opponents, map_at(maps, start) if maps else None) for start, _ in spans]


def _our_side(start: float, sightings: Sightings, opponents: frozenset[str], court: CourtMap | None) -> str | None:
    if court is None:
        return None
    votes = {"near": 0, "far": 0}
    for player, seen in sightings.items():
        for time, box in seen:
            if start <= time <= start + START_SECONDS:
                side = _side(court, box)
                votes[OTHER_SIDE[side] if player in opponents else side] += 1
    return None if votes["near"] == votes["far"] else max(votes, key=lambda side: votes[side])
