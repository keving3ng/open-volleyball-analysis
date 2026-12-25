"""The Teams window: opened from any step, it sorts everyone named into two teams."""

import json
from urllib.request import urlopen

import pytest
from conftest import VIDEO_ID, Match
from playwright.sync_api import Page, expect

STILL = {"t": 5.0, "people": [{"track": 1, "box": [200, 400, 280, 800], "side": "near", "name": "Ana"},
                              {"track": 2, "box": [600, 400, 680, 800], "side": "far", "name": "Zed"},
                              {"track": 9, "box": [900, 400, 980, 800], "side": "far", "name": None}]}
SORTED = {"team": ["Ana"], "opponents": ["Zed"], "positions": {}, "knows_both": False, "players": ["Ana", "Cy", "Zed"],
          "stills": [STILL], "is_saved": False}


def _open(page: Page, match: Match, path: str = "/rallies?step=rallies", **changes: object) -> None:
    page.route("**/api/teams", lambda route: route.fulfill(json=SORTED | changes))
    page.route("**/api/people/still?*", lambda route: route.abort())
    page.goto(f"{match.address}{path}&video={VIDEO_ID}")
    page.get_by_role("button", name="Teams", exact=True).click()
    expect(page.get_by_role("dialog", name="Teams")).to_be_visible()


@pytest.mark.parametrize("path", ["/edit?step=clips", "/people?step=names", "/edit?mode=players&step=guesses", "/rallies?step=rallies", "/stats?step=stats"])
def test_it_opens_from_any_step(page: Page, match: Match, path: str) -> None:
    _open(page, match, path)
    expect(page.locator(".teams .teamSide.ours")).to_contain_text("Your team, near side in this picture (1)")
    page.unroute_all(behavior="wait")


def test_dragging_and_the_arrows_move_people_and_saving_keeps_it(page: Page, match: Match) -> None:
    _open(page, match)
    ours, theirs = page.locator(".teams .teamSide.ours"), page.locator(".teams .teamSide.theirs")
    page.locator(".teams .teamPlayer", has_text="Cy").drag_to(theirs)
    expect(theirs).to_contain_text("Cy")
    page.get_by_role("button", name="Move to the other team: Ana").click()
    page.get_by_role("button", name="Move to your team: Zed").click()
    expect(ours).to_contain_text("Zed")
    expect(page.locator(".teams .teamSide.none")).to_be_hidden()
    expect(page.locator(".teams .who.theirs")).to_contain_text("Ana")
    page.get_by_label("Position of Zed").select_option("setter")
    page.get_by_label("I can name everyone").check()
    with page.expect_navigation():
        page.get_by_role("button", name="Save the teams").click()
    assert json.loads((match.review / "team.json").read_text()) == {
        "team": ["Zed"], "opponents": ["Ana", "Cy"], "positions": {"Zed": "setter"}, "knows_both": True}
    page.unroute_all(behavior="wait")


def test_the_last_position_on_a_team_fills_itself_in_and_only_those_on_a_team_have_one(page: Page, match: Match) -> None:
    six = ["Ana", "Bo", "Cy", "Di", "Ed", "Flo"]
    _open(page, match, team=six, opponents=[], players=[*six, "Zed"],
          positions={"Ana": "setter", "Bo": "outside", "Cy": "outside", "Di": "middle"})
    page.get_by_label("Position of Ed").select_option("middle")
    expect(page.get_by_label("Position of Flo")).to_have_value("opposite")
    expect(page.get_by_label("Position of Zed")).to_have_count(0)
    page.unroute_all(behavior="wait")


def test_the_other_team_is_asked_for_only_when_everyone_can_be_named(page: Page, match: Match) -> None:
    _open(page, match, positions={"Zed": "setter"})
    theirs, position, both = page.locator(".teams .teamSide.theirs"), page.get_by_label("Position of Zed"), page.get_by_label("I can name everyone")
    expect(position).to_have_count(0)
    both.check()
    expect(position).to_have_value("setter")
    both.uncheck()
    page.get_by_role("button", name="Move to your team: Zed").click()
    expect(theirs).to_be_hidden()
    both.check()
    expect(theirs).to_be_visible()
    page.unroute_all(behavior="wait")


def test_keys_do_nothing_to_the_rally_behind_it(page: Page, match: Match) -> None:
    before = match.saved_touches()
    _open(page, match)
    page.keyboard.press("Delete")
    page.keyboard.press("1")
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog", name="Teams")).to_be_hidden()
    assert match.saved_touches() == before
    page.unroute_all(behavior="wait")


@pytest.mark.parametrize("move", [False, True])
def test_keys_do_nothing_behind_it_once_what_had_the_focus_is_gone(page: Page, match: Match, move: bool) -> None:
    # Bug: drawing the teams took away the button with the focus, and Delete then deleted a touch of the rally behind.
    before = match.saved_touches()
    _open(page, match)
    expect(page.locator(".teams .teamSide.ours")).to_contain_text("Ana")
    if move:
        page.get_by_role("button", name="Move to the other team: Ana").click()
    assert page.evaluate("document.activeElement === document.body")
    touches = page.evaluate("items.length")
    page.keyboard.press("Delete")
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog", name="Teams")).to_be_hidden()
    assert page.evaluate("items.length") == touches
    assert match.saved_touches() == before
    page.unroute_all(behavior="wait")


def test_the_server_sorts_those_named_when_no_teams_were_saved(match: Match) -> None:
    match.forget("team.json")
    with urlopen(f"{match.address}/edit?video={VIDEO_ID}") as opened:
        opened.read()
    with urlopen(f"{match.address}/api/teams") as response:
        told = json.load(response)
    assert told["is_saved"] is False
    assert sorted(told["players"]) == told["players"]
    assert set(told["team"]) | set(told["opponents"]) <= set(told["players"])
