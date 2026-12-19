from pathlib import Path

import pytest

from vball_footage.add_video import folder_name_for, unused_folder


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param("https://www.youtube.com/watch?v=4UkpDrDlLKI&t=10", "4UkpDrDlLKI", id="youtube link"),
        pytest.param("https://youtu.be/4UkpDrDlLKI", "4UkpDrDlLKI", id="short youtube link"),
        pytest.param("/videos/Sunday game (1).mp4", "Sunday-game-1", id="file with spaces"),
        pytest.param("https://example.com/", "video", id="nothing usable"),
    ],
)
def test_folder_name_for(source: str, expected: str) -> None:
    assert folder_name_for(source) == expected


def test_unused_folder_numbers_taken_names(tmp_path: Path) -> None:
    (tmp_path / "game").mkdir()
    (tmp_path / "game-2").mkdir()
    assert unused_folder(tmp_path, "game") == tmp_path / "game-3"
