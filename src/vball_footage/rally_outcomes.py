"""Who won each rally and how, labelled by a person, with a first guess from who serves next.

review/rally_outcomes.json (git-ignored with the rest of work/):
    {"rallies": [{"start": 64.59, "end": 70.83, "winner": "near", "how": "kill"}]}

`winner` is the side of the net, as the camera sees it, whose team won the point. `how` is one of HOW.
A point stopped and replayed (a ball rolled on court, say) has winner "none" and how "replayed".
A label belongs to the clip whose start is within MATCH_SECONDS of its own, so small edits to a clip's ends
keep it.

The guess: the team that wins a rally serves the next one. Where the ball is first seen in a rally tells which
end it was served from, so the first sightings fall into two groups, one per end. Which group means which side
comes from the nearest labelled rally from the same camera position (sides swap between games, so the nearest
label is the one to trust).
"""

import json
import math
from dataclasses import asdict, dataclass, replace
from functools import lru_cache
from pathlib import Path

import numpy as np

from vball_footage.ball import BallSample, read_ball_track
from vball_footage.court import CourtMap, read_court_maps
from vball_footage.whole_file import write_whole

OUTCOMES_FILE_NAME = "rally_outcomes.json"
SIDES = ("near", "far")
HOW = ("kill", "ace", "block", "serve_error", "attack_error", "other_error", "unsure")
NO_POINT = "none"  # the winner of a point stopped and replayed
REPLAYED = "replayed"
MATCH_SECONDS = 1.5
SERVE_SECONDS = 4.0  # clips start a little before the serve; the toss is seen within this
SERVE_SIGHTINGS = 5
CLUSTER_ROUNDS = 20


@dataclass(frozen=True)
class RallyOutcome:
    start: float
    end: float
    winner: str
    how: str


def _is_result(winner: object, how: object) -> bool:
    """A side and how it won, or no point because it was replayed."""
    if winner == NO_POINT:
        return how == REPLAYED
    return winner in SIDES and how in HOW


def _outcome_from(item: object) -> RallyOutcome | None:
    if not isinstance(item, dict):
        return None
    start, end = item.get("start"), item.get("end")
    times_ok = all(isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v) for v in (start, end))
    if not times_ok or not _is_result(item.get("winner"), item.get("how")):
        return None
    return RallyOutcome(float(start), float(end), str(item["winner"]), str(item["how"]))


def outcomes_from(payload: object) -> list[RallyOutcome] | None:
    """The labels in a rally_outcomes.json payload, or None if anything is malformed."""
    if not isinstance(payload, dict) or not isinstance(payload.get("rallies"), list):
        return None
    outcomes = [_outcome_from(item) for item in payload["rallies"]]
    if any(outcome is None for outcome in outcomes):
        return None
    return [outcome for outcome in outcomes if outcome is not None]


def read_outcomes(path: Path) -> list[RallyOutcome]:
    if not path.exists():
        return []
    outcomes = outcomes_from(json.loads(path.read_text()))
    if outcomes is None:
        raise ValueError(f"{path} is not a valid rally outcomes file")
    return outcomes


def write_outcomes(outcomes: list[RallyOutcome], path: Path) -> None:
    write_whole(path, json.dumps({"rallies": [asdict(outcome) for outcome in outcomes]}, indent=2) + "\n")


def set_ending(path: Path, start: float, how: object) -> bool:
    """Change how the rally starting here ended, keeping its winner. False if there is no such rally or ending."""
    outcomes = read_outcomes(path)
    ours = label_for((start, start), outcomes)
    if ours is None or ours.winner not in SIDES or how not in HOW:
        return False
    write_outcomes([replace(outcome, how=str(how)) if outcome is ours else outcome for outcome in outcomes], path)
    return True


def label_for(span: tuple[float, float], outcomes: list[RallyOutcome]) -> RallyOutcome | None:
    """The label whose clip starts closest to this one, within MATCH_SECONDS."""
    near = [outcome for outcome in outcomes if abs(outcome.start - span[0]) <= MATCH_SECONDS]
    return min(near, key=lambda outcome: abs(outcome.start - span[0])) if near else None


def first_sightings(spans: list[tuple[float, float]], ball: list[BallSample]) -> list[tuple[float, float] | None]:
    """Per clip, the average place of the ball's first few sightings near its start; None if not seen."""
    places: list[tuple[float, float] | None] = []
    for start, end in spans:
        seen = [(sample.x, sample.y) for sample in ball
                if sample.detected and start <= sample.time <= min(end, start + SERVE_SECONDS)][:SERVE_SIGHTINGS]
        places.append((float(np.mean([x for x, _ in seen])), float(np.mean([y for _, y in seen]))) if seen else None)
    return places


def serve_groups(places: list[tuple[float, float] | None], cameras: list[int]) -> list[int | None]:
    """Two groups of first sightings per camera position, one per end of the court. `cameras` numbers each
    clip's camera position (a knocked camera moves where the ends are in the picture); group ids are
    camera * 2 + end, so groups of different positions never compare equal."""
    groups: list[int | None] = [None] * len(places)
    for camera in sorted(set(cameras)):
        members = [index for index, value in enumerate(cameras) if value == camera]
        for index, end in zip(members, _two_groups(tuple(places[index] for index in members)), strict=True):
            groups[index] = None if end is None else camera * len(SIDES) + end
    return groups


@lru_cache(maxsize=16)  # tries every pair of places, and they only change when the clips do
def _two_groups(places: tuple[tuple[float, float] | None, ...]) -> tuple[int | None, ...]:
    """Two-means of the known places: of the runs started from each pair of places, the tightest split."""
    known = [index for index, place in enumerate(places) if place is not None]
    if len(known) < len(SIDES):
        return (None,) * len(places)
    points = np.array([places[index] for index in known], dtype=float)
    best: tuple[float, np.ndarray] | None = None
    for first in range(len(points)):
        for second in range(first + 1, len(points)):
            split = _two_means(points, points[[first, second]])
            spread = sum(float(((points[split == end] - points[split == end].mean(axis=0)) ** 2).sum())
                         for end in range(len(SIDES)) if (split == end).any())
            if best is None or spread < best[0]:
                best = (spread, split)
    groups: list[int | None] = [None] * len(places)
    split = best[1] if best is not None else np.zeros(len(known), dtype=int)
    for index, value in zip(known, split, strict=True):
        groups[index] = int(value)
    return tuple(groups)


def _two_means(points: np.ndarray, centres: np.ndarray) -> np.ndarray:
    split = np.zeros(len(points), dtype=int)
    for _ in range(CLUSTER_ROUNDS):
        split = np.argmin(np.linalg.norm(points[:, None] - centres[None], axis=2), axis=1)
        centres = np.array([points[split == end].mean(axis=0) if (split == end).any() else centres[end]
                            for end in range(len(SIDES))])
    return split


def guess_winners(groups: list[int | None], labels: dict[int, str]) -> list[str | None]:
    """A winner for each clip from the next clip's serve group, read with the nearest labelled clip's meaning."""
    guesses: list[str | None] = []
    for index in range(len(groups)):
        served_next = groups[index + 1] if index + 1 < len(groups) else None
        guesses.append(None if served_next is None else _side_for(served_next, index, groups, labels))
    return guesses


def _side_for(group: int, index: int, groups: list[int | None], labels: dict[int, str]) -> str | None:
    camera = group // len(SIDES)
    usable = [other for other in labels if other + 1 < len(groups) and groups[other + 1] is not None
              and groups[other + 1] // len(SIDES) == camera]
    if not usable:
        return None
    nearest = min(usable, key=lambda other: abs(other - index))
    if groups[nearest + 1] == group:
        return labels[nearest]
    return SIDES[1 - SIDES.index(labels[nearest])]


def camera_numbers(spans: list[tuple[float, float]], maps: list[CourtMap] | None) -> list[int]:
    """Which court fit (camera position) each clip starts under; all 0 without a fitted court."""
    if not maps:
        return [0] * len(spans)
    return [max((index for index, court in enumerate(maps) if court.valid_from <= start), default=0)
            for start, _ in spans]


def outcomes_state(spans_json: Path, ball_track: Path | None, court_json: Path) -> dict[str, object]:
    """Every saved clip with its label, if any, and the guess from who serves next, for the outcomes page.
    The labels live beside spans.json."""
    saved = json.loads(spans_json.read_text()) if spans_json.exists() else {}
    spans = [(float(span["start"]), float(span["end"])) for span in saved.get("spans", [])]
    ball = read_ball_track(ball_track) if ball_track is not None and ball_track.exists() else []
    groups = serve_groups(first_sightings(spans, ball), camera_numbers(spans, read_court_maps(court_json)))
    outcomes = read_outcomes(spans_json.parent / OUTCOMES_FILE_NAME)
    labels = {index: label.winner for index, span in enumerate(spans)
              if (label := label_for(span, outcomes)) and label.winner in SIDES}  # a replayed point tells no side
    rallies = []
    for index, span in enumerate(spans):
        label = label_for(span, outcomes)
        others = {other: winner for other, winner in labels.items() if other != index}
        guess = guess_winners(groups, others)[index]
        rallies.append({"start": span[0], "end": span[1], "winner": label.winner if label else None,
                        "how": label.how if label else None, "guess": guess})
    return {"rallies": rallies, "how": list(HOW), "no_point": NO_POINT, "replayed": REPLAYED}
