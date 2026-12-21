"""Cut a track where its box moves on to someone else, which happens when players cross.

What a box shows is summed up by two things: its look (reid.py) and the colours down the body in six bands, from
shirt to shoes. The bands tell apart teammates in alike shirts: white or black knee pads, grey or black shoes. Both
are measured from the video's average box, since everyone in one gym is alike otherwise. A track is cut where the
few clear boxes before a moment and the few after it are unlike. On video 2 of the test set (a team mostly in black),
that took clips showing one person throughout from 80% to 94% of hand-checked boxes.
"""

from pathlib import Path

import cv2
import numpy as np

from vball_footage.tracking import Detection, Frame, Track, TrackSample, iou

BANDS = ((0.15, 0.33), (0.33, 0.50), (0.50, 0.64), (0.64, 0.76), (0.76, 0.88), (0.88, 1.0))  # shirt to shoes
BAND_SIDE = 0.2  # of the box's width left out on each side: mostly background
LIGHT_BINS, TINT_BINS = 8, 6
TINT_FROM, TINT_TO = 110, 150  # the range of LAB a and b that clothes and skin fall in
LEVELS = 256
BAND_BINS = len(BANDS) * (LIGHT_BINS + 2 * TINT_BINS)
MIN_BOX_PIXELS = 12
BAND_PIXELS = 120  # a taller box is thinned to about this many rows
CROSSING_OVERLAP = 0.35  # boxes overlapping more than this show two people, so they don't say who is in the box
BOXES_COMPARED = 3  # on each side of a possible change
SAME_PERSON = 0.6
FEW_BOXES_SLACK = {1: 0.25, 2: 0.1}  # an average of one or two boxes is unsure, so ask for a bigger change
TINY = 1e-6

BoxKey = tuple[float, tuple[float, ...]]


def body_colours(frame_bgr: np.ndarray, box: tuple[float, float, float, float]) -> np.ndarray:
    """Shares of each lightness and tint in each band down the body; zeros for a box too small to tell."""
    left, top, right, bottom = (max(0, int(edge)) for edge in box)
    side = int((right - left) * BAND_SIDE)
    body = frame_bgr[top:bottom, left + side:max(right - side, left + side + 1)]
    if body.size == 0 or body.shape[0] < MIN_BOX_PIXELS:
        return np.zeros(BAND_BINS, dtype=np.float32)
    step = max(1, body.shape[0] // BAND_PIXELS)
    lab = cv2.cvtColor(np.ascontiguousarray(body[::step, ::step]), cv2.COLOR_BGR2LAB).astype(int)
    light = lab[..., 0] * LIGHT_BINS // LEVELS
    tints = np.clip((lab[..., 1:] - TINT_FROM) * TINT_BINS // (TINT_TO - TINT_FROM), 0, TINT_BINS - 1)
    shares = []
    for start, end in BANDS:
        first = int(lab.shape[0] * start)
        rows = slice(first, max(int(lab.shape[0] * end), first + 1))
        pixels = light[rows].size
        shares.append(np.bincount(light[rows].ravel(), minlength=LIGHT_BINS) / pixels)
        shares.extend(np.bincount(tints[rows][..., tint].ravel(), minlength=TINT_BINS) / pixels for tint in range(2))
    return np.concatenate(shares).astype(np.float32)


def _from_average(rows: np.ndarray) -> np.ndarray:
    centred = rows - rows.mean(axis=0)
    return centred / np.maximum(np.linalg.norm(centred, axis=1, keepdims=True), TINY)


def box_key(time: float, box: list[float] | tuple[float, ...]) -> BoxKey:
    """The same for a detection and for the track sample written from it."""
    return round(time, 2), tuple(round(float(edge)) for edge in box)


def box_details(frames: list[Frame]) -> dict[BoxKey, np.ndarray]:
    """What each box shows, look and body colours together, from the video's average. Empty without colours."""
    boxes = [(time, box) for time, found in frames for box in found]
    if not boxes or any(box.look is None or box.colours is None for _, box in boxes):
        return {}
    looks = _from_average(np.stack([box.look for _, box in boxes]))
    colours = _from_average(np.sqrt(np.stack([box.colours for _, box in boxes])))
    return {box_key(time, box.box): row for (time, box), row in zip(boxes, np.hstack([looks, colours]), strict=True)}


def most_overlap(detection: Detection, found: list[Detection]) -> float:
    return max((iou(detection.box, other.box) for other in found if other is not detection), default=0.0)


def _alike(before: np.ndarray, after: np.ndarray) -> float:
    first, second = before.mean(axis=0), after.mean(axis=0)
    alike = float(first @ second / max(float(np.linalg.norm(first) * np.linalg.norm(second)), TINY))
    return alike + FEW_BOXES_SLACK.get(min(len(before), len(after)), 0.0)


def change_points(details: np.ndarray) -> list[int]:
    """Where a run of boxes moves on to someone else: indexes of the first box of each new person."""
    scores = np.array([_alike(details[max(0, at - BOXES_COMPARED):at], details[at:at + BOXES_COMPARED])
                       for at in range(1, len(details))])
    changes = []
    while len(scores) and scores.min() < SAME_PERSON:
        at = int(scores.argmin())
        changes.append(at + 1)
        scores[max(0, at - BOXES_COMPARED + 1):at + BOXES_COMPARED - 1] = 1.0  # one change, not several in a row
    return sorted(changes)


def cut_at_changes(tracks: list[Track], frames: list[Frame]) -> list[Track]:
    """The tracks, each cut where the person in it changes, numbered again from 1."""
    details = box_details(frames)
    if not details:
        return tracks
    clear = {box_key(time, box.box) for time, found in frames for box in found
             if most_overlap(box, found) < CROSSING_OVERLAP}
    pieces: list[Track] = []
    for track in tracks:
        keys = [box_key(sample.time, sample.box) for sample in track.samples]
        shown = [index for index, key in enumerate(keys) if key in clear]
        changes = change_points(np.stack([details[keys[index]] for index in shown])) if shown else []
        # Between the last clear box of one person and the first of the next, cut halfway.
        cuts = [(shown[at - 1] + shown[at] + 1) // 2 for at in changes]
        for start, end in zip([0, *cuts], [*cuts, len(keys)], strict=True):
            pieces.append(_piece(track, track.samples[start:end], len(pieces) + 1))
    return pieces


def _piece(track: Track, samples: list[TrackSample], track_id: int) -> Track:
    return Track(track_id, samples, track.appearances, samples[-1].time, track.look)


def with_body_colours(video: Path, frames: list[Frame]) -> list[Frame]:
    """The same detections with body colours read from the video, for ones saved before colours were."""
    capture = cv2.VideoCapture(str(video))
    coloured = []
    for time, found in frames:
        capture.set(cv2.CAP_PROP_POS_MSEC, time * 1000)
        ok, frame = capture.read()
        if not ok:
            capture.release()
            raise OSError(f"Cannot read {video} at {time} s")
        coloured.append((time, [Detection(box.box, box.score, box.appearance, box.look, body_colours(frame, box.box))
                                for box in found]))
    capture.release()
    return coloured
