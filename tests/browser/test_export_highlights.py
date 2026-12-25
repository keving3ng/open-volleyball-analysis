"""Export…, Highlights only: what is asked of the server, and what the dialog says about it."""

import json

import pytest
from conftest import VIDEO_SECONDS, Match
from playwright.sync_api import Page, expect

from vball_footage.render_job import RenderJob, RenderStatus

RENDERED = "**/api/render"


@pytest.fixture
def dialog(page: Page, match: Match) -> Page:
    """The Export dialog, open over three clips of about 50 s in all."""
    page.goto(f"{match.rallies_page}&step=clips")
    page.wait_for_function("autoSpans.length === 3")
    page.evaluate("document.getElementById('render').click()")
    expect(page.get_by_role("heading", name="Export video")).to_be_visible()
    return page


def _sent(page: Page) -> dict[str, object]:
    """What pressing Export asks for. Nothing is exported: the request is answered here."""
    page.route(RENDERED, lambda route: route.fulfill(json={"started": True, "state": "idle", "seconds": 0, "message": ""}))
    with page.expect_request(lambda request: request.url.endswith("/api/render") and request.method == "POST") as asked:
        page.locator("#exportStart").click()
    return asked.value.post_data_json


def test_every_clip_is_exported_unless_asked(dialog: Page) -> None:
    expect(dialog.get_by_label("Highlights only")).not_to_be_checked()
    assert _sent(dialog)["highlight_minutes"] == 0


def test_highlights_always_remove_dead_time(dialog: Page) -> None:
    dialog.get_by_label("Keep as is").check()
    dialog.get_by_label("Highlights only").check()
    expect(dialog.get_by_label("Speed up")).to_be_disabled()
    expect(dialog.get_by_label("Keep as is")).to_be_disabled()
    sent = _sent(dialog)
    assert (sent["highlight_minutes"], sent["dead_time"]) == (5, "remove")


def test_turning_highlights_off_brings_the_dead_time_choice_back(dialog: Page) -> None:
    dialog.get_by_label("Speed up").check()
    dialog.get_by_label("Highlights only").check()
    dialog.get_by_label("Highlights only").uncheck()
    expect(dialog.get_by_label("Keep as is")).to_be_enabled()
    sent = _sent(dialog)
    assert (sent["highlight_minutes"], sent["dead_time"]) == (0, "speed")


def test_the_length_is_the_limit_only_when_not_everything_fits(dialog: Page) -> None:
    length = dialog.locator("#exportEstimate")
    dialog.get_by_label("Highlights only").check()
    dialog.locator("#exportMinutes").fill("1")
    expect(length).to_have_text("About 0:50 long")
    dialog.evaluate(f"autoSpans = [{{ start: 0, end: {VIDEO_SECONDS} }}]; renderEstimate()")
    expect(length).to_have_text("Up to 1 minute long")


@pytest.mark.parametrize("minutes", ["", "0", "61"])
def test_minutes_out_of_range_are_not_sent(dialog: Page, minutes: str) -> None:
    dialog.get_by_label("Highlights only").check()
    dialog.locator("#exportMinutes").fill(minutes)
    dialog.locator("#exportStart").click()
    expect(dialog.locator("#exportDialog")).to_be_visible()
    assert dialog.locator("#exportMinutes").evaluate("(input) => input.matches(':invalid')")


@pytest.mark.parametrize(("spans", "said"), [
    pytest.param([{"start": 0, "end": VIDEO_SECONDS}], "Nothing to export: no rally fits in 1 minute.", id="too long"),
    pytest.param([], "Nothing to export: no saved clips.", id="no clips"),
])
def test_it_says_why_there_is_nothing_to_export(page: Page, match: Match, spans: list[dict[str, float]], said: str) -> None:
    (match.review / "spans.json").write_text(json.dumps({"duration": VIDEO_SECONDS, "spans": spans, "reviewed": spans}))
    page.goto(f"{match.rallies_page}&step=clips")
    page.wait_for_function(f"duration > 0 && autoSpans.length === {len(spans)}")
    page.evaluate("document.getElementById('render').click()")
    page.get_by_label("Highlights only").check()
    page.locator("#exportMinutes").fill("1")
    page.locator("#exportStart").click()
    expect(page.locator("#snackbar")).to_have_text(said)


def test_a_player_export_under_way_is_not_blamed_on_the_rallies(dialog: Page, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(RenderJob, "status", lambda _job: RenderStatus("running", 1, 0.0, ""))
    dialog.get_by_label("Highlights only").check()
    dialog.locator("#exportStart").click()
    expect(dialog.locator("#snackbar")).to_contain_text("a player's clips are being exported")
