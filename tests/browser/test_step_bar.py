"""The bar of steps at the top: the way on stays shut until the step is done."""

import json
import math
from collections.abc import Callable

import pytest
from conftest import VIDEO_ID, Match, boxes_of
from playwright.sync_api import Page, Route, ViewportSize, expect

from vball_footage.court import CourtMap, write_court_maps


def _finished(match: Match, *steps: str) -> None:
    (match.review / "guide.json").write_text(json.dumps({"finished": list(steps)}))


@pytest.mark.parametrize("window", [{"width": 1500, "height": 770}, {"width": 1100, "height": 700}])
def test_every_court_handle_is_in_reach_when_the_court_opens(page: Page, match: Match, window: ViewportSize) -> None:
    # Bug: a near corner far below the picture opened underneath the buttons along the bottom.
    corners = ((190, 2110), (3440, 1210), (950, 770), (220, 780))
    write_court_maps([CourtMap(corners, ((290, 500), (1410, 560)))], match.review / "court.json")
    page.set_viewport_size(window)
    page.goto(f"{match.rallies_page}&step=court")
    page.wait_for_function("courtSaved && document.querySelectorAll('#courtLayer .shown').length > 0")
    # All measured at once: every redraw replaces the handles, so one looked up on its own can be gone.
    room = page.evaluate("""() => {
      const edges = (element) => { const box = element.getBoundingClientRect(); return [box.left, box.top, box.right, box.bottom]; };
      return { handles: [...document.querySelectorAll("#courtLayer circle.shown")].map(edges),
               top: document.querySelector(".guide").getBoundingClientRect().bottom,
               bottom: document.querySelector(".courtBar").getBoundingClientRect().top };
    }""")
    assert len(room["handles"]) >= 8
    for left, top, right, bottom in room["handles"]:
        assert left >= 0
        assert right <= window["width"]
        assert top >= room["top"]
        assert bottom <= room["bottom"]


def test_a_dragged_court_corner_is_saved_without_pressing_anything(page: Page, match: Match) -> None:
    page.goto(f"{match.rallies_page}&step=court")
    expect(page.locator("#courtNote")).to_contain_text("Court saved")
    # The court is drawn again whenever something the page asked for arrives, before or during a drag.
    page.evaluate("setInterval(drawCourt, 1)")
    before = json.loads((match.review / "court.json").read_text())["maps"][0]["corners"]
    place = boxes_of(page, "#courtLayer circle")[0]
    page.mouse.move(place["x"] + place["width"] / 2, place["y"] + place["height"] / 2)
    page.mouse.down()
    page.mouse.move(place["x"] + 40, place["y"] + 30, steps=4)
    expect(page.locator("#courtNote")).not_to_contain_text("Court saved")
    with page.expect_response("**/api/court"):
        page.mouse.up()
    expect(page.locator("#courtNote")).to_contain_text("Court saved")
    after = json.loads((match.review / "court.json").read_text())["maps"][0]["corners"]
    assert math.dist(after[0], before[0]) > 40
    assert all(math.dist(moved, kept) < 40 for moved, kept in zip(after[1:], before[1:], strict=True))


NET_POSTS = [[450, 330], [1470, 330]]
ON_SCREEN = "([x, y]) => { const at = new DOMPoint(x, y).matrixTransform(courtLayer.getScreenCTM()); return [at.x, at.y]; }"


def test_court_step_waits_for_a_saved_court(page: Page, match: Match) -> None:
    match.forget("court.json", "guide.json")
    page.goto(match.rallies_page)  # goes to the first step left to do
    onward = page.get_by_role("button", name="Next: Trim start and end")
    expect(onward).to_be_disabled()
    expect(page.locator(".guide .steps button", has_text="Label rallies")).to_be_disabled()
    expect(page.locator("#courtNote")).to_contain_text("1 of 6")
    for point in NET_POSTS:
        page.mouse.click(*page.evaluate(ON_SCREEN, point))
    page.click("#courtEnough")
    expect(onward).to_be_enabled()
    onward.click()
    page.wait_for_url("**step=trim**")


def test_a_court_saved_while_it_is_still_loading_is_saved(page: Page, match: Match) -> None:
    # Bug: pressed that early, it sent no court at all and said the corners cross.
    def slowly(route: Route) -> None:
        if route.request.method == "GET":
            page.wait_for_timeout(600)
        route.continue_()

    page.route("**/api/court", slowly)
    page.goto(f"{match.rallies_page}&step=court", wait_until="commit")
    page.wait_for_function("typeof courtShown !== 'undefined' && courtShown")
    with page.expect_response(lambda response: response.request.method == "PUT") as answer:
        page.evaluate("saveCourt()")
    assert answer.value.ok


def test_trim_step_waits_for_a_trim_or_nothing_to_trim(page: Page, match: Match) -> None:
    match.forget("guide.json")
    page.route("**/api/guide", lambda route: route.fulfill(json=_untrimmed(route.fetch().json())))
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&panel=trim-start&step=trim")
    expect(page.get_by_role("button", name="Next: Check clips")).to_be_disabled()
    page.unroute("**/api/guide")
    page.get_by_role("button", name="Nothing to trim").click()
    page.wait_for_url("**step=clips**")
    assert "trim" in json.loads((match.review / "guide.json").read_text())["finished"]


def _untrimmed(state: dict) -> dict:
    # Clips that are all settled count as trimmed, and every made-up one is.
    for step in state["steps"]:
        if step["name"] in ("trim", "clips"):
            step["done"] = False
    return state


def test_clips_step_waits_until_every_clip_is_checked(page: Page, match: Match) -> None:
    _finished(match, "trim")
    spans = json.loads((match.review / "spans.json").read_text())
    spans["spans"].append({"start": 65.0, "end": 69.0})  # no ball seen: someone has to look
    (match.review / "spans.json").write_text(json.dumps(spans))
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=clips")
    onward = page.get_by_role("button", name="Next: Name everyone")  # the players are already found
    expect(onward).to_be_disabled()
    page.get_by_role("button", name="Go to the next clip").click()
    page.keyboard.press("l")
    expect(onward).to_be_enabled(timeout=2000)  # at once, not at the bar's next look every 5 seconds


def test_find_step_waits_for_players(page: Page, match: Match) -> None:
    match.forget("guide.json", "person_detections.npz")
    page.goto(match.rallies_page)
    page.wait_for_url("**step=find**")
    expect(page.get_by_role("button", name="Find players", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="Next: Name everyone")).to_be_disabled()


def test_find_step_is_passed_over_once_players_are_found(page: Page, match: Match) -> None:
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=find")
    page.wait_for_url("**/people?*step=names*")
    expect(page.get_by_role("button", name="✓ Find players")).to_be_disabled()


def _finding(state: str, message: str) -> Callable[[Route], None]:
    def answer(route: Route) -> None:
        told = route.fetch().json()
        route.fulfill(json={**told, "find_players": {"state": state, "message": message}})
    return answer


@pytest.mark.parametrize(("state", "message", "value", "shown"), [
    ("running", "Looking for people: 34%, about 12 min left", "34", "about 12 min left"),
    ("running", "Following each person from frame to frame", None, "Then you can name everyone"),
    ("waiting", "", None, "Another video’s players are being found first"),
])
def test_find_step_shows_how_far_it_is(page: Page, match: Match, state: str, message: str, value: str | None, shown: str) -> None:
    match.forget("person_detections.npz")
    page.route("**/api/guide", _finding(state, message))
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=find")
    working = page.get_by_role("status").filter(has=page.locator("progress"))
    expect(working).to_contain_text(shown)
    assert working.locator("progress").get_attribute("value") == value
    expect(page.get_by_role("button", name="Find players", exact=True)).to_have_count(0)
    page.unroute_all(behavior="wait")


def test_going_on_from_the_clips_starts_finding_players(page: Page, match: Match) -> None:
    match.forget("person_detections.npz")
    asked = []
    page.route("**/api/find_players", lambda route: (asked.append(route.request.method), route.fulfill(json={"started": True})))
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=clips")
    page.get_by_role("button", name="Next: Find players").click()
    page.wait_for_url("**step=find**")
    assert asked == ["POST"]


def test_names_step_waits_until_people_are_named(page: Page, match: Match) -> None:
    match.forget("guide.json", "roster.json")
    page.route("**/api/people", lambda route: route.fulfill(json=_one_unnamed_card()))
    page.goto(match.rallies_page)
    page.wait_for_url("**/people?*step=names*")
    page.wait_for_function("window.nobodyLeftToName && cards.length === 1")
    expect(page.get_by_role("button", name="Next: Check guesses")).to_be_disabled()


def test_a_name_typed_without_enter_is_saved_on_leaving_it(page: Page, match: Match) -> None:
    # Bug: it stayed in the box looking saved, and was gone after a reload.
    match.forget("guide.json", "roster.json")
    saved = []
    page.route("**/api/people", lambda route: route.fulfill(json=_one_unnamed_card()) if route.request.method == "GET"
               else (saved.append(route.request.post_data_json), route.fulfill(json={"saved": True})))
    page.goto(match.rallies_page)
    page.wait_for_function("window.nobodyLeftToName && cards.length === 1")
    page.get_by_placeholder("Name").press_sequentially("Sam")
    page.locator("#progress").click()
    expect(page.locator(".card.done")).to_have_count(1)
    assert [answer["name"] for answer in saved] == ["Sam"]


def test_the_next_name_can_be_typed_while_the_last_is_saved(page: Page, match: Match) -> None:
    # Bug: until the save was back, what was typed next was added to the name before.
    match.forget("guide.json", "roster.json")
    two = _one_unnamed_card()
    two["cards"].append({"shirt": None, "name": None, "pictures": [{**two["cards"][0]["pictures"][0], "track": 2, "clips": [2]}]})
    saved = []

    def answer(route: Route) -> None:
        if route.request.method == "GET":
            route.fulfill(json=two)
            return
        saved.append(route.request.post_data_json["name"])
        page.wait_for_timeout(500)
        route.fulfill(json={"saved": True})

    page.route("**/api/people", answer)
    page.goto(match.rallies_page)
    page.wait_for_function("window.nobodyLeftToName && cards.length === 2")
    page.keyboard.type("Ann")
    page.keyboard.press("Enter")
    page.keyboard.type("Bea")
    page.keyboard.press("Enter")
    expect(page.locator(".card.done")).to_have_count(2)
    assert saved == ["Ann", "Bea"]


def test_the_next_step_waits_for_a_name_still_being_saved(page: Page, match: Match) -> None:
    # Otherwise it loads the names without that one, and its first save is refused as made from older names.
    match.forget("guide.json", "roster.json")
    landed = []

    def answer(route: Route) -> None:
        if route.request.method == "GET":
            route.fulfill(json=_one_unnamed_card())
            return
        page.wait_for_timeout(800)
        landed.append(page.url)
        route.fulfill(json={"saved": True})

    page.route("**/api/people", answer)
    page.goto(match.rallies_page)
    page.wait_for_function("window.nobodyLeftToName && cards.length === 1")
    page.get_by_placeholder("Name").press_sequentially("Sam")
    page.get_by_role("button", name="Fit the court").click()
    page.wait_for_url("**step=court**")
    assert "step=names" in landed[0]


def test_leaving_with_a_name_typed_but_not_saved_asks_first(page: Page, match: Match) -> None:
    match.forget("guide.json", "roster.json")
    page.route("**/api/people", lambda route: route.fulfill(json=_one_unnamed_card()))
    page.goto(match.rallies_page)
    page.wait_for_function("window.nobodyLeftToName && cards.length === 1")
    asks = "() => !window.dispatchEvent(new Event('beforeunload', { cancelable: true }))"
    assert not page.evaluate(asks)
    page.get_by_placeholder("Name").press_sequentially("Sam")
    assert page.evaluate(asks)


def test_a_failed_fill_keeps_the_cards_and_what_was_typed(page: Page, match: Match) -> None:
    # Bug: the cards were drawn again, with another video's when a second tab had one open: a name then went to its clips.
    match.forget("guide.json", "roster.json")
    page.route("**/api/people", lambda route: route.fulfill(json=_one_unnamed_card() | {"named": 2}))
    page.goto(match.rallies_page)
    page.wait_for_function("window.nobodyLeftToName && cards.length === 1")
    other = _one_unnamed_card() | {"video": "other-match", "cards": []}
    page.route("**/api/people", lambda route: route.fulfill(json=other) if route.request.method == "GET" else route.fulfill(json={"saved": True}))
    page.route("**/api/people/fill", lambda route: route.fulfill(status=409))
    page.get_by_role("button", name="Fill in the rest").click()
    page.get_by_text("may not have filled in everyone").wait_for()
    assert page.evaluate("cards.length") == 1
    page.route("**/api/people", lambda route: route.fulfill(status=500))
    page.get_by_placeholder("Name").fill("Sam")
    page.get_by_role("button", name="Fill in the rest").click()
    page.get_by_text("Not saved:").wait_for()
    assert page.get_by_placeholder("Name").input_value() == "Sam"


def _people_requests(page: Page, match: Match, first_save_status: int) -> list[tuple[str, dict]]:
    """Open Name everyone with one card. The first answer gets this status; the list fills with what is sent."""
    sent: list[tuple[str, dict]] = []

    def answer(route: Route) -> None:
        if route.request.method == "GET":
            route.fulfill(json=_one_unnamed_card() | {"named": 2})
            return
        is_first = not sent
        sent.append(("answer", route.request.post_data_json))
        route.fulfill(status=first_save_status if is_first else 200, json={"saved": True})

    def fill(route: Route) -> None:
        sent.append(("fill", {}))
        route.fulfill(json={"filled": 3})

    match.forget("guide.json", "roster.json")
    page.route("**/api/people", answer)
    page.route("**/api/people/fill", fill)
    page.goto(match.rallies_page)
    page.wait_for_function("window.nobodyLeftToName && cards.length === 1")
    return sent


@pytest.mark.parametrize("first_save_status", [200, 500])
def test_a_card_set_aside_after_typing_a_name_stays_aside_in_a_fill(page: Page, match: Match, first_save_status: int) -> None:
    # Bug: Fill in the rest took the abandoned name still in the box for one not saved yet, and saved it.
    sent = _people_requests(page, match, first_save_status)
    page.get_by_placeholder("Name").fill("Newbie")
    page.evaluate("""() => {
        [...document.querySelectorAll("button")].find((button) => button.textContent === "Not playing").click();
        document.getElementById("fill").focus();  // as a real click does first
        document.getElementById("fill").click();
    }""")
    page.get_by_text("Filled in 3 clips").wait_for()
    assert [body.get("aside") for kind, body in sent if kind == "answer"] == ["not_player"] * (1 if first_save_status == 200 else 2)
    assert all("name" not in body for _, body in sent)


def test_a_name_entered_just_before_a_fill_is_saved_again_when_its_save_fails(page: Page, match: Match) -> None:
    # Bug: the cards were drawn again after the fill, and the name was in no box and not saved.
    sent = _people_requests(page, match, 500)
    page.get_by_placeholder("Name").fill("Newbie")
    page.evaluate("""() => {
        document.querySelector(".card input").dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", cancelable: true }));
        document.getElementById("fill").focus();  // as a real click does first
        document.getElementById("fill").click();
    }""")
    page.get_by_text("Filled in 3 clips").wait_for()
    assert [(kind, body.get("name")) for kind, body in sent] == [("answer", "Newbie"), ("answer", "Newbie"), ("fill", None)]


def test_a_lost_answer_does_not_stop_the_next_names(page: Page, match: Match) -> None:
    # Bug: the name was saved without the page hearing of it, so every name after it was refused as made from older ones.
    match.forget("guide.json", "roster.json")
    server = {"version": 1}
    refused: list[str] = []

    def answer(route: Route) -> None:
        version = str(server["version"])
        if route.request.method == "GET":
            route.fulfill(json=_one_unnamed_card(), headers={"X-Version": version})
            return
        if route.request.headers["x-version"] != version:
            refused.append(route.request.post_data_json["name"])
            route.fulfill(status=412)
            return
        server["version"] += 1
        if server["version"] == 2:  # noqa: PLR2004 - the first one: saved, but its answer is lost
            route.abort()
            return
        route.fulfill(json={"saved": True}, headers={"X-Version": str(server["version"])})

    page.route("**/api/people", answer)
    page.goto(match.rallies_page)
    page.wait_for_function("window.nobodyLeftToName && cards.length === 1")
    box = page.get_by_placeholder("Name")
    box.fill("Una")
    box.press("Enter")
    page.get_by_text("Not saved:").wait_for()
    box.press("Enter")
    page.wait_for_function("cards[0].answer !== null")
    assert refused == []


def _two_cards(page: Page, match: Match, shirt: str | None = None) -> tuple[list[dict], list[Route]]:
    """Open Name everyone with two cards. Answers are listed; those that set someone aside wait in the second list."""
    sent: list[dict] = []
    held: list[Route] = []
    card = _one_unnamed_card()["cards"][0] | {"shirt": shirt}
    pictures = [{**card["pictures"][0], "track": track, "clips": [track]} for track in (1, 2, 3)]
    cards = [card | {"pictures": pictures[:2]}, card | {"pictures": pictures[2:]}]

    def answer(route: Route) -> None:
        if route.request.method == "GET":
            route.fulfill(json=_one_unnamed_card() | {"cards": cards})
            return
        sent.append(route.request.post_data_json)
        if "aside" in sent[-1]:
            held.append(route)
        else:
            route.fulfill(json={"saved": True})

    match.forget("guide.json", "roster.json")
    page.route("**/api/people", answer)
    page.goto(match.rallies_page)
    page.wait_for_function("window.nobodyLeftToName && cards.length === 2")
    return sent, held


@pytest.mark.parametrize("shirt", [None, "blue"])
def test_setting_a_card_aside_leaves_what_is_typed_on_the_next_one(page: Page, match: Match, shirt: str | None) -> None:
    # Bug: the cursor moved on when the save came back, so half a name was saved; or Other team took the card too.
    sent, held = _two_cards(page, match, shirt)
    with page.expect_request("**/api/people"):
        page.get_by_role("button", name="Other team").first.click()
    box = page.get_by_placeholder("Name").nth(1)
    box.click()
    box.press_sequentially("Rob")
    held.pop().fulfill(json={"saved": True})
    page.wait_for_function("cards[0].answer !== null")
    box.press_sequentially("erto")
    box.press("Enter")
    page.wait_for_function("cards[1].answer !== null")
    assert [body.get("name") for body in sent] == [None, "Roberto"]


def test_splitting_a_card_keeps_the_name_typed_on_it(page: Page, match: Match) -> None:
    # Bug: the name was gone, unsaved.
    _two_cards(page, match)
    page.locator(".pictures img").nth(1).click()
    page.get_by_placeholder("Name").first.fill("Una")
    page.get_by_role("button", name="Split").first.click()
    assert [page.get_by_placeholder("Name").nth(index).input_value() for index in range(3)] == ["Una", "", ""]


def _one_unnamed_card() -> dict:
    picture = {"track": 1, "t": 6.0, "box": [500, 500, 620, 900], "clips": [1], "seconds": 57}
    return {"ready": True, "named": 0, "filled": 0, "names": [], "video": VIDEO_ID, "cards": [{"shirt": None, "name": None, "pictures": [picture]}]}


def test_guesses_step_waits_until_no_pictures_are_left(page: Page, match: Match) -> None:
    _finished(match, "trim", "clips", "names")
    page.route("**/api/stretch*", lambda route: route.abort())  # its pictures need a model to cut people out
    page.goto(match.rallies_page)
    page.wait_for_url("**step=guesses**")
    page.wait_for_function("window.guessPicturesLeft() === 1")
    onward = page.get_by_role("button", name="Next: Label rallies")
    expect(onward).to_be_disabled()
    page.keyboard.press("Enter")  # the picture is them: name it
    page.wait_for_function("window.guessPicturesLeft() === 0")
    expect(onward).to_be_enabled()


@pytest.mark.parametrize(("left", "feet", "asked"), [(900.0, 640.0, 1), (900.0, 900.0, 2), (70.0, 900.0, 1), (1700.0, 900.0, 1)],
                         ids=["across the net", "on the team's side", "past the left line", "past the right line"])
def test_nobody_across_the_net_or_off_the_court_is_guessed_to_be_a_teammate(page: Page, match: Match, left: float, feet: float, asked: int) -> None:
    _finished(match, "trim", "clips", "names")
    tracks = json.loads((match.review / "tracks.json").read_text())
    ana = tracks["tracks"][0]
    seen_at = [sample["t"] for sample in ana["samples"]]
    middle = seen_at[len(seen_at) // 2]
    ana["samples"] = [sample for sample in ana["samples"] if sample["t"] > middle]  # so she can also be the other clip
    likeness = {"id": 5, "group": 5, "samples": [{"t": time, "box": [left, feet - 150, left + 60, feet]} for time in seen_at if time < middle - 1]}
    tracks["tracks"].append(likeness)
    (match.review / "tracks.json").write_text(json.dumps(tracks))
    page.route("**/api/stretch*", lambda route: route.abort())
    page.route("**/api/suggestions*", lambda route: route.fulfill(json={"ready": True, "assign": {}, "ranked": {}, "off_court": [], "choices": {
        "4": [{"player_id": "p1", "name": "Ana Lima", "score": 0.9}], "5": [{"player_id": "p1", "name": "Ana Lima", "score": 0.8}]}}))
    page.goto(match.rallies_page)
    page.wait_for_function("window.guessPicturesLeft && document.querySelectorAll('.reviewTile').length > 0")
    assert page.evaluate("[...document.querySelectorAll('.reviewTile')].length") == asked
    expect(page.locator("#leftOut")).to_be_visible(visible=asked == 1)


def test_a_spectator_can_be_set_aside_among_the_guesses(page: Page, match: Match) -> None:
    _finished(match, "trim", "clips", "names")
    page.route("**/api/stretch*", lambda route: route.abort())
    page.goto(match.rallies_page)
    page.wait_for_function("window.guessPicturesLeft && window.guessPicturesLeft() === 1")
    for changed_mind in ("Someone else", "Other team", "Bad box"):
        page.get_by_role("button", name=changed_mind, exact=True).last.click()
    page.get_by_role("button", name="Not playing", exact=True).last.click()
    page.locator("#guessCommit").click()
    page.wait_for_function("window.guessPicturesLeft() === 0")
    saved = json.loads((match.review / "roster.json").read_text())
    assert saved["not_player"] == [4]
    assert (saved["not_them"], saved["other_team"], saved["bad_boxes"]) == ([], [], [])


def test_rallies_step_waits_for_every_rally(page: Page, match: Match) -> None:
    page.goto(match.rallies_page)
    page.wait_for_url("**/rallies?*step=rallies*")
    page.wait_for_selector("#bar .marker")
    onward = page.get_by_role("button", name="Next: Final check")
    for done in range(3):
        expect(page.locator("#progress")).to_contain_text(f"{done} done")
        expect(onward).to_be_disabled()
        page.click("#touchesDone")
        page.keyboard.press("n")
        page.keyboard.press("1")
    expect(onward).to_be_enabled()


@pytest.mark.parametrize("address", ["/rallies?step=rallies", "/people?step=names"])
def test_a_shut_step_cannot_be_opened_by_its_address(page: Page, match: Match, address: str) -> None:
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=stats")  # opens the video
    page.wait_for_selector(".guide .now")
    match.forget("court.json", "guide.json", "roster.json")  # a step already done stays open
    page.goto(match.address + address, wait_until="commit")  # it is sent on while still loading
    expect(page.locator("#courtSkip")).to_be_visible()
    expect(page.locator(".guide .steps .current")).to_contain_text("Fit the court")


@pytest.mark.parametrize("step", ["edit?step=clips&", "rallies?", "people?", "stats?"])
def test_every_page_says_which_video_it_is_and_leads_back(page: Page, match: Match, step: str) -> None:
    page.goto(f"{match.address}/{step}video={VIDEO_ID}")
    expect(page.locator(".guide .videoName")).not_to_be_empty()
    expect(page.get_by_role("link", name="← Videos")).to_have_count(1)


def test_the_key_for_next_goes_on_only_from_a_finished_step(page: Page, match: Match) -> None:
    match.forget("roster.json")
    _finished(match, "trim")
    path = match.review / "spans.json"
    saved = json.loads(path.read_text())
    path.write_text(json.dumps(saved | {"reviewed": saved["spans"][1:]}))
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=clips")
    expect(page.locator("#clipListTitle")).to_contain_text("1 to check")
    page.keyboard.press("ControlOrMeta+Enter")
    expect(page.locator(".guide .left")).to_have_text("Finish “Check clips” first")
    page.keyboard.press("l")
    expect(page.locator("#nextStep")).to_be_enabled(timeout=2000)
    page.keyboard.press("ControlOrMeta+Enter")
    page.wait_for_url("**/people?*step=names*")


def test_the_key_for_next_saves_a_name_still_being_typed(page: Page, match: Match) -> None:
    asked = []

    def people(route: Route) -> None:
        if route.request.method == "PUT":
            asked.append(route.request.post_data_json["name"])
            route.fulfill(json={"named": 1})
        else:
            route.fulfill(json=_one_unnamed_card())

    page.route("**/api/people", people)
    page.goto(f"{match.address}/people?video={VIDEO_ID}&step=names")
    page.wait_for_function("window.nobodyLeftToName && cards.length === 1")
    page.locator("#cards input").first.fill("Dee Falk")
    expect(page.locator("#nextStep")).to_be_enabled()
    page.keyboard.press("ControlOrMeta+Enter")
    page.wait_for_url("**step=guesses**", wait_until="commit")
    assert asked == ["Dee Falk"]
    page.unroute_all(behavior="wait")


def test_naming_opens_by_itself_when_the_players_are_found(page: Page, match: Match) -> None:
    found = (match.review / "person_detections.npz").read_bytes()
    match.forget("person_detections.npz")
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=find")
    expect(page.get_by_role("button", name="Find players", exact=True)).to_be_visible()
    (match.review / "person_detections.npz").write_bytes(found)
    page.wait_for_url("**/people?*step=names*")


def test_check_guesses_with_nothing_to_check_goes_on_and_can_still_be_opened(page: Page, match: Match) -> None:
    _finished(match, "trim", "clips", "names")
    tracks = json.loads((match.review / "tracks.json").read_text())
    tracks["tracks"] = tracks["tracks"][:3]
    (match.review / "tracks.json").write_text(json.dumps(tracks))
    page.route("**/api/suggestions*", lambda route: route.fulfill(json={"ready": True, "choices": {}, "assign": {}}))
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&mode=players&step=guesses")
    page.wait_for_url("**/rallies?*step=rallies*")
    expect(page.locator(".guide .left")).to_contain_text("No guesses to check")
    page.get_by_role("button", name="✓ Check guesses").click()
    expect(page.locator("#reviewTitle")).to_contain_text("Nothing left to check")
    page.wait_for_timeout(500)
    assert "step=guesses" in page.url
    page.unroute_all(behavior="ignoreErrors")


def test_fill_in_the_rest_goes_once_no_card_is_left(page: Page, match: Match) -> None:
    page.route("**/api/people", lambda route: route.fulfill(json=_one_unnamed_card() | {"named": 3} if route.request.method == "GET" else {"named": 3}))
    page.goto(f"{match.address}/people?video={VIDEO_ID}&step=names")
    expect(page.locator("#fill")).to_be_visible()
    page.get_by_role("button", name="Other team", exact=True).click()
    expect(page.locator("#progress")).to_contain_text("0 of these 1 cards left")
    expect(page.locator("#fill")).to_be_hidden()
