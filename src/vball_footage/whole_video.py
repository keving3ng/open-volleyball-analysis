"""Name everyone in a video from a few names, by solving the whole video at once.

Three things make a few names go far. Nobody is given two clips on screen at the same moment, so a clip that could be
two people is settled by whoever else is there. The surest names are settled first. And each person's look is then
learned again from their surest clips across the whole video, in the directions that tell these people apart, and
everything is named again. On a tournament video with a team in alike black shirts, that named 89% of clips right from
two named clips each, against 72% when each clip was compared on its own; on a home gym video it was right on 99.8%
from one each.

People nobody has named yet are given as groups of their own (see `unknown_as`), so their clips aren't called a
teammate's.
"""

import heapq
from dataclasses import dataclass

import numpy as np

from vball_footage.people import Clip, by_team, clips_together

DIRECTIONS = 80  # main directions looks differ in: more adds noise when only a few clips are named
ROUNDS = 6
SUREST_SHARE = 0.6  # of each person's clips, used to learn their look again
SPREAD_SMOOTHING = 0.5  # how much a direction's spread within people is pulled towards the average spread
MIN_LEARN_SAMPLES = 6
MAX_CLIP_WEIGHT = 40
CHECKED_WEIGHT = 5  # a name a person checked counts this many times over
LONG_CLIP_SAMPLES = 16  # clips this long are settled on likeness alone; shorter ones wait a little
MAX_MARGIN = 3.0
TAKEN = -9.0
SURE_MARGIN = 0.2  # names at least this much more likely than the next were 98% right on the tournament video
UNKNOWN = "?"  # people nobody has named yet
TINY = 1e-9


@dataclass(frozen=True)
class Guess:
    who: str
    margin: float  # how much more alike than the next person


@dataclass(frozen=True)
class _Team:
    clips: list[Clip]
    looks: np.ndarray
    samples: np.ndarray
    together: list[np.ndarray]  # per clip, the clips on screen at the same moments


def unknown_as(number: int) -> str:
    """The label for one group of clips showing someone nobody has named."""
    return f"{UNKNOWN}{number}"


def _unit(rows: np.ndarray) -> np.ndarray:
    return rows / np.maximum(np.linalg.norm(rows, axis=-1, keepdims=True), TINY)


def _team(clips: list[Clip]) -> _Team:
    samples = np.array([len(clip.times) for clip in clips], dtype=float)
    looks = np.stack([clip.look for clip in clips]).astype(float)
    centred = looks - np.average(looks, axis=0, weights=samples)
    _, _, directions = np.linalg.svd(centred * np.sqrt(samples)[:, None], full_matrices=False)
    together = [np.array(sorted(others), dtype=int) for others in clips_together(clips)]
    return _Team(clips, _unit(centred @ directions[:DIRECTIONS].T), samples, together)


def _margins(alike: np.ndarray, who: np.ndarray) -> np.ndarray:
    """How much more alike each clip is to the person it was given than to the next; 0 for a clip given nobody."""
    given = np.flatnonzero(who >= 0)
    others = alike[given].copy()
    others[np.arange(len(given)), who[given]] = -np.inf
    margins = np.zeros(len(who))
    margins[given] = alike[given, who[given]] - others.max(axis=1)
    return margins


def _settle(alike: np.ndarray, team: _Team, checked: dict[int, int]) -> tuple[np.ndarray, np.ndarray]:
    """Who each clip is (-1 for nobody free) and by what margin: the surest first, nobody in two places at once."""
    count = len(alike)
    open_to = alike.copy()
    who = np.full(count, -1)
    for index, person in checked.items():
        who[index] = person
        open_to[team.together[index], person] = TAKEN
    patience = np.sqrt(np.minimum(1.0, team.samples / LONG_CLIP_SAMPLES))

    def urgency(index: int) -> float:
        best = np.sort(open_to[index])
        return min(float(best[-1] - best[-2]), MAX_MARGIN) * float(patience[index])

    waiting = {index: urgency(index) for index in range(count) if index not in checked}
    queue = [(-value, index) for index, value in waiting.items()]
    heapq.heapify(queue)
    while queue:
        value, index = heapq.heappop(queue)
        if waiting.get(index) != -value:
            continue  # settled already, or waiting under a newer value
        del waiting[index]
        person = int(open_to[index].argmax())
        if open_to[index, person] == TAKEN:
            continue
        who[index] = person
        for other in team.together[index]:
            if other in waiting and open_to[other, person] != TAKEN:
                open_to[other, person] = TAKEN
                waiting[other] = urgency(other)
                heapq.heappush(queue, (-waiting[other], other))
    margins = _margins(alike, who)
    margins[list(checked)] = MAX_MARGIN
    return who, margins


def _surest(who: np.ndarray, margins: np.ndarray, team: _Team, checked: dict[int, int], people: int) -> np.ndarray:
    """The clips each person's look is learned from."""
    chosen = list(checked)
    for person in range(people):
        theirs = [index for index in np.flatnonzero((who == person) & (team.samples >= MIN_LEARN_SAMPLES)) if index not in checked]
        theirs.sort(key=lambda index: -margins[index])
        chosen += theirs[:max(1, int(SUREST_SHARE * len(theirs)))]
    return np.array(chosen, dtype=int)


def _apart_directions(looks: np.ndarray, who: np.ndarray, weights: np.ndarray) -> np.ndarray:
    """A change of view that shrinks the ways one person's clips differ, so what is left tells people apart."""
    size = looks.shape[1]
    spread = np.zeros((size, size))
    for person in np.unique(who):
        theirs, weight = looks[who == person], weights[who == person]
        off = theirs - np.average(theirs, axis=0, weights=weight)
        spread += (off * weight[:, None]).T @ off
    spread /= weights.sum()
    smooth = (1 - SPREAD_SMOOTHING) * spread + SPREAD_SMOOTHING * np.trace(spread) / size * np.eye(size)
    values, vectors = np.linalg.eigh(smooth + TINY * np.eye(size))
    return (vectors / np.sqrt(values)) @ vectors.T


def _likeness(looks: np.ndarray, chosen: np.ndarray, who: np.ndarray, weights: np.ndarray, people: int) -> np.ndarray:
    average = np.stack([np.average(looks[chosen[who == person]], axis=0, weights=weights[who == person]) for person in range(people)])
    return looks @ _unit(average).T


def _solve_team(team: _Team, checked_names: dict[int, str]) -> dict[int, Guess]:
    names = sorted(set(checked_names.values()))
    if len(names) < 2 or all(name.startswith(UNKNOWN) for name in names):
        return {}  # nobody to tell apart, or nobody named
    checked = {index: names.index(checked_names[clip.track]) for index, clip in enumerate(team.clips) if clip.track in checked_names}
    chosen = np.array(list(checked), dtype=int)
    learned = np.array([checked[index] for index in chosen])
    alike = _likeness(team.looks, chosen, learned, np.ones(len(chosen)), len(names))
    who, margins = _settle(alike, team, checked)
    for _ in range(ROUNDS):
        chosen = _surest(who, margins, team, checked, len(names))
        learned = who[chosen]
        sureness = np.array([CHECKED_WEIGHT if index in checked else 1 for index in chosen])
        weights = np.minimum(team.samples[chosen], MAX_CLIP_WEIGHT) * sureness
        middle = np.average(team.looks[chosen], axis=0, weights=weights)
        looks = _unit((team.looks - middle) @ _apart_directions(team.looks[chosen], learned, weights))
        who, margins = _settle(_likeness(looks, chosen, learned, weights, len(names)), team, checked)
    return {clip.track: Guess(names[who[index]], float(margins[index])) for index, clip in enumerate(team.clips)
            if index not in checked and who[index] >= 0}


class WholeVideo:
    """A video's clips made ready once, to be solved from one set of names after another. Each team in a bright shirt
    of its own is solved apart."""

    def __init__(self, clips: list[Clip]) -> None:
        self._teams = [_team(team) for team in by_team(clips)]

    def solve(self, checked_names: dict[int, str]) -> dict[int, Guess]:
        """Who every other clip shows, from the clips whose person is known."""
        guesses: dict[int, Guess] = {}
        for team in self._teams:
            tracks = {clip.track for clip in team.clips}
            guesses |= _solve_team(team, {track: name for track, name in checked_names.items() if track in tracks})
        return guesses


def sure_names(guesses: dict[int, Guess]) -> dict[int, str]:
    """The guesses sure enough to save: a real name, clearly more likely than anyone else."""
    return {track: guess.who for track, guess in guesses.items()
            if guess.margin >= SURE_MARGIN and not guess.who.startswith(UNKNOWN)}
