"""Where each player spends their time, as a heatmap of their own half of the court.

The near end line is usually out of the picture, so a person fitting the court has to guess it, and every place is
squeezed toward it. The side lines and the far end are in view and right, which leaves one number wrong: how long the
court is. The net sets it straight. Two teams never cross it, so the emptiest strip between them is the net, and the
court is stretched until that strip is halfway. Checked against painted lines on one video, this put the net within 1%
of the court's length.

The saved court is never changed; only places used here are.
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass
from statistics import median

import numpy as np

from vball_footage.court import (
    FRAME_HEIGHT,
    FRAME_WIDTH,
    NET_Y,
    CourtMap,
    map_at,
    to_court,
    to_image,
)
from vball_footage.roster import Roster, player_for, stretches_of

FAR_END = 1.0
PICTURE_EDGE = 4  # pixels: a box ending this near the bottom of the picture has its feet out of it
STRIP = 0.02  # of the court's length
NET_FROM, NET_TO = 0.3, 0.6  # where the net can be on a court fitted at all sensibly
LEAST_SAMPLES = 1000  # of each team, a few minutes' play
CLEAR_DIVIDE = 0.8  # share of each team on its own side of the net; less, and the teams aren't told apart
SIDE_CELLS = 18  # cells across the court, and along one half of it: half a metre each
MARGIN_CELLS = 4  # around it, two metres: servers and chases
SMOOTH_CELLS = 1.2
DECIMALS = 3

Place = tuple[float, float]
Span = tuple[float, float]


@dataclass(frozen=True)
class Sighting:
    owner: str | None  # a named player, or None for anyone else
    rally: int
    time: float
    place: Place


def _place(court: CourtMap, box: list[float]) -> Place | None:
    """Where someone stood, in shares of the court; None with their feet out of the picture."""
    left, _, right, bottom = box
    return None if bottom >= FRAME_HEIGHT - PICTURE_EDGE else to_court(court, ((left + right) / 2, bottom))


def _sightings(tracks: list[dict], roster: Roster, spans: list[Span], maps: list[CourtMap]) -> list[Sighting]:
    found = []
    for track in stretches_of(tracks, roster):
        owner = player_for(track, roster)
        for sample in track["samples"]:
            time = float(sample["t"])
            rally = next((index for index, (start, end) in enumerate(spans) if start <= time <= end), None)
            court = map_at(maps, time)
            place = _place(court, sample["box"]) if rally is not None and court is not None else None
            if place is not None:
                found.append(Sighting(owner, rally, time, place))
    return found


def _far_rallies(sightings: list[Sighting]) -> set[int]:
    """The rallies the named team played on the far side."""
    alongs: dict[int, list[float]] = {}
    for seen in sightings:
        if seen.owner is not None:
            alongs.setdefault(seen.rally, []).append(seen.place[1])
    return {rally for rally, along in alongs.items() if median(along) > NET_Y}


def net_place(near: Iterable[float], far: Iterable[float]) -> float:
    """How far along the fitted court the net really is, from how far along the two teams stood; NET_Y if unclear."""
    near_team, far_team = np.array(list(near)), np.array(list(far))
    if min(len(near_team), len(far_team)) < LEAST_SAMPLES:
        return NET_Y
    starts = np.arange(NET_FROM, NET_TO, STRIP / 2)
    split = [((near_team < at).mean() + (far_team > at).mean()) / 2 for at in starts]
    best = float(starts[int(np.argmax(split))])
    if max(split) < CLEAR_DIVIDE:
        return NET_Y
    strips = [at for at in starts if abs(at - best) <= 2 * STRIP]
    people = [sum(((team >= at) & (team < at + STRIP)).mean() for team in (near_team, far_team)) for at in strips]
    return float(strips[int(np.argmin(people))]) + STRIP / 2


def _stretched(place: Place, net: float) -> Place:
    return place[0], FAR_END - (FAR_END - place[1]) * NET_Y / (FAR_END - net)


def _squeezed(place: Place, net: float) -> Place:
    """The other way: a true place, in shares of the court as fitted."""
    return place[0], FAR_END - (FAR_END - place[1]) * (FAR_END - net) / NET_Y


def _own_half(place: Place, is_far: bool) -> Place:
    """A place as seen from behind the team's own end line, whichever end that was."""
    return (1 - place[0], 1 - place[1]) if is_far else place


def _blurred(cells: np.ndarray) -> np.ndarray:
    reach = math.ceil(3 * SMOOTH_CELLS)
    weights = np.exp(-(np.arange(-reach, reach + 1) ** 2) / (2 * SMOOTH_CELLS**2))
    for axis in (0, 1):
        cells = np.apply_along_axis(np.convolve, axis, cells, weights / weights.sum(), mode="same")
    return cells


def _heat(places: list[Place]) -> list[list[float]]:
    """Time spent in each cell as a share of the busiest one; rows run from the net to behind the end line."""
    size = SIDE_CELLS + 2 * MARGIN_CELLS
    cells = np.zeros((size, size))
    for across, along in places:
        column = math.floor(across * SIDE_CELLS) + MARGIN_CELLS
        row = math.floor((NET_Y - along) / NET_Y * SIDE_CELLS) + MARGIN_CELLS
        if 0 <= row < size and 0 <= column < size:
            cells[row, column] += 1
    blurred = _blurred(cells)
    return (blurred / max(float(blurred.max()), 1e-9)).round(DECIMALS).tolist()


def _is_in_picture(court: CourtMap, place: Place) -> bool:
    x, y = to_image(court, place)
    return 0 <= x <= FRAME_WIDTH and 0 <= y < FRAME_HEIGHT - PICTURE_EDGE


def _unseen_cells(court: CourtMap, net: float, is_far: bool) -> list[list[int]]:
    """The cells of the team's half the camera can't see feet in, as [row, column]."""
    unseen = []
    for row in range(SIDE_CELLS):
        for column in range(SIDE_CELLS):
            own = ((column + 0.5) / SIDE_CELLS, NET_Y * (1 - (row + 0.5) / SIDE_CELLS))
            if not _is_in_picture(court, _squeezed(_own_half(own, is_far), net)):
                unseen.append([row + MARGIN_CELLS, column + MARGIN_CELLS])
    return unseen


def court_heat(tracks: list[dict], roster: Roster, spans: list[Span], maps: list[CourtMap] | None,
               opponents: frozenset[str] = frozenset()) -> dict[str, object]:
    """Each named player's heatmap, by player id, and which cells the camera can't see."""
    if not maps:
        return {"players": {}, "unseen": [], "side_cells": SIDE_CELLS, "margin_cells": MARGIN_CELLS}
    sightings = _sightings(tracks, roster, spans, maps)
    ours = {player.id for player in roster.players} - opponents
    far = _far_rallies([seen for seen in sightings if seen.owner in ours])
    on_court = [seen for seen in sightings if 0 <= seen.place[0] <= 1 and seen.place[1] <= FAR_END]
    net = net_place((seen.place[1] for seen in on_court if (seen.owner in ours) != (seen.rally in far)),
                    (seen.place[1] for seen in on_court if (seen.owner in ours) == (seen.rally in far)))
    places: dict[str, list[Place]] = {}
    for seen in sightings:
        if seen.owner is not None:
            places.setdefault(seen.owner, []).append(_own_half(_stretched(seen.place, net), (seen.owner in ours) == (seen.rally in far)))
    is_mostly_far = len(far) * 2 > len(spans)
    return {"players": {owner: _heat(stood) for owner, stood in places.items()},
            "unseen": _unseen_cells(maps[0], net, is_mostly_far),
            "side_cells": SIDE_CELLS, "margin_cells": MARGIN_CELLS}
