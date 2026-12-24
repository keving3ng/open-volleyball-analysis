"""The court of a video nobody has fitted yet, from another video filmed from the same spot, where a person did fit it.

Two pictures from one spot differ only by how the camera was turned, so whatever lies still in both (walls, lights, the
floor) says where every point of the first is in the second. From another spot no single such rule fits the whole
picture, and nothing is offered.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from vball_footage.court import (
    COURT_FILE_NAME,
    FRAME_HEIGHT,
    FRAME_WIDTH,
    CourtMap,
    Point,
    frame_at,
    map_at,
    read_court_maps,
)

LANDMARKS = 4000  # looked for in each picture
CLEARLY_THE_SAME = 0.7  # the best match must be this much closer than the next best
SAME_PLACE_PIXELS = 3.0
# On 11 videos, pictures from one spot agreed on 150 landmarks or more, 70% of those matched, spread over 27% of the
# picture. Pictures from different spots never agreed on more than 67, and those covered less than 1% of it or were fewer than 20.
MIN_AGREEING = 100
MIN_SHARE_AGREEING = 0.6
MIN_SPREAD = 0.2
MIN_FOR_A_TURN = 4

Landmarks = tuple[np.ndarray, np.ndarray]  # where they are, and what each looks like


@dataclass(frozen=True)
class FittedVideo:
    name: str
    proxy: Path
    spans_json: Path


def rally_starts(spans_json: Path) -> list[float]:
    return [float(span["start"]) for span in json.loads(spans_json.read_text())["spans"]]


@lru_cache(maxsize=64)
def _landmarks_at(video: Path, time: float) -> Landmarks | None:
    frame = frame_at(video, time)
    if frame is None:
        return None
    grey = cv2.cvtColor(cv2.resize(frame, (FRAME_WIDTH, FRAME_HEIGHT)), cv2.COLOR_BGR2GRAY)
    points, looks = cv2.SIFT_create(LANDMARKS).detectAndCompute(grey, None)
    return None if looks is None else (np.float32([point.pt for point in points]), looks)


def turn_between(first: Landmarks, second: Landmarks) -> tuple[np.ndarray, int] | None:
    """How points of the first picture move to the second, and how many landmarks agree. None from different spots."""
    pairs = [pair for pair in cv2.BFMatcher().knnMatch(first[1], second[1], k=2) if len(pair) == 2]  # noqa: PLR2004 - k
    same = [best for best, next_best in pairs if best.distance < CLEARLY_THE_SAME * next_best.distance]
    if len(same) < MIN_FOR_A_TURN:
        return None
    before = first[0][[match.queryIdx for match in same]]
    after = second[0][[match.trainIdx for match in same]]
    turn, agreeing = cv2.findHomography(before, after, cv2.USAC_MAGSAC, SAME_PLACE_PIXELS)
    if turn is None:
        return None
    agrees = agreeing.ravel() > 0
    if agrees.sum() < MIN_AGREEING or agrees.mean() < MIN_SHARE_AGREEING:
        return None
    spread = cv2.contourArea(cv2.convexHull(after[agrees])) / (FRAME_WIDTH * FRAME_HEIGHT)
    return (turn, int(agrees.sum())) if spread >= MIN_SPREAD else None


def _turned(turn: np.ndarray, points: Sequence[Point]) -> tuple[Point, ...]:
    moved = cv2.perspectiveTransform(np.float64(points).reshape(-1, 1, 2), turn).reshape(-1, 2)
    return tuple((round(float(x), 1), round(float(y), 1)) for x, y in moved)


def turned_court(court: CourtMap, turn: np.ndarray) -> CourtMap:
    placed = court.placed and tuple(zip((name for name, _ in court.placed), _turned(turn, [at for _, at in court.placed]), strict=True))
    return replace(court, corners=_turned(turn, court.corners), net=_turned(turn, court.net), valid_from=0.0, valid_to=None,
                   source="guess", posts=court.posts and _turned(turn, court.posts), placed=placed)


def _fitted_views(video: FittedVideo) -> list[tuple[CourtMap, float]]:
    """Each court a person fitted there, with a moment it holds for: a rally's start halfway through its time."""
    maps = read_court_maps(video.proxy.parent / COURT_FILE_NAME) or []
    starts = rally_starts(video.spans_json)
    views = []
    for court in maps:
        during = [start for start in starts if map_at(maps, start) is court]
        if court.source == "person" and during:
            views.append((court, during[len(during) // 2]))
    return views


def known_court(proxy: Path, spans_json: Path, others: Sequence[FittedVideo]) -> tuple[CourtMap, str] | None:
    """The court for this video, and the name of the one it comes from: whichever agrees on most landmarks."""
    starts = rally_starts(spans_json)
    here = _landmarks_at(proxy, starts[0]) if starts else None
    if here is None:
        return None
    best, most = None, 0
    for video in others:
        for court, time in _fitted_views(video):
            there = _landmarks_at(video.proxy, time)
            found = turn_between(there, here) if there else None
            if found and found[1] > most:
                best, most = (turned_court(court, found[0]), video.name), found[1]
    return best
