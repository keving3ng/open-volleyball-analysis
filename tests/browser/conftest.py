"""The labelling app in a real browser, over a made-up match: no real footage, names or saved labels.

Needs Chrome, ffmpeg and the `browser` extra; without any of them these tests are skipped.
"""

import importlib.util
import json
import shutil
import socket
import subprocess
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.request import urlopen

import numpy as np
import pytest

from vball_footage.ball import BallSample, write_ball_track
from vball_footage.court import CourtMap, write_court_maps
from vball_footage.editor import EditorSession, make_handler
from vball_footage.library import FolderLibrary
from vball_footage.reid import FEATURE_DIM, write_track_embeddings
from vball_footage.roster import Player, Roster, write_roster
from vball_footage.tracking import save_frames

if TYPE_CHECKING:
    from playwright.sync_api import Browser, Page

if importlib.util.find_spec("playwright") is None:
    collect_ignore_glob = ["test_*.py"]

FPS = 30
VIDEO_SECONDS = 70
VIDEO_ID = "made-up-match"
LONG, BLOCKED, SHORT = (5.0, 45.0), (48.3454, 54.0), (58.0, 62.0)  # rallies: start and end
# Where the ball is hit. Between hits it isn't seen, so these are the only touches proposed.
HITS = {LONG: [6.0, 9.0, 12.0, 20.0, 30.0, 40.0], BLOCKED: [49.0, 51.0, 52.5], SHORT: [58.5, 59.5, 60.5]}
SWING_SECONDS = 0.35  # the ball is seen this long before and after a hit
BALL_SPEED = 900.0  # pixels per second
STEPS_BEFORE_RALLIES = ["clips", "guesses", "names", "trim"]
PLAYERS = [Player("p1", "Ana Lima", [], [1]), Player("p2", "Bo Chen", [], [2]), Player("p3", "Cy Dunn", [], [3])]


def _ball_track() -> list[BallSample]:
    hits = sorted(time for times in HITS.values() for time in times)
    samples = []
    for frame in range(VIDEO_SECONDS * FPS):
        time = frame / FPS
        hit = next((hit for hit in hits if abs(time - hit) <= SWING_SECONDS), None)
        if hit is None:
            samples.append(BallSample(time, -1.0, -1.0, False))
        else:
            samples.append(BallSample(time, 900 + BALL_SPEED * abs(time - hit), 400.0, True))  # there and back
    return samples


def _track(track_id: int, left: float, start: float, end: float) -> dict[str, object]:
    times = np.arange(start, end, 0.25)
    return {"id": track_id, "group": track_id,
            "samples": [{"t": float(time), "box": [left, 500.0, left + 120, 900.0]} for time in times]}


@dataclass(frozen=True)
class Match:
    """The open video's review folder, and the address the app is served at."""

    review: Path
    address: str

    @property
    def rallies_page(self) -> str:
        return f"{self.address}/edit?video={VIDEO_ID}"

    def saved_touches(self) -> dict[str, object]:
        path = self.review / "touches.json"
        return json.loads(path.read_text()) if path.exists() else {}

    def forget(self, *names: str) -> None:
        for name in names:
            (self.review / name).unlink(missing_ok=True)


@pytest.fixture(scope="session")
def video(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg is not installed")
    path = tmp_path_factory.mktemp("video") / "scrub_proxy.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc=size=640x360:rate={FPS}:duration={VIDEO_SECONDS}",
                    "-f", "lavfi", "-i", f"sine=frequency=440:duration={VIDEO_SECONDS}", "-c:a", "aac",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-g", "10", "-movflags", "+faststart",
                    str(path)], check=True)
    return path


@pytest.fixture
def match(tmp_path: Path, video: Path) -> Iterator[Match]:
    """A match with every step before the rallies done, and one clip of the first player (track 4) left unnamed."""
    review = tmp_path / "library" / "match" / "review"
    review.mkdir(parents=True)
    shutil.copy(video, review / "scrub_proxy.mp4")
    (review / "video_id.txt").write_text(VIDEO_ID)
    (review / "spans.json").write_text(json.dumps(
        {"duration": VIDEO_SECONDS, "spans": [{"start": start, "end": end} for start, end in HITS],
         "reviewed": [{"start": start, "end": end} for start, end in HITS]}))
    (review / "guide.json").write_text(json.dumps({"finished": STEPS_BEFORE_RALLIES}))
    write_ball_track(_ball_track(), review / "ball_track.csv")
    write_court_maps([CourtMap(((200, 1000), (1700, 1000), (1300, 550), (600, 550)), ((400, 300), (1500, 300)))],
                     review / "court.json")
    tracks = [_track(1, 500, 16, 62), _track(2, 850, 5, 62), _track(3, 1200, 5, 62), _track(4, 700, 5, 15)]
    (review / "tracks.json").write_text(json.dumps({"tracks": tracks}))
    write_roster(Roster(PLAYERS, []), review / "roster.json")
    save_frames([], review / "person_detections.npz")  # having colours in it says the players were found
    looks = {track_id: np.eye(FEATURE_DIM, dtype=np.float32)[place] for track_id, place in [(1, 0), (2, 1), (3, 2), (4, 0)]}
    write_track_embeddings(looks, review / "tracks.json", review / "track_embeddings.npz")

    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    session = EditorSession(None, FolderLibrary(tmp_path / "library"))
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(session, port))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield Match(review, f"http://127.0.0.1:{port}")
    server.shutdown()
    server.server_close()


def open_other_video(match: Match) -> Path:
    """Open a second video, as another tab would. Returns its review folder."""
    review = match.review.parent.parent / "other" / "review"
    shutil.copytree(match.review, review)
    (review / "video_id.txt").write_text("other")
    with urlopen(f"{match.address}/edit?video=other") as response:
        response.read()
    return review


@pytest.fixture(scope="session")
def browser() -> Iterator["Browser"]:
    from playwright.sync_api import Error, sync_playwright  # noqa: PLC0415 - an optional extra

    with sync_playwright() as playwright:
        try:
            chrome = playwright.chromium.launch(channel="chrome")
        except Error as error:
            pytest.skip(f"Chrome did not start: {error}")
        yield chrome
        chrome.close()


@pytest.fixture
def page(browser: "Browser") -> Iterator["Page"]:
    context = browser.new_context(viewport={"width": 1440, "height": 800})
    tab = context.new_page()
    tab.set_default_timeout(8000)
    errors: list[str] = []
    tab.on("pageerror", lambda error: errors.append(str(error)))
    yield tab
    context.close()
    # Leaving a page mid-load cancels its play() and its requests, which Chrome reports as errors.
    assert [error for error in errors if "play() request was interrupted" not in error and error != "Failed to fetch"] == []


def boxes_of(page: "Page", selector: str) -> list[dict[str, float]]:
    """Where everything matching is on screen, found and measured at once: every redraw of the court replaces its
    handles, so one looked up first can be gone when it is measured."""
    return page.evaluate("(selector) => [...document.querySelectorAll(selector)].map((part) => part.getBoundingClientRect().toJSON())", selector)
