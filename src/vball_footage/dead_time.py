"""Dead-time cutting: find spans of play by measuring frame-to-frame motion.

This is a heuristic baseline. It samples frames at a low rate, scores motion
between consecutive samples, and keeps spans where motion stays above a threshold.
"""

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

SAMPLE_FPS = 2.0
FRAME_WIDTH = 160
MOTION_THRESHOLD = 4.0
MIN_GAP_SECONDS = 4.0
MIN_PLAY_SECONDS = 3.0
PRE_ROLL_SECONDS = 3.0
POST_ROLL_SECONDS = 1.0


@dataclass(frozen=True)
class Span:
    start: float
    end: float


def video_duration(video: Path) -> float:
    """Length of the video in seconds, from its frame count and frame rate."""
    capture = cv2.VideoCapture(str(video))
    if not capture.isOpened():
        raise OSError(f"Cannot open video {video}")
    fps = capture.get(cv2.CAP_PROP_FPS) or 30.0
    frames = capture.get(cv2.CAP_PROP_FRAME_COUNT)
    capture.release()
    return frames / fps


def motion_scores(video: Path, window_start: float = 0.0, window_end: float | None = None) -> tuple[list[float], float]:
    """Return one motion score per sampled frame inside the time window, and the sample interval in seconds.

    Sample times are taken from absolute frame indices, so scores line up with the source timeline.
    """
    capture = cv2.VideoCapture(str(video))
    if not capture.isOpened():
        raise OSError(f"Cannot open video {video}")
    native_fps = capture.get(cv2.CAP_PROP_FPS) or 30.0
    step = max(1, round(native_fps / SAMPLE_FPS))
    scores: list[float] = []
    previous: np.ndarray | None = None
    index = 0
    while True:
        ok, frame = capture.read()
        if not ok:
            break
        time = index / native_fps
        index += 1
        if window_end is not None and time > window_end:
            break
        if time < window_start or (index - 1) % step != 0:
            continue
        scores.append(_motion_against(previous, frame))
        previous = _prepare(frame)
    capture.release()
    return scores, step / native_fps


def _prepare(frame: np.ndarray) -> np.ndarray:
    height = round(frame.shape[0] * FRAME_WIDTH / frame.shape[1])
    small = cv2.resize(frame, (FRAME_WIDTH, height))
    return cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 0)


def _motion_against(previous: np.ndarray | None, frame: np.ndarray) -> float:
    current = _prepare(frame)
    if previous is None:
        return 0.0
    return float(np.mean(cv2.absdiff(previous, current)))


def active_spans(scores: list[float], sample_seconds: float, offset_seconds: float = 0.0) -> list[Span]:
    """Turn per-sample motion scores into merged spans of play, starting at offset_seconds."""
    spans: list[Span] = []
    run_start: int | None = None
    for index, score in enumerate(scores + [0.0]):
        if score >= MOTION_THRESHOLD and run_start is None:
            run_start = index
        elif score < MOTION_THRESHOLD and run_start is not None:
            spans.append(Span(offset_seconds + run_start * sample_seconds, offset_seconds + index * sample_seconds))
            run_start = None
    return _drop_short(_merge_close(spans))


def pad_spans(spans: list[Span], total_seconds: float, floor_seconds: float = 0.0) -> list[Span]:
    """Extend each span backwards to catch the serve and forwards to finish the rally, within [floor, total]."""
    return [
        Span(max(floor_seconds, span.start - PRE_ROLL_SECONDS), min(total_seconds, span.end + POST_ROLL_SECONDS))
        for span in spans
    ]


def merge_overlapping(spans: list[Span]) -> list[Span]:
    """Join spans that overlap after padding."""
    merged: list[Span] = []
    for span in sorted(spans, key=lambda item: item.start):
        if merged and span.start <= merged[-1].end:
            merged[-1] = Span(merged[-1].start, max(merged[-1].end, span.end))
        else:
            merged.append(span)
    return merged


def _merge_close(spans: list[Span]) -> list[Span]:
    merged: list[Span] = []
    for span in spans:
        if merged and span.start - merged[-1].end < MIN_GAP_SECONDS:
            merged[-1] = Span(merged[-1].start, span.end)
        else:
            merged.append(span)
    return merged


def _drop_short(spans: list[Span]) -> list[Span]:
    return [span for span in spans if span.end - span.start >= MIN_PLAY_SECONDS]
