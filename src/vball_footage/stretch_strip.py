"""A strip of close-ups of one person at a few moments of their stretch, so the person meant is clear even
when, at the moment on screen, they stand in front of or behind someone else."""

import json
from pathlib import Path

import cv2
import numpy as np

from vball_footage.court import frame_at
from vball_footage.reid import spread_picks
from vball_footage.roster import Roster, apply_splits

STRIP_MOMENTS = 6  # enough to catch a stretch that hops between people
TILE_WIDTH = 120
TILE_HEIGHT = 200
CROP_PAD = 0.3  # of the box's larger side, so who is around them shows too
JPEG_QUALITY = 85
BOX_COLOUR = (255, 255, 255)
FOOT_COLOUR = (60, 220, 255)
LINE_WIDTH = 3
FOOT_RADIUS = 7


def _tile(frame: np.ndarray, box: list[float]) -> np.ndarray:
    """The box with some room around it, fitted into a tile, the box outlined and a dot at the feet."""
    x1, y1, x2, y2 = box
    pad = CROP_PAD * max(x2 - x1, y2 - y1)
    height, width = frame.shape[:2]
    left, top = int(max(0, x1 - pad)), int(max(0, y1 - pad))
    right, bottom = int(min(width, x2 + pad)), int(min(height, y2 + pad))
    crop = frame[top:bottom, left:right].copy()
    cv2.rectangle(crop, (int(x1 - left), int(y1 - top)), (int(x2 - left), int(y2 - top)), BOX_COLOUR, LINE_WIDTH)
    cv2.circle(crop, (int((x1 + x2) / 2 - left), int(y2 - top)), FOOT_RADIUS, FOOT_COLOUR, -1)
    scale = min(TILE_WIDTH / crop.shape[1], TILE_HEIGHT / crop.shape[0])
    resized = cv2.resize(crop, (max(1, int(crop.shape[1] * scale)), max(1, int(crop.shape[0] * scale))))
    tile = np.zeros((TILE_HEIGHT, TILE_WIDTH, 3), dtype=np.uint8)
    y, x = (TILE_HEIGHT - resized.shape[0]) // 2, (TILE_WIDTH - resized.shape[1]) // 2
    tile[y:y + resized.shape[0], x:x + resized.shape[1]] = resized
    return tile


def stretch_strip(video: Path, tracks_path: Path, roster: Roster, track_id: int,
                  moments: int = STRIP_MOMENTS) -> bytes | None:
    """JPEG bytes of the strip, or None when the track is unknown or no frame could be read."""
    tracks = apply_splits(json.loads(tracks_path.read_text())["tracks"], roster.splits)
    track = next((track for track in tracks if int(track["id"]) == track_id), None)
    if track is None:
        return None
    samples = track["samples"]
    tiles = []
    for index in spread_picks(len(samples), moments):
        frame = frame_at(video, float(samples[index]["t"]))
        if frame is not None:
            tiles.append(_tile(frame, samples[index]["box"]))
    if not tiles:
        return None
    ok, encoded = cv2.imencode(".jpg", np.hstack(tiles), [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
    return encoded.tobytes() if ok else None
