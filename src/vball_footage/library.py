"""Find processed videos under a folder, so the editor can list them and open any one."""

import json
from dataclasses import dataclass
from pathlib import Path

from vball_footage.dead_time import video_duration
from vball_footage.editor import EditorFiles
from vball_footage.review import BALL_TRACK_FILE_NAME, PROXY_FILE_NAME, TRIM_FILE_NAME

REVIEW_DIR_NAME = "review"
SPANS_FILE_NAME = "spans.json"


@dataclass(frozen=True)
class LibraryEntry:
    name: str
    review_dir: Path
    clips: int
    kept_seconds: float


def find_videos(root: Path) -> list[LibraryEntry]:
    """Every folder under root whose review/ holds both the 1080p copy and a saved clip list."""
    entries = []
    for spans_path in sorted(root.rglob(f"{REVIEW_DIR_NAME}/{SPANS_FILE_NAME}")):
        review_dir = spans_path.parent
        if not (review_dir / PROXY_FILE_NAME).exists():
            continue
        spans = json.loads(spans_path.read_text()).get("spans", [])
        name = str(review_dir.parent.relative_to(root)) if review_dir.parent != root else root.name
        kept = sum(float(span["end"]) - float(span["start"]) for span in spans)
        entries.append(LibraryEntry(name, review_dir, len(spans), kept))
    return entries


def editor_files_for(entry: LibraryEntry) -> EditorFiles:
    """The editor plays and edits the 1080p copy; clip times are on that copy's clock."""
    proxy = entry.review_dir / PROXY_FILE_NAME
    return EditorFiles(
        video=proxy,
        proxy=proxy,
        duration=video_duration(proxy),
        spans_json=entry.review_dir / SPANS_FILE_NAME,
        trim_json=entry.review_dir / TRIM_FILE_NAME,
        ball_track=entry.review_dir / BALL_TRACK_FILE_NAME,
    )


class FolderLibrary:
    """Processed videos under a folder, rescanned on every listing so newly cut videos appear."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._entries = find_videos(root)

    def listing(self) -> list[dict[str, object]]:
        self._entries = find_videos(self._root)
        return [
            {"name": entry.name, "clips": entry.clips, "kept_seconds": round(entry.kept_seconds, 1)}
            for entry in self._entries
        ]

    def files_for(self, index: int) -> EditorFiles:
        return editor_files_for(self._entries[index])
