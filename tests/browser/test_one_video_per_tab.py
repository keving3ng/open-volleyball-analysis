"""A tab keeps to its own video, and says when another tab has it open too."""

import json

import pytest
from conftest import VIDEO_ID, Match, open_other_video
from playwright.sync_api import Page, expect

ALSO_OPEN = "also open in another tab"


@pytest.mark.parametrize("path", ["/rallies?step=rallies", "/check?step=check", "/people?step=names", "/stats?step=stats"])
def test_a_reload_comes_back_to_the_same_video(page: Page, match: Match, path: str) -> None:
    # Bug: after another video was opened in a second tab, a reload showed that one.
    page.request.get(match.rallies_page)
    everything = {"finished": ["clips", "guesses", "names", "trim"]}
    (match.review / "guide.json").write_text(json.dumps(everything))
    page.goto(match.address + path)
    expect(page.locator(".guide .now")).to_be_visible()
    open_other_video(match)
    page.reload()
    assert page.evaluate("document.documentElement.dataset.video") == VIDEO_ID


def test_the_same_video_in_two_tabs_is_warned_about_in_both(page: Page, match: Match) -> None:
    address = f"{match.rallies_page}&step=clips"
    page.goto(address)
    expect(page.locator(".guide .now")).to_be_visible()
    expect(page.locator(".guide .otherTab")).to_be_hidden()
    second = page.context.new_page()
    second.goto(address)
    second.evaluate("window.refreshGuide()")
    page.evaluate("window.refreshGuide()")
    expect(second.locator(".guide .otherTab")).to_contain_text(ALSO_OPEN)
    expect(page.locator(".guide .otherTab")).to_contain_text(ALSO_OPEN)
    second.close()
    page.evaluate("window.refreshGuide()")
    expect(page.locator(".guide .otherTab")).to_contain_text("Reload before you go on", timeout=8000)
    page.get_by_role("button", name="Reload", exact=True).click()
    expect(page.locator(".guide .now")).to_be_visible()
    expect(page.locator(".guide .otherTab")).to_be_hidden()


def test_going_on_to_another_step_is_not_taken_for_a_second_tab(page: Page, match: Match) -> None:
    page.goto(match.rallies_page)
    page.wait_for_url("**/rallies?*")
    page.goto(f"{match.rallies_page}&step=clips")
    page.wait_for_timeout(500)
    page.evaluate("window.refreshGuide()")
    page.wait_for_timeout(300)
    expect(page.locator(".guide .otherTab")).to_be_hidden()
