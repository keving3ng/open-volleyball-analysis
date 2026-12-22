from vball_footage.touch_report import score_touches


def test_serves_and_rally_touches_are_scored_apart_and_unfinished_rallies_left_out() -> None:
    touches = [{"t": 1.0, "player": "ann", "choices": ["bea", "ann"]}, {"t": 2.0, "player": "bea", "choices": ["bea"]},
               {"t": 3.0, "player": "other_team", "choices": ["ann"]}]
    proposed = [{"t": 1.1, "choices": []}, {"t": 2.6, "choices": []}]
    checked = {"checked": True, "touches": touches, "proposed": proposed}
    report = score_touches({"rallies": [checked, {**checked, "checked": False}]})
    assert (report.our_serves.first, report.our_serves.offered, report.our_serves.touches) == (0, 1, 1)
    assert (report.rally_touches.first, report.rally_touches.touches) == (1, 1)
    assert (report.found, report.labelled, report.proposed) == (1, 3, 2)
