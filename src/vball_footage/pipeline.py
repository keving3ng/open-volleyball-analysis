"""Processing as named steps with timings, and rally cutting as a chain of switchable factors.

Two ideas live here:

- Steps: the slow processing stages (preprocess, ball tracking, cutting, rendering, player tracking). Each
  names the review files it reads and writes; `run_steps` runs them in dependency order and records how long
  each took in review/timings.json.
- Factors: small, optional changes to the rally decision. A factor either filters ball samples before the
  rally rule or adjusts the clips after it. Each can be switched on or off in review/pipeline.json, and
  `open-volleyball-score --ablate` scores every factor with and without it.
"""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from vball_footage.ball import BallSample, RallySettings, rally_spans, track_fps
from vball_footage.dead_time import Span, merge_overlapping
from vball_footage.rally_spacing import spaced_like_rallies

PIPELINE_FILE_NAME = "pipeline.json"
TIMINGS_FILE_NAME = "timings.json"
SECONDS_PER_MINUTE = 60.0

SampleFilter = Callable[[list[BallSample]], list[BallSample]]
SpanAdjuster = Callable[[list[BallSample], list[Span]], list[Span]]


@dataclass(frozen=True)
class Factor:
    """An optional change to the rally decision. Exactly one of filter_samples or adjust_spans is set."""

    name: str
    description: str
    default_on: bool
    filter_samples: SampleFilter | None = None
    adjust_spans: SpanAdjuster | None = None


# A flat serve that ends the rally crosses little higher than the net, whose top is 500 to 560 pixels down when
# filmed from further back. The usual line (RallySettings.max_y) misses it.
LOW_SERVE_MAX_Y = 560.0


def _add_low_serves(samples: list[BallSample], spans: list[Span]) -> list[Span]:
    """Add clips where the ball only flew lower. The clips already found stay exactly as they are."""
    lower = rally_spans(samples, track_fps(samples), RallySettings(max_y=LOW_SERVE_MAX_Y))
    added = [low for low in lower if not any(low.start < span.end and low.end > span.start for span in spans)]
    return sorted([*spans, *added], key=lambda span: span.start)


FACTORS: list[Factor] = [
    Factor("low_serves", "also keep short rallies whose serve never flew high", default_on=True, adjust_spans=_add_low_serves),
    Factor("rally_spacing", "mark short clips squeezed in before the next as weak, and look harder in long gaps", default_on=True, adjust_spans=spaced_like_rallies),
]


def register_factor(factor: Factor) -> None:
    if (factor.filter_samples is None) == (factor.adjust_spans is None):
        raise ValueError(f"factor {factor.name} must set exactly one of filter_samples or adjust_spans")
    if any(existing.name == factor.name for existing in FACTORS):
        raise ValueError(f"factor {factor.name} is already registered")
    FACTORS.append(factor)


def all_factors() -> list[Factor]:
    return list(FACTORS)


def enabled_factors(overrides: dict[str, bool]) -> list[Factor]:
    """Factors switched on: each factor's default, unless the overrides name it."""
    factors = all_factors()
    unknown = set(overrides) - {factor.name for factor in factors}
    if unknown:
        raise ValueError(f"unknown factors in pipeline config: {sorted(unknown)}")
    return [factor for factor in factors if overrides.get(factor.name, factor.default_on)]


def read_factor_overrides(review_dir: Path) -> dict[str, bool]:
    """Per-video switches from review/pipeline.json: {"factors": {"name": true|false}}. Missing file: none."""
    path = review_dir / PIPELINE_FILE_NAME
    if not path.exists():
        return {}
    factors = json.loads(path.read_text()).get("factors", {})
    if not isinstance(factors, dict) or not all(isinstance(value, bool) for value in factors.values()):
        raise ValueError(f"{path}: 'factors' must map factor names to true or false")
    return factors


@dataclass(frozen=True)
class Cut:
    clips: list[Span]
    weak: list[Span]  # clips an adjuster left out, for a person to keep or reject


def _left_out(before: list[Span], after: list[Span]) -> list[Span]:
    """The clips an adjuster dropped, not the ones it only joined or shortened."""
    return [span for span in merge_overlapping(before)
            if not any(span.start <= kept.start and kept.end <= span.end for kept in after)]


def _inside(spans: list[Span], window: tuple[float, float]) -> list[Span]:
    low, high = window
    clipped = [Span(max(low, span.start), min(high, span.end)) for span in spans if span.end > low and span.start < high]
    return merge_overlapping(clipped)


def _beside(span: Span, clips: list[Span]) -> Span:
    """The part of the span that no clip covers, up to the next clip."""
    return Span(max([span.start, *(clip.end for clip in clips if clip.start <= span.start)]),
                min([span.end, *(clip.start for clip in clips if clip.start > span.start)]))


def cut_rallies(samples: list[BallSample], window: tuple[float, float], settings: RallySettings,
                factors: list[Factor]) -> list[Span]:
    return cut_with_weak(samples, window, settings, factors).clips


def cut_with_weak(samples: list[BallSample], window: tuple[float, float], settings: RallySettings,
                  factors: list[Factor]) -> Cut:
    """The rally cutter: sample filters, the rally rule, clip adjusters, then clip to the window and merge."""
    if not samples:
        return Cut([], [])
    fps = track_fps(samples)
    filtered = samples
    for factor in factors:
        if factor.filter_samples is not None:
            filtered = factor.filter_samples(filtered)
    spans = rally_spans(filtered, fps, settings)
    weak: list[Span] = []
    for factor in factors:
        if factor.adjust_spans is not None:
            adjusted = factor.adjust_spans(filtered, spans)
            weak += _left_out(spans, adjusted)
            spans = adjusted
    clips = _inside(spans, window)
    beside = [_beside(span, clips) for span in _inside(weak, window)]
    return Cut(clips, [span for span in beside if span.start < span.end])


@dataclass(frozen=True)
class Step:
    """A processing stage: the review files it needs, the files it makes, and the work itself."""

    name: str
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    run: Callable[[], None]


def step_order(steps: list[Step], available: set[str]) -> list[Step]:
    """Order steps so each runs after the steps that make its inputs. Raises if an input can never exist."""
    ordered: list[Step] = []
    have = set(available)
    remaining = list(steps)
    while remaining:
        ready = [step for step in remaining if set(step.inputs) <= have]
        if not ready:
            missing = {step.name: sorted(set(step.inputs) - have) for step in remaining}
            raise ValueError(f"steps cannot run, missing inputs: {missing}")
        for step in ready:
            ordered.append(step)
            have.update(step.outputs)
            remaining.remove(step)
    return ordered


def run_steps(steps: list[Step], available: set[str], review_dir: Path, video_minutes: float) -> dict[str, float]:
    """Run steps in dependency order; write and return seconds per minute of video for each step."""
    timings: dict[str, float] = {}
    for step in step_order(steps, available):
        started = time.monotonic()
        step.run()
        elapsed = time.monotonic() - started
        timings[step.name] = round(elapsed / video_minutes, 2) if video_minutes > 0 else round(elapsed, 2)
    payload = {"unit": "seconds per minute of video", "steps": timings}
    (review_dir / TIMINGS_FILE_NAME).write_text(json.dumps(payload, indent=2) + "\n")
    return timings


def video_minutes(window: tuple[float, float]) -> float:
    return max(0.0, window[1] - window[0]) / SECONDS_PER_MINUTE
