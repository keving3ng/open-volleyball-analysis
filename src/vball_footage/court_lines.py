"""Find long painted lines on the floor, to show as guides and to snap court corners to while fitting.

Picking which lines are the court is left to a person: gyms mix volleyball, badminton and basketball lines
in many colours, and the camera can be anywhere, so a guess at which line is which is often wrong. Finding
the lines themselves is reliable, and snapping a corner to where two of them cross is quick.

A painted line differs from the floor right next to it, so each pixel is compared with a blurred copy of
the frame at two scales (thin far lines and thick near ones), then straight segments are found and
segments along the same line are merged.
"""

import math
from dataclasses import dataclass

import cv2
import numpy as np

COARSE_SHRINK = 4
COARSE_BLUR = 21
FINE_BLUR = 15
COARSE_DIFFERENCE = 25  # in Lab units
FINE_DIFFERENCE = 30
MIN_SEGMENT_SHARE = 0.08  # of frame width
HOUGH_VOTES = 120
MAX_GAP = 12
SAME_ANGLE_DEGREES = 2.0
SAME_OFFSET_PIXELS = 15.0
MAX_LINES = 16


@dataclass(frozen=True)
class FloorLine:
    """One straight line: the two ends of the painted part found, and how many pixels of paint support it."""
    start: tuple[float, float]
    end: tuple[float, float]
    support: float


def line_mask(frame_bgr: np.ndarray) -> np.ndarray:
    """Pixels that stand out from the floor around them, at a coarse and a fine scale."""
    height, width = frame_bgr.shape[:2]
    small = cv2.resize(frame_bgr, (width // COARSE_SHRINK, height // COARSE_SHRINK))
    background = cv2.resize(cv2.medianBlur(small, COARSE_BLUR), (width, height), interpolation=cv2.INTER_LINEAR)
    lab = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2LAB).astype(np.int16)
    lab_background = cv2.cvtColor(background, cv2.COLOR_BGR2LAB).astype(np.int16)
    coarse = (np.abs(lab - lab_background).max(axis=2) > COARSE_DIFFERENCE).astype(np.uint8) * 255
    coarse = cv2.morphologyEx(coarse, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    fine = (cv2.absdiff(frame_bgr, cv2.medianBlur(frame_bgr, FINE_BLUR)).max(axis=2) > FINE_DIFFERENCE)
    return cv2.bitwise_or(coarse, fine.astype(np.uint8) * 255)


def _normal_form(x1: float, y1: float, x2: float, y2: float) -> tuple[float, float]:
    """Angle in degrees (0 to 180) and signed distance of the line from the origin."""
    angle = math.atan2(y2 - y1, x2 - x1) % math.pi
    offset = -x1 * math.sin(angle) + y1 * math.cos(angle)
    return math.degrees(angle), offset


def _same_line(first: tuple[float, float], second: tuple[float, float]) -> bool:
    angle_gap = abs(first[0] - second[0])
    angle_gap = min(angle_gap, 180 - angle_gap)
    return angle_gap <= SAME_ANGLE_DEGREES and abs(first[1] - second[1]) <= SAME_OFFSET_PIXELS


def merge_segments(segments: list[tuple[float, float, float, float]]) -> list[FloorLine]:
    """Join segments that lie along one line; the longest segment of each group sets its direction."""
    ordered = sorted(segments, key=lambda s: -math.hypot(s[2] - s[0], s[3] - s[1]))
    groups: list[tuple[tuple[float, float], list[tuple[float, float, float, float]]]] = []
    for segment in ordered:
        form = _normal_form(*segment)
        group = next((members for key, members in groups if _same_line(key, form)), None)
        if group is None:
            groups.append((form, [segment]))
        else:
            group.append(segment)
    return [_line_from(members) for _, members in groups]


def _line_from(members: list[tuple[float, float, float, float]]) -> FloorLine:
    x1, y1, x2, y2 = members[0]
    length = math.hypot(x2 - x1, y2 - y1)
    direction = ((x2 - x1) / length, (y2 - y1) / length)
    points = [(m[0], m[1]) for m in members] + [(m[2], m[3]) for m in members]
    along = [(px - x1) * direction[0] + (py - y1) * direction[1] for px, py in points]
    low, high = min(along), max(along)
    support = sum(math.hypot(m[2] - m[0], m[3] - m[1]) for m in members)
    return FloorLine(start=(round(x1 + direction[0] * low, 1), round(y1 + direction[1] * low, 1)),
                     end=(round(x1 + direction[0] * high, 1), round(y1 + direction[1] * high, 1)),
                     support=round(support, 1))


def find_floor_lines(frame_bgr: np.ndarray, floor_top: float) -> list[FloorLine]:
    """The strongest straight lines below `floor_top` (a y in pixels, such as the top of the net)."""
    width = frame_bgr.shape[1]
    mask = line_mask(frame_bgr)
    mask[: max(0, int(floor_top))] = 0
    found = cv2.HoughLinesP(mask, 1, np.pi / 360, threshold=HOUGH_VOTES,
                            minLineLength=int(width * MIN_SEGMENT_SHARE), maxLineGap=MAX_GAP)
    if found is None:
        return []
    segments = [tuple(float(v) for v in segment) for segment in found.reshape(-1, 4)]
    lines = merge_segments(segments)
    return sorted(lines, key=lambda line: -line.support)[:MAX_LINES]
