import pytest

from vball_footage.court import CourtMap
from vball_footage.servers import PastRally, is_sure_server, likely_servers
from vball_footage.touches import OTHER_TEAM, Sightings

SERVE = 100.0


def _in_view(*times: float) -> list[tuple[float, list[float]]]:
    return [(time, [0.0, 0.0, 50.0, 100.0]) for time in times]


# Ann is in the picture at the serve; Bea walks in after a second, Cat after three.
COURT: Sightings = {"ann": _in_view(99.8, 100.1), "bea": _in_view(101.0), "cat": _in_view(103.0)}


def test_the_server_is_missing_at_the_serve_and_walks_in_first() -> None:
    assert likely_servers([], COURT, SERVE) == ["bea", "cat"]


def test_someone_who_served_lately_waits_for_the_others() -> None:
    assert likely_servers([PastRally("bea", None), PastRally(OTHER_TEAM, None)], COURT, SERVE) == ["cat", "bea"]


def test_a_winning_server_serves_again() -> None:
    past = [PastRally(OTHER_TEAM, "near"), PastRally("cat", "near")]
    assert likely_servers(past, COURT, SERVE)[0] == "cat"


def test_the_other_team_serves_after_winning() -> None:
    past = [PastRally(OTHER_TEAM, "near"), PastRally("cat", "far")]
    assert likely_servers(past, COURT, SERVE)[0] == OTHER_TEAM


def test_sides_swapped_between_games_are_learned_again() -> None:
    before_swap = [PastRally("cat", "near")] * 12
    after_swap = [PastRally("cat", "far")] * 10
    assert likely_servers(before_swap + after_swap, COURT, SERVE)[0] == "cat"


WE_ARE_NEAR = [PastRally(OTHER_TEAM, "near"), PastRally("cat", "near")]


@pytest.mark.parametrize(("last", "is_sure"), [
    (PastRally("cat", "far"), True),  # they won it, so they serve
    (PastRally("cat", "near"), True),  # she won her serve, and is out of the picture again
    (PastRally("ann", "near"), False),  # so should she, but she is in the picture
    (PastRally(OTHER_TEAM, "near"), False),  # we won it back, and either of two could be next
    (PastRally("cat", None), False),
])
def test_a_server_is_sure_only_when_the_rules_settle_it(last: PastRally, is_sure: bool) -> None:
    assert is_sure_server([*WE_ARE_NEAR, last], COURT, SERVE) == is_sure


def test_the_only_one_missing_after_winning_the_serve_back_is_sure() -> None:
    only_bea = {player: seen for player, seen in COURT.items() if player != "cat"}
    past = [*WE_ARE_NEAR, PastRally("cat", "far"), PastRally(OTHER_TEAM, "near")]
    assert is_sure_server(past, only_bea, SERVE)
    assert likely_servers(past, only_bea, SERVE)[0] == "bea"


# Seen from above: 100 pixels to the metre, with the near end line at the bottom.
FLOOR = CourtMap(((0, 1800), (900, 1800), (900, 0), (0, 0)), ((0, 900), (900, 900)))


def _standing(time: float, metres_inside: float) -> tuple[float, list[float]]:
    feet = 1800 - 100 * metres_inside
    return time, [400.0, feet - 180, 460.0, feet]


@pytest.mark.parametrize("seen_at", [SERVE - 1.0, SERVE + 0.3])
def test_someone_hidden_well_inside_the_court_is_not_the_server(seen_at: float) -> None:
    # Bug: a player hidden for a moment came back into view before the server did, and was guessed instead.
    players: Sightings = {"dee": [_standing(seen_at, 6.0)], "cat": [_standing(SERVE + 2, 1.0)]}
    assert likely_servers([], players, SERVE, FLOOR) == ["cat"]


def test_a_server_may_have_come_in_by_the_time_they_are_seen() -> None:
    players: Sightings = {"cat": [_standing(SERVE + 1.2, 3.0)], "dee": [_standing(SERVE + 3, 7.0)]}
    assert likely_servers([], players, SERVE, FLOOR) == ["cat", "dee"]


def test_everyone_well_inside_still_gives_a_guess() -> None:
    assert likely_servers([], {"dee": [_standing(SERVE + 0.3, 6.0)]}, SERVE, FLOOR) == ["dee"]
