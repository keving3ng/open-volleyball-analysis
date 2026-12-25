"""Guessing a run's next game from a named one. Made-up looks: a person is a direction, and the side they stand on
changes how everyone looks more than who they are does."""

import numpy as np
import pytest

from vball_footage.people import Clip, cards_by_guess
from vball_footage.run_guesses import SeenFromSides, guess_from_game, measured_by_side
from vball_footage.tracking import APPEARANCE_BINS
from vball_footage.whole_video import Guess, sure_names

OURS, THEIRS = ["Ana", "Bo", "Cy", "Di"], ["Eli", "Flo", "Gus", "Hal"]
EVERYONE = [*OURS, *THEIRS]
NEAR, SIZE = len(EVERYONE), len(EVERYONE) + 2
SIDE_LOOK = 3.0
CLIPS_EACH = 6
SAMPLES = 40
NOBODY_NAMED: frozenset[tuple[int, str]] = frozenset()


def _game(near: list[str], seed: int, is_named: bool) -> tuple[tuple[Clip, ...], SeenFromSides, dict[int, str]]:
    """Everybody on court at once, clip after clip; also who each clip really is."""
    random = np.random.default_rng(seed)
    clips, vectors, sides, who = [], {}, {}, {}
    for part in range(CLIPS_EACH):
        for place, person in enumerate(EVERYONE):
            track = part * len(EVERYONE) + place + 1
            sides[track], who[track] = "near" if person in near else "far", person
            look = random.normal(0, 0.1, SIZE)
            look[place] += 1.0
            look[NEAR if person in near else NEAR + 1] += SIDE_LOOK
            vectors[track] = look
            times = frozenset(part * 100 + index * 0.25 for index in range(SAMPLES))
            clips.append(Clip(track, look / np.linalg.norm(look), np.eye(APPEARANCE_BINS)[-1], times, part * 100.0, [0.0, 0.0, 1.0, 1.0]))
    return tuple(clips), measured_by_side(clips, vectors, sides, who if is_named else {}), who


def _names(guesses: dict[int, Guess]) -> dict[int, str]:
    return {track: guess.who for track, guess in guesses.items()}


@pytest.mark.parametrize("near", [OURS, THEIRS, ["Ana", "Bo", "Eli", "Flo"]], ids=["same ends", "ends swapped", "teams mixed up"])
def test_everyone_is_known_again_whichever_side_they_stand_on(near: list[str]) -> None:
    _, named, _ = _game(OURS, 1, is_named=True)
    clips, game, who = _game(near, 2, is_named=False)
    guesses = guess_from_game(clips, NOBODY_NAMED, game, named)
    assert _names(guesses) == who
    cards = cards_by_guess(list(clips), sure_names(guesses))
    assert sorted((card.name or "", {who[clip.track] for clip in card.clips} == {card.name}) for card in cards) == [(name, True) for name in EVERYONE]


def test_names_given_in_this_game_count_for_more_than_the_other_game() -> None:
    _, named, _ = _game(OURS, 1, is_named=True)
    clips, game, who = _game(OURS, 2, is_named=False)
    renamed = {"Ana": "Bo", "Bo": "Ana"}  # the other game had these two the wrong way round
    right = {track: renamed.get(name, name) for track, name in who.items()}
    given = {track: name for track, name in right.items() if track <= 2}
    assert _names(guess_from_game(clips, frozenset(given.items()), game, named)) == {track: name for track, name in right.items() if track > 2}


def test_nothing_is_guessed_from_a_game_without_names() -> None:
    clips, game, _ = _game(OURS, 2, is_named=False)
    assert guess_from_game(clips, NOBODY_NAMED, game, _game(OURS, 1, is_named=False)[1]) == {}
