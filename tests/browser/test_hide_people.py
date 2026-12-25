"""Fitting the court on a picture without people, and going back to the normal one."""

import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np
import pytest
from conftest import VIDEO_SECONDS, Match
from playwright.sync_api import Page, Route, expect

FPS = 5
SIZE = (1280, 720)
FLOOR, WALL, PAINT = (110, 165, 205), (150, 140, 130), (245, 245, 245)
SHIRTS = [(40, 40, 190), (170, 80, 30), (60, 130, 50), (50, 50, 50), (30, 150, 220), (150, 60, 140)]
CORNERS = [(133, 667), (1133, 667), (867, 367), (400, 367)]  # as in conftest's court, at this size
AT = 20.0
BRIGHTNESS_OF_SOMEONE = """() => {
  const box = [SPOT[0] * courtStill.width, SPOT[1] * courtStill.height].map(Math.round);
  return Math.max(...courtStill.getContext('2d').getImageData(...box, 1, 1).data.slice(0, 3));
}"""


def _person_at(person: int, time: float) -> tuple[int, int]:
    """Where someone's feet are: each wanders about the court at their own pace."""
    across = 640 + 330 * np.sin(time / (5 + person) + 2.1 * person)
    return int(across), int(520 + 110 * np.sin(time / (7 - person / 2) + person))


def _picture(time: float) -> np.ndarray:
    picture = np.full((SIZE[1], SIZE[0], 3), FLOOR, dtype=np.uint8)
    picture[:340] = WALL
    cv2.polylines(picture, [np.int32(CORNERS)], True, PAINT, 5, cv2.LINE_AA)
    for left, right in (((299, 452), (967, 452)), ((222, 542), (1044, 542)), ((353, 410), (914, 410))):
        cv2.line(picture, left, right, PAINT, 4, cv2.LINE_AA)
    cv2.rectangle(picture, (267, 200), (1000, 290), (190, 190, 190), 1)
    cv2.line(picture, (267, 200), (1000, 200), PAINT, 6)
    for person, shirt in sorted(enumerate(SHIRTS), key=lambda each: _person_at(each[0], time)[1]):
        x, y = _person_at(person, time)
        cv2.rectangle(picture, (x - 22, y - 60), (x + 22, y), (45, 40, 40), -1)
        cv2.rectangle(picture, (x - 28, y - 130), (x + 28, y - 60), shirt, -1)
        cv2.circle(picture, (x, y - 150), 18, (120, 150, 190), -1)
    return picture


@pytest.fixture(scope="session")
def busy_video(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("busy") / "scrub_proxy.mp4"
    frames = b"".join(_picture(frame / FPS).tobytes() for frame in range(VIDEO_SECONDS * FPS))
    subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{SIZE[0]}x{SIZE[1]}", "-r", str(FPS), "-i", "-",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-g", "5", "-movflags", "+faststart", str(path)],
                   input=frames, check=True)
    return path


@pytest.fixture
def busy_court(page: Page, match: Match, busy_video: Path) -> Page:
    """Fit the court open at a moment with people on it."""
    shutil.copy(busy_video, match.review / "scrub_proxy.mp4")
    page.goto(f"{match.rallies_page}&step=court&t={AT}")
    page.wait_for_function("cameraFound !== null && courtMap !== null && courtStill.width === 1280")
    page.wait_for_timeout(300)  # the bar settles its height, and the picture with it
    return page


def _shirt_brightness(page: Page) -> int:
    x, y = _person_at(3, AT)  # in the dark shirt
    return page.evaluate(BRIGHTNESS_OF_SOMEONE.replace("SPOT", f"[{x / SIZE[0]}, {(y - 95) / SIZE[1]}]"))


def _hide_people(page: Page) -> None:
    page.keyboard.press("h")
    expect(page.locator("#hidePeople")).to_contain_text("Show people")
    expect(page.locator("#courtTime")).to_have_text("People hidden")


@pytest.mark.parametrize("back", [pytest.param("h", id="the same key"), pytest.param(".", id="moving in the video")])
def test_people_are_hidden_until_asked_for_or_moving_on(busy_court: Page, back: str) -> None:
    assert _shirt_brightness(busy_court) < 90
    _hide_people(busy_court)
    assert _shirt_brightness(busy_court) > 120
    busy_court.keyboard.press(back)
    expect(busy_court.locator("#hidePeople")).to_contain_text("Hide people")
    expect(busy_court.locator("#courtTime")).not_to_have_text("People hidden")
    busy_court.wait_for_timeout(200)
    assert _shirt_brightness(busy_court) < 90


def test_a_dot_is_moved_and_saved_on_the_picture_without_people(busy_court: Page, match: Match) -> None:
    before = (match.review / "court.json").read_text()
    _hide_people(busy_court)
    dot = busy_court.locator("#courtLayer [data-place='near left corner'] .handle").bounding_box()
    x, y = dot["x"] + dot["width"] / 2, dot["y"] + dot["height"] / 2
    busy_court.mouse.move(x, y)
    busy_court.mouse.down()
    busy_court.mouse.move(x + 15, y - 5, steps=4)
    busy_court.mouse.up()
    busy_court.wait_for_function("courtSaved")
    assert (match.review / "court.json").read_text() != before
    expect(busy_court.locator("#courtTime")).to_have_text("People hidden")


def test_a_failure_leaves_the_normal_picture_and_can_be_tried_again(busy_court: Page) -> None:
    def fail(route: Route) -> None:
        route.fulfill(status=404)

    busy_court.route("**/api/court/empty*", fail)
    busy_court.keyboard.press("h")
    failed = busy_court.locator("#stageWait .hasFailed")
    expect(failed).to_contain_text("Couldn’t take the people out")
    assert _shirt_brightness(busy_court) < 90
    busy_court.unroute("**/api/court/empty*")
    failed.get_by_role("button", name="Try again").click()
    expect(busy_court.locator("#courtTime")).to_have_text("People hidden")
    expect(busy_court.locator("#stageWait")).to_be_empty()
