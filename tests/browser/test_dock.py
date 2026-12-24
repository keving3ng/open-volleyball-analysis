"""The bar docked on every page while the computer is working on a video."""

import json
from urllib.request import urlopen

import pytest
from conftest import VIDEO_ID, Match
from playwright.sync_api import Page, Route, expect

SEARCHING = {"kind": "players", "video": VIDEO_ID, "name": "2026-08-18 · Run 1 Game 2", "state": "running",
             "message": "Learning what everyone looks like: 42%, about 6 min left", "ended_at": None}
WAITING = {"kind": "players", "video": "next", "name": "Playoffs G1", "state": "waiting", "message": "", "ended_at": None}
READY = {"kind": "players", "video": "ready", "name": "Run 1 Game 1", "state": "done", "message": "Everyone is found", "ended_at": 5.0}


def _processing(page: Page, *jobs: dict[str, object]) -> None:
    page.route("**/api/processing", lambda route: route.fulfill(json={"jobs": list(jobs)}))


def test_nothing_is_docked_while_nothing_is_processed(page: Page, match: Match) -> None:
    with urlopen(f"{match.address}/api/processing") as response:
        assert json.load(response) == {"jobs": []}
    page.goto(f"{match.address}/")
    expect(page.locator(".dock")).to_be_hidden()


@pytest.mark.parametrize("path", ["/", "/players", "/collections", f"/edit?video={VIDEO_ID}&step=clips", f"/people?video={VIDEO_ID}&step=names",
                                  f"/rallies?video={VIDEO_ID}&step=rallies", f"/check?video={VIDEO_ID}&step=check", f"/stats?video={VIDEO_ID}&step=stats"])
def test_every_page_shows_how_far_the_search_is(page: Page, match: Match, path: str) -> None:
    _processing(page, SEARCHING, WAITING)
    page.goto(match.address + path)
    top = page.locator(".dockTop")
    expect(top).to_contain_text("Run 1 Game 2: learning what they look like")
    expect(top).to_contain_text("42%, about 6 min left · +1")
    page.unroute_all(behavior="wait")


def test_opened_it_says_what_each_part_makes_possible_and_stays_open(page: Page, match: Match) -> None:
    _processing(page, SEARCHING, WAITING, READY)
    page.goto(f"{match.address}/")
    page.locator(".dockTop").click()
    dock = page.locator(".dock")
    expect(dock).to_contain_text("✓ Everyone is found: you can name them")
    expect(dock).to_contain_text("● Learning what they look like, then Check guesses opens (42%, about 6 min left)")
    expect(dock).to_contain_text("○ Looking at arms")
    expect(dock.get_by_role("link", name="Run 1 Game 1")).to_have_attribute("href", "/edit?video=ready")
    page.goto(f"{match.address}/players")
    expect(dock).to_contain_text("Waiting in line. It starts by itself.")
    dock.get_by_role("button", name="Hide").click()
    expect(dock).not_to_contain_text("Run 1 Game 1")
    page.unroute_all(behavior="wait")


def test_a_waiting_video_can_be_taken_out_of_the_line(page: Page, match: Match) -> None:
    asked: list[object] = []
    _processing(page, SEARCHING, WAITING)

    def leave(route: Route) -> None:
        asked.append(route.request.post_data_json)
        route.fulfill(json={"left": True})

    page.route("**/api/find_players/leave", leave)
    page.goto(f"{match.address}/")
    page.locator(".dockTop").click()
    page.get_by_role("button", name="Take out of the line").click()
    page.wait_for_timeout(200)
    assert asked == [{"video": "next"}]
    page.unroute_all(behavior="wait")


def test_opening_it_leaves_the_typing_where_it_was(page: Page, match: Match) -> None:
    _processing(page, SEARCHING)
    page.goto(f"{match.address}/players")
    page.evaluate("document.body.prepend(Object.assign(document.createElement('input'), { id: 'typing' }))")
    page.locator("#typing").focus()
    page.locator(".dockTop").click()
    expect(page.locator(".dockJobs")).to_be_visible()
    expect(page.locator("#typing")).to_be_focused()
    page.unroute_all(behavior="wait")
