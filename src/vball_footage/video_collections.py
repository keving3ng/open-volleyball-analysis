"""Collections: named sets of videos, such as one tournament's games, kept as links so they can be found again
before any of them is downloaded.

collections.json, in the library folder:
    {"collections": [{"name": "Spring tournament", "date": "2026-04-18",
                      "videos": [{"label": "Game 1, set 1", "url": "https://youtu.be/abc123"}]}]}

A video counts as in the library when a processed folder is named after its YouTube id, or holds a download
named after it.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlparse

COLLECTIONS_FILE_NAME = "collections.json"
SHORT_LINK_HOST = "youtu.be"


@dataclass(frozen=True)
class CollectionVideo:
    label: str
    url: str


@dataclass(frozen=True)
class Collection:
    name: str
    date: str
    videos: list[CollectionVideo]


def youtube_id(url: str) -> str | None:
    """The video id in a youtube.com/watch?v= or youtu.be/ link."""
    parsed = urlparse(url)
    if parsed.hostname == SHORT_LINK_HOST:
        return parsed.path.strip("/") or None
    return parse_qs(parsed.query).get("v", [None])[0]


def _video_from(item: object) -> CollectionVideo | None:
    if not isinstance(item, dict):
        return None
    label, url = item.get("label"), item.get("url")
    if not isinstance(label, str) or not isinstance(url, str) or not url.startswith(("http://", "https://")):
        return None
    return CollectionVideo(label, url)


def _collection_from(item: object) -> Collection | None:
    if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not isinstance(item.get("videos"), list):
        return None
    videos = [_video_from(video) for video in item["videos"]]
    if any(video is None for video in videos):
        return None
    return Collection(item["name"], str(item.get("date", "")), [video for video in videos if video is not None])


def read_collections(root: Path) -> list[Collection]:
    """The library's collections; none when the file is missing. A malformed file is an error, not silently empty."""
    path = root / COLLECTIONS_FILE_NAME
    if not path.exists():
        return []
    payload = json.loads(path.read_text())
    items = payload.get("collections") if isinstance(payload, dict) else None
    collections = [_collection_from(item) for item in items] if isinstance(items, list) else [None]
    if any(collection is None for collection in collections):
        raise ValueError(f"{path} is not a valid collections file")
    return [collection for collection in collections if collection is not None]


def holds_video(review_dir: Path, source_id: str) -> bool:
    """Whether this processed video came from the YouTube video with this id."""
    folder = review_dir.parent
    if source_id in folder.name:
        return True
    downloads = folder / "downloads"
    return downloads.is_dir() and any(source_id in path.name for path in downloads.iterdir())


def place_in_collections(review_dir: Path, collections: list[Collection]) -> dict[str, object] | None:
    """The first collection this processed video belongs to, and its place in it (from 0); None when in none."""
    for collection in collections:
        for place, video in enumerate(collection.videos):
            source_id = youtube_id(video.url)
            if source_id is not None and holds_video(review_dir, source_id):
                return {"name": collection.name, "date": collection.date, "place": place}
    return None


def collections_state(collections: list[Collection], processed: list[tuple[str, Path]]) -> dict[str, object]:
    """Each collection's videos, with the library id of the ones already processed (else None).
    `processed` pairs each library video's id with its review folder."""
    def library_id(url: str) -> str | None:
        source_id = youtube_id(url)
        if source_id is None:
            return None
        return next((video_id for video_id, review in processed if holds_video(review, source_id)), None)

    return {"collections": [
        {"name": collection.name, "date": collection.date,
         "videos": [{"label": video.label, "url": video.url, "library_id": library_id(video.url)}
                    for video in collection.videos]}
        for collection in collections
    ]}
