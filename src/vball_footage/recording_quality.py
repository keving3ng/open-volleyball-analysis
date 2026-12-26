"""Say before a game is reviewed whether its recording is poor, and why: python -m vball_footage.recording_quality work/review.

Where "poor" starts has to be fitted to real games, and those numbers aren't part of this project. Set
OPEN_VOLLEYBALL_RECORDING_LIMITS to a JSON file with the fields of Limits; without it the recording is measured and
no warning is given.
"""

import argparse
import json
import os
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
from statistics import median

from vball_footage.ball import BallSample, read_ball_track
from vball_footage.dead_time import Span
from vball_footage.review import BALL_TRACK_FILE_NAME
from vball_footage.tracking import SAMPLE_FPS

LIMITS_SETTING = "OPEN_VOLLEYBALL_RECORDING_LIMITS"
TRACKS_FILE_NAME = "tracks.json"
SPANS_FILE_NAME = "spans.json"
FRAME_WIDTH = 1920
EDGE_PIXELS = 20.0
SECONDS_PER_MINUTE = 60.0
COVERED_SHARE = 0.8
LEAST_HEIGHT_RATIO = 0.7
LOST_AFTER_SECONDS = 1.0

Box = tuple[float, float, float, float]
Track = list[tuple[float, Box]]


@dataclass(frozen=True)
class Limits:
    least_ball_seen: float
    least_people: float
    most_doubled: float
    most_lost_per_minute: float


@dataclass(frozen=True)
class Quality:
    ball_seen: float
    people: float
    doubled: float
    lost_per_minute: float
    warnings: list[str]


def read_limits() -> Limits | None:
    path = os.environ.get(LIMITS_SETTING)
    if not path or not Path(path).exists():
        return None
    try:
        return Limits(**json.loads(Path(path).read_text()))
    except (TypeError, ValueError) as error:
        raise ValueError(f"{path} doesn't hold the limits for a poor recording: {error}") from error


def assess(review: Path, limits: Limits | None) -> Quality:
    """Measure a review folder. Play is its clips, or the whole tracked stretch before there are any."""
    ball = read_ball_track(review / BALL_TRACK_FILE_NAME)
    play = _play(review / SPANS_FILE_NAME, ball)
    tracks = _read_tracks(review / TRACKS_FILE_NAME)
    in_play = [sample for sample in ball if any(span.start <= sample.time <= span.end for span in play)]
    if not in_play:
        unchecked = [] if limits is None else ["No play was found in this recording, so it could not be checked."]
        return Quality(0.0, 0.0, 0.0, 0.0, unchecked)
    moments = _moments(tracks, play)
    ball_seen = sum(sample.detected for sample in in_play) / len(in_play)
    people = _typical_people(moments, play)
    doubled = _doubled_share(moments)
    lost = _lost_per_minute(tracks, play)
    measured = Quality(ball_seen, people, doubled, lost, [])
    if limits is None:
        return measured
    warnings = measured.warnings
    if ball_seen < limits.least_ball_seen:
        warnings.append(f"The ball was seen in only {ball_seen:.0%} of play, so rallies and touches may be missed. "
                        "Keep the whole flight of the ball in the picture, with good light and a plain background.")
    if people < limits.least_people:
        warnings.append(f"Usually only {people:.0f} people were found during play, so some players may be missing. "
                        "Film from higher up or further back, so the whole court is in view.")
    if doubled > limits.most_doubled:
        warnings.append(f"Boxes sat on top of each other in {doubled:.0%} of play, so one player may be counted twice "
                        "or hidden behind another. Film from higher up, behind one end of the court.")
    if lost > limits.most_lost_per_minute:
        warnings.append(f"Players kept disappearing (about {lost:.0f} times a minute for each player), so naming them "
                        "will take more work. Keep the camera still, with a clear view of everyone.")
    return measured


def _play(spans_json: Path, ball: Sequence[BallSample]) -> list[Span]:
    if spans_json.exists():
        return [Span(span["start"], span["end"]) for span in json.loads(spans_json.read_text())["spans"]]
    return [Span(ball[0].time, ball[-1].time)] if ball else []


def _read_tracks(path: Path) -> list[Track]:
    return [[(sample["t"], tuple(sample["box"])) for sample in track["samples"]]
            for track in json.loads(path.read_text())["tracks"]]


def _moments(tracks: list[Track], play: list[Span]) -> dict[float, list[Box]]:
    moments: dict[float, list[Box]] = {}
    for track in tracks:
        for time, box in track:
            if any(span.start <= time <= span.end for span in play):
                moments.setdefault(time, []).append(box)
    return moments


def _typical_people(moments: dict[float, list[Box]], play: list[Span]) -> float:
    """The middle number of boxes over play, counting the moments when nobody at all was found."""
    counts = [len(boxes) for boxes in moments.values()]
    expected = sum(int((span.end - span.start) * SAMPLE_FPS) for span in play)
    counts += [0] * max(0, expected - len(counts))
    return float(median(counts)) if counts else 0.0


def _doubled_share(moments: dict[float, list[Box]]) -> float:
    doubled = Counter(any(_is_doubled(first, second) for first, second in combinations(boxes, 2))
                      for boxes in moments.values())
    return doubled[True] / len(moments) if moments else 0.0


def _is_doubled(first: Box, second: Box) -> bool:
    """One box mostly inside another of about its height. A much smaller one is someone further back."""
    heights = sorted((first[3] - first[1], second[3] - second[1]))
    if heights[0] <= 0 or heights[0] / heights[1] < LEAST_HEIGHT_RATIO:
        return False
    width = min(first[2], second[2]) - max(first[0], second[0])
    height = min(first[3], second[3]) - max(first[1], second[1])
    smaller = min((box[2] - box[0]) * (box[3] - box[1]) for box in (first, second))
    return max(0.0, width) * max(0.0, height) >= COVERED_SHARE * smaller


def _lost_per_minute(tracks: list[Track], play: list[Span]) -> float:
    """How often a box stops partway through play, away from the sides of the picture, per minute of one player."""
    seen = lost = 0
    for track in tracks:
        next_times = [time for time, _ in track[1:]] + [float("inf")]
        for (time, box), next_time in zip(track, next_times, strict=True):
            span = next((span for span in play if span.start <= time <= span.end), None)
            if span is None:
                continue
            seen += 1
            stops = next_time - time > LOST_AFTER_SECONDS and span.end - time > LOST_AFTER_SECONDS
            lost += stops and EDGE_PIXELS < box[0] and box[2] < FRAME_WIDTH - EDGE_PIXELS
    return lost / (seen / SAMPLE_FPS / SECONDS_PER_MINUTE) if seen else 0.0


def main(arguments: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Say whether a recording is poor, and why.")
    parser.add_argument("review", type=Path)
    review = parser.parse_args(arguments).review
    missing = [name for name in (BALL_TRACK_FILE_NAME, TRACKS_FILE_NAME) if not (review / name).exists()]
    if missing:
        parser.error(f"{review} has no {' or '.join(missing)}: track the ball and find the players first")
    limits = read_limits()
    quality = assess(review, limits)
    if limits is None:
        print(f"No limits are set, so no warnings are given. Ball seen in {quality.ball_seen:.0%} of play, "
              f"{quality.people:g} people usually found, boxes doubled in {quality.doubled:.0%} of play, "
              f"each player lost {quality.lost_per_minute:.1f} times a minute.")
        return
    for warning in quality.warnings or ["The recording looks fine."]:
        print(warning)


if __name__ == "__main__":
    main()
