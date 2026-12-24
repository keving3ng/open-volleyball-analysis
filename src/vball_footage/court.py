"""Map image points to court positions, and a first guess at the court for a person to correct.

Court positions are fractions, not metres, because many courts are not regulation size:
x runs across the court from its left sideline (0) to its right sideline (1), as seen from the camera;
y runs along it from the end line nearest the camera (0) to the far end line (1). The net is at y = 0.5.
Points are in 1080p frame pixels and may lie outside the frame: the near end line is often below it.

review/court.json holds one map per camera position, so a moved camera gets its own map:
    {"maps": [{"valid_from": 0, "valid_to": null,
               "corners": [[x, y], [x, y], [x, y], [x, y]],   # near-left, near-right, far-right, far-left
               "net": [[x, y], [x, y]],                        # top of the net at the left and right posts
               "posts": [[x, y], [x, y]] | null,               # foot of each net post on the floor
               "length_m": null, "width_m": null, "net_height_m": null, "source": "guess" | "person"}]}
"""

import json
import math
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from vball_footage.whole_file import write_whole

COURT_FILE_NAME = "court.json"
GUESS_FILE_NAME = "court_guess.json"
FRAME_WIDTH = 1920
FRAME_HEIGHT = 1080
NET_Y = 0.5
UNIT_SQUARE = np.float32([[0, 0], [1, 0], [1, 1], [0, 1]])
# Points may sit this far outside the frame, in frame sizes. Near corners are often well below it, and worked out
# from the lines that are in the picture (editor.html, MAX_OFF_FRAME).
MAX_OFF_FRAME = 5.0
CORNER_COUNT = 4
NET_POINT_COUNT = 2
SOURCES = ("guess", "person")
FLOOR_PLACES = tuple(f"{row} {side}" for row in ("near", "near 3 m", "centre", "far 3 m", "far") for side in ("left", "right"))

Point = tuple[float, float]


@dataclass(frozen=True)
class CourtMap:
    corners: tuple[Point, Point, Point, Point]
    net: tuple[Point, Point]
    valid_from: float = 0.0
    valid_to: float | None = None
    length_m: float | None = None
    width_m: float | None = None
    net_height_m: float | None = None
    source: str = "guess"
    # Where each net post meets the floor. Posts stand outside the sidelines, so these are fitted on their
    # own, not taken from the court corners. Optional: older maps have none.
    posts: tuple[Point, Point] | None = None
    # Where a person put each place on the floor, by its name in the editor. The corners are the real court that fits
    # them best; these are what the editor shows, so none moves when another is placed. Optional.
    placed: tuple[tuple[str, Point], ...] | None = None


@lru_cache(maxsize=64)  # asked for every sighting of every person, for the same few courts
def homography(court: CourtMap) -> np.ndarray:
    """3x3 matrix taking image points to court fractions."""
    return cv2.getPerspectiveTransform(np.float32(court.corners), UNIT_SQUARE)


def to_court(court: CourtMap, point: Point) -> Point:
    """Court fractions (x across, y along) of a point on the floor in the image."""
    mapped = cv2.perspectiveTransform(np.float32([[point]]), homography(court))[0][0]
    return float(mapped[0]), float(mapped[1])


def to_court_all(court: CourtMap, points: list[Point]) -> list[Point]:
    """The same for many points at once, much faster than one by one."""
    mapped = cv2.perspectiveTransform(np.float32([points]), homography(court))[0]
    return [(float(across), float(along)) for across, along in mapped]


def to_image(court: CourtMap, court_point: Point) -> Point:
    """Image pixels of a floor point given in court fractions."""
    inverse = np.linalg.inv(homography(court))
    mapped = cv2.perspectiveTransform(np.float32([[court_point]]), inverse)[0][0]
    return float(mapped[0]), float(mapped[1])


def side_of_net(court_point: Point) -> str:
    return "near" if court_point[1] < NET_Y else "far"


def is_inside(court_point: Point) -> bool:
    return 0.0 <= court_point[0] <= 1.0 and 0.0 <= court_point[1] <= 1.0


def map_at(maps: list[CourtMap], time: float) -> CourtMap | None:
    """The map in use at a time: the last one that starts at or before it and has not ended."""
    current = None
    for court in maps:
        ended = court.valid_to is not None and time >= court.valid_to
        if court.valid_from <= time and not ended:
            current = court
    return current


def _point(value: object) -> Point | None:
    if not isinstance(value, list) or len(value) != NET_POINT_COUNT:
        return None
    if not all(isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v) for v in value):
        return None
    x, y = float(value[0]), float(value[1])
    if abs(x) > FRAME_WIDTH * (1 + MAX_OFF_FRAME) or abs(y) > FRAME_HEIGHT * (1 + MAX_OFF_FRAME):
        return None
    return x, y


def _optional_number(item: dict, key: str) -> tuple[bool, float | None]:
    value = item.get(key)
    if value is None:
        return True, None
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value) or value < 0:
        return False, None
    return True, float(value)


def _points(value: object, count: int) -> list[Point] | None:
    if not isinstance(value, list) or len(value) != count:
        return None
    points = [_point(item) for item in value]
    return None if any(point is None for point in points) else [p for p in points if p is not None]


def _placed_from(value: object) -> tuple[bool, tuple[tuple[str, Point], ...] | None]:
    """Whether the places are readable, and what they are. None is allowed: not every court has them."""
    if value is None:
        return True, None
    if not isinstance(value, list) or not all(isinstance(pair, list) and len(pair) == len(("name", "point")) for pair in value):
        return False, None
    places = [(name, _point(point)) for name, point in value]
    if any(name not in FLOOR_PLACES or point is None for name, point in places):
        return False, None
    return True, tuple((name, point) for name, point in places if point is not None)


def court_map_from(item: object) -> CourtMap | None:
    """A CourtMap from one JSON entry, or None if any field is missing or out of range."""
    if not isinstance(item, dict):
        return None
    corners = _points(item.get("corners"), CORNER_COUNT)
    net = _points(item.get("net"), NET_POINT_COUNT)
    numbers = {key: _optional_number(item, key) for key in ("valid_to", "length_m", "width_m", "net_height_m")}
    valid_from = _optional_number(item, "valid_from")
    source = item.get("source", "person")
    posts = _points(item["posts"], NET_POINT_COUNT) if item.get("posts") is not None else []
    if corners is None or net is None or posts is None or not valid_from[0] or not all(ok for ok, _ in numbers.values()):
        return None
    is_placed_readable, placed = _placed_from(item.get("placed"))
    if source not in SOURCES or not _is_convex(corners) or not is_placed_readable:
        return None
    return CourtMap(
        corners=(corners[0], corners[1], corners[2], corners[3]),
        net=(net[0], net[1]),
        valid_from=valid_from[1] or 0.0,
        valid_to=numbers["valid_to"][1],
        length_m=numbers["length_m"][1],
        width_m=numbers["width_m"][1],
        net_height_m=numbers["net_height_m"][1],
        source=source,
        posts=(posts[0], posts[1]) if posts else None,
        placed=placed,
    )


def _is_convex(corners: list[Point]) -> bool:
    """True when the four corners go round the court without crossing (a mapping needs this)."""
    signs = []
    for index in range(CORNER_COUNT):
        ax, ay = corners[index]
        bx, by = corners[(index + 1) % CORNER_COUNT]
        cx, cy = corners[(index + 2) % CORNER_COUNT]
        signs.append((bx - ax) * (cy - by) - (by - ay) * (cx - bx))
    return all(sign > 0 for sign in signs) or all(sign < 0 for sign in signs)


def court_maps_from(payload: object) -> list[CourtMap] | None:
    """All maps from a court.json payload, or None if the payload or any map is invalid."""
    if not isinstance(payload, dict) or not isinstance(payload.get("maps"), list) or not payload["maps"]:
        return None
    maps = [court_map_from(item) for item in payload["maps"]]
    return None if any(court is None for court in maps) else [c for c in maps if c is not None]


def write_court_maps(maps: list[CourtMap], out_path: Path) -> None:
    payload = court_payload(maps, saved=True)
    write_whole(out_path, json.dumps({"maps": payload["maps"]}, indent=2) + "\n")


def read_court_maps(path: Path) -> list[CourtMap] | None:
    if not path.exists():
        return None
    return court_maps_from(json.loads(path.read_text()))


# First guess. The net's top tape is the most reliable feature in every gym tried: a long, bright, nearly
# level line in the upper part of the frame. The court is then sketched below it; a person drags it into place.
NET_SEARCH_TOP = 0.1
NET_SEARCH_BOTTOM = 0.6
MAX_NET_TILT = 0.15  # rise over run
MIN_NET_SPAN = 0.3  # of frame width
BRIGHT_THRESHOLD = 200
GUESS_FAR_DEPTH = 0.12  # far end line below the net top, in frame heights
GUESS_CENTRE_DEPTH = 0.2  # centre line (floor under the net) below the net top, in frame heights
GUESS_NEAR_DEPTH = 0.9  # near end line below the net top, usually off the bottom of the frame
FAR_NARROWING = 0.85  # the far end line looks shorter than the net
NEAR_WIDENING = 1.6  # the near end line looks wider than the net


def find_net_top(frame_bgr: np.ndarray) -> tuple[Point, Point] | None:
    """The longest bright, nearly level line in the upper part of a 1080p frame, or None."""
    height, width = frame_bgr.shape[:2]
    grey = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    band = grey[int(height * NET_SEARCH_TOP):int(height * NET_SEARCH_BOTTOM)]
    _, bright = cv2.threshold(band, BRIGHT_THRESHOLD, 255, cv2.THRESH_BINARY)
    lines = cv2.HoughLinesP(bright, 1, np.pi / 360, threshold=100,
                            minLineLength=int(width * MIN_NET_SPAN * 0.5), maxLineGap=int(width * 0.02))
    if lines is None:
        return None
    best = None
    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        run = abs(x2 - x1)
        if run == 0 or abs(y2 - y1) / run > MAX_NET_TILT:
            continue
        if best is None or run > abs(best[2] - best[0]):
            best = (x1, y1, x2, y2)
    if best is None or abs(best[2] - best[0]) < width * MIN_NET_SPAN:
        return None
    offset = height * NET_SEARCH_TOP
    left, right = sorted([(float(best[0]), best[1] + offset), (float(best[2]), best[3] + offset)])
    return (left[0], float(left[1])), (right[0], float(right[1]))


def guess_court(frame_bgr: np.ndarray) -> CourtMap:
    """A first guess from one frame. Rough on purpose: the editor lets a person drag every point."""
    height, width = frame_bgr.shape[:2]
    scale = (FRAME_WIDTH / width, FRAME_HEIGHT / height)
    net = find_net_top(frame_bgr)
    if net is None:
        net = ((width * 0.2, height * 0.3), (width * 0.8, height * 0.3))
    (lx, ly), (rx, ry) = net
    centre_x, net_y, half = (lx + rx) / 2, (ly + ry) / 2, (rx - lx) / 2
    far_y = net_y + height * GUESS_FAR_DEPTH
    near_y = net_y + height * GUESS_NEAR_DEPTH
    corners = (
        (centre_x - half * NEAR_WIDENING, near_y),
        (centre_x + half * NEAR_WIDENING, near_y),
        (centre_x + half * FAR_NARROWING, far_y),
        (centre_x - half * FAR_NARROWING, far_y),
    )

    def to_1080p(point: Point) -> Point:
        return round(point[0] * scale[0], 1), round(point[1] * scale[1], 1)

    return CourtMap(
        corners=(to_1080p(corners[0]), to_1080p(corners[1]), to_1080p(corners[2]), to_1080p(corners[3])),
        net=(to_1080p(net[0]), to_1080p(net[1])),
        source="guess",
        posts=(to_1080p((lx, ly + height * GUESS_CENTRE_DEPTH)), to_1080p((rx, ry + height * GUESS_CENTRE_DEPTH))),
    )


def court_payload(maps: list[CourtMap], saved: bool) -> dict[str, object]:
    """What the editor reads: the maps, and whether a person saved them (False means a fresh guess)."""
    return {"saved": saved, "maps": [{**asdict(court), "corners": [list(p) for p in court.corners],
                                       "net": [list(p) for p in court.net],
                                       "posts": [list(p) for p in court.posts] if court.posts else None}
                                      for court in maps]}


GUESS_SECONDS_INTO_MATCH = 30.0


def court_state(proxy: Path, court_path: Path, match_start: float, fresh_guess: bool) -> dict[str, object]:
    """Saved maps if a person saved some (unless a fresh guess is asked for), else a guess from a frame
    shortly after the match starts."""
    saved = None if fresh_guess else read_court_maps(court_path)
    if saved is not None:
        return court_payload(saved, saved=True)
    frame = frame_at(proxy, match_start + GUESS_SECONDS_INTO_MATCH)
    if frame is None:
        frame = frame_at(proxy, match_start)
    if frame is None:
        frame = np.zeros((FRAME_HEIGHT, FRAME_WIDTH, 3), dtype=np.uint8)
    return court_payload([guess_court(frame)], saved=False)


def frame_at(video: Path, time: float) -> np.ndarray | None:
    capture = cv2.VideoCapture(str(video))
    capture.set(cv2.CAP_PROP_POS_MSEC, time * 1000)
    ok, frame = capture.read()
    capture.release()
    return frame if ok else None
