from vball_footage.dead_time import Span
from vball_footage.rally_report import GroundTruth, compare

WINDOW = (0.0, 100.0)
TRUTH = GroundTruth(rallies=[Span(10, 20), Span(40, 50)], rejected=[Span(70, 75)])


def test_perfect_prediction() -> None:
    report = compare([Span(10, 20), Span(40, 50)], TRUTH, WINDOW)
    assert (report.found, report.good_starts, report.cut_short, report.false_clips) == (2, 2, 0, 0)
    assert report.extra_seconds == 0
    assert report.missed_seconds == 0


def test_late_start_and_short_end_are_flagged() -> None:
    report = compare([Span(13, 16), Span(40, 50)], TRUTH, WINDOW)
    assert report.good_starts == 1
    assert report.cut_short == 1


def test_long_end_is_not_cut_short() -> None:
    report = compare([Span(10, 26), Span(40, 50)], TRUTH, WINDOW)
    assert report.cut_short == 0
    assert report.extra_seconds == 6


def test_merged_split_false_and_rejected_clips() -> None:
    report = compare([Span(10, 50), Span(55, 58), Span(71, 74)], TRUTH, WINDOW)
    assert report.merged == 1
    assert report.false_clips == 2
    assert report.rejected_kept == 1
    split = compare([Span(10, 14), Span(15, 20), Span(40, 50)], TRUTH, WINDOW)
    assert split.split == 1
