import json
from pathlib import Path

import pytest

from vball_footage.video_collections import (
    collections_state,
    place_in_collections,
    read_collections,
    youtube_id,
)


@pytest.mark.parametrize(("url", "expected"), [
    ("https://youtu.be/-P4pM9dqP6o", "-P4pM9dqP6o"),
    ("https://www.youtube.com/watch?v=EpCPeD5C5KQ", "EpCPeD5C5KQ"),
    ("https://example.com/clip.mp4", None),
])
def test_youtube_ids_are_read_from_both_link_forms(url: str, expected: str | None) -> None:
    assert youtube_id(url) == expected


def _write(root: Path, payload: object) -> None:
    (root / "collections.json").write_text(json.dumps(payload))


def test_a_malformed_collections_file_is_an_error(tmp_path: Path) -> None:
    _write(tmp_path, {"collections": [{"name": "Cup", "videos": [{"label": "G1"}]}]})
    with pytest.raises(ValueError, match="not a valid collections file"):
        read_collections(tmp_path)


def test_videos_already_processed_link_to_the_library(tmp_path: Path) -> None:
    _write(tmp_path, {"collections": [{"name": "Cup", "date": "2026-04-18", "videos": [
        {"label": "G1", "url": "https://youtu.be/aaa111"}, {"label": "G2", "url": "https://youtu.be/bbb222"}]}]})
    by_folder = tmp_path / "aaa111" / "review"
    by_download = tmp_path / "game-2" / "review"
    for review in (by_folder, by_download):
        review.mkdir(parents=True)
    (tmp_path / "game-2" / "downloads").mkdir()
    (tmp_path / "game-2" / "downloads" / "bbb222.mp4").write_bytes(b"")
    state = collections_state(read_collections(tmp_path), [("lib-1", by_folder), ("lib-2", by_download)])
    assert [video["library_id"] for video in state["collections"][0]["videos"]] == ["lib-1", "lib-2"]


def test_videos_not_yet_downloaded_have_no_library_link(tmp_path: Path) -> None:
    _write(tmp_path, {"collections": [{"name": "Cup", "videos": [{"label": "G1", "url": "https://youtu.be/ccc333"}]}]})
    state = collections_state(read_collections(tmp_path), [])
    assert state["collections"][0]["videos"][0]["library_id"] is None


def test_a_video_is_placed_in_the_first_collection_that_has_it(tmp_path: Path) -> None:
    _write(tmp_path, {"collections": [
        {"name": "Cup", "date": "2026-04-18", "videos": [
            {"label": "G1", "url": "https://youtu.be/aaa111"}, {"label": "G2", "url": "https://youtu.be/bbb222"}]},
        {"name": "Best of", "date": "2026-12-01", "videos": [{"label": "Final", "url": "https://youtu.be/bbb222"}]}]})
    collections = read_collections(tmp_path)
    assert place_in_collections(tmp_path / "bbb222" / "review", collections) == {"name": "Cup", "date": "2026-04-18", "place": 1}
    assert place_in_collections(tmp_path / "ccc333" / "review", collections) is None
