"""Choose the clips that are spaced the way rallies are.

After a rally the ball goes back to the server, so the next one starts some seconds later. A short clip squeezed in
right before another is usually that ball being passed back, and a long gap often hides a serve that missed. So weaker
candidates are looked at too, and the set of clips is kept whose own evidence and gaps are together the likeliest.
A short missed serve can look just like a ball passed back, so pipeline.py keeps the clips dropped here as weak ones.

How much each thing counts has to be fitted to checked videos, and those numbers aren't part of this project. Set
OPEN_VOLLEYBALL_RALLY_SPACING to a JSON file with the fields of SpacingNumbers; without it clips are left as they are.
"""

import json
import math
import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from vball_footage.ball import (
    BallSample,
    RallySettings,
    fast_ball_seconds,
    rally_spans,
    track_fps,
)
from vball_footage.dead_time import Span, merge_overlapping

SPACING_SETTING = "OPEN_VOLLEYBALL_RALLY_SPACING"
SHORTEST_GAP_SECONDS = 0.3
LEAST_CHANCE = 0.004
SURE = 99.0
USUAL_SHORT_SECONDS, USUAL_FAST_SECONDS, MOST_FAST_SECONDS = 6.5, 0.6, 1.5
MOST_OVERLAP_SECONDS = 1.5
MOST_LEFT_OUT_IN_A_ROW = 13


@dataclass(frozen=True)
class SpacingNumbers:
    usual_gap_seconds: float
    gap_spread: float  # of the logarithm of the gap
    long_gap_chance: float  # a timeout, a change of sides
    sure_seconds: float  # a clip this long always stays
    base: float
    per_second: float
    per_fast_second: float
    weak: float
    weak_candidates: RallySettings  # lower, sparser and shorter flight than a clip usually needs


@dataclass(frozen=True)
class Candidate:
    span: Span
    evidence: float  # log odds that it is a rally, before looking at its neighbours


def read_spacing_numbers(path: Path) -> SpacingNumbers:
    saved = json.loads(path.read_text())
    try:
        return SpacingNumbers(**{**saved, "weak_candidates": RallySettings(**saved["weak_candidates"])})
    except (KeyError, TypeError) as error:
        raise ValueError(f"{path} doesn't hold the numbers rally spacing needs: {error}") from error


def _overlap(first: Span, second: Span) -> float:
    return min(first.end, second.end) - max(first.start, second.start)


def _evidence(span: Span, fast_seconds: float, is_weak: bool, numbers: SpacingNumbers) -> float:
    length = span.end - span.start
    if length >= numbers.sure_seconds and not is_weak:
        return SURE
    return (numbers.base + numbers.per_second * (min(length, numbers.sure_seconds) - USUAL_SHORT_SECONDS)
            + numbers.per_fast_second * (min(fast_seconds, MOST_FAST_SECONDS) - USUAL_FAST_SECONDS)
            + (numbers.weak if is_weak else 0.0))


def _gap_evidence(seconds: float, numbers: SpacingNumbers) -> float:
    gap = max(seconds, SHORTEST_GAP_SECONDS)
    away = math.log(gap / numbers.usual_gap_seconds) / numbers.gap_spread
    long_gap = numbers.long_gap_chance if gap > numbers.usual_gap_seconds else 0.0
    return math.log((1 - numbers.long_gap_chance) * math.exp(-away * away / 2) + long_gap + LEAST_CHANCE)


def likeliest(candidates: Sequence[Candidate], numbers: SpacingNumbers) -> list[Span]:
    """The candidates, in time order, that together are the likeliest rallies."""
    totals = [candidate.evidence for candidate in candidates]
    before: list[int | None] = [None] * len(candidates)
    for index, candidate in enumerate(candidates):
        for earlier in range(max(0, index - MOST_LEFT_OUT_IN_A_ROW - 1), index):
            gap = candidate.span.start - candidates[earlier].span.end
            if gap < -MOST_OVERLAP_SECONDS:
                continue
            total = totals[earlier] + candidate.evidence + _gap_evidence(gap, numbers)
            if total > totals[index]:
                totals[index], before[index] = total, earlier
    chosen = []
    place = max(range(len(candidates)), key=totals.__getitem__, default=None)
    while place is not None:
        chosen.append(candidates[place].span)
        place = before[place]
    return chosen[::-1]


def spaced_like_rallies(samples: list[BallSample], spans: list[Span]) -> list[Span]:
    path = os.environ.get(SPACING_SETTING)
    if not path:
        return spans
    numbers = read_spacing_numbers(Path(path))
    whole = merge_overlapping(spans)  # a long rally may still be in pieces, each short enough to drop
    weak = [span for span in rally_spans(samples, track_fps(samples), numbers.weak_candidates)
            if all(_overlap(span, strong) <= MOST_OVERLAP_SECONDS for strong in whole)]
    found = sorted([(span, False) for span in whole] + [(span, True) for span in weak], key=lambda each: each[0].start)
    fast = fast_ball_seconds(samples, [span for span, _ in found])
    candidates = [Candidate(span, _evidence(span, seconds, is_weak, numbers))
                  for (span, is_weak), seconds in zip(found, fast, strict=True)]
    return likeliest(candidates, numbers)
