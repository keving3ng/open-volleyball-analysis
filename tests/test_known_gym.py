"""A court carried from one video to another filmed from the same spot, on made-up walls."""

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from vball_footage.court import FRAME_HEIGHT, FRAME_WIDTH, CourtMap, write_court_maps
from vball_footage.known_gym import FittedVideo, known_court

COURT = CourtMap(((300, 1000), (1600, 1000), (1200, 600), (700, 600)), ((500, 300), (1400, 300)), source="person",
                 posts=((500, 800), (1400, 800)), placed=(("far left", (700.0, 600.0)),))
TURNED = np.array([[1.0, 0.02, 60.0], [-0.02, 1.0, 25.0], [1e-5, 0.0, 1.0]])


def _wall(seed: int) -> np.ndarray:
    blotches = np.random.default_rng(seed).integers(0, 255, (FRAME_HEIGHT // 20, FRAME_WIDTH // 20, 3), np.uint8)
    return cv2.resize(blotches, (FRAME_WIDTH, FRAME_HEIGHT), interpolation=cv2.INTER_CUBIC)


def _video(folder: Path, picture: np.ndarray, court: CourtMap | None) -> FittedVideo:
    folder.mkdir()
    writer = cv2.VideoWriter(str(folder / "scrub_proxy.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 10, (FRAME_WIDTH, FRAME_HEIGHT))
    for _ in range(20):
        writer.write(picture)
    writer.release()
    (folder / "spans.json").write_text(json.dumps({"spans": [{"start": 0.5, "end": 1.5}]}))
    if court:
        write_court_maps([court], folder / "court.json")
    return FittedVideo(folder.name, folder / "scrub_proxy.mp4", folder / "spans.json")


def test_a_court_fitted_before_is_turned_to_match_a_new_video(tmp_path: Path) -> None:
    fitted = _video(tmp_path / "fitted", _wall(1), COURT)
    new = _video(tmp_path / "new", cv2.warpPerspective(_wall(1), TURNED, (FRAME_WIDTH, FRAME_HEIGHT)), None)
    court, name = known_court(new.proxy, new.spans_json, [_video(tmp_path / "elsewhere", _wall(2), COURT), fitted])
    where = cv2.perspectiveTransform(np.float64(COURT.corners).reshape(-1, 1, 2), TURNED).reshape(-1, 2)
    assert name == "fitted"
    assert np.abs(np.array(court.corners) - where).max() < 3
    assert court.placed[0][1] == pytest.approx(tuple(where[3]), abs=3)
    assert court.source == "guess"


@pytest.mark.parametrize("court", [COURT, None])
def test_nothing_is_offered_from_another_gym_or_one_nobody_fitted(tmp_path: Path, court: CourtMap | None) -> None:
    other = _video(tmp_path / "other", _wall(2 if court else 1), court)
    new = _video(tmp_path / "new", _wall(1), None)
    assert known_court(new.proxy, new.spans_json, [other]) is None
