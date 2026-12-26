"""Which of the cards still to name wait at the back: those that mostly stand across the net from the named players.

Teams swap ends between sets, so a box is only compared with where the named players stood around the same moment.
Nothing is hidden or named, only reordered.
"""

from bisect import bisect_left
from collections import defaultdict

from vball_footage.court import CourtMap, map_at, side_of_net, to_court
from vball_footage.people import Card, Clip

NEAR_SECONDS = 30.0
ACROSS_SHARE = 0.5


def _side(maps: list[CourtMap], time: float, box: list[float]) -> str | None:
    court = map_at(maps, time)
    return None if court is None else side_of_net(to_court(court, ((box[0] + box[2]) / 2, box[3])))


def _sides_of(clips: list[Clip], maps: list[CourtMap]) -> dict[float, str]:
    """The side of the net most of these clips stand on, at each of their moments."""
    seen: dict[float, list[str]] = defaultdict(list)
    for clip in clips:
        for time, box in clip.places.items():
            side = _side(maps, time, box)
            if side is not None:
                seen[time].append(side)
    return {time: max(sides, key=sides.count) for time, sides in seen.items()}


def _is_across(card: Card, ours: dict[float, str], times: list[float], maps: list[CourtMap]) -> bool:
    across = compared = 0
    for clip in card.clips:
        for time, box in clip.places.items():
            after = bisect_left(times, time)
            nearest = min(times[max(after - 1, 0):after + 1], key=lambda other: abs(other - time))
            side = _side(maps, time, box)
            if side is None or abs(nearest - time) > NEAR_SECONDS:
                continue
            compared += 1
            across += side != ours[nearest]
    return across > ACROSS_SHARE * compared


def split_by_team(cards: list[Card], named: list[Clip], maps: list[CourtMap]) -> tuple[list[Card], list[Card]]:
    """The cards to show first and those across the net from the `named` clips, each in the order given."""
    ours = _sides_of(named, maps)
    if not ours:
        return cards, []
    times = sorted(ours)
    across = [_is_across(card, ours, times, maps) for card in cards]
    return ([card for card, is_back in zip(cards, across, strict=True) if not is_back],
            [card for card, is_back in zip(cards, across, strict=True) if is_back])
