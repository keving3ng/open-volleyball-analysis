"""Naming a team from how its people looked in other games. Made-up looks: a person is a direction, a gym adds its own."""

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from vball_footage.editor import _people_state
from vball_footage.known_looks import (
    TeamGuess,
    guess_on_team,
    known_looks,
    looks_in,
    read_team,
    team_from,
    write_team,
)
from vball_footage.person_change import BAND_BINS
from vball_footage.reid import FEATURE_DIM, write_track_embeddings
from vball_footage.roster import Player, Roster, write_roster
from vball_footage.tracking import APPEARANCE_BINS, Detection, save_frames

PEOPLE = {name: place for place, name in enumerate(["Ana", "Bo", "Cy", "stranger", "another stranger"])}
GYM = 20  # the first of the places only a gym's light and camera change


def _look(person: str, gym: int) -> np.ndarray:
    look = np.zeros(FEATURE_DIM, dtype=np.float32)
    look[PEOPLE[person]] = 1.0
    look[GYM + gym] = 2.0  # changes everyone's look more than who they are does
    return look / np.linalg.norm(look)


def _video(folder: Path, gym: int, people: dict[int, str], named: list[str]) -> Path:
    folder.mkdir()
    tracks = [{"id": track, "group": track, "samples": [{"t": float(t), "box": [0, 0, 10, 20], "score": 0.9} for t in range(5)]}
              for track in people]
    (folder / "tracks.json").write_text(json.dumps({"tracks": tracks}))
    write_track_embeddings({track: _look(person, gym) for track, person in people.items()}, folder / "tracks.json",
                           folder / "track_embeddings.npz")
    write_roster(Roster([Player(name, name, tracks=[track for track, person in people.items() if person == name]) for name in named], []),
                 folder / "roster.json")
    return folder


@pytest.fixture
def earlier(tmp_path: Path) -> Path:
    return _video(tmp_path / "earlier", 0, {1: "Ana", 2: "Bo", 3: "Cy", 4: "stranger"}, ["Ana", "Bo", "Cy"])


@pytest.fixture
def new(tmp_path: Path) -> Path:
    return _video(tmp_path / "new", 1, {11: "Ana", 12: "Bo", 13: "another stranger", 14: "Cy"}, [])


@pytest.mark.parametrize(("track", "who"), [(11, "Ana"), (12, "Bo"), (14, "Cy"), (13, None)])
def test_teammates_are_known_in_another_gym_and_strangers_are_not(earlier: Path, new: Path, track: int, who: str | None) -> None:
    video = looks_in(new)
    assert video is not None
    assert guess_on_team([track], video, known_looks([earlier])) == TeamGuess(who)


def test_nothing_is_said_without_looks_to_compare(earlier: Path, new: Path) -> None:
    video = looks_in(new)
    assert video is not None
    assert guess_on_team([99], video, known_looks([earlier])) is None  # a clip too short to have a look saved
    assert guess_on_team([11], video, {}) is None


def test_a_new_name_is_seen_at_once(earlier: Path) -> None:
    assert set(known_looks([earlier])) == {"Ana", "Bo", "Cy"}
    write_roster(Roster([Player("a", "Ana", tracks=[1]), Player("b", "B", tracks=[2])], []), earlier / "roster.json")
    assert set(known_looks([earlier])) == {"Ana"}  # B is only a letter given to someone nobody has named


def test_a_video_without_players_found_teaches_nothing(tmp_path: Path) -> None:
    assert known_looks([tmp_path]) == {}


def test_the_team_is_remembered(tmp_path: Path) -> None:
    assert read_team(tmp_path) is None
    write_team(tmp_path, ["Ana", "Bo"])
    assert read_team(tmp_path) == ["Ana", "Bo"]


@pytest.mark.parametrize(("payload", "team"), [
    ({"team": [" Ana ", "Bo", "Ana"]}, ["Ana", "Bo"]),
    ({"team": []}, []),
    ({"team": "Ana"}, None),
    ({"team": [""]}, None),
    ({"team": [1]}, None),
    ({"team": ["x" * 61]}, None),
    (["Ana"], None),
])
def test_a_team_in_a_request(payload: object, team: list[str] | None) -> None:
    assert team_from(payload) == team


def test_the_cards_say_who_on_the_team_they_look_like(tmp_path: Path, earlier: Path) -> None:
    people = {11: "Ana", 12: "Bo", 13: "another stranger"}
    new = _video(tmp_path / "new", 1, people, [])
    times = [index * 0.25 for index in range(80)]
    boxes = {track: (track * 100.0, 0.0, track * 100.0 + 50, 150.0) for track in people}
    tracks = json.loads((new / "tracks.json").read_text())
    for track in tracks["tracks"]:
        track["samples"] = [{"t": time, "box": list(boxes[track["id"]]), "score": 0.9} for time in times]
    (new / "tracks.json").write_text(json.dumps(tracks))
    write_track_embeddings({track: _look(person, 1) for track, person in people.items()}, new / "tracks.json", new / "track_embeddings.npz")
    black = np.eye(APPEARANCE_BINS)[-3]
    save_frames([(time, [Detection(boxes[track], 0.9, black, _look(person, 1), np.eye(BAND_BINS, dtype=np.float32)[track])
                         for track, person in people.items()]) for time in times], new / "person_detections.npz")
    write_team(new, ["Ana", "Bo", "Zoe"])

    state = _people_state(SimpleNamespace(spans_json=new / "spans.json"), [earlier / "roster.json", new / "roster.json"])

    said = {card["pictures"][0]["track"]: (card["name"], card.get("is_stranger", False)) for card in state["cards"]}
    assert said == {11: ("Ana", False), 12: ("Bo", False), 13: (None, True)}
    assert state["newcomers"] == ["Zoe"]
