import numpy as np

from vball_footage.learned_view import learn_projection, project

DIMENSIONS = 8
PLAYERS = ("sam", "ali", "kat")


def _stretches(rng: np.random.Generator, player: int, count: int) -> list[np.ndarray]:
    # Players differ a little in one direction each; four other directions vary a lot (light, pose) and say
    # nothing about who it is. Unit length, as the network's vectors are.
    out = []
    for _ in range(count):
        vector = np.zeros(DIMENSIONS)
        vector[0] = 1.0
        vector[1 + player] += 0.2
        vector[1:4] += rng.normal(0, 0.02, 3)
        vector[4:] += rng.normal(0, 0.5, DIMENSIONS - 4)
        out.append(vector / np.linalg.norm(vector))
    return out


def _share_right(named: dict[str, list[np.ndarray]], queries: dict[str, list[np.ndarray]], view: object) -> float:
    def seen(vector: np.ndarray) -> np.ndarray:
        return vector if view is None else project(vector, view)

    right = total = 0
    for player, group in queries.items():
        for query in group:
            best = max(named, key=lambda other: max(float(seen(query) @ seen(vector)) for vector in named[other]))
            right += best == player
            total += 1
    return right / total


def test_learned_directions_tell_apart_players_the_raw_vectors_confuse() -> None:
    rng = np.random.default_rng(1)
    named = {name: _stretches(rng, index, 40) for index, name in enumerate(PLAYERS)}
    queries = {name: _stretches(rng, index, 30) for index, name in enumerate(PLAYERS)}
    view = learn_projection([vector for group in named.values() for vector in group],
                            [name for name, group in named.items() for _ in group])
    assert view is not None
    assert _share_right(named, queries, view) > _share_right(named, queries, None) + 0.15


def test_nothing_is_learned_from_too_few_names() -> None:
    vectors = [np.ones(4)] * 6
    assert learn_projection(vectors, ["sam", "sam", "sam", "ali", "ali", "ali"]) is None  # only two players
    assert learn_projection(vectors, ["sam", "ali", "kat", "sam", "ali", "kat"]) is None  # two names each
