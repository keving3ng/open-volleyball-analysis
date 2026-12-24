"""Learn, from the names given so far in a video, which parts of the appearance vectors tell its players apart.

The appearance network was trained on other people; in one gym many players look alike to it (dark shirts,
the same shorts). Linear discriminant analysis on the stretches already named finds the directions in which
those players differ most and least within themselves, and the guesses compare people in those directions.

On the home gym's first 538 hand names, holding out every other rally, the right player was the top guess
75% of the time without this and 84% with it (in the top three, 92% and 95%); holding out the later half of
those names, 70% and 80% (89% and 95%). It is learned again from the names each time, so it stores nothing and
improves as more are named.
"""

from collections import Counter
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
    counts = Counter(players)
    kept = [index for index, player in enumerate(players) if counts[player] >= MIN_NAMED_EACH]
    classes = sorted({players[index] for index in kept})
    if len(classes) < MIN_PLAYERS:
        return None
    matrix = np.stack([vectors[index] for index in kept]).astype(np.float64)
    labels = np.array([players[index] for index in kept])
    mean = matrix.mean(axis=0)
    within = np.zeros((matrix.shape[1], matrix.shape[1]))
    offsets = []  # each player's average from everyone's, weighted by how much they were seen
    for player in classes:
        own = matrix[labels == player]
        centre = own.mean(axis=0)
        within += (own - centre).T @ (own - centre)
        offsets.append(np.sqrt(len(own) / len(matrix)) * (centre - mean))
    within = within / len(matrix)
    even = np.trace(within) / len(within) * np.eye(len(within))
    within = (1 - SHRINKAGE) * within + SHRINKAGE * even
    # The players differ in fewer directions than there are players, so only those are searched, not every one a
    # vector has: the same answer in a fraction of the time.
    apart = np.stack(offsets, axis=1)
    lifted = np.linalg.solve(within, apart)
    values, mixes = np.linalg.eigh(apart.T @ lifted)
    directions = lifted @ mixes[:, np.argsort(-values)[: min(len(classes) - 1, MAX_DIRECTIONS)]]
    return LearnedView(mean, directions / np.linalg.norm(directions, axis=0))


def project(vector: np.ndarray, view: LearnedView) -> np.ndarray:
    """The vector in the learned directions, unit length so a dot product is a cosine."""
    seen = (vector - view.centre) @ view.directions
    return seen / (np.linalg.norm(seen) or 1.0)
