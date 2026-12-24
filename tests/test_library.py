import json
from pathlib import Path

import pytest

from vball_footage.ball import BallSample, write_ball_track
from vball_footage.editor import EditorFiles, EditorSession, unsure_clips
from vball_footage.library import FolderLibrary, find_videos


def _processed(review_dir: Path, spans: list[tuple[float, float]], with_proxy: bool = True) -> None:
    review_dir.mkdir(parents=True)
    (review_dir / "spans.json").write_text(json.dumps({"spans": [{"start": a, "end": b} for a, b in spans]}))
    if with_proxy:
        (review_dir / "scrub_proxy.mp4").write_bytes(b"")


def test_find_videos_lists_processed_folders_only(tmp_path: Path) -> None:
    _processed(tmp_path / "game-a" / "review", [(1.0, 5.0), (10.0, 12.5)])
    _processed(tmp_path / "game-b" / "review", [], with_proxy=False)
    entries = find_videos(tmp_path)
    assert [(e.name, e.clips, e.kept_seconds) for e in entries] == [("game-a", 2, 6.5)]


class _FakeLibrary:
    root = Path("no-such-library")

    def __init__(self, files: list[EditorFiles]) -> None:
        self._files = files
        self.remembered: str | None = None

    def listing(self) -> list[dict[str, object]]:
        return [{"id": f"id-{f.proxy.parent.name}", "name": f.proxy.parent.name} for f in self._files]

    def files_for(self, index: int) -> EditorFiles:
        return self._files[index]

    def thumbnail(self, index: int) -> Path | None:
        return None

    def add(self, source: str) -> str:
        return source

    def jobs(self) -> list[dict[str, object]]:
        return []

    def collections(self) -> dict[str, object]:
        return {"collections": []}

    def set_archived(self, video_id: str, archived: bool) -> bool:
        return False

    def remembered_video(self) -> str | None:
        return self.remembered

    def remember_video(self, video_id: str) -> None:
        self.remembered = video_id


def _files(name: str) -> EditorFiles:
    review = Path("/videos") / name
    return EditorFiles(review / "p.mp4", review / "p.mp4", 60.0, review / "spans.json", review / "trim.json")


def test_session_opens_library_videos_by_index() -> None:
    session = EditorSession(None, _FakeLibrary([_files("a"), _files("b")]))
    assert session.files is None
    assert session.open(1)
    assert session.files == _files("b")
    assert session.library_state()["current"] == 1


def test_session_opens_library_videos_by_lasting_id() -> None:
    session = EditorSession(None, _FakeLibrary([_files("a"), _files("b")]))
    assert session.current_video_id() is None
    assert session.open_by_id("id-b")
    assert session.files == _files("b")
    assert session.current_video_id() == "id-b"
    assert session.open_by_id("id-b")  # already open
    assert not session.open_by_id("id-missing")


def test_the_open_video_stays_open_when_the_list_changes_order() -> None:
    # Regression: the place in the list was kept, so once a video was added before it, a page on the new one read and
    # saved the files of the one that was open.
    files = [_files("b"), _files("c")]
    session = EditorSession(None, _FakeLibrary(files))
    assert session.open_by_id("id-b")
    files.insert(0, _files("a"))
    assert (session.current_video_id(), session.library_state()["current"]) == ("id-b", 1)
    assert session.open_by_id("id-a")
    assert session.files == _files("a")


def test_video_id_is_made_once_and_kept(tmp_path: Path) -> None:
    _processed(tmp_path / "game-a" / "review", [(1.0, 5.0)])
    first = find_videos(tmp_path)[0].video_id
    (tmp_path / "game-a").rename(tmp_path / "renamed")
    assert find_videos(tmp_path)[0].video_id == first
    assert len(first) == len("00000000-0000-0000-0000-000000000000")


def test_session_refuses_unknown_index_and_single_video_mode() -> None:
    library_session = EditorSession(None, _FakeLibrary([_files("a")]))
    assert not library_session.open(5)
    single = EditorSession(_files("a"))
    assert not single.open(0)
    assert single.library_state() == {"library": False, "current": None, "videos": [], "processing": []}


def test_unsure_clips_is_empty_without_a_ball_track(tmp_path: Path) -> None:
    spans = [{"start": 1.0, "end": 7.0}]
    assert unsure_clips(None, spans, []) == []
    assert unsure_clips(tmp_path / "missing.csv", spans, []) == []


def test_unsure_clips_skips_reviewed_clips(tmp_path: Path) -> None:
    track = tmp_path / "ball_track.csv"
    write_ball_track([BallSample(i / 30, -1.0, -1.0, detected=False) for i in range(600)], track)
    quiet_a, quiet_b = {"start": 1.0, "end": 7.0}, {"start": 10.0, "end": 16.0}
    assert unsure_clips(track, [quiet_a, quiet_b], []) == [quiet_a, quiet_b]
    assert unsure_clips(track, [quiet_a, quiet_b], [quiet_a]) == [quiet_b]


def test_add_refuses_a_source_that_is_neither_link_nor_file(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Not a link or a video file"):
        FolderLibrary(tmp_path).add(str(tmp_path / "missing.mp4"))
    assert list(tmp_path.iterdir()) == []


def test_title_file_names_and_orders_videos(tmp_path: Path) -> None:
    _processed(tmp_path / "zeta" / "review", [])
    _processed(tmp_path / "alpha" / "review", [])
    (tmp_path / "zeta" / "review" / "title.txt").write_text("1 · First gym\n")
    assert [entry.name for entry in find_videos(tmp_path)] == ["1 · First gym", "alpha"]


def test_roster_paths_cover_every_library_video() -> None:
    session = EditorSession(None, _FakeLibrary([_files("a"), _files("b")]))
    assert session.roster_paths() == [_files(name).spans_json.parent / "roster.json" for name in ("a", "b")]


def test_session_reopens_the_last_video_after_a_restart() -> None:
    # Regression: a restarted server had no video open, so an open editor page got 409 on every request.
    library = _FakeLibrary([_files("a"), _files("b")])
    EditorSession(None, library).open(1)
    assert EditorSession(None, library).files == _files("b")


def test_folder_library_remembers_the_open_video(tmp_path: Path) -> None:
    library = FolderLibrary(tmp_path)
    assert library.remembered_video() is None
    library.remember_video("abc")
    assert FolderLibrary(tmp_path).remembered_video() == "abc"


def test_archiving_marks_a_video_and_restoring_brings_it_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("vball_footage.library.video_duration", lambda path: 60.0)
    _processed(tmp_path / "game-a" / "review", [(1.0, 5.0)])
    library = FolderLibrary(tmp_path)
    video = str(library.listing()[0]["id"])
    assert library.set_archived(video, True)
    assert [entry["archived"] for entry in library.listing()] == [True]
    assert library.set_archived(video, False)
    assert [entry["archived"] for entry in library.listing()] == [False]
    assert not library.set_archived("missing", True)
