"""Which side of the net each rally's own team is on, from where the people named on either team stand as it starts,
and from that, which team someone not on either yet stands with."""

from collections.abc import Mapping, Sequence

from vball_footage.court import CourtMap, map_at, side_of_net, to_court
from vball_footage.touches import sightings_between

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
        for _, box in sightings_between(seen, start, start + START_SECONDS):
            side = _side(court, box)
            votes[OTHER_SIDE[side] if player in opponents else side] += 1
    return None if votes["near"] == votes["far"] else max(votes, key=lambda side: votes[side])


def teams_they_stand_with(spans: list[tuple[float, float]], sightings: Sightings, team: frozenset[str], opponents: frozenset[str],
                          maps: list[CourtMap] | None) -> dict[str, bool]:
    """For each player on neither team, whether they are on ours: the side they start most rallies on. Goes by our side in
    each rally, so it holds when the teams change ends. Leaves out anyone seen as often on both."""
    placed = {player: seen for player, seen in sightings.items() if player in team or player in opponents}
    our_sides = our_sides_seen(spans, placed, opponents, maps)
    stands_with = {}
    for player, seen in sightings.items():
        if player in placed:
            continue
        lean = sum(_lean(start, seen, our_side, maps) for (start, _), our_side in zip(spans, our_sides, strict=True))
        if lean:
            stands_with[player] = lean > 0
    return stands_with


def _lean(start: float, seen: Sequence[tuple[float, Box]], our_side: str | None, maps: list[CourtMap] | None) -> int:
    """1 when they start this rally on our side, -1 on the other, 0 when it can't be told."""
    court = map_at(maps, start) if maps and our_side else None
    if court is None:
        return 0
    votes = sum(1 if _side(court, box) == our_side else -1 for time, box in seen if start <= time <= start + START_SECONDS)
    return (votes > 0) - (votes < 0)


def side_of_ours(standing: list[tuple[str, str]], team: frozenset[str]) -> str:
    """The side most of the team stands on, of people given with their side; near while nobody says otherwise."""
    lean = sum(1 if side == "near" else -1 for name, side in standing if name in team)
    return "far" if lean < 0 else "near"
