from vball_footage.servers import PastRally, likely_servers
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
