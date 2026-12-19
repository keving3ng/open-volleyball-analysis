import cv2
import numpy as np

from vball_footage.court_lines import find_floor_lines, merge_segments


def test_segments_along_one_line_merge_and_others_stay_apart() -> None:
    lines = merge_segments([(0, 100, 400, 100), (500, 101, 900, 101), (0, 0, 300, 300)])
    assert len(lines) == 2
    level = next(line for line in lines if abs(line.start[1] - line.end[1]) < 5)
    assert level.start[0] == 0
    assert level.end[0] > 890
    assert level.support == 800


def test_finds_painted_lines_on_a_plain_floor_and_ignores_the_top() -> None:
    frame = np.full((1080, 1920, 3), (120, 170, 210), dtype=np.uint8)  # wood-coloured floor
    cv2.line(frame, (100, 1000), (900, 500), (40, 40, 200), 8)  # red sideline
    cv2.line(frame, (300, 600), (1800, 620), (40, 200, 230), 5)  # yellow line across
    cv2.line(frame, (0, 100), (1900, 120), (255, 255, 255), 8)  # net tape, above the floor
    lines = find_floor_lines(frame, floor_top=300)
    assert len(lines) >= 2
    assert all(min(line.start[1], line.end[1]) >= 300 for line in lines)
    slopes = sorted(round((line.end[1] - line.start[1]) / (line.end[0] - line.start[0]), 2) for line in lines[:2])
    assert slopes[0] < -0.5  # the sideline
    assert abs(slopes[1]) < 0.05  # the line across
