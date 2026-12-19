"""Intake: turn a local video file or a URL into a local MP4 we can process."""

import subprocess
from pathlib import Path


def fetch_url(url: str, dest_dir: Path) -> Path:
    """Download a video with its audio track (merged to MP4) and return the downloaded file path."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    template = str(dest_dir / "%(id)s.%(ext)s")
    result = subprocess.run(
        ["yt-dlp", "--no-playlist", "-f", "bv*+ba/b", "--merge-output-format", "mp4",
         "-o", template, "--print", "after_move:filepath", url],
        check=True,
        capture_output=True,
        text=True,
    )
    return Path(result.stdout.strip().splitlines()[-1])


def resolve_source(source: str, work_dir: Path) -> Path:
    """Return a local video path for a file path or an http(s) URL."""
    if source.startswith(("http://", "https://")):
        return fetch_url(source, work_dir / "downloads")
    path = Path(source).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"No video file at {path}")
    return path
