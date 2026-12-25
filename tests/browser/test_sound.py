"""The volume control: the same on every video, kept between pages, and never in the way of the page's own keys."""

import json
import subprocess
from typing import TYPE_CHECKING

import pytest

pytest.importorskip("playwright")
from conftest import HITS, LONG, VIDEO_ID, Match
from playwright.sync_api import expect

if TYPE_CHECKING:
    from playwright.sync_api import Page

HEARD = "!video.muted && !video.paused"
STATES = "[video.muted, video.volume]"
HOVER_TRIES = 20
OPENING_MS = 250  # the slider slides open in 120


def _go(page: "Page", match: Match, path: str, step: str) -> None:
    if path == "check":  # it opens only with something to check: here, a kill off the serve
        touches = [{"t": time, "player": player} for time, player in zip(HITS[LONG], ["p1", "other_team", "p2", "other_team", "other_team", "p3"], strict=True)]
        spans = [{"start": start, "end": end} for start, end in HITS]
        (match.review / "touches.json").write_text(json.dumps({"touches": touches, "checked": spans}))
        (match.review / "rally_outcomes.json").write_text(json.dumps({"rallies": [span | {"winner": "near", "how": "kill"} for span in spans]}))
    page.goto(f"{match.address}/{path}?video={VIDEO_ID}&step={step}")
    page.wait_for_function("video.readyState >= 2")


def _drag_to(page: "Page", share: float, inside: str = "main") -> None:
    slider = page.locator(f"{inside} .volumeBox input").first
    for _ in range(HOVER_TRIES):  # a page still being laid out can move the speaker from under the mouse
        page.locator(f"{inside} .volumeBox button").first.hover()
        page.wait_for_timeout(OPENING_MS)
        if slider.evaluate("(slider) => slider.getBoundingClientRect().width > 89"):
            break
    else:
        pytest.fail("The volume slider did not open")
    box = slider.bounding_box()
    assert box
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] * share, box["y"] + box["height"] / 2, steps=4)
    page.mouse.up()


def test_the_level_and_mute_are_kept_on_every_page(page: "Page", match: Match) -> None:
    _go(page, match, "rallies", "rallies")
    _drag_to(page, 0.25)
    level = page.evaluate("video.volume")
    assert 0.1 < level < 0.4
    for path, step in [("edit", "clips"), ("edit", "trim"), ("check", "check"), ("stats", "stats"), ("rallies", "rallies")]:
        _go(page, match, path, step)
        page.keyboard.press("Shift")
        expect(page.locator("main .volumeBox button").first).to_be_visible()
        page.mouse.click(2, 2)
        page.evaluate("setInterval(() => { video.playbackRate = 1; })")  # some pages play slowly, which is silent
        page.wait_for_function("!video.muted")
        assert page.evaluate(STATES) == [False, level], step
    page.locator(".player .volumeBox button").click()
    page.reload()
    page.mouse.click(2, 2)
    assert page.evaluate("video.muted")


def test_a_page_opened_afresh_plays_and_is_heard_from_the_first_key(page: "Page", match: Match) -> None:
    # Looks without page.evaluate, which Chrome counts as someone using the page.
    page.add_init_script("""setInterval(() => { const video = document.querySelector("video");
        document.title = video && !video.paused && video.currentTime > 0 ? (video.muted ? "plays muted" : "plays aloud") : "stopped"; }, 50)""")
    page.goto(f"{match.address}/rallies?video={VIDEO_ID}&step=rallies")
    expect(page).to_have_title("plays muted")
    page.wait_for_timeout(1000)
    expect(page).to_have_title("plays muted")
    page.keyboard.press("g")  # the whole rally, at normal speed
    expect(page).to_have_title("plays aloud")


def test_labelling_keys_work_after_the_slider(page: "Page", match: Match) -> None:
    _go(page, match, "rallies", "rallies")
    page.wait_for_function("rallies.length > 0 && items.length > 0")
    _drag_to(page, 0.7)
    page.keyboard.press("ArrowRight")
    page.wait_for_function("focus === 1")
    page.evaluate("stopPlaying(); video.currentTime = 9.5")
    page.wait_for_function("!video.seeking")
    page.keyboard.press("m")
    page.wait_for_function("items.some((item) => Math.abs(item.t - 9.5) < 0.1)")
    page.keyboard.press("g")  # the whole rally, at normal speed: touches loop slowly, which is silent
    page.wait_for_function("!video.muted")
    page.keyboard.press("v")
    assert page.evaluate("video.muted") is True


def test_the_trim_windows_own_keys_work_after_the_slider(page: "Page", match: Match) -> None:
    _go(page, match, "rallies", "rallies")
    page.wait_for_function("rallies.length > 0")
    page.keyboard.press("x")
    page.wait_for_function("trimDialog.open && trimStopAt === null && trimVideo.readyState >= 2 && trimVideo.paused", timeout=10000)
    _drag_to(page, 0.7, "#trimDialog")
    assert page.evaluate("document.activeElement.id") == "trimEnd"
    page.keyboard.press("Space")
    page.wait_for_function("!trimVideo.paused && !trimVideo.muted && video.paused")
    page.keyboard.press("v")
    assert page.evaluate("trimVideo.muted")


@pytest.mark.parametrize(("path", "step"), [("edit", "clips"), ("stats", "stats"), ("check", "check")])
def test_play_and_mute_keys_work_after_the_slider(page: "Page", match: Match, path: str, step: str) -> None:
    _go(page, match, path, step)
    _drag_to(page, 0.7)
    page.keyboard.press("m")
    assert page.evaluate("video.muted")
    page.keyboard.press("m")
    was_paused = page.evaluate("video.paused")
    page.keyboard.press("Space")
    assert page.evaluate("video.paused") is not was_paused


def test_only_speeds_worth_hearing_are_heard(page: "Page", match: Match) -> None:
    _go(page, match, "stats", "stats")
    page.mouse.click(2, 2)
    for rate, is_silent, word in [(2, False, ""), (4, True, "Fast"), (1, False, ""), (0.5, True, "Slow"), (1, False, "")]:
        page.evaluate("(rate) => { video.playbackRate = rate; }", rate)
        page.wait_for_function("(isSilent) => video.muted === isSilent", arg=is_silent)
        expect(page.locator(".volumeBox button")).to_have_text(f"{word}M")
    assert page.evaluate("video.volume") == 0.5


def test_a_video_without_sound_says_so(page: "Page", match: Match) -> None:
    copy = match.review / "scrub_proxy.mp4"
    silent = copy.with_name("silent.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(copy), "-an", "-c:v", "copy", str(silent)], check=True)
    silent.replace(copy)
    _go(page, match, "rallies", "rallies")
    expect(page.locator(".player .volumeBox")).to_have_text("No sound in this video")


def test_match_view_plays_the_copy_when_only_that_has_sound(page: "Page", match: Match) -> None:
    downloads = match.review.parent / "downloads"
    downloads.mkdir()
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(match.review / "scrub_proxy.mp4"), "-an", "-c:v", "copy", str(downloads / "original.mp4")], check=True)
    _go(page, match, "stats", "stats")
    page.mouse.click(2, 2)
    assert page.evaluate("new URL(video.currentSrc).pathname") == "/proxy"
    expect(page.locator(".volumeBox button")).to_be_enabled()
    assert page.evaluate("video.muted") is False
