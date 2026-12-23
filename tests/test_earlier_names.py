import numpy as np

from vball_footage.earlier_names import People, names_from_earlier
from vball_footage.roster import Player, Roster

LOOKS = {"p1": 0, "p2": 1, "p3": 2, "other": 3}
SIZE = 8


def _look(person: str, seed: int) -> np.ndarray:
    vector = np.random.default_rng(seed).normal(0, 0.05, SIZE)
    vector[LOOKS[person]] += 1
    return vector


def _track(track_id: int, start: float) -> dict[str, object]:
    return {"id": track_id, "group": None, "samples": [{"t": start + step / 4, "box": [0, 0, 10, 20]} for step in range(8)]}


def _earlier_set() -> People:
    people = [person for person in LOOKS for _ in range(4)]
    tracks = [_track(index, 10.0 * index) for index in range(len(people))]
    named = {person: [index for index, other in enumerate(people) if other == person] for person in LOOKS}
    roster = Roster([Player("p1", "Sam", tracks=named["p1"]), Player("p2", "Kim", tracks=named["p2"]),
                     Player("p3", "Pat", tracks=named["p3"])], [], other_team=named["other"])
    return People(tracks, roster, {index: _look(person, index) for index, person in enumerate(people)})


def _found(tracks: list[dict], vectors: dict[int, np.ndarray]) -> People:
    return People(tracks, Roster([], []), vectors)


def _tracks_named(roster: Roster) -> dict[str, list[int]]:
    return {player.name: player.tracks for player in roster.players}


def test_people_from_the_earlier_set_are_named_as_guesses() -> None:
    vectors = {1: _look("p1", 101), 2: _look("p2", 102), 3: _look("other", 103)}
    roster = names_from_earlier(_found([_track(1, 0), _track(2, 0), _track(3, 0)], vectors), _earlier_set())
    assert _tracks_named(roster) == {"Sam": [1], "Kim": [2], "Pat": []}
    assert (sorted(roster.accepted), roster.other_team) == ([1, 2], [3])


def test_someone_between_two_players_is_left_for_a_person_to_name() -> None:
    earlier = _earlier_set()
    sam_and_kim = [track for player in earlier.roster.players[:2] for track in player.tracks]
    between = np.mean([earlier.vectors[track] for track in sam_and_kim], axis=0)
    roster = names_from_earlier(_found([_track(1, 0)], {1: between}), earlier)
    assert _tracks_named(roster) == {"Sam": [], "Kim": [], "Pat": []}


def test_a_player_is_never_named_in_two_places_at_once() -> None:
    vectors = {1: _look("p1", 106), 2: _look("p1", 107)}
    together = names_from_earlier(_found([_track(1, 0), _track(2, 0)], vectors), _earlier_set())
    apart = names_from_earlier(_found([_track(1, 0), _track(2, 30)], vectors), _earlier_set())
    assert (len(_tracks_named(together)["Sam"]), len(_tracks_named(apart)["Sam"])) == (1, 2)


def test_people_off_the_court_are_not_named() -> None:
    roster = names_from_earlier(_found([_track(1, 0)], {1: _look("p1", 108)}), _earlier_set(), on_court=[])
    assert _tracks_named(roster)["Sam"] == []


def test_names_from_an_earlier_set_are_not_ones_filled_in() -> None:
    # Bug: Undo of Fill in the rest took them all off too.
    roster = names_from_earlier(_found([_track(1, 0)], {1: _look("p1", 108)}), _earlier_set())
    assert _tracks_named(roster)["Sam"] == [1]
    assert roster.filled == []


def test_a_wrong_name_in_the_earlier_set_does_not_hide_a_player() -> None:
    # Bug: a few stretches of one player saved under another's name made the two look alike, so neither was named.
    earlier = _earlier_set()
    sam, kim = (next(player for player in earlier.roster.players if player.name == name) for name in ("Sam", "Kim"))
    wrong = {100: _look("p2", 200)}
    sam.tracks.extend(wrong)
    earlier.tracks.append(_track(100, 900.0))
    earlier.vectors.update(wrong)
    roster = names_from_earlier(_found([_track(1, 0)], {1: _look("p2", 109)}), earlier)
    assert _tracks_named(roster)[kim.name] == [1]
