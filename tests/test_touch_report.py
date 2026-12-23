from vball_footage.touch_report import match_proposals, score_touches


def test_serves_and_rally_touches_are_scored_apart_and_unfinished_rallies_left_out() -> None:
    touches = [{"t": 1.0, "player": "ann", "choices": ["bea", "ann"]}, {"t": 2.0, "player": "bea", "choices": ["bea"]},
               {"t": 3.0, "player": "other_team", "choices": ["ann"]}]
    proposed = [{"t": 1.1, "choices": []}, {"t": 2.6, "choices": []}]
    checked = {"checked": True, "touches": touches, "proposed": proposed}
    report = score_touches({"rallies": [checked, {**checked, "checked": False}]})
    assert (report.our_serves.first, report.our_serves.offered, report.our_serves.touches) == (0, 1, 1)
    assert (report.rally_touches.first, report.rally_touches.touches) == (0, 1)  # after our serve the page guesses the other team
    assert (report.found, report.labelled, report.proposed) == (1, 3, 2)


def test_with_no_help_a_touch_is_right_only_if_its_own_proposal_guesses_it() -> None:
    touches = [{"t": 1.0, "player": "ann", "choices": ["ann"]}, {"t": 2.0, "player": "bea", "choices": ["bea"]},
               {"t": 3.0, "player": "other_team", "choices": []}]
    proposed = [{"t": 1.1, "choices": ["bea", "ann"]}, {"t": 3.1, "choices": ["bea"]}]  # nothing near bea's touch
    report = score_touches({"rallies": [{"checked": True, "touches": touches, "proposed": proposed}]})
    assert (report.unaided.first, report.unaided.offered, report.unaided.touches) == (0, 1, 2)
    assert (report.their_touches.first, report.their_touches.touches) == (1, 1)
    assert (report.shown.first, report.shown.touches) == (1, 3)


def test_guesses_are_scored_as_the_page_shows_them() -> None:
    # Bug: the report left out whose turn it was, so it called most of the other team's touches wrong.
    touches = [{"t": 1.0, "player": "ann", "choices": ["ann"]}, {"t": 2.0, "player": "other_team", "choices": ["bea"]},
               {"t": 3.0, "player": "other_team", "choices": ["bea"]}]
    proposed = [{"t": touch["t"], "choices": touch["choices"]} for touch in touches]
    report = score_touches({"rallies": [{"checked": True, "touches": touches, "proposed": proposed}]})
    assert (report.their_touches.first, report.their_touches.touches) == (2, 2)
    assert (report.shown.first, report.shown.touches) == (3, 3)


def test_one_proposal_finds_only_the_closer_of_two_quick_touches() -> None:
    assert match_proposals([1.0, 1.2], [1.15]) == {1: 0}
