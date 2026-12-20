import numpy as np

from vball_footage.court import CourtMap
from vball_footage.player_suggest import Suggester, on_court_tracks
from vball_footage.roster import NotThem, Player, Removal, Roster


def _track(track_id: int, start: float, end: float) -> dict:
    return {"id": track_id, "group": None, "samples": [{"t": start, "box": [0, 0, 1, 1]}, {"t": end, "box": [0, 0, 1, 1]}]}


def _unit(*values: float) -> np.ndarray:
    vector = np.array(values, dtype=np.float32)
    return vector / np.linalg.norm(vector)


# Real appearance vectors of different people still score about 0.8 to 0.9 alike, so the toy ones do too.
RED, BLUE, REDDISH, UNLIKE = _unit(1, 0), _unit(0.7, 0.7), _unit(0.9, 0.2), _unit(0, 1)


def test_choices_rank_the_most_alike_player_first() -> None:
    tracks = [_track(1, 0, 5), _track(2, 0, 5), _track(3, 10, 15)]
    roster = Roster([Player("p1", "Sam", tracks=[1]), Player("p2", "Ali", tracks=[2])], [])
    suggester = Suggester(tracks, roster, {1: RED, 2: BLUE, 3: REDDISH})
    assert [choice.name for choice in suggester.choices(3)] == ["Sam", "Ali"]


def test_with_few_names_one_odd_stretch_does_not_pull_the_guess() -> None:
    # Sam has one stretch that looks like Ali's (a mislabel, or someone behind him); the new person is Ali-like.
    # Against Sam's best stretch alone Sam would win; against his average look Ali does.
    tracks = [_track(1, 0, 5), _track(2, 6, 9), _track(3, 10, 15), _track(4, 0, 5), _track(5, 20, 25)]
    roster = Roster([Player("p1", "Sam", tracks=[1, 2, 3]), Player("p2", "Ali", tracks=[4])], [])
    suggester = Suggester(tracks, roster, {1: RED, 2: RED, 3: _unit(0.6, 0.8), 4: BLUE, 5: _unit(0.62, 0.78)})
    assert suggester.ranked(5)[0].name == "Ali"


def test_a_player_already_on_court_at_that_time_is_not_scored() -> None:
    tracks = [_track(1, 0, 5), _track(2, 0, 5), _track(3, 10, 15), _track(4, 10, 15)]
    roster = Roster([Player("p1", "Sam", tracks=[1, 4]), Player("p2", "Ali", tracks=[2])], [])
    suggester = Suggester(tracks, roster, {1: RED, 2: BLUE, 3: REDDISH, 4: RED})
    assert [choice.name for choice in suggester.ranked(3)] == ["Ali"]


def test_assign_never_gives_one_player_two_people_at_once() -> None:
    tracks = [_track(1, 0, 5), _track(2, 0, 5), _track(3, 10, 15), _track(4, 10, 15)]
    roster = Roster([Player("p1", "Sam", tracks=[1]), Player("p2", "Ali", tracks=[2])], [])
    suggester = Suggester(tracks, roster, {1: RED, 2: BLUE, 3: REDDISH, 4: RED})
    assert suggester.assign(9, 16) == {4: "p1", 3: "p2"}


def test_a_track_without_a_vector_gets_only_unscored_choices() -> None:
    tracks = [_track(1, 0, 5), _track(3, 10, 15)]
    roster = Roster([Player("p1", "Sam", tracks=[1])], [])
    suggester = Suggester(tracks, roster, {1: RED})
    assert suggester.ranked(3) == []
    assert [(choice.name, choice.score) for choice in suggester.choices(3)] == [("Sam", None)]


def test_only_people_standing_on_the_court_count_as_players() -> None:
    court = CourtMap(corners=((0.0, 100.0), (100.0, 100.0), (100.0, 0.0), (0.0, 0.0)), net=((0.0, 50.0), (100.0, 50.0)))
    player = {"id": 1, "samples": [{"t": 0, "box": [40, 20, 60, 50]}]}
    watcher = {"id": 2, "samples": [{"t": 0, "box": [180, 20, 200, 50]}]}
    assert on_court_tracks([player, watcher], [court]) == {1}


def test_someone_mostly_beside_the_sideline_is_not_a_player() -> None:
    # The court is x 0..100 (across), y 0..100 (along). A scorekeeper sits just past the sideline; a server
    # stands well behind the end line; a player chases a ball off court for one moment.
    court = CourtMap(corners=((0.0, 100.0), (100.0, 100.0), (100.0, 0.0), (0.0, 0.0)), net=((0.0, 50.0), (100.0, 50.0)))

    def stretch(track_id: int, feet: list[tuple[float, float]]) -> dict:
        return {"id": track_id, "samples": [{"t": float(t), "box": [x - 5, y - 30, x + 5, y]} for t, (x, y) in enumerate(feet)]}

    scorekeeper = stretch(1, [(-10, 40)] * 4)
    server = stretch(2, [(50, 115), (50, 115), (50, 90), (50, 80)])
    chaser = stretch(3, [(30, 40), (30, 40), (30, 40), (-30, 40)])
    assert on_court_tracks([scorekeeper, server, chaser], [court]) == {2, 3}


def test_people_skipped_on_purpose_are_not_guessed() -> None:
    tracks = [_track(1, 0, 5), _track(3, 10, 15)]
    roster = Roster([Player("p1", "Sam", tracks=[1])], [], skipped=[3])
    assert Suggester(tracks, roster, {1: RED, 3: REDDISH}).assign(9, 16) == {}


def test_names_accepted_in_bulk_do_not_teach_the_guesses() -> None:
    tracks = [_track(1, 0, 5), _track(2, 0, 5), _track(3, 10, 15)]
    roster = Roster([Player("p1", "Sam", tracks=[1]), Player("p2", "Ali", tracks=[2])], [], accepted=[1])
    assert [choice.name for choice in Suggester(tracks, roster, {1: RED, 2: BLUE, 3: REDDISH}).ranked(3)] == ["Ali"]


def test_the_owner_of_a_part_taken_out_with_x_is_still_guessed_for_the_rest() -> None:
    # Regression: the part taken out of stretch 3 (now 900, named Sam) lies inside 3's time range, so Sam was
    # wrongly treated as on court at the same moment as 3 and never offered for it.
    tracks = [_track(1, 0, 5), {"id": 3, "group": None, "samples": [{"t": t, "box": [0, 0, 1, 1]} for t in (10, 12, 14)]}]
    roster = Roster([Player("p1", "Sam", tracks=[1, 900])], [], removed=[Removal(3, 11.0, 13.0, new_track=900)])
    suggester = Suggester(tracks, roster, {1: RED, 3: REDDISH, 900: RED})
    assert [choice.name for choice in suggester.choices(3)] == ["Sam"]


def test_guesses_are_filled_from_the_whole_roster() -> None:
    # Sam has a checked stretch to compare with; Kat has a name but no appearance; Lee is named on another box at
    # the same time as track 2, so comes last.
    tracks = [_track(1, 0, 5), _track(2, 10, 15), _track(3, 20, 25), _track(4, 10, 15)]
    roster = Roster([Player("p1", "Sam", tracks=[1]), Player("p2", "Kat", tracks=[3]), Player("p3", "Lee", tracks=[4])],
                    [], accepted=[])
    suggester = Suggester(tracks, roster, {1: RED, 2: REDDISH})
    names = [(choice.name, choice.score is None) for choice in suggester.choices(2)]
    assert names == [("Sam", False), ("Kat", True), ("Lee", True)]



def test_a_player_seen_briefly_twice_at_one_moment_is_still_offered() -> None:
    # Regression: the tracker followed Sam twice for one moment, at the end of one stretch and the start of
    # the next; ruling him out on any overlap in time hid the right name.
    sam_before = {"id": 1, "group": None, "samples": [{"t": t, "box": [0, 0, 1, 1]} for t in (0, 1, 2, 3)]}
    sam_after = {"id": 2, "group": None, "samples": [{"t": t, "box": [0, 0, 1, 1]} for t in (3, 4, 5, 6)]}
    tracks = [sam_before, sam_after, _track(3, 0, 1)]
    roster = Roster([Player("p1", "Sam", tracks=[1]), Player("p2", "Ali", tracks=[3])], [])
    suggester = Suggester(tracks, roster, {1: RED, 2: REDDISH, 3: BLUE})
    assert suggester.ranked(2)[0].name == "Sam"


def test_a_player_said_not_to_be_this_person_is_not_guessed_again() -> None:
    tracks = [_track(1, 0, 5), _track(2, 0, 5), _track(3, 10, 15)]
    roster = Roster([Player("p1", "Sam", tracks=[1]), Player("p2", "Ali", tracks=[2])], [],
                    not_them=[NotThem(3, "p1")])
    suggester = Suggester(tracks, roster, {1: RED, 2: BLUE, 3: REDDISH})
    assert [choice.name for choice in suggester.ranked(3)] == ["Ali"]
    assert [choice.name for choice in suggester.choices(3)] == ["Ali", "Sam"]
