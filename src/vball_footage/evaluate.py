"""Score cutter spans against hand-labelled rallies.

Labels are a CSV with start_seconds,end_seconds,note in the original video's clock.
Scoring samples the labelled range on a fixed grid and compares "in play" between labels and predictions.
"""

import csv
from dataclasses import dataclass
from pathlib import Path

from vball_footage.dead_time import Span

GRID_SECONDS = 0.5
DEFAULT_TOLERANCE_SECONDS = 1.5


@dataclass(frozen=True)
class Score:
    precision: float
    recall: float
    f1: float
    serves_caught: int
    rallies: int


def read_labels(path: Path) -> list[Span]:
    with path.open() as handle:
        return [Span(float(row["start_seconds"]), float(row["end_seconds"])) for row in csv.DictReader(handle)]


def _covered(spans: list[Span], time: float) -> bool:
    return any(span.start <= time <= span.end for span in spans)


def _near_boundary(labels: list[Span], time: float, tolerance: float) -> bool:
    return any(abs(time - label.start) < tolerance or abs(time - label.end) < tolerance for label in labels)


def _serve_caught(predicted: list[Span], serve: float, tolerance: float) -> bool:
    return any(span.start <= serve + tolerance and span.end >= serve - tolerance for span in predicted)


def score_spans(
    predicted: list[Span],
    labels: list[Span],
    window: tuple[float, float],
    tolerance: float = DEFAULT_TOLERANCE_SECONDS,
) -> Score:
    """Grid-sampled precision and recall of play time, plus how many labelled serves fall inside a prediction.

    Hand labels are rough, so grid points within `tolerance` seconds of a label boundary are not scored,
    and a serve counts as caught if a prediction covers any point within `tolerance` of the labelled start.
    """
    true_positive = false_positive = false_negative = 0
    time = window[0]
    while time <= window[1]:
        if _near_boundary(labels, time, tolerance):
            time += GRID_SECONDS
            continue
        actual = _covered(labels, time)
        guessed = _covered(predicted, time)
        true_positive += actual and guessed
        false_positive += guessed and not actual
        false_negative += actual and not guessed
        time += GRID_SECONDS
    precision = true_positive / (true_positive + false_positive) if true_positive + false_positive else 0.0
    recall = true_positive / (true_positive + false_negative) if true_positive + false_negative else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    serves = sum(_serve_caught(predicted, label.start, tolerance) for label in labels)
    return Score(precision, recall, f1, serves, len(labels))
