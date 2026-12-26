from dataclasses import replace

import numpy as np
import pytest

from vball_footage.card_answers import fill_in
from vball_footage.fill_names import names_to_fill
from vball_footage.people import Clip
from vball_footage.roster import NotThem, Player, Roster
from vball_footage.tracking import APPEARANCE_BINS
from vball_footage.whole_video import WholeVideo

PLAIN = np.eye(APPEARANCE_BINS)[-1]
SIZE = 12


def _clip(track: int, person: int, start: int, count: int = 100, towards: int | None = None, how_far: float = 0.0) -> Clip:
    """A clip of one person, slightly different each time, or part of the way towards another."""
    look = np.eye(SIZE)[person] + 0.05 * np.random.default_rng(track).normal(size=SIZE)
    if towards is not None:
        look = (1 - how_far) * look + how_far * np.eye(SIZE)[towards]
    times = frozenset(start + index * 0.25 for index in range(count))
    return Clip(track, look / np.linalg.norm(look), PLAIN, times, float(start), [0.0, 0.0, 1.0, 1.0])


def _game(rallies: int = 6, people: int = 3) -> list[Clip]:
    """Everyone on court together in every rally; a clip's track is 10 * rally + person."""
    return [_clip(10 * rally + person, person, 100 * rally) for rally in range(1, rallies + 1) for person in range(people)]


def test_one_named_clip_each_names_everyone() -> None:
    guesses = WholeVideo(_game()).solve({10: "Ann", 11: "Bo", 12: "Cy"})
    assert {track: guess.who for track, guess in guesses.items()} == {
        10 * rally + person: name for rally in range(2, 7) for person, name in enumerate(("Ann", "Bo", "Cy"))}


def test_a_clip_like_two_people_is_whoever_is_not_already_there() -> None:
    clips = [clip for clip in _game() if clip.track != 60]
    unclear = _clip(60, 0, 600, towards=1, how_far=0.55)  # a little more like Bo, who is on screen then
    assert WholeVideo([*clips, unclear]).solve({10: "Ann", 11: "Bo", 12: "Cy"})[60].who == "Ann"


def test_nobody_is_named_from_one_name() -> None:
    assert WholeVideo(_game()).solve({10: "Ann"}) == {}


def test_someone_never_named_stays_unnamed() -> None:
    filled = names_to_fill(_game(), {10: "Ann", 11: "Bo"}, aside=set())
    assert {track % 10 for track in filled} == {0, 1}


def test_someone_set_aside_is_never_named() -> None:
    clips = _game()
    aside = {clip.track for clip in clips if clip.track % 10 == 2 and clip.track < 40}
    filled = names_to_fill(clips, {10: "Ann", 11: "Bo"}, aside)
    assert {track % 10 for track in filled} == {0, 1}


def test_filled_names_count_as_guesses_and_respect_what_a_person_ruled_out() -> None:
    roster = Roster([Player("p1", "Ann", tracks=[1])], [], not_them=[NotThem(3, "p1")])
    filled = fill_in(roster, {2: "Ann", 3: "Ann"})
    assert (filled.players[0].tracks, filled.accepted) == ([1, 2], [2])


@pytest.mark.parametrize(("second_box", "named", "filled_tracks"), [
    ([100.0, 0.0, 150.0, 100.0], {}, set()),  # two people: neither keeps the name
    ([10.0, 0.0, 60.0, 100.0], {}, {60, 61}),  # one person boxed twice: the boxes overlap
    ([100.0, 0.0, 150.0, 100.0], {61: "Ann"}, set()),  # the person's own name stays, the computer's goes
])
def test_one_name_is_not_filled_on_two_people_at_one_moment(second_box: list[float], named: dict[int, str],
                                                            filled_tracks: set[int]) -> None:
    clips = [clip for clip in _game() if clip.track != 60]
    first, second = _clip(60, 0, 600, count=20), _clip(61, 0, 604, count=20)
    moment = min(second.times)
    clips += [replace(first, places={moment: [0.0, 0.0, 50.0, 100.0]}), replace(second, places={moment: second_box})]

    filled = names_to_fill(clips, {10: "Ann", 11: "Bo", 12: "Cy"} | named, aside=set())

    assert {track for track in filled if track in (60, 61)} == filled_tracks
