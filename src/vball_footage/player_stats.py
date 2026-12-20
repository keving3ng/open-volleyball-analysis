"""Per-player numbers from the names alone: time on court, rallies played, and where they stood.

Nothing new to label: a player's named stretches give the moments they were seen, and the fitted court turns
where their feet were into a place on the court (shares of its width across and length along, near end 0).
"""

import math
from pathlib import Path

from vball_footage.court import CourtMap, map_at, read_court_maps, to_court
from vball_footage.roster import Roster, player_for, stretches_of

SAMPLE_SECONDS = 0.25  # the tracker samples people four times a second
MAX_PLACES = 400  # places per player sent to the page; more only draws the same picture
PLACE_MARGIN = 0.5  # places further than this outside the court are mistakes in the fit or the box


def _in_rallies(time: float, spans: list[tuple[float, float]]) -> int | None:
    return next((index for index, (start, end) in enumerate(spans) if start <= time <= end), None)


def _place(maps: list[CourtMap] | None, sample: dict) -> tuple[float, float] | None:
    court = map_at(maps, sample["t"]) if maps else None
    if court is None:
        return None
    box = sample["box"]
    across, along = to_court(court, ((box[0] + box[2]) / 2, box[3]))
    inside = -PLACE_MARGIN <= across <= 1 + PLACE_MARGIN and -PLACE_MARGIN <= along <= 1 + PLACE_MARGIN
    return (round(across, 3), round(along, 3)) if inside else None


def player_stats(tracks: list[dict], roster: Roster, spans: list[tuple[float, float]],
                 court_json: Path) -> list[dict[str, object]]:
    """One entry per named player, most time on court first."""
    maps = read_court_maps(court_json)
    moments: dict[str, set[float]] = {}
    rallies: dict[str, set[int]] = {}
    places: dict[str, list[tuple[float, float]]] = {}
    for track in stretches_of(tracks, roster):
        owner = player_for(track, roster)
        if owner is None:
            continue
        for sample in track["samples"]:
            rally = _in_rallies(sample["t"], spans)
            if rally is None:
                continue
            moments.setdefault(owner, set()).add(round(sample["t"], 2))
            rallies.setdefault(owner, set()).add(rally)
            place = _place(maps, sample)
            if place is not None:
                places.setdefault(owner, []).append(place)
    names = {player.id: player.name for player in roster.players}
    stats = []
    for owner, seen in moments.items():
        spots = places.get(owner, [])
        step = max(1, math.ceil(len(spots) / MAX_PLACES))
        stats.append({"id": owner, "name": names.get(owner, owner), "seconds": round(len(seen) * SAMPLE_SECONDS),
                      "rallies": len(rallies[owner]), "places": spots[::step]})
    return sorted(stats, key=lambda entry: -int(entry["seconds"]))
