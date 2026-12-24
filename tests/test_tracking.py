from pathlib import Path

import numpy as np
import pytest

from vball_footage.tracking import (
    APPEARANCE_BINS,
    Detection,
    Track,
    TrackSample,
    appearance_signature,
    group_by_appearance,
    iou,
    link_detections,
    load_frames,
    match_score,
    progress_line,
    save_frames,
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


def _track(track_id: int, start: float, appearance: np.ndarray, count: int = 3) -> Track:
    track = Track(track_id=track_id)
    for index in range(count):
        track.add(start + index, Detection((0.0, 0.0, 10.0, 10.0), 0.9, appearance))
    return track


def _colour(index: int) -> np.ndarray:
    histogram = np.zeros(APPEARANCE_BINS)
    histogram[index] = 1.0
    return histogram


def test_same_outfit_at_different_times_shares_a_group_and_different_outfit_does_not() -> None:
    red, blue = _colour(3), _colour(9)
    tracks = [_track(1, 0.0, red), _track(2, 10.0, red.copy()), _track(3, 20.0, blue)]
    groups = group_by_appearance(tracks)
    assert groups[1] == groups[2]
    assert groups[3] != groups[1]


def test_two_tracks_seen_at_the_same_time_never_share_a_group() -> None:
    red = _colour(3)
    groups = group_by_appearance([_track(1, 0.0, red), _track(2, 1.0, red.copy())])
    assert groups[1] != groups[2]


def test_link_follows_a_player_who_moved_too_far_for_boxes_to_overlap() -> None:
    tracks: list[Track] = []
    link_detections(tracks, [Detection((0, 0, 50, 100), 0.9)], time=0.0)
    link_detections(tracks, [Detection((40, 0, 90, 100), 0.9)], time=0.25)  # boxes barely overlap; 0.4 heights in 0.25 s
    assert len(tracks) == 1


def test_link_does_not_follow_an_impossible_jump() -> None:
    tracks: list[Track] = []
    link_detections(tracks, [Detection((0, 0, 50, 100), 0.9)], time=0.0)
    link_detections(tracks, [Detection((600, 0, 650, 100), 0.9)], time=0.25)
    assert len(tracks) == 2


def test_two_people_crossing_keep_their_own_tracks_by_look() -> None:
    # They swap places between samples: by place alone each would take the other's box.
    one, two = np.array([1.0, 0.0], dtype=np.float32), np.array([0.0, 1.0], dtype=np.float32)
    left, right = (0, 0, 50, 100), (30, 0, 80, 100)
    tracks: list[Track] = []
    link_detections(tracks, [Detection(left, 0.9, look=one), Detection(right, 0.9, look=two)], time=0.0)
    link_detections(tracks, [Detection(left, 0.9, look=two), Detection(right, 0.9, look=one)], time=0.25)
    assert [track.samples[-1].box for track in tracks] == [right, left]


def test_a_track_never_moves_to_someone_in_another_shirt() -> None:
    look = np.array([1.0, 0.0], dtype=np.float32)
    tracks: list[Track] = []
    link_detections(tracks, [Detection((0, 0, 50, 100), 0.9, _colour(11), look)], time=0.0)
    link_detections(tracks, [Detection((5, 0, 55, 100), 0.9, _colour(12), look)], time=0.25)
    assert len(tracks) == 2


def test_link_gives_each_detection_to_its_closest_track() -> None:
    tracks: list[Track] = []
    link_detections(tracks, [Detection((0, 0, 50, 100), 0.9), Detection((100, 0, 150, 100), 0.9)], time=0.0)
    link_detections(tracks, [Detection((95, 0, 145, 100), 0.9), Detection((5, 0, 55, 100), 0.9)], time=0.25)
    assert [track.samples[-1].box[0] for track in tracks] == [5, 95]


@pytest.mark.parametrize(
    ("box", "positive"),
    [
        pytest.param((0, 0, 50, 100), True, id="same place"),
        pytest.param((40, 0, 90, 100), True, id="near"),
        pytest.param((60, 0, 160, 200), False, id="twice as tall and not overlapping"),
        pytest.param((900, 0, 950, 100), False, id="far"),
    ],
)
def test_match_score(box: tuple[float, float, float, float], positive: bool) -> None:
    assert (match_score((0, 0, 50, 100), box, 0.25) > 0) is positive


def test_detections_round_trip_through_the_cache(tmp_path: Path) -> None:
    frames = [(0.0, [Detection((1.0, 2.0, 3.0, 4.0), 0.8, _colour(5))]), (0.25, [])]
    path = tmp_path / "detections.npz"
    save_frames(frames, path)
    loaded = load_frames(path)
    assert [time for time, _ in loaded] == [0.0, 0.25]
    assert loaded[0][1][0].box == (1.0, 2.0, 3.0, 4.0)
    assert loaded[0][1][0].score == pytest.approx(0.8)
    assert np.allclose(loaded[0][1][0].appearance, _colour(5))


def test_shirt_signature_tells_black_from_white_and_ignores_the_background() -> None:
    frame = np.full((200, 100, 3), (0, 200, 0), dtype=np.uint8)  # green wall
    frame[40:90, 30:70] = (20, 20, 20)  # black chest
    black = appearance_signature(frame, (0.0, 0.0, 100.0, 200.0))
    frame[40:90, 30:70] = (240, 240, 240)
    white = appearance_signature(frame, (0.0, 0.0, 100.0, 200.0))
    assert black.argmax() != white.argmax()
    assert black.argmax() >= APPEARANCE_BINS - 3  # a shade bin, not a hue bin


def test_progress_says_how_far_and_how_long_is_left() -> None:
    assert progress_line("Step 1 of 3, looking for people", 25, 100, 60.0) == "Step 1 of 3, looking for people: 25%, about 3 min left in this step"
