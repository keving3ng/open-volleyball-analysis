from vball_footage.player_stats import player_stats
from vball_footage.roster import Player, Roster
from vball_footage.touches import Touch


def test_time_and_rallies_come_from_named_stretches_inside_rallies() -> None:
    samples = [{"t": t, "box": [40, 55, 60, 75]} for t in (1.0, 1.25, 1.5, 9.0)]  # 9.0 is between rallies
    roster = Roster([Player("p1", "Sam", tracks=[1])], [])
    stats = player_stats([{"id": 1, "group": None, "samples": samples}], roster, [(0.0, 2.0), (5.0, 6.0)])
    assert [(entry["name"], entry["seconds"], entry["rallies"]) for entry in stats] == [("Sam", 1, 1)]


def test_a_player_missing_at_their_touches_or_seen_far_less_shows_up() -> None:
    def track(track_id: int, times: list[float]) -> dict[str, object]:
        return {"id": track_id, "group": None, "samples": [{"t": time, "box": [0, 0, 10, 20]} for time in times]}

    roster = Roster([Player("p1", "Sam", tracks=[1]), Player("p2", "Kim", tracks=[2]), Player("p3", "Pat", tracks=[3])], [])
    often = [step / 4 for step in range(20)]
    stats = player_stats([track(1, often), track(2, often), track(3, often[:4])], roster, [(0.0, 6.0)],
                         [Touch(0.5, "p3"), Touch(4.0, "p3")])
    assert [entry["name"] for entry in stats if entry["seen_little"]] == ["Pat"]
    assert (stats[-1]["touches_seen"], stats[-1]["touches"]) == (1, 2)
