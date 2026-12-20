import json
from pathlib import Path

import cv2
import numpy as np

from vball_footage.roster import Roster
from vball_footage.stretch_strip import TILE_HEIGHT, TileCache, stretch_strip


def _video(path: Path, frames: int) -> None:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (320, 240))
    for _ in range(frames):
        writer.write(np.full((240, 320, 3), 90, dtype=np.uint8))
    writer.release()


def test_strip_shows_one_tile_per_moment_and_none_for_an_unknown_track(tmp_path: Path) -> None:
    video, tracks = tmp_path / "v.mp4", tmp_path / "tracks.json"
    _video(video, 30)
    samples = [{"t": t / 10, "box": [100, 50, 140, 150]} for t in range(0, 25, 5)]
    tracks.write_text(json.dumps({"tracks": [{"id": 7, "group": None, "samples": samples}]}))
    strip = stretch_strip(video, tracks, Roster([], []), 7)
    assert strip is not None
    image = cv2.imdecode(np.frombuffer(strip, np.uint8), cv2.IMREAD_COLOR)
    assert image.shape[0] == TILE_HEIGHT
    assert stretch_strip(video, tracks, Roster([], []), 8) is None


def test_tile_cache_keeps_the_newest_up_to_its_limit() -> None:
    cache = TileCache(limit=2)
    tile = np.zeros((1, 1, 3), dtype=np.uint8)
    cache.put(("a",), tile)
    cache.put(("b",), tile)
    assert cache.get(("a",)) is not None  # "a" is now the newest
    cache.put(("c",), tile)
    assert cache.get(("b",)) is None
    assert cache.get(("a",)) is not None
