"""Player tracking: detect people on play spans, link detections over time, group tracks by appearance.

Detector: the box half of torchvision Mask R-CNN v2 (BSD-3 code, COCO weights), person class only. The small
Faster R-CNN used before missed players and drew one box around two people standing close.
Tracker: each sample's detections are matched to recent tracks by place (box overlap, or, when a player moved
too far for boxes to overlap, how close the box is for the time passed) and by look (the re-identification
model in reid.py, and shirt colour), so two people crossing keep their own tracks. On 12 hand-named rallies, boxes
on someone other than the track's main person fell from 8.7% to 2.3%. Tracks are then grouped by shirt colour; two tracks seen at the same moment are never put in one group (they are two people).
Detections are saved in review/person_detections.npz so linking and grouping can be re-run without the
detector.
"""

import math
import time as clock
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

PERSON_LABEL = 1
SCORE_SLACK = 1e-6
MIN_DETECTION_SCORE = 0.5
MIN_PLAYER_SCORE = 0.7  # the stronger detector is surer of real people
PROGRESS_EVERY_SAMPLES = 40  # about every ten seconds of video
MIN_SAME_LOOK = 0.7  # a box less alike than this is someone else, however close
LOOK_WEIGHT = 0.7  # look against place, when both fit
MAX_SHIRT_DIFFERENCE = 0.6  # half the chest in other colours is someone else
SHIRT_WEIGHT = 0.6  # how much a different shirt counts against a match
WEAKEST_MATCH = 0.001  # a match that passed every check always beats no match
BEST_PLACE_SCORE = 2.0  # match_score for a box that hasn't moved
LOOK_MEMORY = 0.85  # how much of a track's look each new box leaves unchanged
CLEAR_OVERLAP = 0.2  # a box overlapping another more than this may show the other person: its look isn't learned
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
    look: np.ndarray | None = field(default=None, compare=False)  # unit vector from the re-identification model
    colours: np.ndarray | None = field(default=None, compare=False)  # down the body, from person_change.py
    outline: np.ndarray | None = field(default=None, compare=False)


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
    look: np.ndarray | None = None

    @property
    def appearance(self) -> np.ndarray | None:
        """Mean shirt-colour histogram over the samples kept for this track."""
        return np.mean(self.appearances, axis=0) if self.appearances else None

    def add(self, time: float, detection: Detection) -> None:
        self.samples.append(TrackSample(time, detection.box))
        self.last_time = time
        if detection.appearance is not None and len(self.appearances) < APPEARANCE_SAMPLES:
            self.appearances.append(detection.appearance)

    def learn_look(self, look: np.ndarray) -> None:
        """Blend a new box's look into the track's, which starts as the first box's."""
        blended = look if self.look is None else LOOK_MEMORY * self.look + (1 - LOOK_MEMORY) * look
        self.look = blended / max(float(np.linalg.norm(blended)), 1e-6)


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


def keep_only_above(model, lowest_score: float) -> None:  # noqa: ANN001
    """Drop weaker boxes inside the detector. Suppression runs from the highest score down, so the boxes kept are the
    same ones the caller would have kept."""
    model.roi_heads.score_thresh = lowest_score - SCORE_SLACK


def load_player_detector(device: str):  # noqa: ANN201 - torch module type is optional at import time
    """The stronger, slower detector used for tracking."""
    import torch
    from torchvision.models.detection import (
        MaskRCNN_ResNet50_FPN_V2_Weights,
        maskrcnn_resnet50_fpn_v2,
    )

    model = maskrcnn_resnet50_fpn_v2(weights=MaskRCNN_ResNet50_FPN_V2_Weights.DEFAULT)
    keep_only_above(model, MIN_PLAYER_SCORE)
    model.eval()
    model.to(torch.device(device))
    return model


def detect_people(model, device: str, frame_rgb: np.ndarray) -> list[Detection]:  # noqa: ANN001
    import torch

    tensor = torch.from_numpy(frame_rgb).permute(2, 0, 1).float() / 255.0
    with torch.no_grad():
        output = model([tensor.to(device)])[0]
    detections: list[Detection] = []
    for index, (box, label, score) in enumerate(zip(output["boxes"].cpu().tolist(), output["labels"].cpu().tolist(),
                                                    output["scores"].cpu().tolist(), strict=True)):
        if label == PERSON_LABEL and score >= MIN_DETECTION_SCORE:
            mask = output["masks"][index, 0] if "masks" in output else None
            detections.append(Detection(tuple(box), score, outline=None if mask is None else mask_outline(mask, box)))
    return detections


def mask_outline(mask, box: list[float]) -> np.ndarray | None:  # noqa: ANN001
    """The mask's largest contour. Only the part under the box is copied off the GPU."""
    from vball_footage.body_outline import MASK_THRESHOLD, SIMPLIFY_PIXELS  # noqa: PLC0415

    left, top = max(0, int(box[0])), max(0, int(box[1]))
    part = (mask[top:math.ceil(box[3]) + 1, left:math.ceil(box[2]) + 1] >= MASK_THRESHOLD).cpu().numpy()
    contours, _ = cv2.findContours(part.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    largest = cv2.approxPolyDP(max(contours, key=cv2.contourArea), SIMPLIFY_PIXELS, closed=True)
    return largest.reshape(-1, 2) + (left, top)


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


def _pair_score(track: Track, detection: Detection, time: float) -> float:
    """How well a detection continues a track by place and look together; 0 when it can't be the same person."""
    place = match_score(track.samples[-1].box, detection.box, time - track.last_time)
    if place <= 0 or track.look is None or detection.look is None:
        return place
    alike = float(track.look @ detection.look)
    if alike < MIN_SAME_LOOK:
        return 0.0
    different = _shirt_difference(track.appearance, detection.appearance)
    if different > MAX_SHIRT_DIFFERENCE:
        return 0.0
    score = LOOK_WEIGHT * alike + (1 - LOOK_WEIGHT) * place / BEST_PLACE_SCORE - SHIRT_WEIGHT * different
    return max(score, WEAKEST_MATCH)


def _shirt_difference(first: np.ndarray | None, second: np.ndarray | None) -> float:
    """0 for the same share of every colour, 1 for no colour in common; 0 when either chest wasn't seen."""
    if first is None or second is None or not first.any() or not second.any():
        return 0.0
    return float(np.abs(first / first.sum() - second / second.sum()).sum() / 2)


def _add_to_track(track: Track, index: int, detections: list[Detection], time: float) -> None:
    detection = detections[index]
    track.add(time, detection)
    if detection.look is None:
        return
    crowded = any(iou(detection.box, other.box) >= CLEAR_OVERLAP
                  for other_index, other in enumerate(detections) if other_index != index)
    if track.look is None or not crowded:
        track.learn_look(detection.look)


def link_detections(tracks: list[Track], detections: list[Detection], time: float) -> None:
    """Attach detections to recent tracks, best matches first; unmatched detections start new tracks."""
    active = [track for track in tracks if time - track.last_time <= MAX_GAP_SECONDS]
    pairs = []
    for track in active:
        for index, detection in enumerate(detections):
            score = _pair_score(track, detection, time)
            if score > 0:
                pairs.append((score, track.track_id, index))
    used_tracks: set[int] = set()
    used_detections: set[int] = set()
    by_id = {track.track_id: track for track in active}
    for _, track_id, index in sorted(pairs, reverse=True):
        if track_id in used_tracks or index in used_detections:
            continue
        _add_to_track(by_id[track_id], index, detections, time)
        used_tracks.add(track_id)
        used_detections.add(index)
    for index in range(len(detections)):
        if index not in used_detections:
            track = Track(track_id=len(tracks) + 1)
            _add_to_track(track, index, detections, time)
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
    """People detected at SAMPLE_FPS inside the spans, each with its shirt-colour histogram and look."""
    from vball_footage.person_change import body_colours  # noqa: PLC0415 - person_change imports this module
    from vball_footage.reid import ReidModel  # noqa: PLC0415 - needs torch, an optional extra

    device = select_device()
    print(f"tracking on device: {device}", flush=True)
    model = load_player_detector(device)
    reid = ReidModel()
    capture = cv2.VideoCapture(str(video))
    fps = capture.get(cv2.CAP_PROP_FPS) or 30.0
    all_times = list(sample_times_in(spans, 1.0 / SAMPLE_FPS))
    wanted = iter(all_times)
    next_time = next(wanted, None)
    started = clock.monotonic()
    frames: list[Frame] = []
    frame_index = 0
    while next_time is not None:
        if not capture.grab():
            break
        time = frame_index / fps
        frame_index += 1
        if time < next_time:
            continue
        ok, frame = capture.retrieve()
        if not ok:
            break
        scale = DETECT_WIDTH / frame.shape[1]
        small_rgb = cv2.cvtColor(cv2.resize(frame, (DETECT_WIDTH, round(frame.shape[0] * scale))), cv2.COLOR_BGR2RGB)
        people = [person for person in detect_people(model, device, small_rgb) if person.score >= MIN_PLAYER_SCORE]
        boxes = [tuple(edge / scale for edge in person.box) for person in people]
        looks = reid.embed(frame, boxes)
        outlines = [None if person.outline is None else (person.outline / scale).astype(np.int32) for person in people]
        frames.append((time, [Detection(box, person.score, appearance_signature(frame, box), look, body_colours(frame, box), outline)
                              for person, box, look, outline in zip(people, boxes, looks, outlines, strict=True)]))
        next_time = next(wanted, None)
        if len(frames) % PROGRESS_EVERY_SAMPLES == 0:
            print(progress_line("Looking for people", len(frames), len(all_times), clock.monotonic() - started), flush=True)
    capture.release()
    return frames


def progress_line(step: str, done: int, total: int, elapsed_seconds: float) -> str:
    """How far through a step, and roughly how long is left at the pace so far."""
    share = done / total if total else 1.0
    left = elapsed_seconds * (1 - share) / share if share else 0.0
    return f"{step}: {round(share * 100)}%, about {max(1, round(left / 60))} min left"


def tracks_from_frames(frames: list[Frame]) -> tuple[list[Track], dict[int, int]]:
    """Link detections into tracks, cut each where its person changes, then group tracks by appearance."""
    from vball_footage.person_change import cut_at_changes  # noqa: PLC0415 - person_change imports this module

    tracks: list[Track] = []
    for time, detections in frames:
        link_detections(tracks, detections, time)
    tracks = cut_at_changes(tracks, frames)
    return tracks, group_by_appearance(tracks)


def save_frames(frames: list[Frame], out_path: Path) -> None:
    rows = [(time, det) for time, detections in frames for det in detections]
    bins = APPEARANCE_BINS
    outlines = [det.outline if det.outline is not None else np.zeros((0, 2), np.int32) for _, det in rows]
    np.savez_compressed(
        out_path,
        outline_lengths=np.array([len(points) for points in outlines], dtype=np.int32),
        outline_points=np.concatenate(outlines) if outlines else np.zeros((0, 2), np.int32),
        frame_times=np.array([time for time, _ in frames], dtype=np.float64),
        times=np.array([time for time, _ in rows], dtype=np.float64),
        boxes=np.array([det.box for _, det in rows], dtype=np.float32).reshape(-1, 4),
        scores=np.array([det.score for _, det in rows], dtype=np.float32),
        appearances=np.array([det.appearance for _, det in rows], dtype=np.float32).reshape(-1, bins),
        looks=np.array([det.look for _, det in rows if det.look is not None], dtype=np.float32),
        colours=np.array([det.colours for _, det in rows if det.colours is not None], dtype=np.float32),
    )


def load_frames(path: Path) -> list[Frame]:
    data = np.load(path)
    by_time: dict[float, list[Detection]] = {float(time): [] for time in data["frame_times"]}
    # Files from before looks were saved have none, and are linked by place alone; ones without body colours
    # aren't cut where the person changes.
    looks, colours = (data[name] if name in data and len(data[name]) else [None] * len(data["times"])
                      for name in ("looks", "colours"))
    rows = zip(data["times"], data["boxes"], data["scores"], data["appearances"], looks, colours, strict=True)
    for time, box, score, appearance, look, bands in rows:
        x1, y1, x2, y2 = (float(value) for value in box)
        by_time[float(time)].append(Detection((x1, y1, x2, y2), float(score), appearance.astype(np.float64), look, bands))
    return sorted(by_time.items())


def run_tracking(video: Path, window: tuple[float, float], out_path: Path) -> int:
    """Detect, track and group people; write tracks JSON and the detections beside it. Returns the track count.

    The whole window is followed, not just the rallies: someone in view between two rallies stays one track, and the
    dead time shows more of everyone. On a tournament video, about as many naming cards then covered 77% of a team's
    rally time, from 65% when every rally started afresh."""
    frames = detect_in_spans(video, [window])
    save_frames(frames, out_path.with_name(DETECTIONS_FILE_NAME))
    print("Following each person from frame to frame, a minute or so", flush=True)
    tracks, groups = tracks_from_frames(frames)
    write_tracks_json(tracks, groups, out_path)
    return len(tracks)
