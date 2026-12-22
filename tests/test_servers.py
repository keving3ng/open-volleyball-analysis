import pytest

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
