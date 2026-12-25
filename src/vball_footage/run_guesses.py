"""Guess who everyone is in a run's next game, from a game of it where everybody has a name.

Teams swap ends between games, and that changes a look more than who it is does: whoever was seen from the front
behind the net is now seen from the back on open floor. So each clip is measured from the average of everyone on its
side of the net, in two ways: by the appearance network, and by what each box shows, colours down the body included
(people.py). The two teams of the named game go to the two sides whichever way fits better, unless neither does: teams
may have been mixed up again. When just a player or two changed teams, those few are guessed wrong. The surer half of
those guesses then name the whole game, as names given by a person would (whole_video.py): nobody is in two places at
once, and everyone's look is learned again from this game.

On one run's two games, each guessed from the other, that was right for 96% and 93% of the time that has a name. It
was worked out on those same games, so expect less elsewhere. These are guesses to say yes to, never saved as names by
themselves.
"""

import json
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from math import ceil
from pathlib import Path

import numpy as np

from vball_footage.court import (
    COURT_FILE_NAME,
    CourtMap,
    map_at,
    read_court_maps,
    side_of_net,
    to_court,
)
from vball_footage.people import Clip, clips_from
from vball_footage.player_suggest import on_court_tracks, split_touched
from vball_footage.reid import EMBEDDINGS_FILE_NAME, read_track_embeddings
from vball_footage.roster import (
    ROSTER_FILE_NAME,
    TRACKS_FILE_NAME,
    player_for,
    read_roster,
    stretches_of,
)
from vball_footage.tracking import DETECTIONS_FILE_NAME
from vball_footage.whole_file import version_of
from vball_footage.whole_video import MAX_MARGIN, Guess, WholeVideo

SIDES = ("near", "far")
SAME_TEAMS = 0.85  # of the likeness everyone finds when free to be anyone: one run's two games kept 0.92 and 0.95, mixed-up teams at most 0.89
SURER_SHARE = 0.5  # of the first guesses for each person, used to name the rest: 0.3 to 0.7 did about as well, 0.15 much worse
SIDE_EVERY = 4  # samples: once a second is enough to tell which side someone plays on
NEVER = -9.0
TINY = 1e-9

Looks = dict[int, np.ndarray]


@dataclass(frozen=True, eq=False)
class SeenFromSides:
    """One game's people on court, each clip measured from the average of its side."""

    looks: tuple[Looks, Looks]  # the two ways of seeing someone
    seconds: dict[int, int]  # how much of each clip was seen, in samples
    sides: dict[int, str]
    names: dict[int, str]


def _unit(vector: np.ndarray) -> np.ndarray:
    return vector / max(float(np.linalg.norm(vector)), TINY)


def _side_of(samples: list[dict], maps: list[CourtMap]) -> str | None:
    seen: Counter[str] = Counter()
    for sample in samples[::SIDE_EVERY]:
        court = map_at(maps, sample["t"])
        left, _, right, bottom = sample["box"]
        if court is not None:
            seen[side_of_net(to_court(court, ((left + right) / 2, bottom)))] += 1
    return seen.most_common(1)[0][0] if seen else None


def _from_side_average(looks: Looks, seconds: dict[int, int], sides: dict[int, str]) -> Looks:
    measured: Looks = {}
    for side in SIDES:
        here = [track for track in looks if sides[track] == side]
        if here:
            average = np.average([looks[track] for track in here], axis=0, weights=[seconds[track] for track in here])
            measured |= {track: _unit(looks[track] - average) for track in here}
    return measured


def measured_by_side(clips: list[Clip], vectors: Looks, sides: dict[int, str], names: dict[int, str]) -> SeenFromSides:
    known = [clip for clip in clips if clip.track in vectors and clip.track in sides]
    seconds = {clip.track: len(clip.times) for clip in known}
    ways = ({clip.track: _unit(vectors[clip.track]) for clip in known}, {clip.track: clip.look for clip in known})
    network, boxes = (_from_side_average(looks, seconds, sides) for looks in ways)
    return SeenFromSides((network, boxes), seconds, sides, names)


def seen_from_sides(review: Path) -> SeenFromSides | None:
    """None until the game's players are found and its court is fitted. Kept until any of its files change."""
    files = (ROSTER_FILE_NAME, TRACKS_FILE_NAME, EMBEDDINGS_FILE_NAME, DETECTIONS_FILE_NAME, COURT_FILE_NAME)
    return _seen_as_of(review, version_of(*(review / name for name in files)))


@lru_cache(maxsize=4)
def _seen_as_of(review: Path, version: str) -> SeenFromSides | None:  # noqa: ARG001 - only tells versions apart
    tracks_path, detections = review / TRACKS_FILE_NAME, review / DETECTIONS_FILE_NAME
    vectors = read_track_embeddings(review / EMBEDDINGS_FILE_NAME, tracks_path)
    maps = read_court_maps(review / COURT_FILE_NAME)
    if not vectors or not maps or not detections.exists():
        return None
    roster = read_roster(review / ROSTER_FILE_NAME)
    stretches = stretches_of(json.loads(tracks_path.read_text())["tracks"], roster)
    usable = on_court_tracks(stretches, maps) - split_touched(roster)  # a cut track's look mixes two people
    playing = [stretch for stretch in stretches if int(stretch["id"]) in usable]
    sides = {int(stretch["id"]): side for stretch in playing if (side := _side_of(stretch["samples"], maps)) is not None}
    name_of = {player.id: player.name for player in roster.players}
    names = {int(stretch["id"]): name_of[owner] for stretch in playing if (owner := player_for(stretch, roster)) is not None}
    return measured_by_side(clips_from(playing, detections), vectors, sides, names)


def _mean_look(tracks: list[int], looks: Looks, seconds: dict[int, int]) -> np.ndarray:
    return _unit(np.average([looks[track] for track in tracks], axis=0, weights=[seconds[track] for track in tracks]))


def _likeness(tracks: list[int], game: SeenFromSides, people: list[list[int]], named: SeenFromSides) -> np.ndarray:
    """How alike each clip is to each person, both ways of seeing them together."""
    total = np.zeros((len(tracks), len(people)))
    for looks, theirs in zip(game.looks, named.looks, strict=True):
        total += np.stack([looks[track] for track in tracks]) @ np.stack([_mean_look(clips, theirs, named.seconds) for clips in people]).T
    return total


def _main_side(tracks: list[int], game: SeenFromSides) -> str:
    time = {side: sum(game.seconds[track] for track in tracks if game.sides[track] == side) for side in SIDES}
    return max(SIDES, key=time.__getitem__)


def _open_to(alike: np.ndarray, sides: list[str], team_sides: list[str], seconds: np.ndarray) -> np.ndarray:
    """Whether each clip can be each person: each side of the net has one of the named game's teams, unless that fits badly."""
    everyone = np.ones(alike.shape, dtype=bool)
    if len(set(team_sides)) < len(SIDES):
        return everyone
    stayed = np.array([[side == team for team in team_sides] for side in sides])

    def fit(allowed: np.ndarray) -> float:
        return float(np.where(allowed, alike, NEVER).max(axis=1) @ seconds)

    kept = max((stayed, ~stayed), key=fit)
    return kept if fit(kept) >= SAME_TEAMS * fit(everyone) else everyone


@dataclass(frozen=True)
class _FirstGuesses:
    """Going by the named game alone: the surer half of the clips guessed to be each person, and who stands where."""

    sure: dict[int, str]
    sides: dict[str, set[str]]  # by person


def _first_guesses(game: SeenFromSides, named: SeenFromSides) -> _FirstGuesses:
    tracks_of: dict[str, list[int]] = {}
    for track in named.seconds:
        if track in named.names:
            tracks_of.setdefault(named.names[track], []).append(track)
    tracks = list(game.seconds)
    if len(tracks_of) < 2 or not tracks:  # nobody to tell apart
        return _FirstGuesses({}, {})
    who = list(tracks_of)
    alike = _likeness(tracks, game, list(tracks_of.values()), named)
    can_be = _open_to(alike, [game.sides[track] for track in tracks], [_main_side(tracks_of[name], named) for name in who],
                      np.array([game.seconds[track] for track in tracks]))
    alike = np.where(can_be, alike, NEVER)
    ranked = np.sort(alike, axis=1)
    margins, best = ranked[:, -1] - ranked[:, -2], alike.argmax(axis=1)
    sure = {}
    for person, name in enumerate(who):
        theirs = sorted(np.flatnonzero(best == person), key=lambda index: -margins[index])
        sure |= {tracks[index]: name for index in theirs[:ceil(SURER_SHARE * len(theirs))]}
    sides = {name: {game.sides[tracks[index]] for index in np.flatnonzero(can_be[:, person])} for person, name in enumerate(who)}
    return _FirstGuesses(sure, sides)


@lru_cache(maxsize=2)
def guess_from_game(clips: tuple[Clip, ...], names: frozenset[tuple[int, str]], game: SeenFromSides, named: SeenFromSides) -> dict[int, Guess]:
    """Who each clip without a name shows, going by the `named` game. `names` are the clips named in this game so far:
    whoever has a name here is known from here, not from there. No guess for a clip on the other team's side."""
    known = dict(names)
    here = set(known.values())
    guessed = _first_guesses(game, named)
    first = {track: who for track, who in guessed.sure.items() if track not in known and who not in here}
    if not first:
        return {}
    solved = WholeVideo(list(clips)).solve(first | known) | {track: Guess(who, MAX_MARGIN) for track, who in first.items()}
    return {track: guess for track, guess in solved.items()
            if guess.who in here or guess.who not in guessed.sides or game.sides.get(track, "") in {"", *guessed.sides[guess.who]}}
