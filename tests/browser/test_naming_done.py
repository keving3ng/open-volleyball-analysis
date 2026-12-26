"""Finishing Name everyone: Done fills in the rest, waits for the name guesses, and opens Check guesses."""

from conftest import VIDEO_ID, Match
from playwright.sync_api import Page, Route, expect

GUESSES_PAGE = "**/edit?*step=guesses*"


def _name_everyone(page: Page, match: Match, finding: dict[str, object], filled: int = 0) -> list[str]:
    """Open Name everyone with one card to answer. The list fills with the changes asked for."""
    match.forget("guide.json")
    asked: list[str] = []
    picture = {"track": 1, "clips": [1], "t": 6.0, "box": [0, 0, 50, 100], "seconds": 5.0}
    people = {"video": VIDEO_ID, "ready": True, "named": 2, "filled": filled, "names": ["Ana Lima"], "team": ["Ana Lima"],
              "cards": [{"shirt": None, "name": None, "pictures": [picture]}]}

    def cards(route: Route) -> None:
        if route.request.method == "GET":
            route.fulfill(json=people)
            return
        asked.append("answer")
        route.fulfill(json={"saved": True})

    def fill(route: Route) -> None:
        asked.append("fill")
        route.fulfill(json={"filled": 3})

    page.route("**/api/people", cards)
    page.route("**/api/people/fill", fill)
    page.route("**/api/guide", lambda route: route.fulfill(json=route.fetch().json() | finding))
    page.goto(f"{match.address}/people?video={VIDEO_ID}&step=names")
    page.wait_for_function("loaded && cards.length === 1")
    return asked


def _still_looking(message: str) -> dict[str, object]:
    return {"find_players": {"state": "running", "message": message}, "guesses_ready": False}


def test_done_shows_how_far_the_guesses_are_and_opens_them_once_ready(page: Page, match: Match) -> None:
    # Bug: with every card answered, nothing said what came next: Next was off, and only a line of text said why.
    finding = _still_looking("Learning what everyone looks like: 40%, about 2 min left")
    asked = _name_everyone(page, match, finding)
    page.get_by_role("button", name="Other team", exact=True).click()
    expect(page.locator("#done")).to_be_focused()
    page.keyboard.press("Enter")
    waiting = page.get_by_role("heading", name="Getting the guesses ready")
    expect(waiting).to_be_visible()
    expect(page.locator(".guideWaiting progress")).to_have_attribute("value", "40")
    expect(page.locator("#cards")).to_be_hidden()
    assert asked == ["answer", "fill"]
    finding["guesses_ready"] = True  # while the arms are still being looked at
    page.wait_for_url(GUESSES_PAGE, wait_until="commit")
    page.unroute_all(behavior="wait")


def test_back_to_the_names_shows_the_cards_again(page: Page, match: Match) -> None:
    _name_everyone(page, match, _still_looking("Learning what everyone looks like: starting"))
    page.get_by_role("button", name="Other team", exact=True).click()
    page.locator("#done").click()
    page.get_by_role("button", name="Back to the names").click()
    expect(page.locator("#cards")).to_be_visible()
    expect(page.locator(".guideWaiting")).to_have_count(0)
    page.unroute_all(behavior="wait")


def test_next_fills_in_nothing_when_nothing_was_answered(page: Page, match: Match) -> None:
    # Passing through a finished video must not change its names.
    asked = _name_everyone(page, match, {"guesses_ready": True}, filled=5)
    page.get_by_role("button", name="Next: Check guesses").click()
    page.wait_for_url(GUESSES_PAGE, wait_until="commit")
    assert asked == []
    page.unroute_all(behavior="wait")


def test_naming_says_what_is_prepared_meanwhile(page: Page, match: Match) -> None:
    _name_everyone(page, match, _still_looking("Learning what everyone looks like: 40%, about 2 min left"))
    expect(page.locator("body")).to_contain_text("Getting the guesses ready: 40%, about 2 min left")
    page.unroute_all(behavior="wait")


def test_naming_a_card_sends_the_unseen_cards_of_the_other_team_to_the_end(page: Page, match: Match) -> None:
    tracks = list(range(1, 41))
    pictures = [{"track": track, "clips": [track], "t": 6.0, "box": [0, 0, 50, 100], "seconds": 5.0} for track in tracks]
    people = {"video": VIDEO_ID, "ready": True, "named": 0, "filled": 0, "names": [], "team": [], "at_back": [],
              "cards": [{"shirt": None, "name": None, "pictures": [picture]} for picture in pictures]}
    at_back = [track for track in tracks if track % 2]

    def cards(route: Route) -> None:
        if route.request.method == "GET":
            route.fulfill(json=people)
            return
        people["at_back"] = at_back
        route.fulfill(json={"saved": True})

    page.route("**/api/people", cards)
    page.goto(f"{match.address}/people?video={VIDEO_ID}&step=names")
    page.wait_for_function("loaded && cards.length === 40")
    order = "cards.map((card) => tracksOf(card)[0])"
    late = "Bo Chen"
    page.evaluate(f"saveAnswer(cards[34], {{ name: '{late}' }})")
    page.wait_for_function("cards[34].answer")
    first = page.locator("#cards .card input").first
    first.fill("Ana Lima")
    first.press("Enter")
    page.wait_for_function(f"cards.findIndex((card) => card.answer) === 0 && {order}[39] % 2 === 1")
    seen = page.evaluate("cards.filter((card) => card.isSeen).length")
    rest = [track for track in tracks[seen:] if track != 35]
    expected = tracks[:seen] + [t for t in rest if t not in at_back] + [t for t in rest if t in at_back]
    expected.insert(34, 35)
    assert 1 < seen < 30
    assert page.evaluate(order) == expected
    assert page.evaluate("[...document.querySelectorAll('#cards .card')].map((e) => cards.findIndex((c) => c.element === e))") == list(range(40))
    expect(page.locator("#cards .card input").nth(1)).to_be_focused()
    page.unroute_all(behavior="wait")
