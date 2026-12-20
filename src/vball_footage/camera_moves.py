"""Find when the camera was knocked or moved, so the court can be fitted again from there.

The still parts of the picture (walls, net posts, court lines) only change when the camera moves. For each
moment, the median picture of the WINDOW_FRAMES before it is compared with the median of those after it: the
median keeps out people walking past, so a big difference means the camera itself moved. On the home gym the
knock at about 6:02 scored 15 times the video's typical difference; nothing in six other videos passed 3.

review/camera_moves.json caches the result: {"moves": [{"start": 362.0, "end": 372.0}]}.
"""

import json
from pathlib import Path

import cv2
import numpy as np

CAMERA_MOVES_FILE_NAME = "camera_moves.json"
STEP_SECONDS = 2.0
WINDOW_FRAMES = 10  # 20 seconds each side
SMALL_SIZE = (320, 180)
MOVE_FACTOR = 6.0  # this many times the typical difference is a move


def _small_frames(video: Path) -> tuple[list[float], np.ndarray]:
    capture = cv2.VideoCapture(str(video))
    fps = capture.get(cv2.CAP_PROP_FPS) or 1.0
    duration = capture.get(cv2.CAP_PROP_FRAME_COUNT) / fps
    times: list[float] = []
    frames: list[np.ndarray] = []
    time = 0.0
    while time < duration:
        capture.set(cv2.CAP_PROP_POS_MSEC, time * 1000)
        ok, frame = capture.read()
        if not ok:
            break
        frames.append(cv2.cvtColor(cv2.resize(frame, SMALL_SIZE), cv2.COLOR_BGR2GRAY).astype(np.float32))
        times.append(time)
        time += STEP_SECONDS
    capture.release()
    return times, np.stack(frames) if frames else np.zeros((0, SMALL_SIZE[1], SMALL_SIZE[0]), dtype=np.float32)


def change_scores(frames: np.ndarray) -> list[float]:
    """For each frame, how different the still scene after it is from the one before; 0 near the ends."""
    scores = [0.0] * len(frames)
    for index in range(WINDOW_FRAMES, len(frames) - WINDOW_FRAMES):
        before = np.median(frames[index - WINDOW_FRAMES:index], axis=0)
        after = np.median(frames[index:index + WINDOW_FRAMES], axis=0)
        scores[index] = float(np.median(np.abs(before - after)))
    return scores


def moves_from_scores(times: list[float], scores: list[float]) -> list[tuple[float, float]]:
    """Runs of moments scoring MOVE_FACTOR times the typical score, as (first, last) times."""
    inside = [score for score in scores if score > 0]
    if not inside:
        return []
    typical = max(float(np.median(inside)), 1e-6)
    moves: list[tuple[float, float]] = []
    for time, score in zip(times, scores, strict=True):
        if score < MOVE_FACTOR * typical:
            continue
        if moves and time - moves[-1][1] <= STEP_SECONDS:
            moves[-1] = (moves[-1][0], time)
        else:
            moves.append((time, time))
    return moves


def camera_moves(video: Path, review: Path) -> list[tuple[float, float]]:
    """The camera moves in this video, worked out once and then read from review/camera_moves.json."""
    cache = review / CAMERA_MOVES_FILE_NAME
    if cache.exists():
        return [(float(move["start"]), float(move["end"])) for move in json.loads(cache.read_text())["moves"]]
    times, frames = _small_frames(video)
    moves = moves_from_scores(times, change_scores(frames))
    cache.write_text(json.dumps({"moves": [{"start": start, "end": end} for start, end in moves]}) + "\n")
    return moves
