import pytest

from vball_footage.card_order import split_by_team
from vball_footage.court import CourtMap
from vball_footage.people import Card, Clip

COURT = CourtMap(corners=((0.0, 0.0), (90.0, 0.0), (90.0, 180.0), (0.0, 180.0)), net=((0.0, 90.0), (90.0, 90.0)))
ONE_END, OTHER_END = [40.0, 10.0, 50.0, 30.0], [40.0, 130.0, 50.0, 150.0]


def _clip(track: int, start: float, box: list[float]) -> Clip:
    times = frozenset({start, start + 0.25})
    return Clip(track, None, None, times, start, box, {time: box for time in times})


def _card(track: int, start: float, box: list[float]) -> Card:
    return Card([_clip(track, start, box)], 0.5, None)


def _order(cards: list[Card], named: list[Clip]) -> list[int]:
    front, back = split_by_team(cards, named, [COURT])
    return [card.clips[0].track for card in front + back]


@pytest.mark.parametrize(("named", "expected"), [
    ([], [1, 2, 3]),
    ([_clip(9, 0.0, ONE_END)], [2, 1, 3]),
    ([_clip(9, 0.0, OTHER_END)], [1, 3, 2]),
])
def test_cards_across_the_net_from_the_named_players_go_last(named: list[Clip], expected: list[int]) -> None:
    cards = [_card(1, 0.0, OTHER_END), _card(2, 0.0, ONE_END), _card(3, 0.0, OTHER_END)]

    assert _order(cards, named) == expected


def test_ends_are_compared_only_around_the_same_time() -> None:
    swapped = [_clip(9, 0.0, ONE_END), _clip(8, 1000.0, OTHER_END)]
    cards = [_card(1, 1000.0, ONE_END), _card(2, 1000.0, OTHER_END), _card(3, 500.0, ONE_END)]

    assert _order(cards, swapped) == [2, 3, 1]
