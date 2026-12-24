"""Name everyone: ticking who is on the team, and what the cards then say."""

import json
from urllib.request import urlopen

from conftest import VIDEO_ID, Match
from playwright.sync_api import Page, Route, expect


def _card(track: int, **guess: object) -> dict:
    picture = {"track": track, "t": float(track), "box": [500, 500, 620, 900], "clips": [track], "seconds": 20}
    return {"shirt": None, "name": None, "pictures": [picture], **guess}


def _open(page: Page, match: Match, people: dict) -> list[dict]:
    """The naming page with these cards; returns the answers it saves, as they come."""
    match.forget("guide.json", "roster.json")
    saved = []

    def answer(route: Route) -> None:
        if route.request.method == "GET":
            route.fulfill(json={"ready": True, "named": 0, "filled": 0, "names": ["Ana Lima", "Bo Chen"], "video": VIDEO_ID,
                                "team": None, "newcomers": [], **people})
            return
        saved.append(route.request.post_data_json)
        route.fulfill(json={"saved": True})

    page.route("**/api/people", answer)
    page.route("**/api/person_picture*", lambda route: route.abort())
    page.goto(f"{match.address}/people?video={VIDEO_ID}&step=names")
    page.wait_for_function("window.nobodyLeftToName && window.nobodyLeftToName() === false")
    return saved


def test_ticking_the_team_saves_it_with_the_video(page: Page, match: Match) -> None:
    _open(page, match, {"cards": [_card(1)]})
    page.get_by_role("button", name="Bo Chen").click()
    page.get_by_placeholder("Someone new").fill("Zoe")
    with page.expect_response("**/api/people/team"):
        page.get_by_role("button", name="Find them").click()
    assert json.loads((match.review / "team.json").read_text()) == {"team": ["Bo Chen", "Zoe"], "opponents": [], "positions": {}, "knows_both": False}
    with urlopen(f"{match.address}/api/people") as response:
        assert json.load(response)["team"] == ["Bo Chen", "Zoe"]


def test_a_teammate_known_from_other_games_only_needs_a_yes(page: Page, match: Match) -> None:
    saved = _open(page, match, {"team": ["Ana Lima"], "cards": [_card(1, name="Ana Lima", from_other_games=True)]})
    expect(page.locator(".card")).to_contain_text("Looks like Ana Lima, from your other games")
    page.get_by_placeholder("Name", exact=True).press("Enter")
    expect(page.locator(".card.done")).to_have_count(1)
    assert [answer["name"] for answer in saved] == ["Ana Lima"]


def test_strangers_are_set_aside_together(page: Page, match: Match) -> None:
    cards = [_card(1, name="Ana Lima", from_other_games=True), _card(2, is_stranger=True), _card(3, is_stranger=True)]
    saved = _open(page, match, {"team": ["Ana Lima"], "cards": cards})
    page.get_by_role("button", name="Set aside the 2 not on your team").click()
    expect(page.locator(".card.aside")).to_have_count(2)
    assert [(answer["tracks"], answer["aside"]) for answer in saved] == [([2], "other_team"), ([3], "other_team")]
    expect(page.locator("#asideStrangers")).to_be_hidden()


def test_a_new_teammate_may_be_one_of_the_strangers(page: Page, match: Match) -> None:
    _open(page, match, {"team": ["Ana Lima", "Zoe"], "newcomers": ["Zoe"], "cards": [_card(1, is_stranger=True), _card(2, is_stranger=True)]})
    expect(page.locator(".card").first).to_contain_text("Zoe, or not on your team")
    expect(page.locator("#asideStrangers")).to_be_hidden()


def test_a_second_click_puts_someone_on_the_other_team(page: Page, match: Match) -> None:
    _open(page, match, {"cards": [_card(1)]})
    page.get_by_role("button", name="Ana Lima").click()
    page.get_by_role("button", name="Bo Chen").click()
    page.get_by_role("button", name="Bo Chen").click()
    expect(page.get_by_role("button", name="Bo Chen")).to_have_text("Bo Chen · other team")
    with page.expect_response("**/api/people/team"):
        page.get_by_role("button", name="Find them").click()
    assert json.loads((match.review / "team.json").read_text()) == {"team": ["Ana Lima"], "opponents": ["Bo Chen"], "positions": {}, "knows_both": False}
