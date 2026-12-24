import pytest

from vball_footage.match_stats import (
    BlockJump,
    Rally,
    played_rallies,
    player_numbers,
    rotations,
    team_numbers,
    touch_credits,
)
from vball_footage.rally_outcomes import RallyOutcome
from vball_footage.touches import OTHER_TEAM, Touch, TouchLabels

THEM = OTHER_TEAM
Played = tuple[list[str], str, str]  # who touched it in order, the side that won, and how

# The named team (sam, kim, pat) is on the near side throughout: whoever won the rally before serves.
MATCH: list[Played] = [
    (["sam", THEM, THEM, THEM], "near", "attack_error"),
    (["sam", THEM, "kim", "pat", "sam", THEM], "near", "kill"),  # they got a hand to sam's hit
    (["sam"], "far", "serve_error"),
    ([THEM, "kim"], "far", "ace"),
    ([THEM, "kim", "pat", "sam"], "far", "attack_error"),
    ([THEM], "near", "serve_error"),
    (["kim", THEM, THEM, THEM, "pat"], "near", "block"),
]


def _numbers(match: list[Played]) -> tuple[dict[str, dict[str, int]], dict[str, object] | None]:
    spans = [(10.0 * (index + 1), 10.0 * (index + 1) + 8) for index in range(len(match))]
    touches = [Touch(start + place, player)
               for (start, _), (players, _, _) in zip(spans, match, strict=True) for place, player in enumerate(players)]
    outcomes = [RallyOutcome(start, end, winner, how) for (start, end), (_, winner, how) in zip(spans, match, strict=True)]
    rallies = played_rallies(spans, TouchLabels(touches, spans), outcomes)
    return player_numbers(rallies), team_numbers(rallies)


@pytest.mark.parametrize(("player", "expected"), [
    ("sam", {"serves": 3, "serves_won": 2, "serve_errors": 1, "kills": 1, "attack_errors": 1}),
    ("kim", {"receives": 2, "serves": 1, "serves_won": 1, "attack_errors": 0}),
    ("pat", {"assists": 1, "blocks": 1, "serves": 0}),
])
def test_each_ending_goes_to_the_player_who_ended_it(player: str, expected: dict[str, int]) -> None:
    numbers, _ = _numbers(MATCH)
    assert {name: numbers[player][name] for name in expected} == expected


def test_a_point_ended_by_a_touch_nobody_labelled_is_not_the_servers() -> None:
    # Bug: a block with no touch of ours after the serve was counted as the server's block.
    numbers, _ = _numbers([*MATCH[:2], (["sam", THEM, THEM, THEM], "near", "block")])
    assert numbers["sam"]["blocks"] == 0


def test_the_team_numbers_leave_out_replayed_points() -> None:
    _, team = _numbers([*MATCH, (["kim", THEM], "none", "replayed")])
    assert team is not None
    assert team["score"] == [4, 3]
    assert (team["serving"], team["receiving"]) == ({"won": 3, "of": 4}, {"won": 1, "of": 3})
    assert (team["best_run"], team["longest"]) == (2, {"rally": 2, "touches": 6})


def test_there_are_no_team_numbers_before_anything_is_labelled() -> None:
    assert _numbers([]) == ({}, None)


@pytest.mark.parametrize(("played", "player", "expected"), [
    (MATCH[1], "sam", {"serves": 2, "attacks": 1, "kills": 1, "sets": 0}),
    (MATCH[1], "kim", {"digs": 0, "attacks": 0}),  # their receive came straight back over: nothing to dig
    ((["sam", THEM, THEM, THEM, "kim", "pat", "sam"], "near", "kill"), "kim", {"digs": 1}),
    (MATCH[1], "pat", {"sets": 1, "assists": 1}),
    (MATCH[3], "kim", {"receives": 1, "receive_errors": 1}),
    (MATCH[4], "kim", {"receives": 1, "receive_errors": 0}),
    (MATCH[6], "pat", {"blocks": 1, "block_touches": 1, "digs": 0}),
])
def test_each_touch_counts_as_what_it_was(played: Played, player: str, expected: dict[str, int]) -> None:
    numbers, _ = _numbers([MATCH[0], played])  # the first, where sam only serves, tells the sides apart
    assert {name: numbers[player][name] for name in expected} == expected


@pytest.mark.parametrize(("servers", "expected"), [
    (["sam", "sam", THEM, THEM, "kim", THEM], ["sam", "sam", "sam", "sam", "kim", "kim"]),
    ([THEM, "sam", THEM, "kim", THEM, "sam"], ["kim", "sam", "sam", "kim", "kim", "sam"]),  # kim stood there before sam, who served again
    ([THEM, "sam", THEM, "kim"], [None, "sam", "sam", "kim"]),  # the order hasn't come round yet
    ([THEM, None], [None, None]),
])
def test_a_rotation_lasts_until_the_next_of_us_serves(servers: list[str | None], expected: list[str | None]) -> None:
    rallies = [Rally(number, float(number), (float(number),), [server], True, "kill") for number, server in enumerate(servers, start=1)]
    found = rotations(rallies)
    assert [found.get(rally.number) for rally in rallies] == expected


def test_an_ace_counts_against_whoever_received_it_even_when_a_teammate_reached_it_last() -> None:
    # Bug: only the last touch was looked at, so the receiver wasn't aced.
    numbers, _ = _numbers([*MATCH[:3], ([THEM, "kim", "pat"], "far", "ace")])
    assert numbers["kim"]["receive_errors"] == 1
    assert numbers["pat"]["receive_errors"] == 0


@pytest.mark.parametrize(("watched", "went_up", "kind"), [
    ((3.0,), ["sam"], "block_touches"),
    ((3.0,), ["kim"], "digs"),
    ((3.0,), [None], "block_touches"),  # someone went up, and it may have been sam
    ((), [], "block_touches"),  # nobody looked
])
def test_a_quick_reply_is_a_dig_only_when_its_player_is_known_to_have_stayed_down(
        watched: tuple[float, ...], went_up: list[str | None], kind: str) -> None:
    jumps = tuple(BlockJump(3.0, 3.1, player) for player in went_up)
    rally = Rally(1, 0.0, (0.0, 1.0, 2.0, 3.0, 3.3, 4.5), ["kim", THEM, THEM, THEM, "sam", THEM], True, "attack_error",
                  block_jumps=jumps, watched_attacks=watched)
    assert kind in touch_credits(rally)[4]
