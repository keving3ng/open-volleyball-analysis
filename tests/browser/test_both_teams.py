"""A game where people on both sides are known by name."""

import json

import pytest
from conftest import VIDEO_ID, Match
from playwright.sync_api import Page, expect

from vball_footage.rally_outcomes import RallyOutcome, write_outcomes
from vball_footage.touches import OTHER_TEAM, Touch, TouchLabels, write_touches


@pytest.fixture
def both(match: Match) -> Match:
    """Cy Dunn (p3) plays for the other team."""
    (match.review / "team.json").write_text(json.dumps({"team": ["Ana Lima", "Bo Chen"], "opponents": ["Cy Dunn"]}))
    return match


def test_the_buttons_are_split_by_team(page: Page, both: Match) -> None:
    page.goto(both.rallies_page)
    expect(page.locator("#choices button .label")).to_have_text(["Ana Lima", "Bo Chen"])
    expect(page.locator("#theirChoices button .label")).to_have_text(["Cy Dunn"])
    expect(page.locator("#theirTitle")).to_be_visible()
    expect(page.locator("#otherTeam")).to_contain_text("Someone else on their team")
    page.keyboard.press("1")  # our serve, so it is theirs to receive
    expect(page.locator("#theirChoices button.guess .label")).to_have_text("Cy Dunn")
    page.keyboard.press("Enter")
    expect(page.locator("#theirChoices button.guess .label")).to_have_text("Cy Dunn")  # the only one of theirs to guess


def test_knowing_everyone_leaves_no_other_team_button(page: Page, both: Match) -> None:
    sheet = {"team": ["Ana Lima", "Bo Chen"], "opponents": ["Cy Dunn"], "knows_both": True}
    (both.review / "team.json").write_text(json.dumps(sheet))
    page.goto(both.rallies_page)
    expect(page.locator("#theirChoices button .label")).to_have_text(["Cy Dunn"])
    expect(page.locator("#otherTeam")).to_be_hidden()
    page.keyboard.press("o")  # does nothing now
    page.keyboard.press("1")
    assert page.evaluate("guessesFor(items[1])").count(OTHER_TEAM) == 0
    page.evaluate("rallies[current].ourSide = 'far'; drawTouch()")
    expect(page.locator("#ourTitle")).to_have_text("Far side")
    expect(page.locator("#theirTitle")).to_have_text("Near side")


def test_with_no_opponent_named_there_is_one_list(page: Page, match: Match) -> None:
    page.goto(match.rallies_page)
    expect(page.locator("#choices button")).to_have_count(3)
    expect(page.locator("#theirTitle")).to_be_hidden()
    expect(page.locator("#otherTeam")).to_have_text("Other team O")


def test_the_first_team_has_the_number_keys_and_the_second_the_row_below(page: Page, both: Match) -> None:
    page.goto(both.rallies_page)
    expect(page.locator("#choices button kbd")).to_have_text(["1", "2"])
    expect(page.locator("#theirChoices button kbd")).to_have_text(["Q"])
    page.keyboard.press("2")
    page.keyboard.press("q")
    page.keyboard.press("3")  # nobody has these
    page.keyboard.press("w")
    assert page.evaluate("items.slice(0, 3).map(({ player }) => player ?? '')") == ["p2", "p3", ""]


def test_substitutes_carry_on_along_their_teams_row(page: Page, both: Match) -> None:
    page.goto(both.rallies_page)
    expect(page.locator("#theirChoices button")).to_have_count(1)
    page.evaluate("""() => {
        const ids = (side, count) => Array.from({ length: count }, (_, index) => `${side}${index}`);
        opponents = new Set(ids("their", 9));
        team = [...ids("our", 10), ...opponents];
        for (const id of team) players[id] = id;
        drawTouch();
    }""")
    keys = "(buttons) => buttons.map((button) => button.querySelector('kbd')?.textContent ?? '')"
    assert page.locator("#choices button").evaluate_all(keys) == [*"123456789", ""]
    assert page.locator("#theirChoices button").evaluate_all(keys) == [*"QWERTYUI", ""]


def test_r_is_a_player_until_the_ending_is_being_picked(page: Page, both: Match) -> None:
    page.goto(both.rallies_page)
    expect(page.locator("#theirChoices button")).to_have_count(1)
    page.evaluate("() => { opponents = new Set(['x', 'y', 'z', 'p3']); team = ['p1', 'p2', ...opponents]; drawTouch(); }")
    page.keyboard.press("r")
    assert page.evaluate("items[0].player") == "p3"
    page.keyboard.press("d")
    page.keyboard.press("q")  # a player's key does nothing by now
    assert page.evaluate("choosingResult && current === 0")
    page.keyboard.press("r")
    page.wait_for_function("rallies[0].how === 'replayed' && current === 1")


TABLES = 2  # attack and setting, then serve, receive and defence


def test_the_match_lists_opponents_under_their_team(page: Page, both: Match) -> None:
    spans = [(span["start"], span["end"]) for span in json.loads((both.review / "spans.json").read_text())["spans"][:2]]
    (start, end), (next_start, next_end) = spans
    touches = [Touch(start + 1, "p1"), Touch(start + 2, "p3"), Touch(start + 3, OTHER_TEAM), Touch(start + 4, "p2")]
    write_touches(TouchLabels([*touches, Touch(next_start + 1, "p1")], spans), both.review / "touches.json")
    outcomes = [RallyOutcome(start, end, "near", "block"), RallyOutcome(next_start, next_end, "far", "serve_error")]
    write_outcomes(outcomes, both.review / "rally_outcomes.json")
    page.goto(f"{both.address}/stats?video={VIDEO_ID}&step=stats&tab=stats")
    expect(page.locator("#players tr.teamName")).to_have_text(["Your team", "Other team"] * TABLES)
    expect(page.locator("#players tbody tr.theirs th")).to_have_text(["Cy Dunn", "Others on their team"] * TABLES)
    page.goto(f"{both.address}/stats?video={VIDEO_ID}&step=stats&player=their_team")
    expect(page.locator('[data-filter="player"]')).to_contain_text("Other team")
    assert page.evaluate("moments.map(({ touch }) => touch.player)") == ["p3", OTHER_TEAM]
