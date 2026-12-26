import json
from dataclasses import asdict
from pathlib import Path

import pytest

from vball_footage.ball import BallSample, write_ball_track
from vball_footage.recording_quality import LIMITS_SETTING, Limits, assess, main

SECONDS = 60
PLAYERS = 12
LIMITS = Limits(least_ball_seen=0.6, least_people=9, most_doubled=0.3, most_lost_per_minute=5)


def _review(folder: Path, *, ball_every: int = 1, players: int = PLAYERS, twins: int = 0,
            blink_every: int = 0) -> Path:
    write_ball_track([BallSample(frame / 30, 900.0, 300.0, frame % ball_every == 0) for frame in range(SECONDS * 30)],
                     folder / "ball_track.csv")
    lefts = [100 + 140 * player for player in range(players)] + [110 + 140 * player for player in range(twins)]
    tracks = []
    for number, left in enumerate(lefts, start=1):
        samples = [{"t": tick / 4, "box": [left, 400, left + 60, 600]} for tick in range(SECONDS * 4)
                   if not blink_every or tick % blink_every >= 6]
        tracks.append({"id": number, "group": None, "samples": samples})
    (folder / "tracks.json").write_text(json.dumps({"tracks": tracks}))
    (folder / "spans.json").write_text(json.dumps({"duration": SECONDS, "spans": [{"start": 0, "end": SECONDS}]}))
    return folder


def _set_limits(folder: Path, monkeypatch: pytest.MonkeyPatch, saved: dict[str, float]) -> None:
    (folder / "limits.json").write_text(json.dumps(saved))
    monkeypatch.setenv(LIMITS_SETTING, str(folder / "limits.json"))


def test_good_recording_gets_no_warning(tmp_path: Path, capsys: pytest.CaptureFixture[str],
                                        monkeypatch: pytest.MonkeyPatch) -> None:
    _set_limits(tmp_path, monkeypatch, asdict(LIMITS))
    main([str(_review(tmp_path))])
    assert capsys.readouterr().out == "The recording looks fine.\n"


@pytest.mark.parametrize(("fault", "words"), [
    ({"ball_every": 3}, "ball was seen in only 33%"),
    ({"players": 5}, "only 5 people"),
    ({"players": 0}, "only 0 people"),
    ({"twins": 2}, "on top of each other"),
    ({"blink_every": 24}, "kept disappearing"),
])
def test_each_fault_gets_its_own_warning(tmp_path: Path, fault: dict[str, int], words: str) -> None:
    warnings = assess(_review(tmp_path, **fault), LIMITS).warnings
    assert len(warnings) == 1
    assert words in warnings[0]


def test_only_the_clips_count_as_play(tmp_path: Path) -> None:
    review = _review(tmp_path)
    write_ball_track([BallSample(float(second), 0.0, 0.0, second <= SECONDS) for second in range(SECONDS * 4)],
                     review / "ball_track.csv")
    assert assess(review, LIMITS).ball_seen == 1.0


def test_no_clips_is_reported(tmp_path: Path) -> None:
    review = _review(tmp_path)
    (review / "spans.json").write_text(json.dumps({"spans": []}))
    assert "No play was found" in assess(review, LIMITS).warnings[0]


def test_missing_tracks_is_explained(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    review = _review(tmp_path)
    (review / "tracks.json").unlink()
    with pytest.raises(SystemExit):
        main([str(review)])
    assert "has no tracks.json" in capsys.readouterr().err


@pytest.mark.parametrize("named", [None, "absent.json"])
def test_without_a_limits_file_nothing_is_warned(tmp_path: Path, capsys: pytest.CaptureFixture[str],
                                                 monkeypatch: pytest.MonkeyPatch, named: str | None) -> None:
    monkeypatch.delenv(LIMITS_SETTING, raising=False)
    if named:
        monkeypatch.setenv(LIMITS_SETTING, str(tmp_path / named))
    main([str(_review(tmp_path, players=5))])
    assert capsys.readouterr().out.startswith("No limits are set, so no warnings are given.")


def test_an_unfinished_limits_file_is_explained(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _set_limits(tmp_path, monkeypatch, {"least_people": 9})
    with pytest.raises(ValueError, match="limits for a poor recording"):
        main([str(_review(tmp_path))])
