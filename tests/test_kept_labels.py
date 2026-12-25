import pytest

from vball_footage.kept_labels import follow_clips, unmatched_outcomes
from vball_footage.rally_outcomes import RallyOutcome
from vball_footage.touches import Touch, TouchLabels, UnfinishedClip

FIRST, SECOND = (10.0, 20.0), (30.0, 40.0)
RESULTS = [RallyOutcome(*FIRST, "near", "kill"), RallyOutcome(*SECOND, "far", "ace")]


@pytest.mark.parametrize(("after", "starts"), [
    ([(7.0, 20.0), SECOND], [7.0, 30.0]),  # a start moved further than labels are matched by
    ([(10.0, 40.0)], [10.0, 30.0]),  # merged: the other result is kept as it was
    ([SECOND], [10.0, 30.0]),  # removed
])
def test_results_follow_their_clips(after: list[tuple[float, float]], starts: list[float]) -> None:
    before = [FIRST, SECOND]
    followed, _ = follow_clips(RESULTS, TouchLabels([], []), before, after)
    assert [result.start for result in followed] == starts


def test_only_results_no_clip_shows_are_held_back() -> None:
    assert unmatched_outcomes(RESULTS, [SECOND]) == [RESULTS[0]]


PARTS = [(10.0, 14.0), (14.001, 20.0)]


@pytest.mark.parametrize(("touches", "ended", "checked"), [
    pytest.param([11.0, 13.0, 16.0], PARTS[1], [*PARTS, SECOND], id="touches in both: it ended with the last"),
    pytest.param([11.0, 14.0], PARTS[0], [PARTS[0], SECOND], id="only the first was labelled: the second is still to do"),
    pytest.param([], PARTS[1], [PARTS[1], SECOND], id="no touches: how the video ended"),
])
def test_a_split_divides_the_labels_and_undoing_it_gives_them_back(
        touches: list[float], ended: tuple[float, float], checked: list[tuple[float, float]]) -> None:
    labels = TouchLabels([Touch(time, "p1") for time in touches], [FIRST, SECOND])
    split_results, split_labels = follow_clips(RESULTS, labels, [FIRST, SECOND], [*PARTS, SECOND])
    assert split_results == [RallyOutcome(*ended, "near", "kill"), RESULTS[1]]
    assert split_labels == TouchLabels(labels.touches, checked)
    assert follow_clips(split_results, split_labels, [*PARTS, SECOND], [FIRST, SECOND]) == (RESULTS, labels)


def test_a_split_divides_what_is_left_to_name() -> None:
    labels = TouchLabels([Touch(11.0, "p1")], [], [UnfinishedClip(*FIRST, [12.0, 16.0])])
    _, split = follow_clips([], labels, [FIRST], PARTS)
    assert split.unfinished == [UnfinishedClip(*PARTS[0], [12.0]), UnfinishedClip(*PARTS[1], [16.0])]
    assert follow_clips([], split, PARTS, [FIRST]) == ([], labels)
