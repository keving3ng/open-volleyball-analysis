"""Naming both teams from one still at the top of Name everyone."""

import json

from conftest import VIDEO_ID, Match
from playwright.sync_api import Page, Route, expect


def _card(track: int) -> dict:
    return {"shirt": None, "name": None, "pictures": [{"track": track, "t": 1.0, "box": [500, 500, 620, 900], "clips": [track, track + 10], "seconds": 20}]}


def _person(track: int, left: int, side: str, name: str | None = None) -> dict:
    return {"track": track, "box": [left, 400, left + 80, 800], "side": side, "name": name}


FIRST = {"t": 5.0, "people": [_person(1, 200, "near"), _person(2, 600, "far"), _person(9, 900, "near")]}
SECOND = {"t": 90.0, "people": [_person(11, 300, "far"), _person(12, 700, "near")]}  # the same two, by their other clips


def _open(page: Page, match: Match, *stills: dict, **people: object) -> list[dict]:
    match.forget("guide.json", "roster.json", "team.json")
    saved = []

    def answer(route: Route) -> None:
        if route.request.method == "GET":
            route.fulfill(json={"ready": True, "named": 0, "filled": 0, "names": ["Ana Lima"], "video": VIDEO_ID, "team": None,
                                "newcomers": [], "cards": [_card(1), _card(2)], **people})
            return
        saved.append(route.request.post_data_json)
        route.fulfill(json={"saved": True})

    page.route("**/api/people", answer)
    page.route("**/api/people/stills", lambda route: route.fulfill(json={"stills": stills}))
    page.route("**/api/people/still?*", lambda route: route.abort())
    page.route("**/api/person_picture*", lambda route: route.abort())
    page.goto(f"{match.address}/people?video={VIDEO_ID}&step=names")
    page.wait_for_function("window.nobodyLeftToName && window.nobodyLeftToName() === false")
    return saved


def _sheet(match: Match) -> dict:
    return json.loads((match.review / "team.json").read_text())


def _name(page: Page, name: str) -> None:
    with page.expect_response("**/api/people/team"):
        page.keyboard.type(name)
        page.keyboard.press("Enter")


def test_typing_names_down_the_picture_names_the_cards_and_both_teams(page: Page, match: Match) -> None:
    saved = _open(page, match, FIRST, knows_both=True)
    expect(page.get_by_label("Name of person 1")).to_be_focused()
    for name in ("Ana Lima", "Zed", "Cy"):
        _name(page, name)
    assert [(answer["name"], answer["tracks"]) for answer in saved] == [("Ana Lima", [1, 11]), ("Zed", [2, 12]), ("Cy", [9])]
    assert _sheet(match) == {"team": ["Ana Lima", "Cy"], "opponents": ["Zed"], "positions": {}, "knows_both": True}
    with page.expect_response("**/api/people/team"):
        page.get_by_label("Position of Zed").select_option("setter")
    assert _sheet(match)["positions"] == {"Zed": "setter"}


def test_swapping_sides_moves_everyone_named_to_the_other_team(page: Page, match: Match) -> None:
    _open(page, match, FIRST)
    _name(page, "Ana Lima")
    with page.expect_response("**/api/people/team"):
        page.get_by_role("button", name="Far side").click()
    assert _sheet(match) == {"team": [], "opponents": ["Ana Lima"], "positions": {}, "knows_both": False}


def test_another_picture_knows_who_was_named_and_that_the_teams_changed_sides(page: Page, match: Match) -> None:
    _open(page, match, FIRST, SECOND)
    _name(page, "Ana Lima")
    page.locator("#lineupNext").click()
    expect(page.locator("#lineupOurs input")).to_have_value("Ana Lima")
    expect(page.get_by_role("button", name="Far side")).to_have_attribute("aria-pressed", "true")


def test_the_side_picked_for_my_team_stays_on_another_picture_and_after_a_reload(page: Page, match: Match) -> None:
    _open(page, match, FIRST, SECOND)
    far = page.get_by_role("button", name="Far side")
    with page.expect_response("**/api/people/team"):
        far.click()
    page.locator("#lineupNext").click()
    expect(far).to_have_attribute("aria-pressed", "true")
    page.reload()
    expect(far).to_have_attribute("aria-pressed", "true")
    page.goto(f"{match.address}/people?step=names")
    expect(far).to_have_attribute("aria-pressed", "true")


def test_a_corrected_name_leaves_the_team_list(page: Page, match: Match) -> None:
    saved = _open(page, match, FIRST)
    _name(page, "Wrong")
    page.get_by_role("button", name="Wrong", exact=True).first.click()
    _name(page, "Right")
    assert _sheet(match)["team"] == ["Right"]
    assert [answer["name"] for answer in saved] == ["Wrong", "Right"]


def test_a_corrected_name_keeps_the_position(page: Page, match: Match) -> None:
    _open(page, match, FIRST)
    _name(page, "Wrong")
    with page.expect_response("**/api/people/team"):
        page.get_by_label("Position of Wrong").select_option("middle")
    page.get_by_role("button", name="Wrong", exact=True).first.click()
    _name(page, "Right")
    assert _sheet(match)["positions"] == {"Right": "middle"}


def test_correcting_a_name_someone_else_has_leaves_them_their_team_and_position(page: Page, match: Match) -> None:
    _open(page, match, FIRST)
    _name(page, "Ana Lima")
    with page.expect_response("**/api/people/team"):
        page.get_by_label("Position of Ana Lima").select_option("setter")
    page.get_by_label("Name of person 3").click()
    _name(page, "Ana Lima")
    page.get_by_role("button", name="Ana Lima", exact=True).nth(1).click()
    _name(page, "Cy")
    sheet = _sheet(match)
    assert sorted(sheet["team"]) == ["Ana Lima", "Cy"]
    assert sheet["positions"] == {"Ana Lima": "setter"}


def test_a_position_puts_someone_named_before_on_the_team_they_stand_with_so_it_is_kept(page: Page, match: Match) -> None:
    named = {"t": 5.0, "people": [_person(1, 200, "near", "Ana Lima"), _person(2, 600, "far", "Zed")]}
    _open(page, match, named, knows_both=True)
    with page.expect_response("**/api/people/team"):
        page.get_by_label("Position of Zed").select_option("setter")
    assert _sheet(match) == {"team": [], "opponents": ["Zed"], "positions": {"Zed": "setter"}, "knows_both": True}
    expect(page.get_by_label("Position of Zed")).to_be_focused()


SIX = ["Ana", "Bo", "Cy", "Di", "Ed", "Flo"]


def test_the_last_positions_on_a_team_fill_themselves_in_and_change_with_what_is_said(page: Page, match: Match) -> None:
    six = {"t": 5.0, "people": [_person(track, 100 * track, "near", name) for track, name in enumerate(SIX, start=1)]}
    said = {"Ana": "setter", "Bo": "outside", "Cy": "outside", "Di": "middle"}
    _open(page, match, six, team=SIX, positions=said)
    expect(page.get_by_label("Position of Ed")).to_have_value("")  # a middle and an opposite are left: either could be either
    with page.expect_response("**/api/people/team"):
        page.get_by_label("Position of Ed").select_option("middle")
    expect(page.get_by_label("Position of Flo")).to_have_value("opposite")
    expect(page.get_by_label("Position of Flo")).to_have_class("positionFollows")
    assert _sheet(match)["positions"] == said | {"Ed": "middle"}  # only what was said is saved
    with page.expect_response("**/api/people/team"):
        page.get_by_label("Position of Ed").select_option("opposite")
    expect(page.get_by_label("Position of Flo")).to_have_value("middle")
    expect(page.get_by_label("Position of Ana")).to_have_value("setter")


def test_positions_follow_only_when_one_kind_is_left_for_six(page: Page, match: Match) -> None:
    _open(page, match)
    cases = [
        ({"Ana": "setter", "Bo": "opposite", "Cy": "middle", "Di": "middle"}, 6, {"Ed": "outside", "Flo": "outside"}),
        ({"Ana": "setter", "Bo": "opposite", "Cy": "middle", "Di": "libero"}, 6, {"Ed": "outside", "Flo": "outside"}),
        ({"Ana": "setter"}, 6, {}),
        ({"Ana": "setter", "Bo": "setter", "Cy": "opposite", "Di": "middle", "Ed": "middle"}, 6, {}),  # not this line-up
        ({"Ana": "setter", "Bo": "opposite", "Cy": "middle", "Di": "middle"}, 7, {}),  # someone is a substitute
    ]
    for said, size, follows in cases:
        assert page.evaluate("([names, said, size]) => window.playerPositions.following(names, said, size)", [SIX, said, size]) == follows


def test_the_list_of_names_leaves_the_close_up_in_view(page: Page, match: Match) -> None:
    _open(page, match, FIRST, names=[f"Player {number}" for number in range(12)])
    page.get_by_label("Name of person 1").click()
    names, close_up = page.locator("#lineupOurs [role=listbox]").first, page.locator("#lineupCloseUp")
    expect(names).to_be_visible()
    expect(close_up).to_be_visible()
    shown, picture = names.bounding_box(), close_up.bounding_box()
    assert shown is not None and picture is not None
    assert picture["y"] + picture["height"] <= shown["y"]


def test_people_named_before_are_put_on_their_teams_in_one_click(page: Page, match: Match) -> None:
    named = {"t": 5.0, "people": [_person(1, 200, "near", "Ana Lima"), _person(2, 600, "far", "Zed"), _person(9, 900, "near")]}
    _open(page, match, named)
    with page.expect_response("**/api/people/team"):
        page.get_by_role("button", name="These teams are right (2 not on a team yet)").click()
    assert _sheet(match) == {"team": ["Ana Lima"], "opponents": ["Zed"], "positions": {}, "knows_both": False}
    expect(page.locator("#lineupKeep")).to_be_hidden()


def test_no_still_shows_no_panel(page: Page, match: Match) -> None:
    _open(page, match)
    expect(page.locator("#lineup")).to_be_hidden()


def test_knowing_just_my_team_asks_only_for_them_and_sets_the_others_aside_together(page: Page, match: Match) -> None:
    saved = _open(page, match, FIRST)
    _name(page, "Ana Lima")
    expect(page.get_by_label("Name of person 3")).to_be_focused()  # past the one across the net
    page.get_by_role("button", name="Set aside the 1 on the other team").click()
    expect(page.locator("#lineupAside")).to_be_hidden()
    assert saved[-1]["tracks"] == [2, 12] and saved[-1]["aside"] == "other_team"


def test_knowing_both_teams_is_kept_and_leaves_no_way_to_call_someone_a_stranger(page: Page, match: Match) -> None:
    _open(page, match, FIRST)
    with page.expect_response("**/api/people/team"):
        page.get_by_role("button", name="Both teams").click()
    assert _sheet(match)["knows_both"] is True
    expect(page.locator("#lineupTheirsTitle")).to_have_text("Far side team")
    expect(page.locator("#lineupSides")).to_be_hidden()
    expect(page.locator(".card").first.get_by_role("button", name="Other team")).to_be_hidden()


def test_guesses_from_the_runs_other_game_show_as_guesses_and_are_saved_only_by_enter(page: Page, match: Match) -> None:
    cards = [_card(1) | {"name": "Bo Chen", "from_other_games": True}, _card(2) | {"name": "Ana Lima", "from_other_games": True}]
    people = [_person(1, 200, "near"), _person(2, 600, "far"), _person(9, 900, "near") | {"guess": "Cy Dunn"}]
    saved = _open(page, match, {"t": 5.0, "people": people}, knows_both=True, cards=cards, run_team=["Ana Lima"])
    expect(page.locator("#lineupOursTitle")).to_have_text("Far side team")  # where Ana, on your team in the other game, stands
    expect(page.locator(".lineup .person.isGuess")).to_have_text(["Bo Chen?", "Ana Lima?", "Cy Dunn?"])
    assert saved == []
    page.get_by_label("Name of person 1").click()
    with page.expect_response("**/api/people/team"):
        page.keyboard.press("Enter")
    assert [answer["name"] for answer in saved] == ["Bo Chen"]
    expect(page.locator(".lineup .person.isGuess")).to_have_text(["Ana Lima?", "Cy Dunn?"])
    assert _sheet(match) == {"team": [], "opponents": ["Bo Chen"], "positions": {}, "knows_both": True}


def test_just_my_team_shows_no_fields_for_the_other_team_and_both_teams_brings_them_back(page: Page, match: Match) -> None:
    _open(page, match, FIRST, knows_both=True, names=["Ana Lima", "Bo Chen"], opponents=["Bo Chen"])
    page.get_by_label("Name of person 2").fill("Half Typ")
    with page.expect_response("**/api/people/team"):
        page.get_by_role("button", name="Just my team").click()
    expect(page.locator("#lineupTheirsTitle")).to_be_hidden()
    expect(page.get_by_label("Name of person 2")).to_have_count(0)
    expect(page.locator("#lineupOurs input")).to_have_count(2)
    expect(page.locator(".lineup .person.theirs")).to_be_disabled()
    expect(page.locator("#lineupCloseUp")).to_be_hidden()  # it showed the one whose field went
    expect(page.locator("#teamSummary")).not_to_contain_text("Bo Chen")
    expect(page.locator("#teamNames button", has_text="Bo Chen")).to_have_count(0)
    assert _sheet(match)["opponents"] == ["Bo Chen"]
    with page.expect_response("**/api/people/team"):
        page.get_by_role("button", name="Both teams").click()
    expect(page.get_by_label("Name of person 2")).to_have_value("Half Typ")
    expect(page.locator("#teamSummary")).to_contain_text("Other team: Bo Chen")


def test_with_just_my_team_a_second_click_only_takes_someone_off_it(page: Page, match: Match) -> None:
    _open(page, match, FIRST)
    page.locator("#team").evaluate("(panel) => { panel.open = true; }")
    name = page.locator("#teamNames button", has_text="Ana Lima")
    name.click()
    expect(name).to_have_attribute("aria-pressed", "true")
    name.click()
    expect(name).to_have_text("Ana Lima")
    expect(name).to_have_attribute("aria-pressed", "false")


def test_emptying_a_name_box_takes_the_name_off(page: Page, match: Match) -> None:
    saved = _open(page, match, FIRST)
    _name(page, "Ana Lima")
    box = page.get_by_label("Name of person 1")
    box.fill("")
    with page.expect_response("**/api/people/team"):
        box.press("Enter")
    assert "name" not in saved[-1] and saved[-1]["tracks"] == [1, 11]
    expect(box).to_have_value("")
    assert _sheet(match)["team"] == []
