"""A strip of close-ups of one person at a few moments of their stretch, so the person meant is clear even
when, at the moment on screen, they stand in front of or behind someone else."""

import json
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np

from vball_footage.court import frame_at
from vball_footage.reid import spread_picks
from vball_footage.roster import Roster, stretches_of

STRIP_MOMENTS = 6  # enough to catch a stretch that hops between people
TILE_WIDTH = 120
TILE_HEIGHT = 200
CROP_PAD = 0.3  # of the box's larger side, so who is around them shows too
JPEG_QUALITY = 85
BOX_COLOUR = (255, 255, 255)
BODY_COLOUR = (80, 220, 60)  # green, in OpenCV's blue-green-red order
FOOT_COLOUR = (60, 220, 255)
LINE_WIDTH = 3
FOOT_RADIUS = 7


# The body outline of the person in a box at a time, in frame pixels, or None when it can't be found.
OutlineFor = Callable[[np.ndarray, float, tuple[float, float, float, float]], list[tuple[int, int]] | None]


def _tile(frame: np.ndarray, box: list[float], body: list[tuple[int, int]] | None = None) -> np.ndarray:
    """The box with some room around it, fitted into a tile, the person outlined (their body when known, else
    the box) and a dot at the feet."""
    x1, y1, x2, y2 = box
    pad = CROP_PAD * max(x2 - x1, y2 - y1)
    height, width = frame.shape[:2]
    left, top = int(max(0, x1 - pad)), int(max(0, y1 - pad))
    right, bottom = int(min(width, x2 + pad)), int(min(height, y2 + pad))
    crop = frame[top:bottom, left:right].copy()
    if body:
        points = np.array([(x - left, y - top) for x, y in body], dtype=np.int32)
        cv2.polylines(crop, [points], isClosed=True, color=BODY_COLOUR, thickness=LINE_WIDTH)
    else:
        cv2.rectangle(crop, (int(x1 - left), int(y1 - top)), (int(x2 - left), int(y2 - top)), BOX_COLOUR, LINE_WIDTH)
    cv2.circle(crop, (int((x1 + x2) / 2 - left), int(y2 - top)), FOOT_RADIUS, FOOT_COLOUR, -1)
    scale = min(TILE_WIDTH / crop.shape[1], TILE_HEIGHT / crop.shape[0])
    resized = cv2.resize(crop, (max(1, int(crop.shape[1] * scale)), max(1, int(crop.shape[0] * scale))))
    tile = np.zeros((TILE_HEIGHT, TILE_WIDTH, 3), dtype=np.uint8)
    y, x = (TILE_HEIGHT - resized.shape[0]) // 2, (TILE_WIDTH - resized.shape[1]) // 2
    tile[y:y + resized.shape[0], x:x + resized.shape[1]] = resized
    return tile


def _picks(samples: list[dict], moments: int, at: float | None) -> list[int]:
    if at is None:
        return spread_picks(len(samples), moments)
    return [min(range(len(samples)), key=lambda index: abs(float(samples[index]["t"]) - at))]


def stretch_strip(video: Path, tracks_path: Path, roster: Roster, track_id: int,
                  moments: int = STRIP_MOMENTS, outline_for: OutlineFor | None = None,
                  at: float | None = None) -> bytes | None:
    """JPEG bytes of the strip, or None when the track is unknown or no frame could be read. With `at`, just one
    picture: the stretch's sample nearest that time."""
    tracks = stretches_of(json.loads(tracks_path.read_text())["tracks"], roster)
    track = next((track for track in tracks if int(track["id"]) == track_id), None)
    if track is None:
        return None
    samples = track["samples"]
    tiles = []
    for index in _picks(samples, moments, at):
        time, box = float(samples[index]["t"]), samples[index]["box"]
        frame = frame_at(video, time)
        if frame is None:
            continue
        body = outline_for(frame, time, tuple(box)) if outline_for else None
        tiles.append(_tile(frame, box, body))
    if not tiles:
        return None
    ok, encoded = cv2.imencode(".jpg", np.hstack(tiles), [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
    return encoded.tobytes() if ok else None
