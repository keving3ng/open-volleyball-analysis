from pathlib import Path

import pytest

from vball_footage.intake import resolve_source


def test_local_file_resolves_to_absolute_path(tmp_path: Path) -> None:
    video = tmp_path / "match.mp4"
    video.write_bytes(b"")
    assert resolve_source(str(video), tmp_path / "work") == video.resolve()


def test_missing_local_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        resolve_source(str(tmp_path / "nope.mp4"), tmp_path / "work")
