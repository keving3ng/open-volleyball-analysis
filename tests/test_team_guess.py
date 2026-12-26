import json
from pathlib import Path

from vball_footage import team_guess
from vball_footage.ball import BallSample
from vball_footage.court import CourtMap
from vball_footage.roster import Roster
from vball_footage.touch_guesses import TouchGuesser

COURT = CourtMap(((200.0, 900.0), (1700.0, 900.0), (1300.0, 400.0), (600.0, 400.0)), ((500.0, 300.0), (1400.0, 300.0)))
SPAN = (10.0, 20.0)
BALL = [BallSample(11.0 + tenth / 10, 900.0, 250.0, True) for tenth in range(20)]
WEIGHTS = [2.0] + [0.0] * 13


def _model_file(folder: Path) -> Path:
    path = folder / team_guess.FILE_NAME
    path.write_text(json.dumps({"weights": WEIGHTS, "stays": [0.5, 0.5, 0.5], "far_share": 0.5, "serve_stays": 0.1,
                                "false_contact": 0.1}))
    return path


def test_a_guess_says_nothing_about_the_far_side_without_the_file(tmp_path: Path) -> None:
    model = team_guess.read_team_model(team_guess.path_near(tmp_path))
    assert model is None
    assert "far" not in TouchGuesser([SPAN], BALL, [], Roster([], []), [COURT], team_model=model).at(12.0)


def test_the_file_is_found_in_a_folder_above_and_gives_each_guess_a_chance(tmp_path: Path) -> None:
    review = tmp_path / "videos" / "one" / "review"
    review.mkdir(parents=True)
    written = _model_file(tmp_path)
    assert team_guess.path_near(review) == written
    model = team_guess.read_team_model(written)
    assert TouchGuesser([SPAN], BALL, [], Roster([], []), [COURT], team_model=model).at(12.0)["far"] > 0.8


def test_a_touch_with_no_court_still_has_a_chance(tmp_path: Path) -> None:
    model = team_guess.read_team_model(_model_file(tmp_path))
    assert TouchGuesser([SPAN], BALL, [], Roster([], []), None, team_model=model).at(12.0)["far"] > 0.8
