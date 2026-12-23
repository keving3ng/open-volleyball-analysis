"""Name the people in a new set from an earlier set of the same day.

The same people in the same clothes look the same to the appearance network, so the names a person gave in one set
say who is who in the next. The other team counts as one more person. Only clear cases are named, and they are saved
as the computer's guesses, never as checked: Check guesses still shows them, and they teach no other guess.

Tried by naming the later half of one set from its first half: 98% of the time named was right, and 98% of the time
people were on court was named. A later set can only do as well or worse.
"""

import json
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from vball_footage.card_answers import fill_in
from vball_footage.learned_view import learn_projection, project
from vball_footage.player_suggest import SHARED_FOR_BUSY, split_touched
from vball_footage.reid import EMBEDDINGS_FILE_NAME, read_track_embeddings
from vball_footage.roster import (
    ROSTER_FILE_NAME,
    TRACKS_FILE_NAME,
    Player,
    Roster,
    player_for,
    read_roster,
    stretches_of,
)
from vball_footage.touches import OTHER_TEAM

CLEAR_MARGIN = 0.1  # of cosine similarity ahead of the next most alike
ALIKE_STRETCHES = 5  # a person's most alike stretches speak for them, not just one

Vectors = dict[int, np.ndarray]


@dataclass(frozen=True)
class People:
    """Everyone found in one set, with whatever names they have."""

    tracks: list[dict]
    roster: Roster
    vectors: Vectors


def read_people(review_dir: Path) -> People | None:
    """None until the set's players have been found."""
    tracks_path = review_dir / TRACKS_FILE_NAME
    vectors = read_track_embeddings(review_dir / EMBEDDINGS_FILE_NAME, tracks_path) if tracks_path.exists() else None
    if vectors is None:
        return None
    return People(json.loads(tracks_path.read_text())["tracks"], read_roster(review_dir / ROSTER_FILE_NAME), vectors)


@dataclass(frozen=True)
class Match:
    track: int
    label: str  # a player's id, or OTHER_TEAM
    score: float


def _named_vectors(earlier: People) -> tuple[list[np.ndarray], list[str]]:
    aside = set(earlier.roster.other_team)
    mixed = split_touched(earlier.roster)  # their one vector shows both people of a split
    named = [(earlier.vectors[track["id"]], OTHER_TEAM if track["id"] in aside else player_for(track, earlier.roster))
             for track in stretches_of(earlier.tracks, earlier.roster) if track["id"] in earlier.vectors.keys() - mixed]
    known = [(vector, label) for vector, label in named if label is not None]
    return [vector for vector, _ in known], [label for _, label in known]


def _likeness(alike: np.ndarray, labels: np.ndarray) -> dict[str, float]:
    """How alike someone is to each person, from their similarity to every named stretch."""
    return {str(label): float(np.sort(alike[labels == label])[-ALIKE_STRETCHES:].mean()) for label in np.unique(labels)}


def _without_doubtful(seen: list[np.ndarray], labels: list[str]) -> tuple[list[np.ndarray], list[str]]:
    """The named stretches less any that look more like someone else. A few wrong names among those accepted in
    bulk are enough to make two players look alike: one hid most of a player's time in the next set."""
    view = learn_projection(seen, labels)
    if view is None:
        return seen, labels
    looks = np.stack([project(vector, view) for vector in seen])
    alike = looks @ looks.T
    np.fill_diagonal(alike, -1.0)  # no stretch speaks for itself
    likeness = [_likeness(row, np.array(labels)) for row in alike]
    kept = [index for index, label in enumerate(labels) if max(likeness[index], key=likeness[index].__getitem__) == label]
    return [seen[index] for index in kept], [labels[index] for index in kept]


def _clear_matches(vectors: Vectors, seen: list[np.ndarray], labels: list[str]) -> list[Match]:
    view = learn_projection(seen, labels)
    if view is None:
        return []
    gallery = np.stack([project(vector, view) for vector in seen])
    matches = []
    for track, vector in vectors.items():
        scores = _likeness(gallery @ project(vector, view), np.array(labels))
        best, second = sorted(scores, key=scores.__getitem__, reverse=True)[:2]
        if scores[best] - scores[second] >= CLEAR_MARGIN:
            matches.append(Match(track, best, scores[best]))
    return matches


def _one_place_at_a_time(matches: list[Match], moments: dict[int, set[float]]) -> list[Match]:
    """The matches, most alike first, less any that would put a player in two places at once."""
    kept: list[Match] = []
    for match in sorted(matches, key=lambda match: -match.score):
        own = moments[match.track]
        is_elsewhere = match.label != OTHER_TEAM and any(
            other.label == match.label
            and len(own & moments[other.track]) >= SHARED_FOR_BUSY * min(len(own), len(moments[other.track]))
            for other in kept)
        if not is_elsewhere:
            kept.append(match)
    return kept


def names_from_earlier(found: People, earlier: People, on_court: Iterable[int] | None = None) -> Roster:
    """A first roster for a new set: the earlier set's players, with everyone clearly recognised named.

    `on_court` limits it to those tracks, when the new set's court is known."""
    seen, labels = _without_doubtful(*_named_vectors(earlier))
    allowed = set(found.vectors) if on_court is None else set(found.vectors) & set(on_court)
    moments = {track["id"]: {round(sample["t"], 2) for sample in track["samples"]} for track in found.tracks}
    matches = _one_place_at_a_time(_clear_matches({track: found.vectors[track] for track in allowed}, seen, labels), moments)
    names = {player.id: player.name for player in earlier.roster.players}
    players = [Player(player.id, player.name, nickname=player.nickname) for player in earlier.roster.players]
    roster = fill_in(Roster(players, []), {match.track: names[match.label] for match in matches if match.label in names})
    # filled is for Fill in the rest: these names were there before anyone pressed it, so its undo must leave them.
    return replace(roster, filled=[], other_team=sorted(match.track for match in matches if match.label == OTHER_TEAM))
