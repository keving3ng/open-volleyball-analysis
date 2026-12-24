"""Name the people on a team from how they looked in other games, once told who is on it.

Light, camera and gym change how everyone looks, so each person is measured from the average person of their own
video. Someone's looks from every other game are then averaged. On four games, each named from the others, with
opponents and spectators in view: 37 of 41 cards of a teammate got the right name, every teammate scored above
`ON_TEAM` and all 31 cards of strangers below it. Without being told the team, every stranger was called someone.
These are guesses to say yes to, never saved as names by themselves.
"""

import json
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from vball_footage.court import COURT_FILE_NAME, read_court_maps
from vball_footage.player_suggest import on_court_tracks, split_touched
from vball_footage.reid import EMBEDDINGS_FILE_NAME, read_track_embeddings
from vball_footage.roster import (
    PLACEHOLDER_NAME,
    ROSTER_FILE_NAME,
    TRACKS_FILE_NAME,
    player_for,
    read_roster,
    stretches_of,
)
from vball_footage.whole_file import version_of

ON_TEAM = 0.22  # likeness to the nearest teammate: strangers reached 0.19, teammates were never under 0.24
TINY = 1e-9

Looks = dict[str, np.ndarray]


@dataclass(frozen=True)
class SeenLooks:
    """One video's people on court, by how they look."""

    vectors: dict[int, np.ndarray]  # per stretch
    samples: dict[int, int]  # how often each stretch was seen
    average: np.ndarray  # person
    people: Looks  # each named person, measured from the average


@dataclass(frozen=True)
class TeamGuess:
    name: str | None  # None for someone not on the team


def _unit(vector: np.ndarray) -> np.ndarray:
    return vector / max(float(np.linalg.norm(vector)), TINY)


def _mean_look(tracks: list[int], vectors: dict[int, np.ndarray], samples: dict[int, int]) -> np.ndarray | None:
    seen = [track for track in tracks if track in vectors]
    if not seen:
        return None
    return _unit(np.average([vectors[track] for track in seen], axis=0, weights=[samples[track] for track in seen]))


def looks_in(review: Path) -> SeenLooks | None:
    """None until the video's players are found. Kept until the names, the court or the players found change."""
    names = (ROSTER_FILE_NAME, TRACKS_FILE_NAME, EMBEDDINGS_FILE_NAME, COURT_FILE_NAME)
    return _looks_as_of(review, version_of(*(review / name for name in names)))


@lru_cache(maxsize=64)
def _looks_as_of(review: Path, version: str) -> SeenLooks | None:  # noqa: ARG001 - only tells versions apart
    tracks_path = review / TRACKS_FILE_NAME
    found = read_track_embeddings(review / EMBEDDINGS_FILE_NAME, tracks_path)
    if not found:
        return None
    roster = read_roster(review / ROSTER_FILE_NAME)
    stretches = stretches_of(json.loads(tracks_path.read_text())["tracks"], roster)
    maps = read_court_maps(review / COURT_FILE_NAME)
    on_court = on_court_tracks(stretches, maps) if maps else {int(stretch["id"]) for stretch in stretches}
    usable = on_court - split_touched(roster)  # a cut track's look mixes two people
    samples = {int(stretch["id"]): len(stretch["samples"]) for stretch in stretches}
    vectors = {track: _unit(vector) for track, vector in found.items() if track in usable}
    average = _mean_look(list(vectors), vectors, samples)
    if average is None:
        return None
    named: dict[str, list[int]] = defaultdict(list)
    name_of = {player.id: player.name for player in roster.players}
    for stretch in stretches:
        owner = player_for(stretch, roster)
        if owner is not None and not PLACEHOLDER_NAME.fullmatch(name_of[owner]):
            named[name_of[owner]].append(int(stretch["id"]))
    looks = {name: _mean_look(tracks, vectors, samples) for name, tracks in named.items()}
    return SeenLooks(vectors, samples, average, {name: _unit(look - average) for name, look in looks.items() if look is not None})


def known_looks(reviews: list[Path]) -> Looks:
    """How everyone named in these videos looks, over all of them."""
    seen: dict[str, list[np.ndarray]] = defaultdict(list)
    for review in reviews:
        video = looks_in(review)
        for name, look in (video.people if video else {}).items():
            seen[name].append(look)
    return {name: _unit(np.mean(looks, axis=0)) for name, looks in seen.items()}


def guess_on_team(tracks: list[int], video: SeenLooks, team: Looks) -> TeamGuess | None:
    """Who on the team these clips of one person show; None when there is nothing to go by."""
    look = _mean_look(tracks, video.vectors, video.samples)
    if look is None or not team:
        return None
    alike = {name: float(theirs @ _unit(look - video.average)) for name, theirs in team.items()}
    best = max(alike, key=alike.__getitem__)
    return TeamGuess(best if alike[best] >= ON_TEAM else None)
