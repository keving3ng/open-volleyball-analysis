from vball_footage.carry_names import carry_names
from vball_footage.roster import Player, Roster


def _track(track_id: int, left: float, times: range) -> dict:
    return {"id": track_id, "group": None,
            "samples": [{"t": t / 4, "box": [left, 0.0, left + 50, 100.0]} for t in times]}


def test_names_and_set_aside_people_move_to_the_new_tracks() -> None:
    old = [_track(1, 0, range(8)), _track(2, 200, range(8)), _track(3, 400, range(8))]
    roster = Roster([Player("p1", "Sam", tracks=[1]), Player("p2", "Alex", tracks=[2])], [], accepted=[2], other_team=[3])
    new = [_track(11, 405, range(8)), _track(12, 5, range(8)), _track(13, 205, range(8)), _track(14, 800, range(8))]
    carried = carry_names(old, roster, new)
    assert {player.name: player.tracks for player in carried.players} == {"Sam": [12], "Alex": [13]}
    assert carried.other_team == [11]
    assert carried.accepted == [13]


def test_a_new_track_over_two_people_stays_unnamed() -> None:
    old = [_track(1, 0, range(4)), _track(2, 0, range(4, 8))]
    roster = Roster([Player("p1", "Sam", tracks=[1]), Player("p2", "Alex", tracks=[2])], [])
    assert [player.tracks for player in carry_names(old, roster, [_track(9, 0, range(8))]).players] == [[], []]


def test_names_carry_when_the_new_run_samples_between_the_old_moments() -> None:
    """Names were lost over whole stretches when two runs sampled each quarter second 0.12 s apart."""
    old = [_track(1, 0, range(8))]
    later = {"id": 9, "group": None, "samples": [{"t": s["t"] + 0.12, "box": s["box"]} for s in old[0]["samples"]]}
    carried = carry_names(old, Roster([Player("p1", "Sam", tracks=[1])], []), [later])
    assert carried.players[0].tracks == [9]
