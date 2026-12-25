import json
from pathlib import Path

import numpy as np

from vball_footage.dead_time import Span
from vball_footage.naming_replay import (
    identity_switches,
    naming_lines,
    replay,
    stretch_under_boxes,
)
from vball_footage.reid import embed_tracks  # noqa: F401  (vectors are written by hand below)
from vball_footage.roster import Player, Roster

BOX = [0, 0, 10, 20]
RED, BLUE = np.array([1.0, 0.0], dtype=np.float32), np.array([0.0, 1.0], dtype=np.float32)


def _track(track_id: int, start: float, end: float, box: list[int] = BOX) -> dict:
    return {"id": track_id, "group": None, "samples": [{"t": start, "box": box}, {"t": end, "box": box}]}


def test_names_checked_later_do_not_teach_earlier_guesses() -> None:
    # Ali's only look alike is named in the third rally: the second rally's guess must not know it.
    tracks = [_track(1, 0, 1), _track(2, 10, 11), _track(3, 20, 21)]
    roster = Roster([Player("p1", "Sam", tracks=[1]), Player("p2", "Ali", tracks=[2, 3])], [])
    rallies = [Span(0, 2), Span(10, 12), Span(20, 22)]
    guesses = list(replay(tracks, roster, {1: RED, 2: BLUE, 3: BLUE}, rallies))
    assert [(g.first, g.is_new_player) for g in guesses] == [(None, True), ("p1", True), ("p2", False)]


def test_each_stretch_takes_one_box_and_switches_are_counted() -> None:
    stretches = [_track(1, 1.0, 1.0), _track(2, 2.0, 2.0)]
    boxes = [{"t": 1.0, "box": BOX, "player": "p1"}, {"t": 1.0, "box": BOX, "player": "p2"},
             {"t": 2.0, "box": BOX, "player": "p1"}]
    under = stretch_under_boxes(stretches, boxes)
    assert under == [None, 1, 2]  # the two boxes at 1.0 tie: the later listed one takes it
    assert identity_switches(boxes, under, [Span(0, 3)]) == 0
    assert identity_switches(boxes, [1, None, 2], [Span(0, 3)]) == 1


def test_a_recording_without_tracks_says_so(tmp_path: Path) -> None:
    (tmp_path / "roster.json").write_text(json.dumps({}))
    assert naming_lines(tmp_path) == ["naming: no tracks"]
