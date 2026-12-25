"""Match view: what is picked is listed and plays one after another, and every number opens what it counts."""

import json

import numpy as np
import pytest
from conftest import BLOCKED, HITS, LONG, SHORT, VIDEO_ID, Match
from playwright.sync_api import Page, expect

from vball_footage.body_poses import BodyPoses, write_body_poses
from vball_footage.clothing import PARTS, write_colours

SPANS = [{"start": start, "end": end} for start, end in (LONG, BLOCKED, SHORT)]
NOW = "video.currentTime"


def _label(match: Match) -> None:
    """Our kill, then our ace and our serve error, both served by p1."""
    players = {LONG: ["p1", "other_team", "p2", "p1", "other_team", "p3"], BLOCKED: ["p1", "other_team"], SHORT: ["p1"]}
    touches = [{"t": time, "player": player} for span, names in players.items() for time, player in zip(HITS[span], names, strict=False)]
    (match.review / "touches.json").write_text(json.dumps({"touches": touches, "checked": SPANS}))
    results = [("near", "kill"), ("near", "ace"), ("far", "serve_error")]
    (match.review / "rally_outcomes.json").write_text(json.dumps(
        {"rallies": [span | {"winner": winner, "how": how} for span, (winner, how) in zip(SPANS, results, strict=True)]}))


def _open(page: Page, match: Match, picked: str = "") -> Page:
    page.goto(f"{match.address}/stats?video={VIDEO_ID}&step=stats{picked}")
    page.wait_for_function("match && video.readyState > 1 && !video.seeking")
    return page


@pytest.fixture
def view(page: Page, match: Match) -> Page:
    _label(match)
    return _open(page, match)


def _pick(page: Page, row: str, label: str) -> None:
    page.locator(f"[data-filter={row}]").get_by_role("button", name=label, exact=True).click()


def test_every_number_opens_the_moments_it_counts(view: Page) -> None:
    view.click("#statsTab")
    cells = view.locator("[data-cell]:enabled").evaluate_all("cells => cells.map((cell) => [cell.dataset.cell, cell.textContent])")
    assert len(cells) > 8
    for cell, count in cells:
        view.click("#statsTab")
        view.click(f"[data-cell='{cell}']")
        expect(view.locator("#moments li")).to_have_count(int(count))
        expect(view.locator("#momentsTab")).to_have_text(f"Moments ({count})")


def test_a_player_and_a_touch_together_narrow_the_list(view: Page) -> None:
    expect(view.locator("#momentsTab")).to_have_text("Rallies (3)")
    _pick(view, "player", "Ana Lima")
    expect(view.locator("#moments li")).to_have_count(4)
    _pick(view, "kind", "Serves")
    expect(view.locator("#moments li")).to_have_count(3)
    _pick(view, "result", "Lost")
    expect(view.locator("#moments li")).to_contain_text(["Ana Lima: serve error"])
    expect(view.locator("[data-filter=kind]").get_by_role("button", name="Kills", exact=True)).to_be_disabled()
    view.click("#clear")
    expect(view.locator("#momentsTab")).to_have_text("Rallies (3)")


def test_what_matches_plays_one_after_another_and_stops_after_the_last(view: Page) -> None:
    view.evaluate("window.played = []; const inner = playStretch; playStretch = (index, ...rest) => { played.push(index); inner(index, ...rest); }")
    _pick(view, "player", "Ana Lima")
    _pick(view, "kind", "Serves")
    view.evaluate("played.length = 0; video.playbackRate = 8; togglePlay()")
    view.wait_for_function("video.paused && playingStretch === 2 && video.currentTime > 60", timeout=15000)
    assert view.evaluate("played") == [1, 2]
    assert view.evaluate("stretches.length") == 3


def test_touches_close_together_play_as_one(view: Page) -> None:
    _pick(view, "player", "Our team")
    first = view.evaluate("moments.filter((moment) => moment.rally.number === 1).map((moment) => moment.stretch)")
    assert first == [0, 1, 2, 3]
    view.evaluate("match.rallies[0].touches[3].t = 13; applyFilters({})")
    assert view.evaluate("moments.filter((moment) => moment.rally.number === 1).map((moment) => moment.stretch)") == [0, 1, 1, 2]


def test_a_click_on_the_timeline_plays_on_from_there(view: Page) -> None:
    _pick(view, "player", "Bo Chen")
    box = view.locator("#timeline").bounding_box()
    assert box is not None
    view.mouse.click(box["x"] + box["width"] * 0.75, box["y"] + 5)  # rally 1, long after Bo's touch
    view.wait_for_function(f"!video.seeking && {NOW} > 30")
    expect(view.locator("#playing")).to_have_text("Playing on from where you clicked")
    view.keyboard.press("Space")
    view.wait_for_timeout(700)
    assert 30 < view.evaluate(NOW) < 45  # not pulled back to the list
    view.click("#backToList")
    view.wait_for_function(f"!video.seeking && {NOW} < 15")
    expect(view.locator("#playing")).to_contain_text("Moment 1 of 1")


def test_a_reload_keeps_what_was_picked(view: Page) -> None:
    _pick(view, "player", "Ana Lima")
    for _ in range(3):
        view.keyboard.press("ArrowRight")
    expect(view.locator("#scoreNow")).to_contain_text("Rally 3")
    view.reload()
    expect(view.locator("#moments li")).to_have_count(4)
    expect(view.locator("#scoreNow")).to_contain_text("Rally 3")


def test_a_video_without_labels_still_plays(page: Page, match: Match) -> None:
    _open(page, match)
    expect(page.locator("#moments li")).to_have_count(3)
    expect(page.locator("#filters")).to_contain_text("once rallies are labelled")
    page.locator("#points button").nth(2).click()
    page.wait_for_function(f"!video.paused && {NOW} >= 58")


def test_a_labelled_video_opens_to_watch_from_the_home_page(page: Page, match: Match) -> None:
    # Its Final check can still have problems left: that is what the button is for.
    _label(match)
    page.goto(match.address)
    expect(page.locator(".card .next")).to_have_text("Continue: Final check")
    page.click(".card .thumb")
    page.wait_for_url("**/stats?*step=stats*")
    expect(page.locator("#moments li")).to_have_count(3)


def test_an_unlabelled_video_opens_at_its_next_step(page: Page, match: Match) -> None:
    page.goto(match.address)
    page.click(".card .thumb")
    page.wait_for_url("**/rallies?*step=rallies*")


def test_a_player_and_an_ending_show_only_the_touches_that_ended_it(view: Page) -> None:
    # Bug: picking a player and Kill listed all of their touches in rallies that ended in a kill, whoever hit it.
    _pick(view, "how", "Kill")
    expect(view.locator("[data-filter=player]").get_by_role("button", name="Ana Lima", exact=True)).to_be_disabled()
    _pick(view, "player", "Cy Dunn")
    expect(view.locator("#moments li")).to_have_count(1)
    expect(view.locator("#moments li")).to_contain_text(["Cy Dunn: kill"])


def test_the_hitting_share_is_kills_less_errors_out_of_attacks(view: Page) -> None:
    view.click("#statsTab")
    shares = view.evaluate("[[3, 1, 4], [0, 1, 4], [0, 0, 0]].map(([kills, hitting_errors, attacks]) => hittingCell({ kills, hitting_errors, attacks }).textContent)")
    assert shares == [".500", "-.250", "–"]


def test_a_rotation_opens_the_rallies_it_counts(view: Page) -> None:
    view.click("#statsTab")
    expect(view.locator("#rotations [data-share]")).to_have_text(["2 of 3", "–", "2 of 3"])
    view.locator("#rotations [data-share]").first.click()
    expect(view.locator("#moments li")).to_have_count(3)
    expect(view.locator("[data-filter=rotation]")).to_contain_text("in the serving spot")
    view.click("#clear")
    expect(view.locator("[data-filter=rotation]")).to_have_count(0)


def test_a_video_where_nobody_was_found_near_the_ball_still_opens(page: Page, match: Match) -> None:
    # Bug: with no joints to learn clothes from, the whole page failed.
    _label(match)
    nobody = BodyPoses(np.zeros(0), np.zeros((0, 4)), np.zeros((0, 17, 3)))
    write_body_poses(nobody, match.review / "body_poses.npz")
    write_colours(nobody, np.zeros((0, PARTS, 3)), match.review / "clothing_colours.npz")
    _open(page, match)
    expect(page.locator("#moments li")).to_have_count(3)


def test_a_rally_of_one_touch_says_touch(view: Page) -> None:
    expect(view.locator("#moments li").nth(2)).to_contain_text("1 touch ·")
