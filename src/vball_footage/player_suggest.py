"""Who is this? Suggest names for unnamed tracks from how much they look like tracks already named.

Each track has an appearance vector (reid.py). A player's score for a track is the best similarity
between it and any track already named for that player. A player who is already named on a track that
overlaps in time is left out: nobody is in two places at once.
"""

from dataclasses import dataclass

import numpy as np

from vball_footage.court import CourtMap, map_at, to_court
from vball_footage.roster import Roster, apply_splits, is_verified, player_for

MAX_CHOICES = 3
COURT_MARGIN = 0.15  # of the court's width or length: players step out to serve and chase balls


@dataclass(frozen=True)
class Choice:
    player_id: str
    name: str
    score: float


@dataclass(frozen=True)
class TrackSpan:
    track_id: int
    start: float
    end: float


def overlaps(first: TrackSpan, second: TrackSpan) -> bool:
    return first.start <= second.end and second.start <= first.end


def on_court_tracks(tracks: list[dict], maps: list[CourtMap]) -> set[int]:
    """Tracks whose person stands (median foot point) on or just around the fitted court: players, not
    the people watching or waiting at the sides."""
    found = set()
    for track in tracks:
        middle = track["samples"][len(track["samples"]) // 2]
        court = map_at(maps, middle["t"])
        if court is None:
            continue
        box = middle["box"]
        across, along = to_court(court, ((box[0] + box[2]) / 2, box[3]))
        if -COURT_MARGIN <= across <= 1 + COURT_MARGIN and -COURT_MARGIN <= along <= 1 + COURT_MARGIN:
            found.add(int(track["id"]))
    return found


class Suggester:
    """Built from one video's tracks, roster and appearance vectors; asked about one time range at a time."""

    def __init__(self, tracks: list[dict], roster: Roster, vectors: dict[int, np.ndarray]) -> None:
        """`vectors` holds one appearance vector per stretch after the roster's splits (see split_vectors)."""
        self._spans: dict[int, TrackSpan] = {}
        self._vectors: dict[int, np.ndarray] = {}
        self._owner: dict[int, str] = {}
        # Only names a person checked one by one teach the guesses: a wrong bulk-accepted name would spread.
        self._gallery: dict[int, str] = {}
        for track in apply_splits(tracks, roster.splits):
            track_id = int(track["id"])
            self._spans[track_id] = TrackSpan(track_id, track["samples"][0]["t"], track["samples"][-1]["t"])
            # `vectors` must describe the stretches as split: a whole-track vector mixes both people of a split.
            vector = vectors.get(track_id)
            if vector is not None:
                self._vectors[track_id] = vector
            owner = player_for(track, roster)
            if owner is not None:
                self._owner[track_id] = owner
            if owner is not None and is_verified(track_id, roster):
                self._gallery[track_id] = owner
        self._names = {player.id: player.name for player in roster.players}
        # Left unnamed on purpose, following several people, or nobody at all: never guessed.
        self._skipped = set(roster.skipped) | set(roster.mixed) | set(roster.not_person)

    def _busy(self, span: TrackSpan) -> set[str]:
        return {owner for track_id, owner in self._owner.items()
                if track_id != span.track_id and overlaps(self._spans[track_id], span)}

    def scores(self, track_id: int) -> dict[str, float]:
        """Every free player's best similarity to this track; empty without a vector for it."""
        vector = self._vectors.get(track_id)
        if vector is None:
            return {}
        busy = self._busy(self._spans[track_id])
        best: dict[str, float] = {}
        for other_id, owner in self._gallery.items():
            if owner in busy or other_id == track_id or other_id not in self._vectors:
                continue
            best[owner] = max(best.get(owner, -1.0), float(vector @ self._vectors[other_id]))
        return best

    def choices(self, track_id: int) -> list[Choice]:
        ranked = sorted(self.scores(track_id).items(), key=lambda item: -item[1])[:MAX_CHOICES]
        return [Choice(owner, self._names[owner], round(score, 3)) for owner, score in ranked]

    def unnamed_between(self, start: float, end: float) -> list[int]:
        window = TrackSpan(-1, start, end)
        return [track_id for track_id, span in self._spans.items()
                if track_id not in self._owner and track_id not in self._skipped and overlaps(span, window)]

    def assign(self, start: float, end: float, players_only: set[int] | None = None) -> dict[int, str]:
        """A name for each unnamed track in the range, decided together: the most alike pairs first, and a
        player never given two tracks that overlap in time (nor one overlapping a track already theirs).
        `players_only` limits it to those tracks (people on court), when the court is known."""
        wanted = [track_id for track_id in self.unnamed_between(start, end)
                  if players_only is None or track_id in players_only]
        pairs = [(score, track_id, owner) for track_id in wanted for owner, score in self.scores(track_id).items()]
        given: dict[int, str] = {}
        for _, track_id, owner in sorted(pairs, reverse=True):
            if track_id in given:
                continue
            span = self._spans[track_id]
            clash = any(other == owner and overlaps(self._spans[other_id], span) for other_id, other in given.items())
            if not clash:
                given[track_id] = owner
        return given


def split_touched(roster: Roster) -> set[int]:
    """Ids whose stretch differs from tracks.json because of a split: both the cut track and its new part."""
    return {split.track for split in roster.splits} | {split.new_track for split in roster.splits}
