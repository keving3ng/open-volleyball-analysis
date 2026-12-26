import json
from pathlib import Path

import pytest

from vball_footage.roster import Player, Roster, write_roster
from vball_footage.touch_report import match_proposals, report_for, score_touches
from vball_footage.touches import Touch, TouchLabels, write_touches
from vball_footage.two_teams import TeamSheet, write_sheet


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


@pytest.mark.parametrize(("touches", "proposed", "matches"), [
    ([1.0, 1.2], [1.15], {1: 0}),  # one proposal finds only the closer of two quick touches
    ([1.0, 1.3], [1.2, 1.55], {0: 0, 1: 1}),  # taking the closest pair first would leave the other touch unfound
    ([1.0, 1.2, 1.4], [1.15, 1.35, 1.6], {0: 0, 1: 1, 2: 2}),  # the same, along a whole chain
    ([1.0, 1.2], [1.1], {0: 0}),  # as close to both: the earlier touch
    ([1.1], [1.0, 1.2], {0: 0}),  # both as close: the earlier proposal
    ([1.3, 1.0], [1.55, 1.2], {1: 1, 0: 0}),  # given out of order
    ([1.0], [1.35], {}),
    ([], [1.0], {}),
    ([1.0], [], {}),
])
def test_touches_and_proposals_are_matched_in_time_order(
        touches: list[float], proposed: list[float], matches: dict[int, int]) -> None:
    assert match_proposals(touches, proposed) == matches


def test_a_named_opponent_is_scored_as_the_other_team(tmp_path: Path) -> None:
    # Bug: the report dropped who the opponents are, so it scored them as our own players.
    (tmp_path / "spans.json").write_text(json.dumps({"spans": [{"start": 0.0, "end": 9.0}]}))
    (tmp_path / "tracks.json").write_text(json.dumps({"tracks": []}))
    (tmp_path / "ball_track.csv").write_text("time,x,y,detected\n")
    write_roster(Roster([Player("ann", "Ann"), Player("lee", "Lee")], []), tmp_path / "roster.json")
    write_sheet(tmp_path, TeamSheet(["Ann"], ["Lee"]))
    write_touches(TouchLabels([Touch(2.0, "ann"), Touch(3.0, "lee")], [(0.0, 9.0)]), tmp_path / "touches.json")
    report = report_for(tmp_path)
    assert (report.their_touches.touches, report.rally_touches.touches) == (1, 0)
