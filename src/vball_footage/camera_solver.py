"""An optional program, installed separately, that works out where the camera stood from a video and its fitted court.

Set OPEN_VOLLEYBALL_CAMERA_SOLVER to a command. After a court is saved it is run as
    COMMAND VIDEO COURT_JSON OUT_JSON --at SECONDS
and writes OUT_JSON as camera_file.py describes, with "trust": "good", "check" or "poor". A good camera is used at once.
Any other is only shown, for a person to compare with the painted lines and turn on. Without the setting, or with the
camera turned off, the court a person fitted is used, as before.

review/camera.json is the camera in use; review/camera_found/ holds the last one found and the court it was found from.
"""

import json
import os
import shlex
import shutil
import subprocess
import threading
from pathlib import Path

import numpy as np

from vball_footage.camera_file import CAMERA_FILE_NAME, SolvedCamera, camera_from
from vball_footage.court import COURT_FILE_NAME, FRAME_HEIGHT, FRAME_WIDTH

SOLVER_SETTING = "OPEN_VOLLEYBALL_CAMERA_SOLVER"
FOUND_DIR_NAME = "camera_found"
LOG_NAME = "solver.log"
FRESH_NAME = "camera_new.json"
GOOD = "good"
MOST_SECONDS = 600
WIDTH, LENGTH, ATTACK = 9.0, 18.0, 3.0  # metres
STEPS = 120  # points along each drawn line
NEAREST = 0.3  # metres in front of the camera: anything nearer can't be drawn

Point = tuple[float, float]


def solver_command() -> list[str]:
    """The command that is set up, or nothing."""
    return shlex.split(os.environ.get(SOLVER_SETTING, ""))


def _read(path: Path) -> tuple[SolvedCamera, str] | None:
    """A camera file's camera, and how far its maker trusts it."""
    try:
        payload = json.loads(path.read_text())
    except (OSError, ValueError):  # not made yet, or cut short
        return None
    camera = camera_from(payload)
    return None if camera is None else (camera, str(payload.get("trust", "")))


def _line_in_picture(camera: SolvedCamera, start: Point, end: Point) -> list[list[float]]:
    """The part of a line on the floor that the camera sees, in pixels."""
    shares = np.linspace(0, 1, STEPS)[:, None]
    floor = np.array(start) + (np.array(end) - np.array(start)) * shares
    x, y, away = camera.matrix() @ np.column_stack([floor, np.zeros(STEPS), np.ones(STEPS)]).T
    ahead = away > NEAREST
    places = camera.bent(np.column_stack([x[ahead], y[ahead]]) / away[ahead, None])
    return [[round(float(px), 1), round(float(py), 1)] for px, py in places if 0 <= px <= FRAME_WIDTH and 0 <= py <= FRAME_HEIGHT]


def court_lines_of(camera: SolvedCamera) -> list[list[list[float]]]:
    """The court's painted lines as this camera would show them."""
    middle = LENGTH / 2
    across = [((0.0, along), (WIDTH, along)) for along in (0.0, middle - ATTACK, middle, middle + ATTACK, LENGTH)]
    along = [((side, 0.0), (side, LENGTH)) for side in (0.0, WIDTH)]
    lines = [_line_in_picture(camera, start, end) for start, end in [*across, *along]]
    return [line for line in lines if len(line) > 1]


def use_found_camera(review: Path, wanted: bool) -> bool:
    """Turn the camera on, or off to go by the fitted court; False when there is none to turn on."""
    used, found = review / CAMERA_FILE_NAME, review / FOUND_DIR_NAME / CAMERA_FILE_NAME
    if wanted:
        if _read(found) is None:
            return False
        shutil.copyfile(found, used)
    elif found.exists():
        used.unlink(missing_ok=True)  # the last one found stays, to be turned on again
    elif used.exists():
        found.parent.mkdir(exist_ok=True)
        used.replace(found)
    return True


def _is_turned_off(review: Path) -> bool:
    """Whether a person turned a good camera off: found ones that good are otherwise in use."""
    found = _read(review / FOUND_DIR_NAME / CAMERA_FILE_NAME)
    return found is not None and found[1] == GOOD and not (review / CAMERA_FILE_NAME).exists()


class CameraJob:
    """One video at a time."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state = "idle"  # "running", "done" or "failed" once started
        self._review: Path | None = None

    def start(self, review: Path, video: Path, at: float) -> bool:
        """False when there is nothing to run, the last camera was found from this same court, or one is being found."""
        command, court, folder = solver_command(), review / COURT_FILE_NAME, review / FOUND_DIR_NAME
        if not command or not court.exists():
            return False
        tried = folder / COURT_FILE_NAME
        with self._lock:
            if self._state == "running" or (tried.exists() and tried.read_bytes() == court.read_bytes()):
                return False
            self._state, self._review = "running", review
        folder.mkdir(exist_ok=True)
        shutil.copyfile(court, tried)
        threading.Thread(target=self._run, args=(command, review, video, at), daemon=True).start()
        return True

    def _run(self, command: list[str], review: Path, video: Path, at: float) -> None:
        """Until one is found from the court as it is now: a court changed meanwhile is started from again."""
        court, tried = review / COURT_FILE_NAME, review / FOUND_DIR_NAME / COURT_FILE_NAME
        is_turned_off = _is_turned_off(review)
        while True:
            found = self._solve(command, review, video, at)
            if not court.exists() or court.read_bytes() == tried.read_bytes():
                break
            shutil.copyfile(court, tried)
        folder = review / FOUND_DIR_NAME
        if found is not None:
            (folder / FRESH_NAME).replace(folder / CAMERA_FILE_NAME)
            if found[1] == GOOD and not is_turned_off:
                use_found_camera(review, wanted=True)
        else:
            tried.unlink(missing_ok=True)  # so saving the same court tries again
        with self._lock:
            self._state = "done" if found is not None else "failed"

    def _solve(self, command: list[str], review: Path, video: Path, at: float) -> tuple[SolvedCamera, str] | None:
        folder = review / FOUND_DIR_NAME
        fresh = folder / FRESH_NAME
        fresh.unlink(missing_ok=True)
        arguments = [str(video.resolve()), str((folder / COURT_FILE_NAME).resolve()), str(fresh.resolve()), "--at", str(at)]
        with (folder / LOG_NAME).open("w") as log:
            try:
                is_run = subprocess.run([*command, *arguments], stdout=log, stderr=subprocess.STDOUT, check=False,
                                        timeout=MOST_SECONDS).returncode == 0
            except (OSError, subprocess.TimeoutExpired) as problem:
                log.write(f"{problem}\n")
                is_run = False
        return _read(fresh) if is_run else None

    def state(self, review: Path) -> dict[str, object]:
        """How the search goes for this video, and the camera to show: the one in use, or else the last one found."""
        with self._lock:
            state = self._state if self._review == review else "idle"
        used = _read(review / CAMERA_FILE_NAME)
        shown = used or _read(review / FOUND_DIR_NAME / CAMERA_FILE_NAME)
        return {"has_solver": bool(solver_command()), "state": state, "used": used is not None,
                "trust": shown[1] if shown else None, "lines": court_lines_of(shown[0]) if shown else []}
