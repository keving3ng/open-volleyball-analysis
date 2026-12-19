"""Compare predicted clips with hand-edited clips, rally by rally.

Hand-edited ends are loose: they always include the end of play, plus a variable amount of celebration.
So a start is judged on accuracy, and an end only on whether it cuts the play short.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from statistics import median

from vball_footage.dead_time import Span

START_TOLERANCE_SECONDS = 1.5
END_SHORTFALL_SECONDS = 1.5


@dataclass(frozen=True)
class GroundTruth:
    rallies: list[Span]
    rejected: list[Span]


@dataclass(frozen=True)
class RallyReport:
    rallies: int
    clips: int
    found: int
    good_starts: int
    median_start_error: float
    cut_short: int
    merged: int
    split: int
    false_clips: int
    rejected_kept: int
    kept_seconds: float
    truth_seconds: float
    extra_seconds: float
    missed_seconds: float

    @property
    def fixes_needed(self) -> int:
        """Edits a person makes in the editor: add a missed rally, move a bad start, extend a short end,
        split a merged clip, rejoin a split rally, or drop a false clip."""
        bad_starts = self.found - self.good_starts
        return (self.rallies - self.found) + bad_starts + self.cut_short + self.merged + self.split + self.false_clips

    def summary(self) -> str:
        return (
            f"fixes needed {self.fixes_needed} over {self.clips} clips, found {self.found}/{self.rallies}, good starts {self.good_starts}, "
            f"median start error {self.median_start_error:+.1f}s, cut short {self.cut_short}, "
            f"merged {self.merged}, split {self.split}, false clips {self.false_clips}, "
            f"rejected kept {self.rejected_kept}, kept {self.kept_seconds:.0f}s vs truth {self.truth_seconds:.0f}s "
            f"(extra {self.extra_seconds:.0f}s, missed {self.missed_seconds:.0f}s)"
        )


def read_ground_truth(path: Path) -> GroundTruth:
    saved = json.loads(path.read_text())
    return GroundTruth(
        rallies=[Span(float(item["start"]), float(item["end"])) for item in saved["spans"]],
        rejected=[Span(float(item["start"]), float(item["end"])) for item in saved.get("rejected", [])],
    )


def _overlap(first: Span, second: Span) -> float:
    return max(0.0, min(first.end, second.end) - max(first.start, second.start))


def _overlapping(spans: list[Span], target: Span) -> list[Span]:
    return [span for span in spans if _overlap(span, target) > 0]


def _total(spans: list[Span]) -> float:
    return sum(span.end - span.start for span in spans)


def _covered_seconds(spans: list[Span], target: Span) -> float:
    return sum(_overlap(span, target) for span in spans)


def in_window(spans: list[Span], window: tuple[float, float]) -> list[Span]:
    """Spans that start inside the window (whole spans, not clipped)."""
    return [span for span in spans if window[0] <= span.start < window[1]]


def compare(predicted: list[Span], truth: GroundTruth, window: tuple[float, float]) -> RallyReport:
    rallies = in_window(truth.rallies, window)
    guesses = in_window(predicted, window)
    start_errors: list[float] = []
    cut_short = split = 0
    for rally in rallies:
        hits = _overlapping(guesses, rally)
        if not hits:
            continue
        start_errors.append(min(hit.start for hit in hits) - rally.start)
        cut_short += max(hit.end for hit in hits) < rally.end - END_SHORTFALL_SECONDS
        split += len(hits) > 1
    truth_seconds = _total(rallies)
    covered = sum(_covered_seconds(guesses, rally) for rally in rallies)
    return RallyReport(
        rallies=len(rallies),
        clips=len(guesses),
        found=len(start_errors),
        good_starts=sum(abs(error) <= START_TOLERANCE_SECONDS for error in start_errors),
        median_start_error=median(start_errors) if start_errors else 0.0,
        cut_short=cut_short,
        merged=sum(len(_overlapping(rallies, guess)) > 1 for guess in guesses),
        split=split,
        false_clips=sum(not _overlapping(rallies, guess) for guess in guesses),
        rejected_kept=sum(bool(_overlapping(guesses, rejected)) for rejected in in_window(truth.rejected, window)),
        kept_seconds=_total(guesses),
        truth_seconds=truth_seconds,
        extra_seconds=_total(guesses) - covered,
        missed_seconds=truth_seconds - covered,
    )
