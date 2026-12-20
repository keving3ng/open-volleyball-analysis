"""Cut one wrong moment out of a stretch: when the tracker swapped to someone else for a while, find where
the other person's part starts and ends by appearance, so it can be split off.

The strip shows a few moments of a stretch. When a person removes one picture, the samples between it and
the kept pictures either side are compared with both: each sample goes with whichever it looks more like.
"""

import json
import threading
from collections import OrderedDict
from pathlib import Path

import cv2
import numpy as np

from vball_footage.reid import ReidModel
from vball_footage.roster import Roster, stretches_of

MAX_CACHED_VECTORS = 20000  # about 40 MB: every sample of a few hundred stretches


class VectorCache:
    """Appearance vectors by video, time and box, newest kept: a picture compared once (or worked out ahead,
    while the strip is on screen) needs no video reading next time."""

    def __init__(self, limit: int = MAX_CACHED_VECTORS) -> None:
        self._limit = limit
        self._vectors: OrderedDict[tuple, np.ndarray] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: tuple) -> np.ndarray | None:
        with self._lock:
            vector = self._vectors.get(key)
            if vector is not None:
                self._vectors.move_to_end(key)
            return vector

    def put(self, key: tuple, vector: np.ndarray) -> None:
        with self._lock:
            self._vectors[key] = vector
            self._vectors.move_to_end(key)
            while len(self._vectors) > self._limit:
                self._vectors.popitem(last=False)


VECTORS = VectorCache()


def dropped_run(looks_dropped: list[bool], drop: int) -> tuple[int, int]:
    """The first and last index of the unbroken run of True around `drop` (which counts as True)."""
    first = drop
    while first - 1 >= 0 and looks_dropped[first - 1]:
        first -= 1
    last = drop
    while last + 1 < len(looks_dropped) and looks_dropped[last + 1]:
        last += 1
    return first, last


def _sample_key(video: Path, sample: dict) -> tuple:
    return (str(video), float(sample["t"]), tuple(sample["box"]))


def _embed_samples(video: Path, samples: list[dict], model: ReidModel) -> np.ndarray:
    capture = None
    vectors = []
    for sample in samples:
        vector = VECTORS.get(_sample_key(video, sample))
        if vector is None:
            capture = capture or cv2.VideoCapture(str(video))
            capture.set(cv2.CAP_PROP_POS_MSEC, float(sample["t"]) * 1000)
            ok, frame = capture.read()
            vector = model.embed(frame, [tuple(sample["box"])])[0] if ok else np.zeros(1)
            if ok:
                VECTORS.put(_sample_key(video, sample), vector)
        vectors.append(vector)
    if capture is not None:
        capture.release()
    width = max(len(vector) for vector in vectors)
    return np.stack([vector if len(vector) == width else np.zeros(width, dtype=np.float32) for vector in vectors])


def cut_times(video: Path, tracks_path: Path, roster: Roster, track_id: int,
              picks: tuple[int | None, int, int | None], model: ReidModel) -> tuple[float | None, float | None]:
    """Times to split at so the removed picture's part stands alone: (start of that part, start of the kept
    part after it). `picks` is (kept picture before, removed picture, kept picture after) as sample indexes;
    a missing neighbour means the part runs to that end of the stretch, and its time is None."""
    before, drop, after = picks
    tracks = stretches_of(json.loads(tracks_path.read_text())["tracks"], roster)
    track = next((item for item in tracks if int(item["id"]) == track_id), None)
    if track is None:
        raise ValueError("no such stretch")
    samples = track["samples"]
    low = drop if before is None else before
    high = drop if after is None else after
    if not 0 <= low <= drop <= high < len(samples):
        raise ValueError("pictures out of order or outside the stretch")
    vectors = _embed_samples(video, samples[low:high + 1], model)
    dropped = vectors[drop - low]
    looks_dropped = []
    for offset, vector in enumerate(vectors):
        neighbour = before if low + offset < drop else after
        if neighbour is None:
            looks_dropped.append(True)
            continue
        kept = vectors[neighbour - low]
        looks_dropped.append(float(vector @ dropped) >= float(vector @ kept))
    if before is not None:
        looks_dropped[0] = False
    if after is not None:
        looks_dropped[-1] = False
    first, last = dropped_run(looks_dropped, drop - low)
    start = None if before is None else float(samples[low + first]["t"])
    end = None if after is None else float(samples[low + last + 1]["t"])
    return start, end


def embed_stretch_ahead(video: Path, tracks_path: Path, roster: Roster, track_id: int, model: ReidModel) -> None:
    """Work out every sample's vector of a stretch now, so a × on its strip later is answered at once."""
    tracks = stretches_of(json.loads(tracks_path.read_text())["tracks"], roster)
    track = next((item for item in tracks if int(item["id"]) == track_id), None)
    if track is not None:
        _embed_samples(video, track["samples"], model)
