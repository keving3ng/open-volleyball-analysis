"""Replays naming a recording rally by rally, to measure how often the guesses are right with only the names given
by then.

At each rally the stretches not seen before are guessed as the Check guesses page would, then corrected: only after
that do their names teach the guesses. Truth is the names a person checked one stretch at a time; splits and removed
parts are taken as given, since they decide what the stretches are. Nothing is read from the video: a stretch with no
saved appearance vector gets no guess.
"""

import json
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from vball_footage.court import COURT_FILE_NAME, read_court_maps
from vball_footage.dead_time import Span
from vball_footage.player_suggest import Suggester, on_court_tracks, split_touched
from vball_footage.rally_report import read_ground_truth
from vball_footage.reid import (
    EMBEDDINGS_FILE_NAME,
    embeddings_preparation,
    read_track_embeddings,
    tracks_fingerprint,
)
from vball_footage.roster import (
    BOXES_FILE_NAME,
    ROSTER_FILE_NAME,
    TRACKS_FILE_NAME,
    Player,
    Roster,
    is_verified,
    player_for,
    read_roster,
    stretches_of,
)
from vball_footage.stretch_vectors import (
    STRETCH_VECTORS_FILE_NAME,
    read_stretch_vectors,
)
from vball_footage.tracking import iou

SPANS_FILE_NAME = "spans.json"
TOP = 3
SAME_BOX_IOU = 0.5


@dataclass(frozen=True)
class Guess:
    rally: int
    track_id: int
    truth: str
    first: str | None
    top: tuple[str, ...]
    is_new_player: bool  # nobody had named them yet, so no guess could be right


def revealed_roster(roster: Roster, seen: set[int]) -> Roster:
    """The roster as it stood once the stretches in `seen` had been checked, and nothing later."""
    players = [Player(id=player.id, name=player.name, tracks=[t for t in player.tracks if t in seen and is_verified(t, roster)])
               for player in roster.players]
    return replace(roster, players=players, accepted=[], filled=[], batch_checked=[], drawn=[], not_them=[], joined={},
                   not_named=[t for t in roster.not_named if t in seen], skipped=[t for t in roster.skipped if t in seen],
                   mixed=[t for t in roster.mixed if t in seen], not_person=[t for t in roster.not_person if t in seen],
                   not_player=[t for t in roster.not_player if t in seen],
                   other_team=[t for t in roster.other_team if t in seen])


def checked_names(tracks: list[dict], roster: Roster) -> dict[int, str]:
    """Each stretch a person named one at a time, and who they said it was."""
    filled = set(roster.filled)
    names = {}
    for stretch in stretches_of(tracks, roster):
        track_id = int(stretch["id"])
        owner = player_for(stretch, roster)
        if owner is not None and is_verified(track_id, roster) and track_id not in filled:
            names[track_id] = owner
    return names


def replay(tracks: list[dict], roster: Roster, vectors: dict[int, np.ndarray], rallies: list[Span],
           on_court: set[int] | None = None) -> Iterator[Guess]:
    """One guess for each checked stretch, at the first rally it shows in."""
    truth = checked_names(tracks, roster)
    spans = {int(s["id"]): (s["samples"][0]["t"], s["samples"][-1]["t"]) for s in stretches_of(tracks, roster)}
    seen: set[int] = set()
    for number, rally in enumerate(sorted(rallies, key=lambda span: span.start)):
        new = {t for t, (start, end) in spans.items() if t not in seen and start <= rally.end and rally.start <= end}
        known = revealed_roster(roster, seen)
        suggester = Suggester(tracks, known, vectors)
        assigned = suggester.assign(rally.start, rally.end, players_only=on_court)
        named = {player.id for player in known.players if player.tracks}
        for track_id in sorted(new & truth.keys()):
            ranked = tuple(choice.player_id for choice in suggester.ranked(track_id)[:TOP])
            yield Guess(number, track_id, truth[track_id], assigned.get(track_id), ranked, truth[track_id] not in named)
        seen |= new


def stretch_under_boxes(stretches: list[dict], boxes: list[dict]) -> list[int | None]:
    """The stretch under each labelled box, one box to a stretch at any moment, best overlaps first."""
    at: dict[float, list[tuple[int, tuple[float, ...]]]] = {}
    for stretch in stretches:
        for sample in stretch["samples"]:
            at.setdefault(round(sample["t"], 2), []).append((int(stretch["id"]), tuple(sample["box"])))
    pairs = sorted(((iou(tuple(box["box"]), found), index, track_id)
                    for index, box in enumerate(boxes) for track_id, found in at.get(round(box["t"], 2), [])), reverse=True)
    under: list[int | None] = [None] * len(boxes)
    taken: set[tuple[float, int]] = set()
    for overlap, index, track_id in pairs:
        key = (round(boxes[index]["t"], 2), track_id)
        if overlap >= SAME_BOX_IOU and under[index] is None and key not in taken:
            under[index] = track_id
            taken.add(key)
    return under


def identity_switches(boxes: list[dict], under: list[int | None], rallies: list[Span]) -> int:
    """How often, within a rally, the stretch following a player changes."""
    switches = 0
    for rally in rallies:
        last: dict[str, int] = {}
        for box, track_id in sorted(zip(boxes, under, strict=True), key=lambda pair: pair[0]["t"]):
            if track_id is None or not rally.start <= box["t"] <= rally.end:
                continue
            switches += last.get(box["player"], track_id) != track_id
            last[box["player"]] = track_id
    return switches


def _share(part: int, whole: int) -> str:
    return f"{part / whole:.0%} ({part}/{whole})" if whole else "none to count"


def _vectors(review: Path, tracks: list[dict], roster: Roster) -> dict[int, np.ndarray] | None:
    """The saved appearance vectors, as the editor combines them: split stretches have their own."""
    tracks_path = review / TRACKS_FILE_NAME
    embeddings = review / EMBEDDINGS_FILE_NAME
    whole = read_track_embeddings(embeddings, tracks_path)
    if whole is None:
        return None
    touched = split_touched(roster)
    vectors = {track_id: vector for track_id, vector in whole.items() if track_id not in touched}
    fingerprint = f"{tracks_fingerprint(tracks_path)}:{embeddings_preparation(embeddings)}"
    saved = {(k[0], round(k[1], 6), round(k[2], 6), k[3]): v
             for k, v in read_stretch_vectors(review / STRETCH_VECTORS_FILE_NAME, fingerprint).items()}
    for stretch in stretches_of(tracks, roster):
        track_id, samples = int(stretch["id"]), stretch["samples"]
        key = (track_id, round(samples[0]["t"], 6), round(samples[-1]["t"], 6), len(samples))
        if track_id in touched and key in saved:
            vectors[track_id] = saved[key]
    return vectors


def naming_lines(review: Path) -> list[str]:
    """The replay's measures for one recording's review folder. Point it at a copy to keep the labels frozen."""
    tracks_path = review / TRACKS_FILE_NAME
    if not tracks_path.exists():
        return ["naming: no tracks"]
    tracks = json.loads(tracks_path.read_text())["tracks"]
    roster = read_roster(review / ROSTER_FILE_NAME)
    vectors = _vectors(review, tracks, roster)
    rallies = read_ground_truth(review / SPANS_FILE_NAME).rallies
    if vectors is None or not rallies:
        return ["naming: no appearance vectors or no rallies"]
    stretches = stretches_of(tracks, roster)
    maps = read_court_maps(review / COURT_FILE_NAME)
    guesses = list(replay(tracks, roster, vectors, rallies, on_court_tracks(stretches, maps) if maps else None))
    boxes_path = review / BOXES_FILE_NAME
    boxes = json.loads(boxes_path.read_text())["boxes"] if boxes_path.exists() else []
    return summary(guesses, stretches, roster, checked_names(tracks, roster),
                   [box for box in boxes if box.get("verified", True)], rallies)


def summary(guesses: list[Guess], stretches: list[dict], roster: Roster, truth: dict[int, str], boxes: list[dict],
            rallies: list[Span]) -> list[str]:
    guessable = [g for g in guesses if not g.is_new_player]
    guessed_ones = [g for g in guessable if g.first is not None]
    right = sum(g.first == g.truth for g in guessed_ones)
    in_top = sum(g.truth in g.top for g in guessed_ones)
    corrections = sum(g.first != g.truth for g in guesses)
    under = stretch_under_boxes(stretches, boxes)
    guessed = {g.track_id for g in guesses if g.first is not None}
    players = set(truth.values())
    unchecked = sum(player_for(s, roster) is not None and int(s["id"]) not in truth for s in stretches)
    missing = len(guessable) - len(guessed_ones)
    return [
        (f"naming: where a guess was offered, first right {_share(right, len(guessed_ones))}, in the top {TOP} "
         f"{_share(in_top, len(guessed_ones))}; no guess for {missing} more; {len(guesses) - len(guessable)} first sights of a player"),
        (f"naming: {corrections} of {len(guesses)} checked stretches would need naming by hand, "
         f"{corrections / max(1, len(rallies)):.2f} a rally; {unchecked} named stretches never checked one by one"),
        (f"naming: {len(truth) / max(1, len(players)):.1f} checked stretches a player ({len(players)} players), "
         f"{identity_switches(boxes, under, rallies)} identity switches within rallies"),
        (f"naming: labelled boxes on a stretch {_share(sum(t is not None for t in under), len(boxes))}, "
         f"with a guess {_share(sum(t in guessed for t in under), len(boxes))}"),
    ]
