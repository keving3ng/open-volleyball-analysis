import json
from pathlib import Path

import pytest

from vball_footage import pipeline
from vball_footage.ball import RallySettings
from vball_footage.benchmark import (
    SpotCheck,
    ablation_rows,
    players_line,
    read_spot_checks,
    score_spot_checks,
)
from vball_footage.dead_time import Span
from vball_footage.pipeline import Factor, register_factor


def test_read_spot_checks_keeps_one_video_and_closes_open_rallies(tmp_path: Path) -> None:
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps({"clips": [
        {"video": "a", "clip0": 100.0, "rallies": [[102.0, 105.0], [110.0, None]]},
        {"video": "b", "clip0": 5.0, "rallies": []},
        {"video": "a", "clip0": 200.0, "rallies": [], "untimed_play": True},
    ]}))
    checks = read_spot_checks(answers, "a")
    assert checks == [
        SpotCheck(100.0, 116.0, [Span(102.0, 105.0), Span(110.0, 116.0)], has_untimed_play=False),
        SpotCheck(200.0, 216.0, [], has_untimed_play=True),
    ]


def test_score_spot_checks_counts_play_dead_and_misses() -> None:
    checks = [
        SpotCheck(0.0, 16.0, [Span(4.0, 10.0)], has_untimed_play=False),
        SpotCheck(100.0, 116.0, [Span(102.0, 112.0)], has_untimed_play=False),
        SpotCheck(200.0, 216.0, [], has_untimed_play=True),
    ]
    predicted = [Span(2.0, 12.0), Span(110.0, 114.0), Span(200.0, 216.0)]
    score = score_spot_checks(predicted, checks)
    assert score.play_seconds == 16.0
    assert score.play_kept == 8.0  # 6 s in the first check, 2 s in the second
    assert score.dead_kept == 6.0  # 4 s around the first rally, 2 s after the second; untimed check not scored
    assert score.missed_checks == 1  # the second check kept 2 of 10 s


def _labelled_manifest(tmp_path: Path) -> Path:
    """One video: a 4 s fast, high ball rally at 10 s, labelled as a rally from 9 to 15 s."""
    fps = 30.0
    rows = ["time,x,y,detected"]
    for index in range(int(30 * fps)):
        time = index / fps
        moving = 10.0 <= time < 14.0
        x, y = (100.0 + (index % 2) * 40.0, 200.0) if moving else (500.0, 900.0)
        rows.append(f"{time:.3f},{x},{y},1")
    (tmp_path / "ball_track.csv").write_text("\n".join(rows) + "\n")
    (tmp_path / "truth.json").write_text(json.dumps({"duration": 30.0, "spans": [{"start": 9.0, "end": 15.0}]}))
    manifest = tmp_path / "benchmark.json"
    manifest.write_text(json.dumps({"videos": [
        {"name": "synthetic", "ball_track": "ball_track.csv", "window": [0, 30], "ground_truth": "truth.json"},
    ]}))
    return manifest


def test_ablation_scores_each_factor_flipped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pipeline, "FACTORS", [])
    register_factor(Factor("hide_ball", "drops every sample", False, filter_samples=lambda samples: []))
    rows = ablation_rows(_labelled_manifest(tmp_path), RallySettings())
    assert [(row.factor, row.fixes_default, row.fixes_flipped) for row in rows] == [("hide_ball", 0, 1)]


def test_ablation_with_no_factors_is_empty(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pipeline, "FACTORS", [])
    assert ablation_rows(_labelled_manifest(tmp_path), RallySettings()) == []


def test_players_line_scores_tracks_against_named_boxes(tmp_path: Path) -> None:
    box = [0, 0, 10, 20]
    (tmp_path / "tracks.json").write_text(json.dumps({"tracks": [{"id": 1, "group": 1, "samples": [{"t": 1.0, "box": box}]}]}))
    (tmp_path / "boxes.json").write_text(json.dumps({"boxes": [{"t": 1.0, "box": box, "player": "p1"}]}))
    line = players_line({"tracks": "tracks.json", "labels": "boxes.json"}, tmp_path)
    assert line.startswith("players: 1 naming actions, 0% of named boxes grouped with someone else")
