import json
import shlex
import sys
from pathlib import Path

import pytest
from conftest import Match
from playwright.sync_api import Page, expect

from vball_footage.camera_solver import SOLVER_SETTING

NUMBERS = [1.5, 0.0, 0.0, 1.57, 0.0, 0.0, 4.5, -6.0, 2.0]


def _set_up_stand_in(folder: Path, monkeypatch: pytest.MonkeyPatch, trust: str, seconds: float = 0) -> None:
    script = folder / "stand_in.py"
    script.write_text(f"import json, sys, time\ntime.sleep({seconds})\njson.dump({json.dumps({'p': NUMBERS, 'trust': trust})}, open(sys.argv[3], 'w'))\n")
    monkeypatch.setenv(SOLVER_SETTING, shlex.join([sys.executable, str(script)]))


def test_a_doubtful_court_is_shown_and_used_only_when_asked(page: Page, match: Match, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _set_up_stand_in(tmp_path, monkeypatch, "check")
    page.goto(f"{match.rallies_page}&step=court")
    expect(page.locator("#courtNote")).to_contain_text("Court saved")
    page.evaluate("saveCourt()")
    expect(page.locator("#cameraText")).to_contain_text("too weak to trust", timeout=15000)
    assert page.locator("#courtLayer .cameraLine").count() > 0
    assert not (match.review / "camera.json").exists()
    page.click("#cameraUse")
    expect(page.locator("#cameraUse")).to_have_text("Use my court instead")
    assert (match.review / "camera.json").exists()
    page.click("#cameraUse")
    expect(page.locator("#cameraUse")).to_have_text("Use the green court")
    assert not (match.review / "camera.json").exists()


def test_a_poor_court_is_not_drawn_over_the_picture(page: Page, match: Match, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Regression: green lines from a failed fit crossed the whole picture while the court was being fitted.
    _set_up_stand_in(tmp_path, monkeypatch, "poor")
    page.goto(f"{match.rallies_page}&step=court")
    expect(page.locator("#courtNote")).to_contain_text("Court saved")
    page.evaluate("saveCourt()")
    page.wait_for_function("cameraFound.trust === 'poor' && cameraFound.lines.length > 0", timeout=15000)
    expect(page.locator("#cameraNote")).to_be_hidden()
    assert page.locator("#courtLayer .cameraLine").count() == 0


def test_the_court_step_is_as_before_without_a_solver(page: Page, match: Match, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(SOLVER_SETTING, raising=False)
    page.goto(f"{match.rallies_page}&step=court")
    expect(page.locator("#courtNote")).to_contain_text("Court saved")
    expect(page.locator("#cameraNote")).to_be_hidden()
    assert page.locator("#courtLayer .cameraLine").count() == 0


def test_moving_a_dot_by_key_never_resizes_the_picture(page: Page, match: Match, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Regression: the note about the painted lines came and went after each key, and the whole page jumped with it.
    _set_up_stand_in(tmp_path, monkeypatch, "check", seconds=2)
    page.goto(f"{match.rallies_page}&step=court&t=20")
    expect(page.locator("#courtNote")).to_contain_text("Court saved")
    page.wait_for_function("cameraFound !== null")
    page.evaluate("""() => {
        window.sizes = new Set();
        const look = () => {
            const [picture, note] = [courtStill, document.getElementById("undoCourt")].map((each) => each.getBoundingClientRect());
            sizes.add(`${picture.width} ${picture.top} ${note.top}`);
            requestAnimationFrame(look);
        };
        selectPlace("far left");
        drawCourt();
        showCourtNote();
        setTimeout(look, 300);
    }""")
    page.wait_for_timeout(600)
    page.keyboard.press("w")
    expect(page.locator("#cameraText .selfWork")).to_be_visible(timeout=15000)
    expect(page.locator("#cameraText")).to_contain_text("too weak to trust", timeout=15000)
    page.keyboard.press("s")
    page.wait_for_function("courtSaved")
    assert page.evaluate("sizes.size") == 1
