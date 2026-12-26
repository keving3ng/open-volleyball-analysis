"""Splitting a long recording into one library entry per game."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from vball_footage.cli import main
from vball_footage.games import Game, read_games
from vball_footage.library import find_videos
from vball_footage.review import read_trim

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
SECONDS = 6
THREE_GAMES = [{"start": 4, "end": 6, "title": "Third"}, {"start": 0, "end": "0:02", "title": "First"},
               {"start": 2, "end": 4, "title": "Second"}]


def _games_file(folder: Path, games: list[dict[str, object]]) -> Path:
    path = folder / "games.json"
    path.write_text(json.dumps({"games": games}))
    return path


def _video(folder: Path) -> Path:
    path = folder / "long.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc=size=320x180:rate=30:duration={SECONDS}",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def test_read_games_orders_them_and_reads_clock_times(tmp_path: Path) -> None:
    games = [{"start": "1:02:03.5", "end": "1:10:00", "title": " Late "}, {"start": "90:00", "end": 6000, "title": "Later"},
             {"start": 0, "end": "1:30", "title": "Early"}]
    assert read_games(_games_file(tmp_path, games)) == [
        Game(0.0, 90.0, "Early"), Game(3723.5, 4200.0, "Late"), Game(5400.0, 6000.0, "Later")]


@pytest.mark.parametrize(("games", "message"), [
    ([], "at least one game"),
    ([{"start": 0, "end": 5, "title": "A"}, {"start": 4, "end": 9, "title": "B"}], '"A" and "B" overlap'),
    ([{"start": 5, "end": 5, "title": "A"}], "ends before it starts"),
    ([{"start": "1:75", "end": 200, "title": "A"}], '"A" start must be'),
    ([{"start": -1, "end": 5, "title": "A"}], '"A" start must be'),
    ([{"start": 0, "title": "A"}], '"A" end must be'),
    ([{"start": 0, "end": 5, "title": " "}], "needs a title"),
])
def test_read_games_says_what_is_wrong(tmp_path: Path, games: list[dict[str, object]], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        read_games(_games_file(tmp_path, games))


@needs_ffmpeg
def test_each_game_is_listed_trimmed_and_shares_one_copy(tmp_path: Path) -> None:
    video, library = _video(tmp_path), tmp_path / "day"
    arguments = [str(video), "--games", str(_games_file(tmp_path, THREE_GAMES)), "--work-dir", str(library)]
    assert main(arguments) == 0
    entries = find_videos(library)
    assert [(entry.name, read_trim(entry.review_dir / "trim.json"), entry.clips) for entry in entries] == [
        ("First", (0.0, 2.0), 0), ("Second", (2.0, 4.0), 0), ("Third", (4.0, 6.0), 0)]
    assert len({(entry.review_dir / "scrub_proxy.mp4").stat().st_ino for entry in entries}) == 1
    assert {(entry.review_dir / "source.txt").read_text() for entry in entries} == {f"{video}\n"}
    assert sorted(path.name for path in library.iterdir()) == ["game-1", "game-2", "game-3"]


@needs_ffmpeg
@pytest.mark.parametrize(("games", "existing", "message"), [
    ([{"start": 0, "end": 2, "title": "A"}, {"start": 3, "end": 60, "title": "B"}], None, "ends after the video"),
    (THREE_GAMES, "game-2", "Already there"),
])
def test_nothing_is_written_when_a_game_cannot_be_made(tmp_path: Path, capsys: pytest.CaptureFixture[str],
                                                      games: list[dict[str, object]], existing: str | None,
                                                      message: str) -> None:
    video, library = _video(tmp_path), tmp_path / "day"
    if existing:
        (library / existing).mkdir(parents=True)
    assert main([str(video), "--games", str(_games_file(tmp_path, games)), "--work-dir", str(library)]) == 2
    assert message in capsys.readouterr().err
    assert [path.name for path in library.glob("*")] == ([existing] if existing else [])
