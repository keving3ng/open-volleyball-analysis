import json
from pathlib import Path

from vball_footage.player_pages import LibraryVideo, name_key, players_across


def _video(review: Path, names: dict[str, str], touches: list[tuple[float, str]]) -> None:
    review.mkdir(parents=True)
    (review / "spans.json").write_text(json.dumps({"spans": [{"start": 0.0, "end": 10.0}]}))
    players = [{"id": pid, "name": name, "tracks": [int(pid[1:])]} for pid, name in names.items()]
    (review / "roster.json").write_text(json.dumps({"players": players, "other_team": []}))
    samples = [{"t": 1.0, "box": [0, 0, 10, 20]}]
    tracks = [{"id": int(pid[1:]), "group": None, "samples": samples} for pid in names]
    (review / "tracks.json").write_text(json.dumps({"tracks": tracks}))
    (review / "touches.json").write_text(json.dumps({"touches": [{"t": t, "player": p} for t, p in touches],
                                                     "checked": []}))


def test_the_same_name_in_two_videos_is_one_person_with_both_games(tmp_path: Path) -> None:
    _video(tmp_path / "a", {"p1": "Sam Lee"}, [(1.0, "p1"), (2.0, "p1")])
    _video(tmp_path / "b", {"p1": "sam  lee", "p2": "Ada"}, [(1.0, "p2"), (3.0, "p1")])
    people = players_across([LibraryVideo("A", "Game A", tmp_path / "a"), LibraryVideo("B", "Game B", tmp_path / "b")])
    sam = next(person for person in people if person["key"] == name_key("Sam Lee"))
    assert [game["title"] for game in sam["games"]] == ["Game A", "Game B"]
    assert (sam["touches"], sam["serves"]) == (3, 1)  # served in game A only: Ada touched first in game B


def test_placeholder_names_are_not_people(tmp_path: Path) -> None:
    _video(tmp_path / "a", {"p1": "K"}, [])
    assert players_across([LibraryVideo("A", "Game A", tmp_path / "a")]) == []


def test_clips_are_those_touched_or_seen_in_and_say_which_touches_were_theirs(tmp_path: Path) -> None:
    review = tmp_path / "a"
    _video(review, {"p1": "Sam", "p2": "Ada"}, [(1.0, "p1"), (21.0, "p2"), (35.0, "p2")])
    spans = [{"start": 0.0, "end": 10.0}, {"start": 20.0, "end": 30.0}]
    (review / "spans.json").write_text(json.dumps({"spans": spans}))
    (review / "touches.json").write_text(json.dumps({
        "touches": [{"t": 1.0, "player": "p1"}, {"t": 21.0, "player": "p2"}, {"t": 35.0, "player": "p2"}],
        "checked": [{"start": 0.3, "end": 10.0}]}))
    people = players_across([LibraryVideo("A", "Game A", review)])
    games = {person["key"]: person["games"][0] for person in people}
    assert games["sam"]["clips"] == [{"number": 1, "start": 0.0, "end": 10.0, "touches": [1.0]}]
    # Seen in rally 1 without touching it; rally 2 has a touch but no sighting. The touch at 35 s is in no clip.
    assert games["ada"]["clips"] == [{"number": 1, "start": 0.0, "end": 10.0, "touches": []},
                                     {"number": 2, "start": 20.0, "end": 30.0, "touches": [21.0]}]
    assert games["ada"]["labelled_rallies"] == 1
