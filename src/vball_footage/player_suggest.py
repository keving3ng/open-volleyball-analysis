"""Who is this? Suggest names for unnamed tracks from how much they look like tracks already named.

Each track has an appearance vector (reid.py), seen in the directions that tell this video's named players
apart once enough are named (learned_view.py). A player's score for a track is the best similarity
between it and any track already named for that player. A player who is already named on a track that
overlaps in time is left out: nobody is in two places at once.
"""

from collections import Counter
from dataclasses import dataclass

import numpy as np

from vball_footage.court import CourtMap, Point, map_at, to_court_all
from vball_footage.learned_view import learn_projection, project
from vball_footage.roster import Roster, is_verified, player_for, stretches_of

# Share of the shorter stretch's moments two stretches must share before one's player is ruled out for the
# other. On the home gym, ruling out on any overlap in time ruled out the right player for 8 of the 13 wrong
# first guesses among stretches of 2 s or more; at 0.75 the first guess was right 90.7% / 89.0% of the time
# (alternate rallies / later half held out) against 90.0% / 88.1%.
SHARED_FOR_BUSY = 0.75
MAX_CHOICES = 7  # the eighth card in the editor is "Someone else?", which lists the rest
# How far outside the fitted court someone may stand and still count as a player, as a share of the court's
# width or length. Servers stand well behind the end lines; along the sidelines sit the scorekeepers, people
# waiting and bags, so the side margin is tight. Checked on the home gym: every person it leaves out sat by the
# net post on the sideline.
SIDE_MARGIN = 0.05
END_MARGIN = 0.2
MOSTLY = 0.5  # a player stands inside on at least this share of their stretch (they chase balls out briefly)


@dataclass(frozen=True)
class Choice:
    player_id: str
    name: str
    score: float | None  # None: no appearance to compare with, offered only to fill the guesses


@dataclass(frozen=True)
class TrackSpan:
    track_id: int
    start: float
    end: float


def overlaps(first: TrackSpan, second: TrackSpan) -> bool:
    return first.start <= second.end and second.start <= first.end


def on_court_tracks(tracks: list[dict], maps: list[CourtMap]) -> set[int]:
    """Tracks whose person mostly stands on or just around the fitted court: players, not the people sitting
    or waiting at the sides. A track with no fitted court at its time counts as on court."""
    seen: dict[CourtMap, list[tuple[int, Point]]] = {}  # under each fit of the court: whose feet, and where
    for track in tracks:
        for sample in track["samples"]:
            court = map_at(maps, sample["t"])
            if court is not None:
                left, _, right, bottom = sample["box"]
                seen.setdefault(court, []).append((int(track["id"]), ((left + right) / 2, bottom)))
    known: Counter[int] = Counter()
    inside: Counter[int] = Counter()
    for court, feet in seen.items():
        known.update(track_id for track_id, _ in feet)
        places = to_court_all(court, [point for _, point in feet])
        inside.update(track_id for (track_id, _), place in zip(feet, places, strict=True) if _is_near_court(place))
    return {track_id for track in tracks if inside[track_id := int(track["id"])] >= MOSTLY * known[track_id]}


def _is_near_court(place: Point) -> bool:
    across, along = place
    return -SIDE_MARGIN <= across <= 1 + SIDE_MARGIN and -END_MARGIN <= along <= 1 + END_MARGIN


class Suggester:
    """Built from one video's tracks, roster and appearance vectors; asked about one time range at a time."""

    def __init__(self, tracks: list[dict], roster: Roster, vectors: dict[int, np.ndarray]) -> None:
        """`vectors` holds one appearance vector per stretch after the roster's splits (see split_vectors)."""
        self._spans: dict[int, TrackSpan] = {}
        self._moments: dict[int, set[float]] = {}  # the sample times of each stretch
        self._vectors: dict[int, np.ndarray] = {}
        self._owner: dict[int, str] = {}
        # Only names a person checked one by one teach the guesses: a wrong bulk-accepted name would spread.
        self._gallery: dict[int, str] = {}
        for track in stretches_of(tracks, roster):
            track_id = int(track["id"])
            self._spans[track_id] = TrackSpan(track_id, track["samples"][0]["t"], track["samples"][-1]["t"])
            self._moments[track_id] = {round(sample["t"], 2) for sample in track["samples"]}
            # `vectors` must describe the stretches as split: a whole-track vector mixes both people of a split.
            vector = vectors.get(track_id)
            if vector is not None:
                self._vectors[track_id] = vector
            owner = player_for(track, roster)
            if owner is not None:
                self._owner[track_id] = owner
            if owner is not None and is_verified(track_id, roster):
                self._gallery[track_id] = owner
        self._times_named = Counter(self._owner.values())
        self._named_ids = np.array(list(self._owner), dtype=int)
        self._named_starts = np.array([self._spans[track_id].start for track_id in self._owner])
        self._named_ends = np.array([self._spans[track_id].end for track_id in self._owner])
        # Kept once worked out: the guesses for a whole video ask for each stretch's several times.
        self._busy_players: dict[int, set[str]] = {}
        self._scores: dict[int, dict[str, float]] = {}
        self._names = {player.id: player.name for player in roster.players}
        # Left unnamed on purpose, following several people, nobody at all, not playing, or the other team: never guessed.
        self._skipped = {*roster.skipped, *roster.mixed, *roster.not_person, *roster.not_player,
                         *roster.other_team}
        self._apart = _apart_in_time(roster)
        self._ruled_out: dict[int, set[str]] = {}  # players a person said a stretch is not
        for pair in roster.not_them:
            self._ruled_out.setdefault(pair.track, set()).add(pair.player)
        self._by_average = True  # until the learned view is on
        self._learn_from_names()
        self._looks = self._looks_by_player()

    def _learn_from_names(self) -> None:
        """Compare people in the directions that tell this video's named players apart (see learned_view)."""
        named = [track_id for track_id in self._gallery if track_id in self._vectors]
        projection = learn_projection([self._vectors[track_id] for track_id in named],
                                      [self._gallery[track_id] for track_id in named])
        # Until there is enough to learn from, compare with each player's average look instead of their single
        # most alike stretch: one odd stretch then can't pull guesses its way. With a few names each (the home
        # gym, 2 per player) that was right 68% of the time against 65%, at 5 each 83% against 76%; once the
        # learned view is on, the two do equally well.
        self._by_average = projection is None
        if projection is not None:
            self._vectors = {track_id: project(vector, projection) for track_id, vector in self._vectors.items()}

    def _looks_by_player(self) -> dict[str, tuple[list[int], np.ndarray]]:
        """Each named player's checked stretches, and their vectors one below another."""
        stretches: dict[str, list[int]] = {}
        for track_id, owner in self._gallery.items():
            if track_id in self._vectors:
                stretches.setdefault(owner, []).append(track_id)
        return {owner: (ids, np.stack([self._vectors[track_id] for track_id in ids])) for owner, ids in stretches.items()}

    def _busy(self, span: TrackSpan) -> set[str]:
        """Players named on another stretch seen at the same moments as this one, so not this person."""
        if span.track_id not in self._busy_players:
            not_counted = self._apart.get(span.track_id, set()) | {span.track_id}
            overlapping = self._named_ids[(self._named_starts <= span.end) & (span.start <= self._named_ends)].tolist()
            self._busy_players[span.track_id] = {
                self._owner[track_id] for track_id in overlapping
                if track_id not in not_counted and self._mostly_together(track_id, span.track_id)}
        return self._busy_players[span.track_id]

    def _mostly_together(self, first: int, second: int) -> bool:
        # Two stretches of one person can share a few moments where the tracker briefly followed them twice, or
        # where a name was slightly off: only sharing much of the shorter stretch means two different people.
        shared = len(self._moments[first] & self._moments[second])
        return shared >= SHARED_FOR_BUSY * min(len(self._moments[first]), len(self._moments[second]))

    def scores(self, track_id: int) -> dict[str, float]:
        """Every free player's similarity to this track (best match, or to their average look until the learned
        view is on); empty without a vector for it."""
        if track_id not in self._scores:
            self._scores[track_id] = self._compare(track_id)
        return self._scores[track_id]

    def _compare(self, track_id: int) -> dict[str, float]:
        vector = self._vectors.get(track_id)
        if vector is None:
            return {}
        unavailable = self._busy(self._spans[track_id]) | self._ruled_out.get(track_id, set())
        scores = {}
        for owner, (ids, looks) in self._looks.items():
            if owner in unavailable:
                continue
            others = np.delete(looks, ids.index(track_id), axis=0) if track_id in ids else looks
            if len(others):
                scores[owner] = _cosine(vector, others.mean(axis=0)) if self._by_average else float((others @ vector).max())
        return scores

    def ranked(self, track_id: int) -> list[Choice]:
        """Every free player, most alike first: the full list behind "Someone else?"."""
        ranked = sorted(self.scores(track_id).items(), key=lambda item: -item[1])
        return [Choice(owner, self._names[owner], round(score, 3)) for owner, score in ranked]

    def choices(self, track_id: int) -> list[Choice]:
        """The guesses shown: the most alike players, however alike they are, then the rest of the roster to fill
        all the cards (the same people play the whole game): first those free at that time, then those named on
        another box at that moment (a name there may be wrong), then those a person said it is not, the most seen
        first within each."""
        ranked = self.ranked(track_id)[:MAX_CHOICES]
        offered = {choice.player_id for choice in ranked}
        busy = self._busy(self._spans[track_id]) if track_id in self._spans else set()
        ruled_out = self._ruled_out.get(track_id, set())
        others = sorted((owner for owner in self._names if owner not in offered),
                        key=lambda owner: (owner in ruled_out, owner in busy, -self._times_named[owner]))
        return ranked + [Choice(owner, self._names[owner], None) for owner in others[:MAX_CHOICES - len(ranked)]]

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


def _cosine(first: np.ndarray, second: np.ndarray) -> float:
    return float(first @ second / ((np.linalg.norm(first) * np.linalg.norm(second)) or 1.0))


def _apart_in_time(roster: Roster) -> dict[int, set[int]]:
    """Stretches that never share a moment though their time ranges overlap: a part taken out with × sits inside
    the range of the stretch it came from, so its owner must not count as on court at the same time."""
    family: dict[int, set[int]] = {}
    for removal in roster.removed:
        if removal.new_track is not None:
            family.setdefault(removal.track, {removal.track}).add(removal.new_track)
    apart: dict[int, set[int]] = {}
    for members in family.values():
        for member in members:
            apart.setdefault(member, set()).update(members - {member})
    return apart


def split_touched(roster: Roster) -> set[int]:
    """Ids whose stretch differs from tracks.json: both parts of a split, and any stretch with a part removed."""
    split_ids = {split.track for split in roster.splits} | {split.new_track for split in roster.splits}
    removed_ids = {removal.track for removal in roster.removed}
    return split_ids | removed_ids | {removal.new_track for removal in roster.removed if removal.new_track is not None}
