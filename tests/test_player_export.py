import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from vball_footage.dead_time import Span
from vball_footage.editor import EditorSession, start_player_export
from vball_footage.export import ExportOptions, Segment
from vball_footage.library import FolderLibrary
from vball_footage.player_export import game_part, player_file_name

TRIM = (5.0, 30.0)


def test_a_game_part_keeps_only_what_is_inside_the_trim(tmp_path: Path) -> None:
    clips = [Span(1.0, 4.0), Span(3.0, 8.0), Span(10.0, 12.0)]
    part = game_part(tmp_path, clips, TRIM, ExportOptions())
    assert part is not None
    assert part.segments == [Segment(5.0, 8.0, 1.0), Segment(10.0, 12.0, 1.0)]
    assert game_part(tmp_path, [Span(1.0, 4.0)], TRIM, ExportOptions()) is None


@pytest.mark.parametrize("name", ["zoë ../ 東", "東京"])
def test_a_file_name_is_plain_ascii_whatever_the_player_is_called(name: str) -> None:
    file_name = player_file_name(name, ["a"], False, ExportOptions())
    assert file_name.isascii()
    assert "/" not in file_name


def _library_video(review: Path, size: str, sound: bool) -> None:
    review.mkdir(parents=True)
    audio = ["-f", "lavfi", "-i", "sine=duration=6", "-shortest"] if sound else []
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc=size={size}:rate=30:duration=6", *audio,
                    "-pix_fmt", "yuv420p", str(review / "scrub_proxy.mp4")], check=True)
    (review / "video_id.txt").write_text(review.parent.name)
    (review / "spans.json").write_text(json.dumps({"spans": [{"start": 1.0, "end": 2.0}, {"start": 3.0, "end": 5.0}]}))
    (review / "roster.json").write_text(json.dumps({"players": [{"id": "p1", "name": "Sam", "tracks": [1]}],
                                                    "other_team": []}))
    (review / "tracks.json").write_text(json.dumps({"tracks": [
        {"id": 1, "group": None, "samples": [{"t": 1.5, "box": [0, 0, 10, 20]}]}]}))
    (review / "touches.json").write_text(json.dumps({"touches": [{"t": 3.5, "player": "p1"}], "checked": []}))


def _seconds(video: Path) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                 str(video)], check=True, capture_output=True, text=True).stdout)


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_one_video_is_made_from_the_chosen_games_of_different_shapes(tmp_path: Path) -> None:
    _library_video(tmp_path / "wide" / "review", "320x180", sound=True)
    _library_video(tmp_path / "tall" / "review", "180x240", sound=False)
    session = EditorSession(None, FolderLibrary(tmp_path))
    options = ExportOptions(height=480)
    assert start_player_export(session, {"player": "nobody", "games": ["wide"]}, options) is None
    assert start_player_export(session, {"player": "sam", "games": ["unknown"]}, options) is None
    assert start_player_export(session, {"player": "sam", "games": ["wide", "tall"]}, options)
    while session.player_export_job.status().state == "running":
        time.sleep(0.1)
    output = session.player_export_job.output
    assert output is not None, session.player_export_job.status().message
    assert session.player_exported == "sam"
    assert output.parent == tmp_path / "player_exports"
    assert _seconds(output) == pytest.approx(4.0, abs=0.3)  # the touched clip, 2 s, from each game

    assert start_player_export(session, {"player": "sam", "games": ["tall"], "on_court": True}, options)
    while session.player_export_job.status().state == "running":
        time.sleep(0.1)
    on_court = session.player_export_job.output
    assert on_court is not None, session.player_export_job.status().message
    assert _seconds(on_court) == pytest.approx(3.0, abs=0.3)  # seen in the 1 s clip, touched in the 2 s one
