import numpy as np

from vball_footage.shirts import same_shirt
from vball_footage.tracking import APPEARANCE_BINS

PINK, DARK = 11, 12


def _shirt(main: int, share: float) -> np.ndarray:
    signature = np.full(APPEARANCE_BINS, (1 - share) / (APPEARANCE_BINS - 1))
    signature[main] = share
    return signature


def _track(track_id: int, count: int = 3) -> dict:
    return {"id": track_id, "samples": [{"t": float(t), "box": [track_id, t, track_id + 50, t + 90]} for t in range(count)]}


def test_same_shirt_lists_least_sure_first_and_ignores_someone_passing_behind() -> None:
    tracks = [_track(1), _track(2), _track(3), _track(4)]
    shares = {1: [(PINK, 0.8)] * 3, 2: [(PINK, 0.7)] * 3, 3: [(PINK, 0.4)] * 3,
              4: [(DARK, 0.9), (PINK, 0.8), (DARK, 0.9)]}  # pink walks behind for one moment
    colours = {(track, float(t)): _shirt(*shirt) for track, seen in shares.items() for t, shirt in enumerate(seen)}
    assert [match.track for match in same_shirt(1, tracks, tracks, colours)] == [3, 2]


def test_a_part_split_off_is_matched_by_its_own_boxes() -> None:
    whole = _track(2, count=4)
    tracks = [_track(1), whole]
    colours = {(1, float(t)): _shirt(PINK, 0.8) for t in range(3)}
    colours |= {(2, float(t)): _shirt(PINK if t >= 2 else DARK, 0.8) for t in range(4)}
    stretches = [tracks[0], {"id": 2, "samples": whole["samples"][:2]}, {"id": 9, "samples": whole["samples"][2:]}]
    assert [match.track for match in same_shirt(1, stretches, tracks, colours)] == [9]
