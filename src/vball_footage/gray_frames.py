"""Small grey pictures of a whole video, one after another."""

import subprocess
from collections.abc import Iterator
from pathlib import Path

import numpy as np


def gray_frames(video: Path, fps: float, size: tuple[int, int]) -> Iterator[np.ndarray]:
    width, height = size
    command = ["ffmpeg", "-loglevel", "error", "-i", str(video), "-vf", f"fps={fps},scale={width}:{height},format=gray", "-f", "rawvideo", "-"]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as process:
        if process.stdout is None:
            raise RuntimeError("ffmpeg gave no output to read")
        while len(frame := process.stdout.read(width * height)) == width * height:
            yield np.frombuffer(frame, np.uint8).reshape(height, width)
    if process.returncode:
        raise RuntimeError(f"ffmpeg couldn't read {video}")
