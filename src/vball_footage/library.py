"""Find processed videos under a folder, so the editor can list them and open any one."""

import json
import logging
import subprocess
import uuid
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

from vball_footage.add_video import ProcessingJob, folder_name_for, unused_folder
from vball_footage.dead_time import video_duration
from vball_footage.editor import EditorFiles
from vball_footage.review import (
    BALL_TRACK_FILE_NAME,
    PROXY_FILE_NAME,
    SOURCE_FILE_NAME,
    TRIM_FILE_NAME,
    read_trim,
)
from vball_footage.video_collections import (
    Collection,
    collections_state,
    place_in_collections,
    read_collections,
)

REVIEW_DIR_NAME = "review"
SPANS_FILE_NAME = "spans.json"
TITLE_FILE_NAME = "title.txt"
VIDEO_ID_FILE_NAME = "video_id.txt"
ARCHIVED_FILE_NAME = "archived"  # there when the video is put away on the home page
THUMBNAIL_NAME = "thumbnail.jpg"
THUMBNAIL_WIDTH = 480
THUMBNAIL_FALLBACK_SECONDS = 30.0
THUMBNAIL_INTO_CLIP_SECONDS = 2.0
SAME_LENGTH_SECONDS = 1.0
DOWNLOADS_DIR_NAME = "downloads"


@dataclass(frozen=True)
class LibraryEntry:
    name: str
    video_id: str
    review_dir: Path
    clips: int
    kept_seconds: float
    first_clip_start: float | None


def find_videos(root: Path) -> list[LibraryEntry]:
    """Every folder under root whose review/ holds both the 1080p copy and a saved clip list."""
    entries = []
    for spans_path in sorted(root.rglob(f"{REVIEW_DIR_NAME}/{SPANS_FILE_NAME}")):
        review_dir = spans_path.parent
        if not (review_dir / PROXY_FILE_NAME).exists():
            continue
        spans = json.loads(spans_path.read_text()).get("spans", [])
        name = _title_for(review_dir, root)
        kept = sum(float(span["end"]) - float(span["start"]) for span in spans)
        first = float(spans[0]["start"]) if spans else None
        entries.append(LibraryEntry(name, video_id(review_dir), review_dir, len(spans), kept, first))
    return sorted(entries, key=lambda entry: entry.name)


def video_id(review_dir: Path) -> str:
    """A video's lasting id for links (review/video_id.txt), made the first time it is asked for. It stays the
    same when folders are renamed or videos are added, unlike the video's place in the list."""
    path = review_dir / VIDEO_ID_FILE_NAME
    if path.exists() and path.read_text().strip():
        return path.read_text().strip()
    new_id = str(uuid.uuid4())
    path.write_text(new_id + "\n")
    return new_id


def _title_for(review_dir: Path, root: Path) -> str:
    """review/title.txt when present, otherwise the folder's path under the library."""
    title_path = review_dir / TITLE_FILE_NAME
    if title_path.exists() and title_path.read_text().strip():
        return title_path.read_text().strip()
    return str(review_dir.parent.relative_to(root)) if review_dir.parent != root else root.name


def container_seconds(video: Path) -> float:
    """Length from the file's container. More reliable than OpenCV's frame count for stream-copied cuts."""
    return _container_seconds_as_of(video, video.stat().st_mtime_ns)


@lru_cache(maxsize=128)
def _container_seconds_as_of(video: Path, changed: int) -> float:  # noqa: ARG001 - only tells versions apart
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
        check=True, capture_output=True, text=True,
    )
    return float(result.stdout.strip())


def source_video_for(review_dir: Path) -> Path | None:
    """The original video (with sound) the 1080p copy was made from: the path saved when it was cut, or the
    only download beside it. Accepted only when its length matches, so clip times line up."""
    recorded = review_dir / SOURCE_FILE_NAME
    candidates = [Path(recorded.read_text().strip())] if recorded.exists() else []
    downloads = sorted((review_dir.parent / DOWNLOADS_DIR_NAME).glob("*.mp4"))
    if len(downloads) == 1:
        candidates.append(downloads[0])
    copy_seconds = container_seconds(review_dir / PROXY_FILE_NAME)
    for candidate in candidates:
        if candidate.is_file() and abs(container_seconds(candidate) - copy_seconds) <= SAME_LENGTH_SECONDS:
            return candidate
    return None


def editor_files_for(entry: LibraryEntry) -> EditorFiles:
    """The editor plays the 1080p copy; exports use the original when it can be found, for sound and quality."""
    proxy = entry.review_dir / PROXY_FILE_NAME
    duration = video_duration(proxy)
    return EditorFiles(
        video=source_video_for(entry.review_dir) or proxy,
        proxy=proxy,
        duration=duration,
        spans_json=entry.review_dir / SPANS_FILE_NAME,
        trim_json=entry.review_dir / TRIM_FILE_NAME,
        ball_track=entry.review_dir / BALL_TRACK_FILE_NAME,
    )


def thumbnail_for(entry: LibraryEntry) -> Path:
    """A small still from early in the first clip, made once and kept beside the clips."""
    path = entry.review_dir / THUMBNAIL_NAME
    if path.exists():
        return path
    if entry.first_clip_start is None:
        trim = read_trim(entry.review_dir / TRIM_FILE_NAME)
        at = (trim[0] if trim else 0.0) + THUMBNAIL_FALLBACK_SECONDS
    else:
        at = entry.first_clip_start + THUMBNAIL_INTO_CLIP_SECONDS
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-ss", f"{at:.2f}", "-i", str(entry.review_dir / PROXY_FILE_NAME),
         "-frames:v", "1", "-vf", f"scale={THUMBNAIL_WIDTH}:-2", str(path)],
        check=True,
    )
    return path


OPEN_VIDEO_FILE_NAME = ".open_video"


class FolderLibrary:
    """Processed videos under a folder, rescanned on every listing so newly cut videos appear."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._entries = find_videos(root)
        self._jobs: list[ProcessingJob] = []
        self._durations: dict[Path, float] = {}

    @property
    def root(self) -> Path:
        return self._root

    def remembered_video(self) -> str | None:
        """The id of the video last opened, kept in the library folder across restarts."""
        path = self._root / OPEN_VIDEO_FILE_NAME
        if not path.exists():
            return None
        return path.read_text().strip() or None

    def remember_video(self, video_id: str) -> None:
        (self._root / OPEN_VIDEO_FILE_NAME).write_text(video_id + "\n")

    def listing(self) -> list[dict[str, object]]:
        self._entries = find_videos(self._root)
        collections = self._readable_collections()
        return [
            {"id": entry.video_id, "name": entry.name, "clips": entry.clips, "kept_seconds": round(entry.kept_seconds, 1),
             "duration_seconds": round(self._duration(entry), 1), "archived": (entry.review_dir / ARCHIVED_FILE_NAME).exists(),
             "collection": place_in_collections(entry.review_dir, collections)}
            for entry in self._entries
        ]

    def _readable_collections(self) -> list[Collection]:
        """The collections, or none when their file is malformed: the videos must still be listed then."""
        try:
            return read_collections(self._root)
        except ValueError:
            logging.getLogger(__name__).exception("Listing the videos without their collections")
            return []

    def set_archived(self, video_id: str, archived: bool) -> bool:
        """Put a video away on the home page, or bring it back. Its files stay. False for an unknown id."""
        entry = next((entry for entry in find_videos(self._root) if entry.video_id == video_id), None)
        if entry is None:
            return False
        marker = entry.review_dir / ARCHIVED_FILE_NAME
        if archived:
            marker.touch()
        else:
            marker.unlink(missing_ok=True)
        return True

    def _duration(self, entry: LibraryEntry) -> float:
        if entry.review_dir not in self._durations:
            self._durations[entry.review_dir] = video_duration(entry.review_dir / PROXY_FILE_NAME)
        return self._durations[entry.review_dir]

    def files_for(self, index: int) -> EditorFiles:
        return editor_files_for(self._entries[index])

    def thumbnail(self, index: int) -> Path | None:
        if not 0 <= index < len(self._entries):
            return None
        return thumbnail_for(self._entries[index])

    def add(self, source: str) -> str:
        """Start cutting a video (a link or a local file path) into a new folder; returns the folder name."""
        if not source.startswith(("http://", "https://")) and not Path(source).expanduser().is_file():
            raise ValueError(f"Not a link or a video file: {source}")
        folder = unused_folder(self._root, folder_name_for(source))
        self._jobs.append(ProcessingJob(source, folder))
        return folder.name

    def collections(self) -> dict[str, object]:
        """The library's collections of video links, marking the ones already processed."""
        processed = [(entry.video_id, entry.review_dir) for entry in find_videos(self._root)]
        return collections_state(read_collections(self._root), processed)

    def jobs(self) -> list[dict[str, object]]:
        """Videos being cut, and ones that failed. Finished ones show up in the listing instead."""
        return [asdict(job.status()) for job in self._jobs if job.status().state != "done"]
