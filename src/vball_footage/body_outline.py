"""The outline of the body a box follows, so the person meant is clear where people overlap.

Model: torchvision Mask R-CNN v2 (BSD-3 code, COCO weights, hash-checked by torchvision on download), person
class only. Version 1 often drew one outline around two people standing close (where its outline differed
from v2's on 41 of 180 overlapping people from the home gym, v2's was the cleaner one in nearly every case) for
about a quarter more time per picture. It runs on a crop around the box, not the whole frame, and picks the person whose own box best
matches the tracked box.
"""

import threading
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np

from vball_footage.person_change import box_key
from vball_footage.tracking import DETECTIONS_FILE_NAME, iou, keep_only_above

PERSON_LABEL = 1
MIN_SCORE = 0.5
MIN_MATCH = 0.3  # least box overlap (intersection over union) to call a found person the tracked one
MASK_THRESHOLD = 0.5
CROP_PAD = 0.3  # of the box's larger side
SIMPLIFY_PIXELS = 1.5

Box = tuple[float, float, float, float]
Outline = list[tuple[int, int]]


def best_match(found: list[Box], target: Box) -> int | None:
    """Index of the found box that best matches the target, or None when none overlaps it enough."""
    scores = [iou(box, target) for box in found]
    if not scores or max(scores) < MIN_MATCH:
        return None
    return scores.index(max(scores))


def load_outliner(device: str):  # noqa: ANN201 - torch module type is optional at import time
    import torch
    from torchvision.models.detection import (
        MaskRCNN_ResNet50_FPN_V2_Weights,
        maskrcnn_resnet50_fpn_v2,
    )

    model = maskrcnn_resnet50_fpn_v2(weights=MaskRCNN_ResNet50_FPN_V2_Weights.DEFAULT)
    keep_only_above(model, MIN_SCORE)
    model.eval()
    model.to(torch.device(device))
    return model


def body_outline(model, device: str, frame_bgr: np.ndarray, box: Box) -> Outline | None:  # noqa: ANN001
    """The outline of the person in `box`, in frame pixels, or None when no person matches the box."""
    left, top, right, bottom = _crop_bounds(frame_bgr.shape, box)
    crop = cv2.cvtColor(frame_bgr[top:bottom, left:right], cv2.COLOR_BGR2RGB)
    found_boxes, masks = _people(model, device, crop)
    target = (box[0] - left, box[1] - top, box[2] - left, box[3] - top)
    match = best_match(found_boxes, target)
    if match is None:
        return None
    return _contour(masks[match], left, top)


def _crop_bounds(shape: tuple[int, ...], box: Box) -> tuple[int, int, int, int]:
    pad = CROP_PAD * max(box[2] - box[0], box[3] - box[1])
    height, width = shape[:2]
    return (int(max(0, box[0] - pad)), int(max(0, box[1] - pad)),
            int(min(width, box[2] + pad)), int(min(height, box[3] + pad)))


def _people(model, device: str, crop_rgb: np.ndarray) -> tuple[list[Box], list[np.ndarray]]:  # noqa: ANN001
    import torch

    tensor = torch.from_numpy(np.ascontiguousarray(crop_rgb)).permute(2, 0, 1).float() / 255.0
    with torch.no_grad():
        output = model([tensor.to(device)])[0]
    boxes, masks = [], []
    for found, label, score, mask in zip(output["boxes"].cpu().tolist(), output["labels"].cpu().tolist(),
                                         output["scores"].cpu().tolist(), output["masks"].cpu().numpy(), strict=True):
        if label == PERSON_LABEL and score >= MIN_SCORE:
            boxes.append((found[0], found[1], found[2], found[3]))
            masks.append(mask[0] >= MASK_THRESHOLD)
    return boxes, masks


def _contour(mask: np.ndarray, left: int, top: int) -> Outline | None:
    contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    largest = cv2.approxPolyDP(max(contours, key=cv2.contourArea), SIMPLIFY_PIXELS, closed=True)
    return [(int(point[0][0]) + left, int(point[0][1]) + top) for point in largest]


class Outliner:
    """Mask R-CNN loaded on first use and shared by the editor's request threads, with outlines cached by
    frame time and box, since the same stretch is shown again and again while naming."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._model = None
        self._device = ""
        self._cache: dict[tuple[float, Box], Outline | None] = {}

    def outline(self, frame_bgr: np.ndarray, time: float, box: Box) -> Outline | None:
        key = (round(time, 3), box)
        with self._lock:
            if key not in self._cache:
                if self._model is None:
                    from vball_footage.tracking import select_device

                    self._device = select_device()
                    self._model = load_outliner(self._device)
                self._cache[key] = body_outline(self._model, self._device, frame_bgr, box)
            return self._cache[key]


def saved_outlines_first(review_dir: Path, outliner: Outliner) -> Callable[[np.ndarray, float, Box], Outline | None]:
    """Outlines kept while the players were detected. A box without one, or a search saved before outlines were kept,
    is outlined afresh."""
    saved: dict = {}
    path = review_dir / DETECTIONS_FILE_NAME
    if path.exists():
        with np.load(path, allow_pickle=False) as data:
            if "outline_points" in data.files:
                pieces = np.split(data["outline_points"], np.cumsum(data["outline_lengths"])[:-1])
                saved = {box_key(float(time), box.tolist()): [(int(x), int(y)) for x, y in points]
                         for time, box, points in zip(data["times"], data["boxes"], pieces, strict=True) if len(points)}

    def outline(frame_bgr: np.ndarray, time: float, box: Box) -> Outline | None:
        return saved.get(box_key(time, box)) or outliner.outline(frame_bgr, time, box)

    return outline
