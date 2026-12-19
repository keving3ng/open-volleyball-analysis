import json
from pathlib import Path

from vball_footage.benchmark import SpotCheck, read_spot_checks, score_spot_checks
from vball_footage.dead_time import Span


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
