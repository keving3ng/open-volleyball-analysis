import pytest

from vball_footage.touch_types import touch_types

US, THEM = False, True


@pytest.mark.parametrize(("sides", "gaps", "ended_by", "expected"), [
    ([US, THEM, THEM, THEM, US], [1] * 4, None, ["serve", "receive", "set", "attack", "dig"]),
    ([US, THEM, US, US], [1] * 3, None, ["serve", "receive", "pass", "set"]),  # an overpass isn't called an attack
    ([US, THEM, THEM, US, US, US, US], [1, 1, 0.3, 1, 1, 1], "attack",
     ["serve", "receive", "attack", "block", "dig", "set", "attack"]),
    ([US, THEM, THEM, US, THEM], [1, 1, 0.1, 1], None, ["serve", "receive", "attack", "block", "dig"]),
    ([US, THEM, THEM, US, US], [1, 1, 0.3, 1], None, ["serve", "receive", "attack", "dig", "set"]),  # too slow for a sure block
    ([US, THEM], [0.1], None, ["serve", "receive"]),  # a serve can't be blocked
    ([US, THEM, THEM, US], [1, 1, 1], "block", ["serve", "receive", "attack", "block"]),
    ([US, None, THEM, THEM], [1] * 3, None, ["serve", None, "pass", "set"]),
    ([], [], None, []),
])
def test_the_order_of_the_touches_says_what_each_one_was(sides: list[bool | None], gaps: list[float], ended_by: str | None,
                                                         expected: list[str | None]) -> None:
    times = [sum(gaps[:place]) for place in range(len(sides))]
    assert touch_types(times, sides, ended_by) == expected


def test_a_quick_reply_by_someone_who_stayed_down_is_a_dig() -> None:
    sides, times = [US, THEM, THEM, US, THEM], [0, 1, 2, 2.3, 3.3]
    assert touch_types(times, sides, None)[3] == "block"
    assert touch_types(times, sides, None, stayed_down={3})[3] == "dig"
