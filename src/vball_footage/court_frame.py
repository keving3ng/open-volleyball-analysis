"""Find a moment with as few people in view as possible, so the court lines are easy to see when a person
fits the court. Looks first in the parts trimmed off before and after the match (warm-up, packing up),
then in the dead time between rallies, then anywhere. Only a handful of frames are checked, so it is fast.

The answer is kept in review/court_frame.json as {"time", "people", "trim": [start, end]} and found again
when the trim changes.
"""

import json
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np

from vball_footage.court import frame_at

FRAME_FILE_NAME = "court_frame.json"
CANDIDATES = 12
MIN_PART_SECONDS = 2.0
COUNT_WIDTH = 640  # people are big enough to find at this width, and it is quick

PeopleCounter = Callable[[np.ndarray], int]
Part = tuple[float, float]


def _long_parts(parts: list[Part]) -> list[Part]:
    return [(start, end) for start, end in parts if end - start >= MIN_PART_SECONDS]


def search_parts(duration: float, trim: Part, spans: list[Part]) -> list[Part]:
    """Where to look: trimmed-off parts, else gaps between rallies, else the whole video."""
    trimmed = _long_parts([(0.0, trim[0]), (trim[1], duration)])
    if trimmed:
        return trimmed
    edges = [trim[0]] + [value for span in sorted(spans) for value in span] + [trim[1]]
    gaps = _long_parts([(edges[index], edges[index + 1]) for index in range(0, len(edges) - 1, 2)])
    return gaps or [(0.0, duration)]


def candidate_times(parts: list[Part], count: int = CANDIDATES) -> list[float]:
    """`count` times spread evenly over the parts by length, none right at a part's edge."""
    total = sum(end - start for start, end in parts)
    if total <= 0:
        return []
    times = []
    for step in range(count):
        offset = total * (step + 0.5) / count
        for start, end in parts:
            if offset <= end - start:
                times.append(round(start + offset, 2))
                break
            offset -= end - start
    return times


def clearest_time(video: Path, times: list[float], count_people: PeopleCounter | None) -> dict[str, object]:
    """The candidate time with the fewest people. Without a people counter, the first candidate."""
    if not times:
        return {"time": 0.0, "people": None}
    if count_people is None:
        return {"time": times[0], "people": None}
    best_time, best_count = times[0], None
    for time in times:
        frame = frame_at(video, time)
        if frame is None:
            continue
        count = count_people(frame)
        if best_count is None or count < best_count:
            best_time, best_count = time, count
        if count == 0:
            break
    return {"time": best_time, "people": best_count}


def detector_counter() -> PeopleCounter | None:
    """Counts people with the tracking detector, or None when the tracking extra is not installed."""
    from vball_footage.tracking import detect_people, load_detector, select_device  # noqa: PLC0415

    try:
        device = select_device()
        model = load_detector(device)
    except ImportError:
        return None

    def count(frame_bgr: np.ndarray) -> int:
        scale = COUNT_WIDTH / frame_bgr.shape[1]
        small = cv2.resize(frame_bgr, (COUNT_WIDTH, round(frame_bgr.shape[0] * scale)))
        return len(detect_people(model, device, cv2.cvtColor(small, cv2.COLOR_BGR2RGB)))

    return count


def video_duration(video: Path) -> float:
    capture = cv2.VideoCapture(str(video))
    fps = capture.get(cv2.CAP_PROP_FPS) or 30.0
    frames = capture.get(cv2.CAP_PROP_FRAME_COUNT)
    capture.release()
    return float(frames / fps) if frames > 0 else 0.0


def court_frame(video: Path, trim: Part | None, spans: list[Part], cache: Path) -> dict[str, object]:
    """The clearest moment for fitting the court, from the cache when the trim has not changed."""
    duration = video_duration(video)
    trim = trim or (0.0, duration)
    if cache.exists():
        saved = json.loads(cache.read_text())
        if saved.get("trim") == [trim[0], trim[1]]:
            return saved
    times = candidate_times(search_parts(duration, trim, spans))
    found = clearest_time(video, times, detector_counter()) | {"trim": [trim[0], trim[1]]}
    cache.write_text(json.dumps(found) + "\n")
    return found
