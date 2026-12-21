"""Find everyone wearing the same shirt as one person, to set a whole opposing team aside at once.

Every tracked box gets a shirt colour signature (see appearance_signature in tracking.py). One person's shirt is
summed up by its main colour, and a stretch matches when that colour fills a fair share of its chest boxes too.
The median over a stretch keeps out moments where someone in that shirt walks behind it. Shirts of a plain dark,
grey or light shade match far more people than a bright one, so the result is always shown to be checked.

review/shirt_colours.npz caches the signatures: tracks, times, signatures, tracks_sha256.
"""

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from vball_footage.tracking import APPEARANCE_BINS, appearance_signature

SHIRT_COLOURS_FILE_NAME = "shirt_colours.npz"
SAME_SHIRT_SHARE = 0.35  # of the chosen person's own share of their main colour

ShirtColours = dict[tuple[int, float], np.ndarray]  # (track id in tracks.json, sample time) -> signature


@dataclass(frozen=True)
class ShirtMatch:
    track: int
    share: float  # of the chest covered by the chosen shirt's main colour


def _measure(video: Path, tracks: list[dict]) -> ShirtColours:
    boxes_at: dict[float, list[tuple[int, list[float]]]] = defaultdict(list)
    for track in tracks:
        for sample in track["samples"]:
            boxes_at[float(sample["t"])].append((int(track["id"]), sample["box"]))
    colours: ShirtColours = {}
    capture = cv2.VideoCapture(str(video))
    for time in sorted(boxes_at):
        capture.set(cv2.CAP_PROP_POS_MSEC, time * 1000)
        ok, frame = capture.read()
        if not ok:
            continue
        for track_id, box in boxes_at[time]:
            colours[track_id, time] = appearance_signature(frame, tuple(box))
    capture.release()
    return colours


def shirt_colours(video: Path, tracks: list[dict], cache: Path, fingerprint: str) -> ShirtColours:
    """Every box's shirt colours, measured once per tracks.json."""
    if cache.exists():
        saved = np.load(cache)
        if str(saved["tracks_sha256"]) == fingerprint:
            return {(int(track), float(time)): signature for track, time, signature
                    in zip(saved["tracks"], saved["times"], saved["signatures"], strict=True)}
    colours = _measure(video, tracks)
    np.savez(cache, tracks=np.array([track for track, _ in colours], dtype=np.int64),
             times=np.array([time for _, time in colours], dtype=np.float64),
             signatures=np.array(list(colours.values())).reshape(-1, APPEARANCE_BINS), tracks_sha256=fingerprint)
    return colours


def _by_stretch(stretches: list[dict], tracks: list[dict], colours: ShirtColours) -> dict[int, np.ndarray]:
    """Signatures per stretch. A part split off has a new id but keeps its boxes, so boxes are matched by time and
    place rather than by id."""
    at_box = {(float(sample["t"]), tuple(sample["box"])): colours[int(track["id"]), float(sample["t"])]
              for track in tracks for sample in track["samples"] if (int(track["id"]), float(sample["t"])) in colours}
    found: dict[int, np.ndarray] = {}
    for stretch in stretches:
        keys = [(float(sample["t"]), tuple(sample["box"])) for sample in stretch["samples"]]
        signatures = [at_box[key] for key in keys if key in at_box]
        if signatures:
            found[int(stretch["id"])] = np.stack(signatures)
    return found


def same_shirt(track_id: int, stretches: list[dict], tracks: list[dict], colours: ShirtColours) -> list[ShirtMatch]:
    """Other stretches in this one's shirt, least sure first; empty when its shirt couldn't be seen."""
    signatures = _by_stretch(stretches, tracks, colours)
    if track_id not in signatures:
        return []
    chosen = np.median(signatures[track_id], axis=0)
    main = int(np.argmax(chosen))
    if chosen[main] <= 0:
        return []
    shares = {other: float(np.median(seen[:, main])) for other, seen in signatures.items() if other != track_id}
    matches = [ShirtMatch(other, round(share, 3)) for other, share in shares.items()
               if share >= SAME_SHIRT_SHARE * chosen[main]]
    return sorted(matches, key=lambda match: match.share)
