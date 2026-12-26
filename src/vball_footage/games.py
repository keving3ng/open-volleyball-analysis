"""Split a long recording into games: one library folder per game, all sharing one 1080p copy of the video."""

import json
import math
import os
import re
import tempfile
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

from vball_footage.library import REVIEW_DIR_NAME, TITLE_FILE_NAME, container_seconds
from vball_footage.review import (
    PROXY_FILE_NAME,
    SOURCE_FILE_NAME,
    TRIM_FILE_NAME,
    render_scrub_proxy,
    write_spans_json,
    write_trim_json,
)

CLOCK_TIME = re.compile(r"(?:(\d+):(?=[0-5]\d:))?(\d+):([0-5]\d(?:\.\d+)?)")
FOLDER_PREFIX = "game-"


@dataclass(frozen=True)
class Game:
    start: float
    end: float
    title: str


def read_games(path: Path) -> list[Game]:
    """The games listed in games.json, earliest first:
    {"games": [{"start": "1:30", "end": "24:10", "title": "Game 1"}]}. Times are seconds, "m:ss" or "h:mm:ss"."""
    payload = json.loads(path.read_text())
    entries = payload.get("games") if isinstance(payload, dict) else None
    if not isinstance(entries, list) or not entries:
        raise ValueError(f'{path}: expected {{"games": [...]}} with at least one game')
    games = [_game(entry, number) for number, entry in enumerate(entries, start=1)]
    ordered = sorted(games, key=lambda game: game.start)
    for earlier, later in pairwise(ordered):
        if later.start < earlier.end:
            raise ValueError(f'"{earlier.title}" and "{later.title}" overlap')
    return ordered


def _game(entry: object, number: int) -> Game:
    if not isinstance(entry, dict):
        raise ValueError(f"game {number} needs a start, an end and a title")  # noqa: TRY004 - a fault in the file, not in the code
    title = entry.get("title")
    if not isinstance(title, str) or not title.strip() or len(title.strip().splitlines()) > 1:
        raise ValueError(f"game {number} needs a title on one line")
    title = title.strip()
    start, end = (_seconds(entry.get(key), f'"{title}" {key}') for key in ("start", "end"))
    if end <= start:
        raise ValueError(f'"{title}" ends before it starts')
    return Game(start, end, title)


def _seconds(value: object, what: str) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0:
        return float(value)
    clock = CLOCK_TIME.fullmatch(value) if isinstance(value, str) else None
    if clock is None:
        raise ValueError(f'{what} must be seconds, "m:ss" or "h:mm:ss", not {value!r}')
    hours, minutes, seconds = clock.groups()
    return int(hours or 0) * 3600 + int(minutes) * 60 + float(seconds)


def split_recording(video: Path, games: list[Game], root: Path) -> list[Path]:
    """Make root/game-1, game-2, ... for the games, each trimmed to its own part of the video and listed by the
    library. Nothing is written unless every game can be made. The video itself is left where it is."""
    duration = container_seconds(video)
    for game in games:
        if game.end > duration:
            raise ValueError(f'"{game.title}" ends after the video does ({duration:.1f} seconds)')
    folders = [root / f"{FOLDER_PREFIX}{number}" for number in range(1, len(games) + 1)]
    taken = [str(folder) for folder in folders if folder.exists()]
    if taken:
        raise ValueError(f"Already there, so nothing was changed: {', '.join(taken)}")
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as scratch:
        proxy = Path(scratch) / PROXY_FILE_NAME
        render_scrub_proxy(video, proxy)
        for game, folder in zip(games, folders):
            _make_game(folder, game, video, proxy, duration)
    return folders


def _make_game(folder: Path, game: Game, video: Path, proxy: Path, duration: float) -> None:
    review_dir = folder / REVIEW_DIR_NAME
    review_dir.mkdir(parents=True)
    _share(proxy, review_dir / PROXY_FILE_NAME, folder.parent / f"{FOLDER_PREFIX}1" / REVIEW_DIR_NAME / PROXY_FILE_NAME)
    (review_dir / SOURCE_FILE_NAME).write_text(f"{video.resolve()}\n")
    (review_dir / TITLE_FILE_NAME).write_text(f"{game.title}\n")
    write_trim_json(duration, game.start, game.end, review_dir / TRIM_FILE_NAME)
    write_spans_json([], duration, review_dir / "spans.json")


def _share(proxy: Path, target: Path, first: Path) -> None:
    """Put the one 1080p copy in a game's folder without taking more disk: a hard link, or where the disk has none,
    a link to the first game's copy, which is moved there."""
    try:
        os.link(proxy, target)
    except OSError:
        if target == first:
            proxy.replace(target)
        else:
            target.symlink_to(first.resolve())
