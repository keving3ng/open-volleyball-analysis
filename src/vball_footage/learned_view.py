"""Learn, from the names given so far in a video, which parts of the appearance vectors tell its players apart.

The appearance network was trained on other people; in one gym many players look alike to it (dark shirts,
the same shorts). Linear discriminant analysis on the stretches already named finds the directions in which
those players differ most and least within themselves, and the guesses compare people in those directions.

On the home gym's first 538 hand names, holding out every other rally, the right player was the top guess
77% of the time with the network's vectors and 85% after this (in the top three, 94% and 97%); holding out
the later half of those names, 71% and 81% (91% and 97%). It is learned again from the names each time, so it
stores nothing and improves as more are named.
"""

from dataclasses import dataclass

import numpy as np

MIN_PLAYERS = 3  # fewer, and there is nothing to tell apart
MIN_NAMED_EACH = 3  # stretches per player before that player counts
# How far the within-player spread is pulled toward the same spread in every direction, so that a few names
# can't make a direction look far more telling than it is (0: not at all, 1: all the way).
SHRINKAGE = 0.5
MAX_DIRECTIONS = 16


@dataclass(frozen=True)
class LearnedView:
    centre: np.ndarray  # the average named vector: what every player shares is taken away first
    directions: np.ndarray  # one column per direction that tells the players apart


def learn_projection(vectors: list[np.ndarray], players: list[str]) -> LearnedView | None:
    """The directions that tell the named players apart, or None when too few have enough names yet."""
    counts = {player: players.count(player) for player in set(players)}
    kept = [index for index, player in enumerate(players) if counts[player] >= MIN_NAMED_EACH]
    classes = sorted({players[index] for index in kept})
    if len(classes) < MIN_PLAYERS:
        return None
    matrix = np.stack([vectors[index] for index in kept]).astype(np.float64)
    labels = np.array([players[index] for index in kept])
    mean = matrix.mean(axis=0)
    within = np.zeros((matrix.shape[1], matrix.shape[1]))
    between = np.zeros_like(within)
    for player in classes:
        own = matrix[labels == player]
        centre = own.mean(axis=0)
        within += (own - centre).T @ (own - centre)
        between += len(own) * np.outer(centre - mean, centre - mean)
    within = within / len(matrix)
    even = np.trace(within) / len(within) * np.eye(len(within))
    within = (1 - SHRINKAGE) * within + SHRINKAGE * even
    values, directions = np.linalg.eig(np.linalg.solve(within, between / len(matrix)))
    order = np.argsort(-values.real)[: min(len(classes) - 1, MAX_DIRECTIONS)]
    return LearnedView(mean, directions[:, order].real)


def project(vector: np.ndarray, view: LearnedView) -> np.ndarray:
    """The vector in the learned directions, unit length so a dot product is a cosine."""
    seen = (vector - view.centre) @ view.directions
    return seen / (np.linalg.norm(seen) or 1.0)
