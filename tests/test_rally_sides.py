from vball_footage.court import CourtMap
from vball_footage.rally_sides import our_sides_seen

COURT = CourtMap(((400.0, 1000.0), (1500.0, 1000.0), (1200.0, 500.0), (700.0, 500.0)), ((600.0, 300.0), (1300.0, 300.0)))
NEAR, FAR = (900.0, 700.0, 960.0, 900.0), (900.0, 400.0, 960.0, 520.0)
SPANS = [(10.0, 20.0), (30.0, 40.0), (50.0, 60.0)]


def test_our_side_follows_both_teams_and_changes_with_them() -> None:
    sightings = {"ana": [(11.0, NEAR), (31.0, FAR)], "zed": [(11.0, FAR), (31.5, NEAR)]}
    assert our_sides_seen(SPANS, sightings, frozenset({"zed"}), [COURT]) == ["near", "far", None]


def test_no_court_says_nothing() -> None:
    assert our_sides_seen(SPANS, {"ana": [(11.0, NEAR)]}, frozenset(), None) == [None, None, None]
