"""Gives a 1080p copy made before copies kept their sound the sound of its original.

The pictures are copied as they are, at the same times, so everything found in them still fits.
"""

import os
import subprocess
from pathlib import Path

from vball_footage.export import has_audio
from vball_footage.library import find_videos, source_video_for
from vball_footage.review import PROXY_FILE_NAME, SOUND_ARGUMENTS


def picture_times(video: Path) -> str:
    """When each picture shows, and a checksum of it."""
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts_time,data_hash", "-show_data_hash", "md5",
         "-of", "csv=p=0", str(video)],
        check=True, capture_output=True, text=True,
    )
    return result.stdout


def copy_with_sound(silent: Path, original: Path, out_path: Path) -> None:
    """Write `silent` with the sound of `original` to out_path. Raises if any picture would change or move."""
    # -copyts: without it a copy whose first picture isn't at 0 would move there, away from its labels.
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-copyts", "-i", str(silent), "-i", str(original),
                    "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", *SOUND_ARGUMENTS, "-movflags", "+faststart", "-f", "mp4", str(out_path)],
                   check=True)
    if picture_times(out_path) != picture_times(silent):
        out_path.unlink()
        raise ValueError(f"Adding sound would have changed the pictures of {silent}")


def add_sound_to_library(root: Path) -> list[str]:
    """Add the sound to every video under root that lacks it and whose original is still there. Returns their names."""
    done = []
    for entry in find_videos(root):
        silent, original = entry.review_dir / PROXY_FILE_NAME, source_video_for(entry.review_dir)
        if has_audio(silent) or original is None or not has_audio(original):
            continue
        part = silent.with_name(f"{silent.name}.part")
        copy_with_sound(silent, original, part)
        os.replace(part, silent)
        done.append(entry.name)
    return done
