"""Name everyone: finishing a name as it is typed, and guessing who was taken out of a card."""

from urllib.parse import parse_qs, urlsplit

import pytest
from conftest import VIDEO_ID, Match
from playwright.sync_api import Locator, Page, Route, expect

NAMES = ["Ana Lima", "Anders Holm", "Bo Chen"]


def _picture(track: int) -> dict:
    return {"track": track, "t": float(track), "box": [500, 500, 620, 900], "clips": [track], "seconds": 20}


@pytest.fixture
def naming(page: Page, match: Match) -> Page:
    """Two cards: one that looks like Ana with a second person in it, and one of nobody known."""
    match.forget("guide.json", "roster.json")
    cards = [{"shirt": None, "name": "Ana Lima", "pictures": [_picture(1), _picture(2)]},
             {"shirt": None, "name": None, "pictures": [_picture(3)]}]
    people = {"ready": True, "named": 0, "filled": 0, "names": NAMES, "video": VIDEO_ID, "cards": cards}
    page.saved = []

    def answer(route: Route) -> None:
        if route.request.method == "GET":
            route.fulfill(json=people)
            return
        page.saved.append(route.request.post_data_json)
        route.fulfill(json={"saved": True})

    page.offered = {"names": NAMES, "elsewhere": [], "video": VIDEO_ID}
    page.route("**/api/people", answer)
    page.route("**/api/known_names", lambda route: route.fulfill(json=page.offered))
    page.route("**/api/person_picture*", lambda route: route.abort())
    page.goto(f"{match.address}/people?video={VIDEO_ID}&step=names")
    page.wait_for_function("window.nobodyLeftToName && cards.length === 2")
    return page


def _box(page: Page, card: int) -> Locator:
    return page.get_by_placeholder("Name").nth(card)


def _names_saved(page: Page) -> list[str]:
    return [answer["name"] for answer in page.saved]


@pytest.mark.parametrize(("typed", "keys", "saved"), [
    ("b", [], "Bo Chen"),
    ("an", [], "Ana Lima"),
    ("and", [], "Anders Holm"),
    ("an", ["ArrowDown"], "Anders Holm"),
    ("Bo", ["Backspace"], "Bo"),  # someone new whose name starts like another's
    ("Zoe", [], "Zoe"),
])
def test_a_name_is_finished_as_it_is_typed(naming: Page, typed: str, keys: list[str], saved: str) -> None:
    box = _box(naming, 1)
    box.click()
    box.press_sequentially(typed)
    for key in keys:
        box.press(key)
    expect(box).to_have_value(saved)  # what will be saved is what it says
    box.press("Enter")
    expect(naming.locator(".card.done")).to_have_count(1)
    assert _names_saved(naming) == [saved]


def test_a_name_can_be_picked_from_the_list(naming: Page) -> None:
    _box(naming, 1).click()
    expect(naming.get_by_role("option")).to_have_text(NAMES)
    naming.get_by_role("option", name="Bo Chen").click()
    expect(naming.locator(".card.done")).to_have_count(1)
    assert _names_saved(naming) == ["Bo Chen"]


def test_once_everyone_is_named_only_they_are_offered_but_anyone_can_be_typed(naming: Page) -> None:
    naming.offered = {"names": ["Ana Lima"], "elsewhere": ["Anders Holm", "Bo Chen"], "video": VIDEO_ID}
    with naming.expect_response("**/api/known_names"):
        _box(naming, 0).press("Enter")
    _box(naming, 1).click()
    expect(naming.get_by_role("option")).to_have_text(["Ana Lima"])
    _box(naming, 1).press_sequentially("bo chen")
    expect(naming.get_by_role("option")).to_have_count(0)
    _box(naming, 1).press("Enter")
    expect(naming.locator(".card.done")).to_have_count(2)
    assert _names_saved(naming) == ["Ana Lima", "Bo Chen"]  # as spelled in their other games


def _choices(*scores: tuple[str, float]) -> list[dict]:
    return [{"player_id": name, "name": name, "score": score} for name, score in scores]


def _take_out_second(page: Page) -> None:
    page.locator(".card").first.locator("img").nth(1).click()
    page.get_by_role("button", name="Split").first.click()
    expect(page.locator(".card")).to_have_count(3)


def test_whoever_is_taken_out_of_a_card_gets_a_guess(naming: Page) -> None:
    def suggest(route: Route) -> None:
        assert parse_qs(urlsplit(route.request.url).query)["start"] == ["2"]
        # Ana is who they were just taken out of.
        route.fulfill(json={"ready": True, "ranked": {"2": _choices(("Ana Lima", 0.9), ("Bo Chen", 0.6), ("Anders Holm", 0.2))}})

    naming.route("**/api/suggestions*", suggest)
    _take_out_second(naming)
    expect(_box(naming, 1)).to_have_value("Bo Chen")
    expect(naming.locator(".card").nth(1)).to_contain_text("Looks like Bo Chen")
    assert _names_saved(naming) == []  # a guess, until Enter


def test_a_guess_comes_once_there_is_someone_to_guess(naming: Page) -> None:
    named = {"2": []}
    naming.route("**/api/suggestions*", lambda route: route.fulfill(json={"ready": True, "ranked": named}))
    _take_out_second(naming)
    expect(_box(naming, 1)).to_have_value("")
    named["2"] = _choices(("Bo Chen", 0.6))
    _box(naming, 2).fill("Bo Chen")
    _box(naming, 2).press("Enter")
    expect(_box(naming, 1)).to_have_value("Bo Chen")


def test_a_guess_never_replaces_what_was_typed(naming: Page) -> None:
    waiting = []
    naming.route("**/api/suggestions*", waiting.append)
    with naming.expect_request("**/api/suggestions*"):
        _take_out_second(naming)
    _box(naming, 1).press_sequentially("Zoe")
    waiting[0].fulfill(json={"ready": True, "ranked": {"2": _choices(("Bo Chen", 0.6))}})
    naming.evaluate("() => new Promise((next) => setTimeout(next, 100))")
    expect(_box(naming, 1)).to_have_value("Zoe")
