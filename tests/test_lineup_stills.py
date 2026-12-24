from vball_footage.court import CourtMap
from vball_footage.dead_time import Span
from vball_footage.lineup_stills import lineup_stills

COURT = CourtMap(((400.0, 1000.0), (1500.0, 1000.0), (1200.0, 500.0), (700.0, 500.0)), ((600.0, 300.0), (1300.0, 300.0)))
NEAR_FEET, FAR_FEET = 900.0, 520.0


def _person(track: int, left: float, feet: float, *times: float) -> dict:
    return {"id": track, "samples": [{"t": time, "box": [left, feet - 200, left + 60, feet]} for time in times]}


def test_the_still_with_most_people_comes_first_and_says_who_is_on_which_side() -> None:
    tracks = [_person(1, 700, NEAR_FEET, 10.5, 100.5), _person(2, 900, FAR_FEET, 100.5)]
    first, second = lineup_stills(tracks, [Span(10, 20), Span(100, 110)], [COURT])
    assert (first.t, [(person.track, person.side) for person in first.people]) == (100.5, [(1, "near"), (2, "far")])
    assert second.t == 10.5


def test_only_the_start_of_a_rally_and_people_on_court_count() -> None:
    tracks = [_person(1, 700, NEAR_FEET, 5.0, 10.5, 18.0), _person(2, 10, NEAR_FEET, 10.5)]
    [still] = lineup_stills(tracks, [Span(10, 20)], [COURT])
    assert (still.t, [person.track for person in still.people]) == (10.5, [1])


def test_someone_hidden_behind_another_makes_a_worse_still() -> None:
    clear = [_person(1, 700, NEAR_FEET, 100.5), _person(2, 900, NEAR_FEET, 100.5)]
    overlapping = [_person(3, 700, NEAR_FEET, 10.5), _person(4, 720, NEAR_FEET, 10.5)]
    assert lineup_stills([*overlapping, *clear], [Span(10, 20), Span(100, 110)], [COURT])[0].t == 100.5
