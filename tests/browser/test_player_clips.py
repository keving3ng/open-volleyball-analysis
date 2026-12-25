"""One player's page: the list of their clips in each game, and exporting those clips as one video."""

from typing import TYPE_CHECKING
from urllib.parse import quote

import pytest

pytest.importorskip("playwright")
from conftest import BLOCKED, LONG, SHORT, VIDEO_ID, Match, open_other_video
from playwright.sync_api import expect

from vball_footage.touches import Touch, TouchLabels, write_touches

if TYPE_CHECKING:
    from playwright.sync_api import Page, Route

ANA, BO = "ana lima", "bo chen"
EXPORT_ROUTE = "**/api/player_export"
EXPORT_MS = 60000  # a real export, of a few seconds of a small video
RUNNING = {"player": ANA, "state": "running", "clips": 1, "seconds": 2.0, "message": ""}
DONE = {"player": ANA, "state": "done", "clips": 1, "seconds": 3.0, "message": "/exports/made-up.mp4"}
FAILED = {"player": ANA, "state": "failed", "clips": 1, "seconds": 3.0, "message": "made-up reason"}
IDLE = {"player": "", "state": "idle", "clips": 0, "seconds": 0.0, "message": ""}


def _label(match: Match, checked: list[tuple[float, float]]) -> None:
    """Ana touches the ball twice in the first rally, and Bo once in the last."""
    touches = [Touch(20.0, "p1"), Touch(30.0, "p1"), Touch(59.5, "p2")]
    write_touches(TouchLabels(touches, checked, []), match.review / "touches.json")


def _open(page: "Page", match: Match, player: str) -> None:
    page.goto(f"{match.address}/player?name={quote(player)}")
    expect(page.locator("#exportForm")).to_be_visible()


def _answer_exports(page: "Page", statuses: list[dict[str, object]], started: bool = True) -> list[dict[str, object]]:
    """Stand in for the app's export: each look at it gets the next status, then the last again. Returns what is asked for."""
    asked: list[dict[str, object]] = []
    left = list(statuses)

    def answer(route: "Route") -> None:
        if route.request.method == "POST":
            asked.append(route.request.post_data_json)
            route.fulfill(json={"started": started})
            return
        if not asked:  # the page looks for an earlier export as it opens
            route.fulfill(json=IDLE)
            return
        route.fulfill(json=left.pop(0) if len(left) > 1 else left[0])

    page.route(EXPORT_ROUTE, answer)
    return asked


def test_the_switch_goes_from_clips_touched_to_clips_on_court(page: "Page", match: Match) -> None:
    _label(match, [LONG, BLOCKED, SHORT])
    _open(page, match, ANA)
    clips = page.locator(".clips li")
    expect(clips).to_have_text(["Rally 1 · 0:05 · 2 touches"])
    expect(clips.locator("a")).to_have_attribute("href", f"/edit?video={VIDEO_ID}&t=5")
    page.get_by_label("On court").check()
    expect(clips).to_have_text(["Rally 1 · 0:05 · 2 touches", "Rally 2 · 0:48 · no touches labelled",
                                "Rally 3 · 0:58 · no touches labelled"])


@pytest.mark.parametrize(
    ("checked", "says"),
    [
        pytest.param([], "Touches labelled in 0 of 3 rallies. Not labelled yet.", id="not labelled"),
        pytest.param([LONG], "Touches labelled in 1 of 3 rallies. No touches in the rallies labelled so far.", id="partly labelled"),
        pytest.param([LONG, BLOCKED, SHORT], "Never touched the ball.", id="all labelled"),
    ],
)
def test_an_empty_list_says_whether_the_game_is_labelled(page: "Page", match: Match, checked: list[tuple[float, float]], says: str) -> None:
    write_touches(TouchLabels([], checked, []), match.review / "touches.json")
    _open(page, match, ANA)
    expect(page.locator(".clipsCell")).to_have_text(says)
    expect(page.locator("#exportStart")).to_be_disabled()


def test_the_chosen_games_and_options_are_exported(page: "Page", match: Match) -> None:
    _label(match, [LONG])
    open_other_video(match)
    asked = _answer_exports(page, [RUNNING, RUNNING, RUNNING, DONE])
    _open(page, match, ANA)
    ticks = page.locator(".exportGame")
    expect(ticks).to_have_count(2)
    page.locator(f".exportGame[value='{VIDEO_ID}']").uncheck()
    page.get_by_label("On court").check()
    expect(page.locator(".exportGame:checked")).to_have_count(1)
    page.locator("#exportHeight").select_option("480")
    page.locator("#exportQuality").select_option("small")
    page.locator("#exportFormat").select_option("webm")
    page.locator("#exportPadding").fill("1.5")
    page.locator("#exportStart").click()
    expect(page.locator("#exportStatus")).to_contain_text("Exporting")
    expect(page.locator("#exportStart")).to_be_disabled()
    expect(page.get_by_role("link", name="Download made-up.mp4")).to_be_visible()
    expect(page.locator("#exportStart")).to_be_enabled()
    assert asked == [{"player": ANA, "games": ["other"], "on_court": True, "height": 480, "quality": "small",
                      "format": "webm", "padding_seconds": 1.5, "speed": 4, "dead_time": "remove"}]


def test_nothing_is_exported_with_every_game_unticked(page: "Page", match: Match) -> None:
    _label(match, [LONG])
    _open(page, match, ANA)
    expect(page.locator("#exportStart")).to_be_enabled()
    page.locator(".exportGame").uncheck()
    expect(page.locator("#exportStart")).to_be_disabled()


def test_the_apps_reason_is_shown_when_it_refuses(page: "Page", match: Match) -> None:
    _label(match, [LONG])
    _open(page, match, ANA)
    match.forget("touches.json")  # taken out in another tab since
    page.locator("#exportStart").click()
    expect(page.locator("#exportStatus .hasFailed")).to_contain_text("Not exported. No clips to export.")
    expect(page.locator("#exportStart")).to_be_enabled()


def test_an_export_that_lost_the_race_is_not_followed(page: "Page", match: Match) -> None:
    _label(match, [LONG])
    _answer_exports(page, [DONE], started=False)
    _open(page, match, ANA)
    page.locator("#exportStart").click()
    expect(page.locator("#exportStatus .hasFailed")).to_contain_text("Another export is running")
    expect(page.locator("#exportStatus a")).to_have_count(0)


@pytest.mark.parametrize(
    ("ending", "says"),
    [pytest.param(FAILED, "The export failed", id="failed"), pytest.param(IDLE, "the app was restarted", id="restarted")],
)
def test_an_export_that_did_not_finish_can_be_tried_again(page: "Page", match: Match, ending: dict[str, object], says: str) -> None:
    _label(match, [LONG])
    asked = _answer_exports(page, [ending, DONE])
    _open(page, match, ANA)
    page.locator("#exportStart").click()
    expect(page.locator("#exportStatus .hasFailed")).to_contain_text(says)
    page.locator("#exportStatus").get_by_role("button", name="Try again").click()
    expect(page.locator("#exportStatus a")).to_be_visible()
    assert len(asked) == 2


def test_a_finished_export_is_only_offered_to_its_own_player(page: "Page", match: Match) -> None:
    _label(match, [LONG])
    _answer_exports(page, [DONE])
    _open(page, match, ANA)
    page.locator("#exportStart").click()
    link = page.locator("#exportStatus a")
    expect(link).to_be_visible()
    with page.expect_response(EXPORT_ROUTE):  # theirs is found again
        page.reload()
    expect(link).to_be_visible()
    _open(page, match, BO)
    page.wait_for_timeout(300)
    expect(link).to_have_count(0)


def test_another_players_export_taking_over_is_not_followed(page: "Page", match: Match) -> None:
    _label(match, [LONG])
    _answer_exports(page, [RUNNING, RUNNING | {"player": BO}])  # as Bo's page starts one, in another tab
    _open(page, match, ANA)
    page.locator("#exportStart").click()
    expect(page.locator("#exportStatus")).to_contain_text("Exporting")
    expect(page.locator("#exportStatus .hasFailed")).to_contain_text("Another player’s clips were exported since")
    expect(page.locator("#exportStatus a")).to_have_count(0)


def test_a_real_export_is_downloaded_until_another_replaces_it(page: "Page", match: Match) -> None:
    _label(match, [LONG])
    _open(page, match, BO)
    page.locator("#exportHeight").select_option("480")
    page.locator("#exportStart").click()
    link = page.locator("#exportStatus a")
    expect(link).to_be_visible(timeout=EXPORT_MS)
    with page.expect_download() as download:
        link.click()
    assert download.value.suggested_filename.startswith("bo-chen-")
    assert download.value.path().stat().st_size > 0
    page.route(EXPORT_ROUTE, lambda route: route.fulfill(json=DONE | {"player": ANA}))  # somebody else's, from another browser
    link.click()
    expect(page.locator("#exportStatus .hasFailed")).to_contain_text("can’t be downloaded here any more")
