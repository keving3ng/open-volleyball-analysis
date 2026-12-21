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
