"""Person re-identification: an appearance vector per person crop, close for the same person.

Uses OSNet-AIN x1.0 (osnet.py) with the Torchreid multi-source weights, as converted to a plain state dict
by LibreYOLO (MIT). The weights are fetched once and checked against a known SHA-256 before use.
torch is an optional extra, so everything that needs it is imported inside the functions.
"""

from pathlib import Path

import cv2
import numpy as np

from vball_footage.weights import download_weights

REID_WEIGHTS_URL = "https://huggingface.co/LibreYOLO/LibreReID-osnet/resolve/main/osnet_ain_x1_0.pt"
REID_WEIGHTS_SHA256 = "34c24e98b6b70c8b62480f846fd0d581aa2fd1535bc0276aecf1f10430b731d1"
DEFAULT_REID_WEIGHTS = Path("work/models/osnet_ain_x1_0.pt")
CROP_HEIGHT = 256
CROP_WIDTH = 128
IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
PIXEL_MAX = 255.0
MIN_CROP_PIXELS = 4

Box = tuple[float, float, float, float]


class ReidModel:
    """The network, loaded once; call `embed` with a BGR frame and boxes in that frame's pixels."""

    def __init__(self, weights: Path = DEFAULT_REID_WEIGHTS) -> None:
        import torch

        from vball_footage.osnet import OSNetAIN

        path = download_weights(weights, REID_WEIGHTS_URL, REID_WEIGHTS_SHA256)
        self._torch = torch
        self._network = OSNetAIN()
        self._network.load_state_dict(torch.load(path, weights_only=True, map_location="cpu"), strict=True)
        self._network.eval()

    def embed(self, frame: np.ndarray, boxes: list[Box]) -> np.ndarray:
        """One unit-length 512-number vector per box; a row of zeros for a box too small to crop."""
        crops = [_crop(frame, box) for box in boxes]
        usable = [index for index, crop in enumerate(crops) if crop is not None]
        vectors = np.zeros((len(boxes), 512), dtype=np.float32)
        if not usable:
            return vectors
        batch = np.stack([crops[index] for index in usable])
        with self._torch.no_grad():
            features = self._network(self._torch.from_numpy(batch)).numpy()
        norms = np.linalg.norm(features, axis=1, keepdims=True)
        vectors[usable] = features / np.maximum(norms, 1e-6)
        return vectors


def _crop(frame: np.ndarray, box: Box) -> np.ndarray | None:
    """The box cut out, resized to the network's 256x128 and normalised, channels first."""
    height, width = frame.shape[:2]
    x1, y1 = max(0, int(box[0])), max(0, int(box[1]))
    x2, y2 = min(width, int(box[2])), min(height, int(box[3]))
    if x2 - x1 < MIN_CROP_PIXELS or y2 - y1 < MIN_CROP_PIXELS:
        return None
    resized = cv2.resize(frame[y1:y2, x1:x2], (CROP_WIDTH, CROP_HEIGHT), interpolation=cv2.INTER_LINEAR)
    rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB).astype(np.float32) / PIXEL_MAX
    return ((rgb - IMAGENET_MEAN) / IMAGENET_STD).transpose(2, 0, 1)
