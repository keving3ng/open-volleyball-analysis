import pytest

from vball_footage.kept_labels import follow_outcomes, moved_clips, unmatched_outcomes
from vball_footage.rally_outcomes import RallyOutcome

FIRST, SECOND = (10.0, 20.0), (30.0, 40.0)
RESULTS = [RallyOutcome(*FIRST, "near", "kill"), RallyOutcome(*SECOND, "far", "ace")]


@pytest.mark.parametrize(("after", "starts"), [
    ([(7.0, 20.0), SECOND], [7.0, 30.0]),  # a start moved further than labels are matched by
    ([(10.0, 14.0), (14.1, 20.0), SECOND], [10.0, 30.0]),  # split: the result stays with the first part
    ([(10.0, 40.0)], [10.0, 30.0]),  # merged: the other result is kept as it was
    ([SECOND], [10.0, 30.0]),  # removed
])
def test_results_follow_their_clips(after: list[tuple[float, float]], starts: list[float]) -> None:
    before = [FIRST, SECOND]
    followed = follow_outcomes(RESULTS, before, moved_clips(before, after))
    assert [result.start for result in followed] == starts


def test_only_results_no_clip_shows_are_held_back() -> None:
    assert unmatched_outcomes(RESULTS, [SECOND]) == [RESULTS[0]]
