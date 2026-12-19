"""Player tracking: detect people on play spans, link detections over time, group tracks by appearance.

Detector: torchvision Faster R-CNN (BSD-3 code, COCO weights), person class only.
Tracker: each sample's detections are matched to recent tracks by box overlap, or, when a player moved
too far for boxes to overlap, by how close the box is for the time passed. Tracks are then grouped by
shirt colour; two tracks seen at the same moment are never put in one group (they are two people).
Detections are saved in review/person_detections.npz so linking and grouping can be re-run without the
detector.
"""

from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

PERSON_LABEL = 1
MIN_DETECTION_SCORE = 0.5
MIN_IOU = 0.15
MAX_GAP_SECONDS = 2.0
SAMPLE_FPS = 4.0
HUE_BINS = 12
APPEARANCE_BINS = HUE_BINS + 3  # hues, then dark, grey and light
SHIRT_TOP, SHIRT_BOTTOM, SHIRT_SIDE = 0.18, 0.45, 0.25  # chest area as fractions of the person's box
MIN_SATURATION = 70
DARK_VALUE = 60
LIGHT_VALUE = 180
SAME_PERSON_SIMILARITY = 0.95
# A player runs at most about two body heights a second; the box height says how big a body is on screen.
MAX_HEIGHTS_PER_SECOND = 2.0
MIN_ALLOWED_SHIFT_HEIGHTS = 0.3
MAX_HEIGHT_CHANGE = 1.4
APPEARANCE_SAMPLES = 5
DETECTIONS_FILE_NAME = "person_detections.npz"


@dataclass(frozen=True)
class Detection:
    box: tuple[float, float, float, float]
    score: float
    appearance: np.ndarray | None = field(default=None, compare=False)


@dataclass
class TrackSample:
    time: float
    box: tuple[float, float, float, float]


@dataclass
class Track:
    track_id: int
    samples: list[TrackSample] = field(default_factory=list)
    appearances: list[np.ndarray] = field(default_factory=list)
    last_time: float = 0.0

    @property
    def appearance(self) -> np.ndarray | None:
        """Mean shirt-colour histogram over the samples kept for this track."""
        return np.mean(self.appearances, axis=0) if self.appearances else None

    def add(self, time: float, detection: Detection) -> None:
        self.samples.append(TrackSample(time, detection.box))
        self.last_time = time
        if detection.appearance is not None and len(self.appearances) < APPEARANCE_SAMPLES:
            self.appearances.append(detection.appearance)


def select_device() -> str:
    import torch

    if torch.cuda.is_available():
        return "cuda"
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def load_detector(device: str):  # noqa: ANN201 - torch module type is optional at import time
    import torch
    from torchvision.models.detection import (
        FasterRCNN_MobileNet_V3_Large_320_FPN_Weights,
        fasterrcnn_mobilenet_v3_large_320_fpn,
    )

    weights = FasterRCNN_MobileNet_V3_Large_320_FPN_Weights.DEFAULT
    model = fasterrcnn_mobilenet_v3_large_320_fpn(weights=weights)
    model.eval()
    model.to(torch.device(device))
    return model


def detect_people(model, device: str, frame_rgb: np.ndarray) -> list[Detection]:  # noqa: ANN001
    import torch

    tensor = torch.from_numpy(frame_rgb).permute(2, 0, 1).float() / 255.0
    with torch.no_grad():
        output = model([tensor.to(device)])[0]
    detections: list[Detection] = []
    for box, label, score in zip(output["boxes"].cpu().tolist(), output["labels"].cpu().tolist(),
                                 output["scores"].cpu().tolist(), strict=True):
        if label == PERSON_LABEL and score >= MIN_DETECTION_SCORE:
            detections.append(Detection(tuple(box), score))
    return detections


def iou(first: tuple[float, ...], second: tuple[float, ...]) -> float:
    x1, y1 = max(first[0], second[0]), max(first[1], second[1])
    x2, y2 = min(first[2], second[2]), min(first[3], second[3])
    intersection = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    first_area = (first[2] - first[0]) * (first[3] - first[1])
    second_area = (second[2] - second[0]) * (second[3] - second[1])
    union = first_area + second_area - intersection
    return intersection / union if union > 0 else 0.0


def match_score(previous: tuple[float, float, float, float], box: tuple[float, float, float, float],
                seconds: float) -> float:
    """How well a new box continues a track: above 1 when the boxes overlap, 0 to 1 when the box is near
    enough for the time passed, and 0 when it cannot be the same person."""
    overlap = iou(previous, box)
    if overlap >= MIN_IOU:
        return 1.0 + overlap
    height, new_height = previous[3] - previous[1], box[3] - box[1]
    if height <= 0 or new_height <= 0 or not 1 / MAX_HEIGHT_CHANGE <= new_height / height <= MAX_HEIGHT_CHANGE:
        return 0.0
    allowed = max(MIN_ALLOWED_SHIFT_HEIGHTS, MAX_HEIGHTS_PER_SECOND * seconds) * height
    shift = float(np.hypot((box[0] + box[2] - previous[0] - previous[2]) / 2, (box[1] + box[3] - previous[1] - previous[3]) / 2))
    return max(0.0, 1.0 - shift / allowed)


def link_detections(tracks: list[Track], detections: list[Detection], time: float) -> None:
    """Attach detections to recent tracks, best matches first; unmatched detections start new tracks."""
    active = [track for track in tracks if time - track.last_time <= MAX_GAP_SECONDS]
    pairs = []
    for track in active:
        for index, detection in enumerate(detections):
            score = match_score(track.samples[-1].box, detection.box, time - track.last_time)
            if score > 0:
                pairs.append((score, track.track_id, index))
    used_tracks: set[int] = set()
    used_detections: set[int] = set()
    by_id = {track.track_id: track for track in active}
    for _, track_id, index in sorted(pairs, reverse=True):
        if track_id in used_tracks or index in used_detections:
            continue
        by_id[track_id].add(time, detections[index])
        used_tracks.add(track_id)
        used_detections.add(index)
    for index, detection in enumerate(detections):
        if index not in used_detections:
            track = Track(track_id=len(tracks) + 1)
            track.add(time, detection)
            tracks.append(track)


def appearance_signature(frame_bgr: np.ndarray, box: tuple[float, float, float, float]) -> np.ndarray:
    """Shirt colour: the middle of the chest, as hue for coloured pixels plus dark, grey and light for the
    rest (black and white shirts have no hue). Skips the head, arms and background at the box edges."""
    x1, y1, x2, y2 = box
    width, height = x2 - x1, y2 - y1
    top, bottom = int(y1 + height * SHIRT_TOP), int(y1 + height * SHIRT_BOTTOM)
    left, right = int(x1 + width * SHIRT_SIDE), int(x2 - width * SHIRT_SIDE)
    shirt = frame_bgr[max(0, top):max(0, bottom), max(0, left):max(0, right)]
    if shirt.size == 0:
        return np.zeros(APPEARANCE_BINS)
    hue, saturation, value = cv2.split(cv2.cvtColor(shirt, cv2.COLOR_BGR2HSV))
    coloured = (saturation >= MIN_SATURATION) & (value >= DARK_VALUE)
    hues = np.histogram(hue[coloured], bins=HUE_BINS, range=(0, 180))[0]
    plain = value[~coloured]
    shades = [np.sum(plain < DARK_VALUE), np.sum((plain >= DARK_VALUE) & (plain < LIGHT_VALUE)), np.sum(plain >= LIGHT_VALUE)]
    signature = np.concatenate([hues, shades]).astype(np.float64)
    total = signature.sum()
    return signature / total if total > 0 else signature


def group_by_appearance(tracks: list[Track]) -> dict[int, int]:
    """Map track id to group id. Tracks with similar shirts share a group, longest tracks first; a track
    never joins a group that already has a track seen at the same time, since that is someone else."""
    group_of: dict[int, int] = {}
    groups: list[_Group] = []
    for track in sorted(tracks, key=lambda item: len(item.samples), reverse=True):
        appearance = track.appearance
        if appearance is None:
            continue
        span = (track.samples[0].time, track.samples[-1].time)
        best = _best_group(appearance, span, groups)
        if best is None:
            best = _Group(group_id=len(groups) + 1)
            groups.append(best)
        best.add(appearance, span)
        group_of[track.track_id] = best.group_id
    return group_of


@dataclass
class _Group:
    group_id: int
    total: np.ndarray | None = None
    count: int = 0
    spans: list[tuple[float, float]] = field(default_factory=list)

    def add(self, appearance: np.ndarray, span: tuple[float, float]) -> None:
        self.total = appearance.copy() if self.total is None else self.total + appearance
        self.count += 1
        self.spans.append(span)

    def overlaps(self, span: tuple[float, float]) -> bool:
        return any(start <= span[1] and span[0] <= end for start, end in self.spans)


def _best_group(appearance: np.ndarray, span: tuple[float, float], groups: list[_Group]) -> _Group | None:
    best, best_similarity = None, SAME_PERSON_SIMILARITY
    for group in groups:
        if group.total is None or group.overlaps(span):
            continue
        similarity = _similarity(appearance, group.total / group.count)
        if similarity >= best_similarity:
            best, best_similarity = group, similarity
    return best


def _similarity(first: np.ndarray, second: np.ndarray) -> float:
    denominator = float(np.linalg.norm(first) * np.linalg.norm(second))
    return float(np.dot(first, second)) / denominator if denominator > 0 else 0.0


def sample_times_in(spans: list[tuple[float, float]], sample_seconds: float) -> list[float]:
    times: list[float] = []
    for start, end in spans:
        time = start
        while time <= end:
            times.append(time)
            time += sample_seconds
    return times


def write_tracks_json(tracks: list[Track], groups: dict[int, int], out_path: Path) -> None:
    import json

    payload = {
        "tracks": [
            {
                "id": track.track_id,
                "group": groups.get(track.track_id),
                "samples": [{"t": round(s.time, 2), "box": [round(v, 1) for v in s.box]} for s in track.samples],
            }
            for track in tracks
        ]
    }
    out_path.write_text(json.dumps(payload) + "\n")


DETECT_WIDTH = 1280


Frame = tuple[float, list[Detection]]


def detect_in_spans(video: Path, spans: list[tuple[float, float]]) -> list[Frame]:
    """People detected at SAMPLE_FPS inside the spans, each with its shirt-colour histogram."""
    device = select_device()
    print(f"tracking on device: {device}", flush=True)
    model = load_detector(device)
    capture = cv2.VideoCapture(str(video))
    fps = capture.get(cv2.CAP_PROP_FPS) or 30.0
    wanted = iter(sample_times_in(spans, 1.0 / SAMPLE_FPS))
    next_time = next(wanted, None)
    frames: list[Frame] = []
    frame_index = 0
    while next_time is not None:
        ok, frame = capture.read()
        if not ok:
            break
        time = frame_index / fps
        frame_index += 1
        if time < next_time:
            continue
        scale = DETECT_WIDTH / frame.shape[1]
        small_rgb = cv2.cvtColor(cv2.resize(frame, (DETECT_WIDTH, round(frame.shape[0] * scale))), cv2.COLOR_BGR2RGB)
        found = []
        for detection in detect_people(model, device, small_rgb):
            box = (detection.box[0] / scale, detection.box[1] / scale, detection.box[2] / scale, detection.box[3] / scale)
            found.append(Detection(box, detection.score, appearance_signature(frame, box)))
        frames.append((time, found))
        next_time = next(wanted, None)
    capture.release()
    return frames


def tracks_from_frames(frames: list[Frame]) -> tuple[list[Track], dict[int, int]]:
    """Link detections into tracks, then group tracks by appearance."""
    tracks: list[Track] = []
    for time, detections in frames:
        link_detections(tracks, detections, time)
    return tracks, group_by_appearance(tracks)


def save_frames(frames: list[Frame], out_path: Path) -> None:
    rows = [(time, det) for time, detections in frames for det in detections]
    bins = APPEARANCE_BINS
    np.savez_compressed(
        out_path,
        frame_times=np.array([time for time, _ in frames], dtype=np.float64),
        times=np.array([time for time, _ in rows], dtype=np.float64),
        boxes=np.array([det.box for _, det in rows], dtype=np.float32).reshape(-1, 4),
        scores=np.array([det.score for _, det in rows], dtype=np.float32),
        appearances=np.array([det.appearance for _, det in rows], dtype=np.float32).reshape(-1, bins),
    )


def load_frames(path: Path) -> list[Frame]:
    data = np.load(path)
    by_time: dict[float, list[Detection]] = {float(time): [] for time in data["frame_times"]}
    rows = zip(data["times"], data["boxes"], data["scores"], data["appearances"], strict=True)
    for time, box, score, appearance in rows:
        x1, y1, x2, y2 = (float(value) for value in box)
        by_time[float(time)].append(Detection((x1, y1, x2, y2), float(score), appearance.astype(np.float64)))
    return sorted(by_time.items())


def run_tracking(video: Path, spans: list[tuple[float, float]], out_path: Path) -> int:
    """Detect, track and group people on the given spans; write tracks JSON and the detections beside it.
    Returns the track count."""
    frames = detect_in_spans(video, spans)
    save_frames(frames, out_path.with_name(DETECTIONS_FILE_NAME))
    tracks, groups = tracks_from_frames(frames)
    write_tracks_json(tracks, groups, out_path)
    return len(tracks)
