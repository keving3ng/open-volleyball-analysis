"""Person re-identification: an appearance vector per person crop, close for the same person.

Uses OSNet-AIN x1.0 (osnet.py) with the Torchreid multi-source weights, as converted to a plain state dict
by LibreYOLO (MIT). The weights are fetched once and checked against a known SHA-256 before use.
torch is an optional extra, so everything that needs it is imported inside the functions.

Each crop is the box with everything outside the person's body outline (body_outline.py) set to the average
colour, so someone standing behind them doesn't count. On the home gym's 538 hand-named stretches that took
the right player's share of first guesses from 82% to 89%. Embeddings record how their crops were prepared,
so stretches compared together are always prepared the same way.
"""

import hashlib
import json
import time as clock
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np

from vball_footage.tracking import progress_line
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
FEATURE_DIM = 512
SAMPLES_PER_TRACK = 5
MIN_TRACK_SAMPLES = 8  # about 2 seconds, as the editor's naming queue
PROGRESS_STEP = "Learning what everyone looks like"
PROGRESS_EVERY_FRAMES = 50
READ_THROUGH_FRAMES = 240
EMBEDDINGS_FILE_NAME = "track_embeddings.npz"
OUTLINED = "outlined"  # crops blanked outside the body outline
WHOLE_BOX = "box"  # crops as the box: embeddings made before outlines

Box = tuple[float, float, float, float]
Outline = list[tuple[int, int]]
OutlineFor = Callable[[np.ndarray, float, Box], Outline | None]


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
        self._device = "mps" if torch.backends.mps.is_available() else "cpu"
        self._network.to(self._device)

    def embed(self, frame: np.ndarray, boxes: list[Box], outlines: list[Outline | None] | None = None) -> np.ndarray:
        """One unit-length 512-number vector per box; a row of zeros for a box too small to crop. With
        `outlines`, everything outside each box's outline is blanked first (a box without one is used whole)."""
        shapes = outlines or [None] * len(boxes)
        crops = [_crop(frame, box, outline) for box, outline in zip(boxes, shapes, strict=True)]
        usable = [index for index, crop in enumerate(crops) if crop is not None]
        vectors = np.zeros((len(boxes), FEATURE_DIM), dtype=np.float32)
        if not usable:
            return vectors
        batch = np.stack([crops[index] for index in usable])
        with self._torch.no_grad():
            features = self._network(self._torch.from_numpy(batch).to(self._device)).cpu().numpy()
        norms = np.linalg.norm(features, axis=1, keepdims=True)
        vectors[usable] = features / np.maximum(norms, 1e-6)
        return vectors


def _crop(frame: np.ndarray, box: Box, outline: Outline | None = None) -> np.ndarray | None:
    """The box cut out, blanked outside the outline if there is one, resized to the network's 256x128 and
    normalised, channels first. Blank is the average colour, which normalises to zero."""
    height, width = frame.shape[:2]
    x1, y1 = max(0, int(box[0])), max(0, int(box[1]))
    x2, y2 = min(width, int(box[2])), min(height, int(box[3]))
    if x2 - x1 < MIN_CROP_PIXELS or y2 - y1 < MIN_CROP_PIXELS:
        return None
    rgb = cv2.cvtColor(frame[y1:y2, x1:x2], cv2.COLOR_BGR2RGB).astype(np.float32) / PIXEL_MAX
    if outline:
        inside = np.zeros((y2 - y1, x2 - x1), dtype=np.uint8)
        cv2.fillPoly(inside, [np.array([(x - x1, y - y1) for x, y in outline], dtype=np.int32)], 1)
        rgb = np.where(inside[..., None] > 0, rgb, IMAGENET_MEAN)
    resized = cv2.resize(rgb, (CROP_WIDTH, CROP_HEIGHT), interpolation=cv2.INTER_LINEAR)
    return ((resized - IMAGENET_MEAN) / IMAGENET_STD).transpose(2, 0, 1).astype(np.float32)


def spread_picks(count: int, wanted: int) -> list[int]:
    """`wanted` sample indexes spread evenly from first to last (all of them if there are fewer)."""
    if count <= wanted:
        return list(range(count))
    if wanted == 1:
        return [count // 2]  # the middle, the most typical moment of the stretch
    return sorted({round(index * (count - 1) / (wanted - 1)) for index in range(wanted)})


def embed_tracks(video: Path, tracks: list[dict], model: ReidModel,
                 outline_for: OutlineFor | None = None) -> dict[int, np.ndarray]:
    """One unit-length vector per track: the mean over a few samples spread along it, each blanked outside
    the body outline when `outline_for` is given. Frames are read in time order, each once, however many
    tracks have a sample there."""
    boxes_at: dict[float, list[tuple[int, Box]]] = defaultdict(list)
    for track in tracks:
        samples = track["samples"]
        for index in spread_picks(len(samples), SAMPLES_PER_TRACK):
            boxes_at[float(samples[index]["t"])].append((int(track["id"]), tuple(samples[index]["box"])))
    sums: dict[int, np.ndarray] = {}
    capture = cv2.VideoCapture(str(video))
    reader = ForwardReader(capture)
    started = clock.monotonic()
    for done, time in enumerate(sorted(boxes_at)):
        if done and done % PROGRESS_EVERY_FRAMES == 0:
            print(progress_line(PROGRESS_STEP, done, len(boxes_at), clock.monotonic() - started), flush=True)
        ok, frame = reader.read(time)
        if not ok:
            continue
        wanted = boxes_at[time]
        boxes = [box for _, box in wanted]
        outlines = [outline_for(frame, time, box) for box in boxes] if outline_for else None
        for (track_id, _), vector in zip(wanted, model.embed(frame, boxes, outlines), strict=True):
            sums[track_id] = sums.get(track_id, np.zeros(FEATURE_DIM, dtype=np.float32)) + vector
    capture.release()
    return {track_id: total / max(float(np.linalg.norm(total)), 1e-6) for track_id, total in sums.items()}


class ForwardReader:
    """Frames at rising times, read through when near: a seek decodes from the last keyframe every time."""

    def __init__(self, capture: cv2.VideoCapture) -> None:
        self._capture = capture
        self._fps = capture.get(cv2.CAP_PROP_FPS) or 30.0
        self._next = 0

    def read(self, time: float) -> tuple[bool, np.ndarray | None]:
        wanted = round(time * self._fps)
        if wanted < self._next or wanted - self._next > READ_THROUGH_FRAMES:
            self._capture.set(cv2.CAP_PROP_POS_FRAMES, wanted)
            self._next = wanted
        while self._next < wanted:
            self._capture.grab()
            self._next += 1
        self._next += 1
        return self._capture.read()


def tracks_fingerprint(tracks_path: Path) -> str:
    """Track ids only mean something for one tracks.json; embeddings carry its hash to stay matched."""
    return hashlib.sha256(tracks_path.read_bytes()).hexdigest()


def write_track_embeddings(vectors: dict[int, np.ndarray], tracks_path: Path, out_path: Path,
                           preparation: str = OUTLINED) -> None:
    ids = sorted(vectors)
    stacked = np.stack([vectors[track_id] for track_id in ids]) if ids else np.zeros((0, FEATURE_DIM), np.float32)
    unfinished = out_path.with_suffix(".part.npz")  # the app looks for this file while it is being written
    np.savez_compressed(unfinished, ids=np.array(ids, dtype=np.int64), vectors=stacked,
                        tracks_sha256=np.array(tracks_fingerprint(tracks_path)), preparation=np.array(preparation))
    unfinished.replace(out_path)


def embeddings_preparation(path: Path) -> str:
    """How the saved embeddings' crops were prepared: OUTLINED, or WHOLE_BOX for files made before outlines."""
    data = np.load(path)
    return str(data["preparation"]) if "preparation" in data.files else WHOLE_BOX


def has_track_embeddings(path: Path, tracks_path: Path) -> bool:
    """Whether there are embeddings, made for this very tracks.json."""
    if not path.exists() or not tracks_path.exists():
        return False
    return str(np.load(path)["tracks_sha256"]) == tracks_fingerprint(tracks_path)


def read_track_embeddings(path: Path, tracks_path: Path) -> dict[int, np.ndarray] | None:
    """None when there are none, or they were made for a different tracks.json."""
    if not has_track_embeddings(path, tracks_path):
        return None
    data = np.load(path)
    return {int(track_id): vector for track_id, vector in zip(data["ids"], data["vectors"], strict=True)}


def run_track_embeddings(video: Path, review_dir: Path, weights: Path = DEFAULT_REID_WEIGHTS) -> int:
    """Embed the tracks in review/tracks.json long enough to be offered for naming; returns how many. Most tracks are
    shorter scraps, and drawing the outlines for those took most of the time."""
    tracks_path = review_dir / "tracks.json"
    from vball_footage.body_outline import Outliner, saved_outlines_first

    tracks = [track for track in json.loads(tracks_path.read_text())["tracks"] if len(track["samples"]) >= MIN_TRACK_SAMPLES]
    print(f"{PROGRESS_STEP}: starting", flush=True)
    vectors = embed_tracks(video, tracks, ReidModel(weights), saved_outlines_first(review_dir, Outliner()))
    write_track_embeddings(vectors, tracks_path, review_dir / EMBEDDINGS_FILE_NAME)
    return len(vectors)
