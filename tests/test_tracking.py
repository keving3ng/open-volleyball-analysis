import numpy as np

from vball_footage.tracking import (
    Detection,
    Track,
    TrackSample,
    group_by_appearance,
    iou,
    link_detections,
)


def _samples(count: int) -> list[TrackSample]:
    return [TrackSample(float(index), (0.0, 0.0, 10.0, 10.0)) for index in range(count)]


def test_iou_identical_and_disjoint() -> None:
    assert iou((0, 0, 10, 10), (0, 0, 10, 10)) == 1.0
    assert iou((0, 0, 10, 10), (20, 20, 30, 30)) == 0.0


def test_link_keeps_one_track_for_a_moving_person() -> None:
    tracks: list[Track] = []
    link_detections(tracks, [Detection((0, 0, 10, 10), 0.9)], time=0.0)
    link_detections(tracks, [Detection((1, 0, 11, 10), 0.9)], time=0.5)
    assert len(tracks) == 1
    assert len(tracks[0].samples) == 2


def test_link_starts_new_track_after_long_gap() -> None:
    tracks: list[Track] = []
    link_detections(tracks, [Detection((0, 0, 10, 10), 0.9)], time=0.0)
    link_detections(tracks, [Detection((0, 0, 10, 10), 0.9)], time=10.0)
    assert len(tracks) == 2


def test_same_outfit_shares_group_and_different_outfit_does_not() -> None:
    red = np.zeros(64)
    red[3] = 1.0
    blue = np.zeros(64)
    blue[40] = 1.0
    tracks = [
        Track(track_id=1, samples=_samples(3), appearance=red),
        Track(track_id=2, samples=_samples(3), appearance=red.copy()),
        Track(track_id=3, samples=_samples(3), appearance=blue),
    ]
    groups = group_by_appearance(tracks)
    assert groups[1] == groups[2]
    assert groups[3] != groups[1]
