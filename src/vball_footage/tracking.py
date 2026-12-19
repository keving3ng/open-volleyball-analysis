"""Player tracking: detect people on play spans, link detections over time, group tracks by appearance.

Detector: torchvision Faster R-CNN (BSD-3 code, COCO weights), person class only.
Tracker: greedy IoU matching between consecutive samples. Simple and dependency-light; a later
iteration can swap in BoT-SORT or ByteTrack.
"""

from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

PERSON_LABEL = 1
MIN_DETECTION_SCORE = 0.5
MIN_IOU = 0.15
MIN_TRACK_SAMPLES = 3
MAX_GAP_SECONDS = 2.0
SAMPLE_FPS = 2.0
HIST_BINS = (8, 8)
SAME_PERSON_SIMILARITY = 0.95


@dataclass(frozen=True)
class Detection:
    box: tuple[float, float, float, float]
    score: float


@dataclass
class TrackSample:
    time: float
    box: tuple[float, float, float, float]


@dataclass
class Track:
    track_id: int
    samples: list[TrackSample] = field(default_factory=list)
    appearance: np.ndarray | None = None
    last_time: float = 0.0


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


def link_detections(tracks: list[Track], detections: list[Detection], time: float) -> None:
    """Greedily attach each detection to the best unmatched active track, else start a new track."""
    unmatched = list(detections)
    for track in tracks:
        if not unmatched or time - track.last_time > MAX_GAP_SECONDS:
            continue
        best = max(unmatched, key=lambda det: iou(track.samples[-1].box, det.box))
        if iou(track.samples[-1].box, best.box) >= MIN_IOU:
            track.samples.append(TrackSample(time, best.box))
            track.last_time = time
            unmatched.remove(best)
    for detection in unmatched:
        tracks.append(Track(track_id=len(tracks) + 1, samples=[TrackSample(time, detection.box)], last_time=time))


def appearance_signature(frame_bgr: np.ndarray, box: tuple[float, float, float, float]) -> np.ndarray:
    """Colour histogram of the upper body, which is where the shirt is."""
    x1, y1, x2, y2 = (int(value) for value in box)
    height = y2 - y1
    torso = frame_bgr[max(0, y1):max(0, y1 + height // 2), max(0, x1):max(0, x2)]
    if torso.size == 0:
        return np.zeros(HIST_BINS[0] * HIST_BINS[1])
    hsv = cv2.cvtColor(torso, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, list(HIST_BINS), [0, 180, 0, 256])
    return cv2.normalize(hist, hist).flatten()


def group_by_appearance(tracks: list[Track]) -> dict[int, int]:
    """Map track id to group id. Tracks with similar outfits share a group; one person may have several."""
    group_of: dict[int, int] = {}
    representatives: list[tuple[int, np.ndarray]] = []
    for track in tracks:
        if track.appearance is None or len(track.samples) < MIN_TRACK_SAMPLES:
            continue
        group = _best_group(track.appearance, representatives)
        if group is None:
            group = len(representatives) + 1
            representatives.append((group, track.appearance))
        group_of[track.track_id] = group
    return group_of


def _best_group(signature: np.ndarray, representatives: list[tuple[int, np.ndarray]]) -> int | None:
    for group, representative in representatives:
        if _similarity(signature, representative) >= SAME_PERSON_SIMILARITY:
            return group
    return None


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


def run_tracking(video: Path, spans: list[tuple[float, float]], out_path: Path) -> int:
    """Detect, track and group people on the given spans, then write tracks JSON. Returns track count."""
    device = select_device()
    print(f"tracking on device: {device}", flush=True)
    model = load_detector(device)
    capture = cv2.VideoCapture(str(video))
    fps = capture.get(cv2.CAP_PROP_FPS) or 30.0
    wanted = iter(sample_times_in(spans, 1.0 / SAMPLE_FPS))
    next_time = next(wanted, None)
    tracks: list[Track] = []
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
        detections = detect_people(model, device, small_rgb)
        full_res = [Detection(tuple(v / scale for v in det.box), det.score) for det in detections]
        link_detections(tracks, full_res, time)
        for track in tracks:
            if track.last_time == time and track.appearance is None:
                track.appearance = appearance_signature(frame, track.samples[-1].box)
        next_time = next(wanted, None)
    capture.release()
    groups = group_by_appearance(tracks)
    write_tracks_json(tracks, groups, out_path)
    return len(tracks)
