import numpy as np

from vball_footage.people import (
    Card,
    Clip,
    _most_overlaps,
    card_json,
    cards_left,
    people_cards,
)
from vball_footage.person_change import most_overlap
from vball_footage.tracking import APPEARANCE_BINS, Detection

PLAIN, PINK = np.eye(APPEARANCE_BINS)[-1], np.eye(APPEARANCE_BINS)[11]


def _clip(track: int, look: tuple[float, float, float], start: int, count: int = 100, shirt: np.ndarray = PLAIN) -> Clip:
    vector = np.array(look) / np.linalg.norm(look)
    return Clip(track, vector, shirt, frozenset(start + index * 0.25 for index in range(count)), float(start), [0.0, 0.0, 1.0, 1.0])


def _tracks_on_cards(clips: list[Clip]) -> list[set[int]]:
    return [{clip.track for clip in card.clips} for card in people_cards(clips)]


def test_clips_of_one_person_share_a_card_and_short_ones_join_it() -> None:
    clips = [_clip(1, (1, 0, 0), 0), _clip(2, (1, 0.1, 0), 100), _clip(3, (0, 1, 0), 0, count=120),
             _clip(4, (0.9, 0.2, 0), 200, count=3), _clip(5, (0, 0, 1), 300, count=3)]
    assert _tracks_on_cards(clips) == [{1, 2, 4}, {3}]  # 5 looks like nobody, so it is left out


def test_two_lookalikes_seen_together_get_their_own_cards() -> None:
    clips = [_clip(1, (1, 0, 0), 0), _clip(2, (1, 0.01, 0), 0), _clip(3, (1, 0, 0), 100, count=140)]
    cards = _tracks_on_cards(clips)
    assert len(cards) == 2
    assert not any({1, 2} <= card for card in cards)


def test_a_clip_nearly_as_alike_to_two_cards_is_left_unnamed() -> None:
    clips = [_clip(1, (1, 0, 0), 0), _clip(2, (0, 1, 0), 0), _clip(3, (1, 1, 0), 100, count=3)]
    assert _tracks_on_cards(clips) == [{1}, {2}]


def test_a_second_person_on_a_card_is_pictured_with_their_clips() -> None:
    clips = [_clip(track, (1, 0.01 * track, 0), 100 * track) for track in range(1, 9)]
    clips += [_clip(20, (1, 0, 0.7), 2000), _clip(21, (1, 0, 0.72), 3000)]
    pictures = card_json(Card(clips, 50.0, None))["pictures"]
    odd = [picture for picture in pictures if picture["track"] in {20, 21}]
    assert sorted(track for picture in odd for track in picture["clips"]) == [20, 21]


def test_a_bright_team_shirt_keeps_alike_people_apart() -> None:
    def cards_with(shirt: np.ndarray) -> list[set[int]]:
        return _tracks_on_cards([_clip(1, (1, 0, 0), 0), _clip(2, (1, 0.1, 0), 100, shirt=shirt), _clip(3, (0, 0, 1), 200)])

    assert {1, 2} in cards_with(PLAIN)
    assert {1, 2} not in cards_with(PINK)


def test_a_card_mostly_of_someone_named_offers_their_name_for_the_rest() -> None:
    clips = [_clip(1, (1, 0, 0), 0), _clip(2, (1, 0.1, 0), 100), _clip(3, (0, 0, 1), 200)]
    left = {tuple(clip.track for clip in card.clips): card.name for card in cards_left(clips, {1: "Ann"})}
    assert left == {(2,): "Ann", (3,): None}


def test_someone_seen_too_little_gets_a_card_once_the_others_are_named() -> None:
    clips = [_clip(1, (1, 0, 0), 0, count=600), _clip(2, (0, 1, 0), 0, count=600), _clip(3, (0, 0, 1), 0, count=40)]
    assert {clip.track for card in cards_left(clips, {}) for clip in card.clips} == {1, 2}
    left = cards_left(clips, {1: "Ann", 2: "Bo"})
    assert [[clip.track for clip in card.clips] for card in left] == [[3]]


def test_overlaps_worked_out_together_match_one_at_a_time() -> None:
    corners = np.random.default_rng(1).uniform(0, 300, (12, 2))
    found = [Detection((x, y, x + 120, y + 260), 1.0, PLAIN, None, None) for x, y in corners.tolist()]
    for boxes in (found, found[:1], []):
        assert _most_overlaps(boxes).tolist() == [most_overlap(box, boxes) for box in boxes]
