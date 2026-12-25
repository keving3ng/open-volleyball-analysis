"""Saves that fail, arrive late, or belong to another video."""

import json
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest
from conftest import VIDEO_ID, Match
from playwright.sync_api import Page, expect

from vball_footage.court import CourtMap, write_court_maps

OTHER_ID = "other-match"
ASKS_TO_STAY = "() => !window.dispatchEvent(new Event('beforeunload', { cancelable: true }))"


def _delay_first(page: Page, method: str, path: str, milliseconds: int) -> None:
    """The page's first request of this kind sets off late."""
    page.add_init_script(f"""{{
      const send = window.fetch;
      let isFirst = true;
      window.fetch = async (path, options = {{}}) => {{
        if (isFirst && path === "{path}" && (options.method || "GET") === "{method}") {{
          isFirst = false;
          await new Promise((resolve) => setTimeout(resolve, {milliseconds}));
        }}
        return send(path, options);
      }};
    }}""")


def _add_other_video(match: Match) -> Path:
    other = match.review.parent.parent / "other" / "review"
    shutil.copytree(match.review, other)
    (other / "video_id.txt").write_text(OTHER_ID)
    return other


def _drag_first_corner(page: Page) -> None:
    # Read in one go: a redraw replaces the corner, and asking for it in two steps can find it gone.
    place = page.wait_for_function("""() => {
      const box = document.querySelector("#courtLayer circle")?.getBoundingClientRect();
      return box?.width ? { x: box.x, y: box.y, width: box.width, height: box.height } : null;
    }""").json_value()
    page.mouse.move(place["x"] + place["width"] / 2, place["y"] + place["height"] / 2)
    page.mouse.down()
    page.mouse.move(place["x"] + 40, place["y"] + 30, steps=4)
    page.mouse.up()


def test_a_court_is_never_saved_into_a_video_opened_in_another_tab(page: Page, match: Match) -> None:
    # Bug: every save went to whichever video was opened last, over that video's own work.
    other = _add_other_video(match)
    page.context.route("**/api/court/frame", lambda route: route.fulfill(json={"time": 10.0, "people": 0}))  # slow to find in two tabs
    page.goto(f"{match.rallies_page}&step=court")
    expect(page.locator("#courtNote")).to_contain_text("Court saved")
    second = page.context.new_page()
    second.goto(f"{match.address}/edit?video={OTHER_ID}&step=court")
    expect(second.locator("#courtNote")).to_contain_text("Court saved")
    before = (other / "court.json").read_text()
    with page.expect_response("**/api/court"):
        _drag_first_corner(page)
    expect(page.locator("#courtNote")).to_contain_text("Not saved")
    assert (other / "court.json").read_text() == before
    page.evaluate("window.refreshGuide()")
    page.get_by_role("button", name="Come back to this video").click()
    expect(page.get_by_role("button", name="Next: Trim start and end")).to_be_visible()
    page.click("#courtSave")
    expect(page.locator("#courtNote")).to_contain_text("Court saved")
    assert (match.review / "court.json").read_text() != before


def test_a_court_that_could_not_be_saved_keeps_saying_so(page: Page, match: Match) -> None:
    # Bug: once the clearest moment was found, the note went back to "Court saved".
    _delay_first(page, "GET", "/api/court/frame", 2500)
    page.route("**/api/court", lambda route: route.abort() if route.request.method == "PUT" else route.continue_())
    page.goto(f"{match.rallies_page}&step=court")
    expect(page.locator("#stageWait")).to_contain_text("Finding a moment")
    page.wait_for_timeout(500)
    _drag_first_corner(page)
    expect(page.locator("#courtNote")).to_contain_text("Not saved")
    page.wait_for_timeout(3000)
    expect(page.locator("#courtNote")).to_contain_text("Not saved")


def test_a_court_can_be_saved_after_it_failed_to_load_once(page: Page, match: Match) -> None:
    # Bug: one failed load, and no save went through again until the page was reloaded.
    failures = iter([True])
    page.route("**/api/court", lambda route: route.abort() if route.request.method == "GET" and next(failures, False) else route.continue_())
    page.goto(f"{match.rallies_page}&step=court")
    page.wait_for_timeout(500)
    page.click("#courtSave")
    expect(page.locator("#courtNote")).to_contain_text("Court saved")
    with page.expect_response(lambda response: response.request.method == "PUT"):
        page.evaluate("saveCourt()")


def test_reloading_the_court_step_stays_on_the_same_moment(page: Page, match: Match) -> None:
    # Bug: it jumped to the clearest moment again, away from the fit being made after the camera moved.
    first = CourtMap(((200, 1000), (1700, 1000), (1300, 550), (600, 550)), ((400, 300), (1500, 300)), valid_to=50.0)
    after = CourtMap(((250, 1000), (1750, 1000), (1350, 550), (650, 550)), ((450, 300), (1550, 300)), valid_from=50.0)
    write_court_maps([first, after], match.review / "court.json")
    page.route("**/api/court/frame", lambda route: route.fulfill(json={"time": 10.0, "people": 0}))
    page.goto(f"{match.rallies_page}&step=court&t=60.00")
    expect(page.locator("#courtNote")).to_contain_text("This fit is for 0:50.0")
    page.wait_for_timeout(1000)
    expect(page.locator("#courtNote")).to_contain_text("This fit is for 0:50.0")
    assert page.evaluate("video.currentTime") == 60


def test_clip_changes_made_quickly_are_saved_in_order(page: Page, match: Match) -> None:
    # Bug: a slow first save landed after a later one and put the older clips back.
    _delay_first(page, "PUT", "/api/spans", 1200)
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=clips&t=20")
    _wait_for_clips(page)
    page.keyboard.press("e")
    page.keyboard.press("e")
    page.wait_for_timeout(2500)
    shown = page.evaluate("autoSpans[0].end")
    assert json.loads((match.review / "spans.json").read_text())["spans"][0]["end"] == shown


def test_a_clip_change_that_cannot_be_saved_says_so(page: Page, match: Match) -> None:
    # Bug: with the server not answering, nothing was said and the change was lost on reload.
    page.route("**/api/spans", lambda route: route.abort() if route.request.method == "PUT" else route.continue_())
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=clips&t=20")
    _wait_for_clips(page)
    page.keyboard.press("e")
    expect(page.locator("#snackbar")).to_contain_text("not saved")


def test_undo_takes_back_looks_right(page: Page, match: Match) -> None:
    # Bug: Looks right pressed by mistake could not be undone; Undo took back the change before it instead.
    spans = json.loads((match.review / "spans.json").read_text())
    spans["spans"].append({"start": 65.0, "end": 69.0})
    (match.review / "spans.json").write_text(json.dumps(spans))
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&step=clips&t=66")
    _wait_for_clips(page)
    with page.expect_response(lambda response: response.request.method == "PUT"):
        page.keyboard.press("l")
    assert {"start": 65.0, "end": 69.0} in json.loads((match.review / "spans.json").read_text())["reviewed"]
    with page.expect_response(lambda response: response.request.method == "PUT"):
        page.keyboard.press("z")
    assert json.loads((match.review / "spans.json").read_text())["reviewed"] == spans["reviewed"]


def test_names_changed_quickly_are_saved_in_order(page: Page, match: Match) -> None:
    # Bug: a slow first save landed after a later one and put the older names back.
    _delay_first(page, "PUT", "/api/roster", 1200)
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&mode=players&step=guesses&t=20")
    page.wait_for_function("roster.players.length === 3 && playerTracks")
    page.evaluate("roster.players[0].name = 'Older'; saveRoster(); roster.players[0].name = 'Newer'; saveRoster()")
    page.wait_for_timeout(2500)
    assert json.loads((match.review / "roster.json").read_text())["players"][0]["name"] == "Newer"


def test_the_trim_step_stays_open_when_the_trim_cannot_be_saved(page: Page, match: Match) -> None:
    # Bug: Next went on to the clips, and the trim was lost without a word.
    page.route("**/api/spans", lambda route: route.abort() if route.request.method == "PUT" else route.continue_())
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&panel=trim-start&step=trim&t=2")
    page.get_by_role("button", name="Next: Check clips").click()
    expect(page.locator("#snackbar")).to_contain_text("not saved")
    assert "step=trim" in page.url


def test_rallies_labelled_in_another_tab_are_not_undone(page: Page, match: Match) -> None:
    # Bug: each save holds every rally, so the first one from a tab opened earlier wiped what the other tab had labelled.
    page.goto(match.rallies_page)
    expect(page.locator("#touchTitle")).not_to_be_empty()
    page.wait_for_function("rallies.length > 0")
    second = page.context.new_page()
    second.goto(match.rallies_page)
    second.wait_for_function("rallies.length > 0")
    with second.expect_response("**/api/touches"):
        second.keyboard.press("o")
    with second.expect_response("**/api/touches"):
        second.keyboard.press("o")  # this tab's own saves still follow one another
    labelled = (match.review / "touches.json").read_text()
    assert len(json.loads(labelled)["touches"]) >= 2
    with page.expect_response("**/api/touches") as refused:
        page.keyboard.press("o")
    assert not refused.value.ok
    expect(page.locator("#touchTitle")).to_contain_text("changed in another tab")
    assert (match.review / "touches.json").read_text() == labelled


def _wait_for_clips(page: Page) -> None:
    page.wait_for_function("lastSaved !== null && autoSpans.length > 0 && selected >= 0")


def _wait_for_court(page: Page) -> None:
    expect(page.locator("#courtNote")).to_contain_text("Court saved")
    page.wait_for_function("cameraFound !== null")


def _change_clip(page: Page) -> None:
    page.keyboard.press("e")


def _change_name(page: Page) -> None:
    page.evaluate("roster.players[0].name += ' again'; saveRoster()")


@pytest.mark.parametrize(("step", "ready", "change", "file", "note"), [
    ("court", _wait_for_court, _drag_first_corner, "court.json", "#courtNote"),
    ("clips&t=20", lambda page: page.wait_for_function("selected >= 0 && lastSaved"), _change_clip, "spans.json", "#snackbar"),
    ("guesses&mode=players&t=20", lambda page: page.wait_for_function("roster.players.length === 3 && playerTracks"),
     _change_name, "roster.json", "#namesUnsaved"),
])
def test_a_tab_opened_earlier_does_not_undo_another(  # noqa: PLR0913, PLR0917 - the parts of one case
    page: Page, match: Match, step: str, ready: Callable[[Page], None], change: Callable[[Page], None], file: str, note: str,
) -> None:
    # Bug: the court, the clips and the names are each saved whole, so an older tab put back what it had opened with.
    path = "**/api/" + {"court.json": "court", "spans.json": "spans", "roster.json": "roster"}[file]
    page.context.route("**/api/court/frame", lambda route: route.fulfill(json={"time": 10.0, "people": 0}))
    second = page.context.new_page()
    for tab in (page, second):
        tab.goto(f"{match.address}/edit?video={VIDEO_ID}&step={step}")
        ready(tab)
    for _ in range(2):  # a tab's own saves still follow one another
        with second.expect_response(path) as kept:
            change(second)
        assert kept.value.ok
        second.wait_for_timeout(300)
    saved = (match.review / file).read_text()
    page.bring_to_front()
    with page.expect_response(path) as refused:
        change(page)
    assert not refused.value.ok
    expect(page.locator(note)).to_contain_text("changed in another tab")
    assert (match.review / file).read_text() == saved


def test_names_are_saved_before_the_pictures_have_loaded(page: Page, match: Match) -> None:
    # Bug: a player's pictures took every connection, and the names just confirmed waited behind them, up to a minute.
    held = []
    page.route("**/api/stretch*", held.append)  # still loading
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&mode=players&step=guesses&t=20")
    page.wait_for_function("roster.players.length === 3 && playerTracks")
    asked = page.evaluate("""() => {
      for (let at = 0; at < 20; at += 1) loadPicture(new Image(), `/api/stretch?track=1&at=${at}`);
      return [picturesLoading, picturesWaiting.length > 10];  // at once: showing a player's guesses clears those waiting
    }""")
    assert asked == [2, True]
    with page.expect_response("**/api/roster", timeout=5000):
        page.evaluate("roster.players[0].name = 'Saved'; saveRoster()")
    assert json.loads((match.review / "roster.json").read_text())["players"][0]["name"] == "Saved"
    page.evaluate("picturesWaiting = picturesForLater = []")
    for picture in held:
        picture.abort()


def test_quick_pictures_do_not_wait_behind_slow_ones(page: Page, match: Match) -> None:
    # Bug: the first guess pictures waited up to 7 seconds behind the players' photos, which take a model to cut out.
    asked = []
    page.route("**/api/stretch*", lambda route: asked.append(route.request.url))  # none is ever answered
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&mode=players&step=guesses&t=20")
    page.wait_for_function("roster.players.length === 3 && playerTracks")
    page.evaluate("for (let at = 0; at < 5; at += 1) loadPicture(new Image(), `/api/stretch?track=1&at=${at}`)")
    page.evaluate("loadQuickPicture(new Image(), '/api/stretch?track=9')")
    page.wait_for_timeout(300)
    assert any("track=9&quick=1" in url for url in asked)
    page.unroute_all(behavior="ignoreErrors")


def test_leaving_while_names_are_being_saved_asks_first(page: Page, match: Match) -> None:
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&mode=players&step=guesses&t=20")
    page.wait_for_function("roster.players.length === 3 && playerTracks")
    held = []
    page.route("**/api/roster", held.append)  # still on its way
    page.mouse.click(5, 5)  # a page nobody touched never asks
    assert not page.evaluate(ASKS_TO_STAY)
    with page.expect_request("**/api/roster"):
        page.evaluate("roster.players[0].name = 'Late'; void saveRoster()")  # not waited for
    assert page.evaluate(ASKS_TO_STAY)
    held[0].abort()


def test_names_that_failed_to_save_stay_on_screen_until_saved(page: Page, match: Match) -> None:
    # Bug: after a failed save the check went on to the next player, and leaving lost the names without a word.
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&mode=players&step=guesses&t=20")
    page.wait_for_function("roster.players.length === 3 && playerTracks")
    page.route("**/api/roster", lambda route: route.fulfill(status=500))
    assert not page.evaluate("roster.players[0].name = 'Kept'; saveRoster()")
    note = page.locator("#namesUnsaved")
    expect(note).to_contain_text("Names not saved")
    assert page.evaluate(ASKS_TO_STAY)
    page.unroute("**/api/roster")
    note.get_by_role("button", name="Save again").click()
    expect(note).to_be_hidden()
    assert not page.evaluate(ASKS_TO_STAY)
    assert json.loads((match.review / "roster.json").read_text())["players"][0]["name"] == "Kept"


def test_a_picture_never_answered_does_not_hold_up_the_rest(page: Page, match: Match) -> None:
    page.clock.install()
    page.route("**/api/stretch*", lambda route: route.abort())
    _finish(match, "trim", "clips", "names")
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&mode=players&step=guesses")
    page.wait_for_function("""guessesLeft !== null && !picturesLoading && !quickLoading
      && !picturesWaiting.length && !quickWaiting.length && !picturesForLater.length""")  # its own are done
    page.evaluate("""() => {
      window.asked = [];
      for (let at = 0; at < 3; at += 1) loadPicture({ set src(url) { window.asked.push(url); } }, `picture ${at}`);
    }""")
    assert page.evaluate("asked") == ["picture 0", "picture 1"]
    page.clock.run_for(31_000)
    assert page.evaluate("asked") == ["picture 0", "picture 1", "picture 2"]


def test_enter_confirms_once_and_keeps_what_was_marked(page: Page, match: Match) -> None:
    # Bug: Enter after marking a picture pressed its button again, and Enter pressed twice marked it twice.
    page.route("**/api/stretch*", lambda route: route.abort())
    _finish(match, "trim", "clips", "names")
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&mode=players&step=guesses")
    tile = page.locator("#reviewTiles .reviewTile").first
    tile.locator(".reviewNot").click()
    _delay_next_save_of_names(page)
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    page.wait_for_function("namesLeft === 0")
    assert len(json.loads((match.review / "roster.json").read_text())["not_them"]) == 1


def _finish(match: Match, *steps: str) -> None:
    (match.review / "guide.json").write_text(json.dumps({"finished": list(steps)}))


def _delay_next_save_of_names(page: Page) -> None:
    page.evaluate("""() => {
      const send = window.fetch;
      window.fetch = async (path, options = {}) => {
        if (path === "/api/roster" && options.method === "PUT") await new Promise((resolve) => setTimeout(resolve, 700));
        return send(path, options);
      };
    }""")


def test_going_on_to_another_player_does_not_ask_for_the_guesses_again(page: Page, match: Match) -> None:
    page.route("**/api/stretch*", lambda route: route.abort())
    _finish(match, "trim", "clips", "names")
    asked = []
    page.on("request", lambda request: asked.append(request.url) if "/api/suggestions?start=0&" in request.url else None)
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&mode=players&step=guesses")
    page.locator("#reviewTiles .reviewTile").first.wait_for()
    before = len(asked)
    page.locator("#guessPlayers li").first.click()
    page.locator("#reviewTiles .reviewTile").first.wait_for()
    assert len(asked) == before
    page.locator("#reviewTiles .reviewNot").first.click()  # a mark changes the guesses
    page.keyboard.press("Enter")
    page.wait_for_function("namesLeft === 0 && guessesFrom === savedRoster")
    assert len(asked) == before + 1


def test_names_can_be_saved_again_over_the_player_list(page: Page, match: Match) -> None:
    # Bug: the note was behind the list, where nothing can be clicked, and closing the list went on to the next player.
    page.route("**/api/stretch*", lambda route: route.abort())
    _finish(match, "trim", "clips", "names")
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&mode=players&step=guesses")
    page.locator("#reviewTiles .reviewNot").first.click()
    page.route("**/api/roster", lambda route: route.fulfill(status=500))
    page.keyboard.press("Enter")
    note = page.locator("#namesUnsaved")
    expect(note).to_be_visible()
    title = page.locator("#reviewTitle").inner_text()
    page.evaluate("document.getElementById('unknownDialog').showModal()")
    page.locator("#unknownDone").click()
    page.wait_for_timeout(300)
    assert page.locator("#reviewTitle").inner_text() == title
    page.evaluate("document.getElementById('unknownDialog').showModal()")
    page.unroute("**/api/roster")
    note.get_by_role("button", name="Save again").click()
    expect(note).to_be_hidden()


def test_enter_confirms_after_marking_by_keyboard(page: Page, match: Match) -> None:
    # Bug: Enter pressed the mark's button again, so the mark went and nothing was confirmed.
    page.route("**/api/stretch*", lambda route: route.abort())
    _finish(match, "trim", "clips", "names")
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&mode=players&step=guesses")
    page.locator("#reviewTiles .reviewNot").first.focus()
    page.keyboard.press("Space")
    with page.expect_response("**/api/roster"):
        page.keyboard.press("Enter")
    assert len(json.loads((match.review / "roster.json").read_text())["not_them"]) == 1


def test_enter_over_a_bigger_picture_or_held_down_names_nobody(page: Page, match: Match) -> None:
    # Bug: Enter named everyone behind the bigger picture, and holding it named the next players unseen.
    page.route("**/api/stretch*", lambda route: route.abort())
    _finish(match, "trim", "clips", "names")
    saves = []
    page.on("request", lambda request: saves.append(request.url) if request.method == "PUT" else None)
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&mode=players&step=guesses")
    page.locator("#reviewTiles .reviewExpand").first.click()
    page.keyboard.press("Enter")
    expect(page.locator("#reviewZoom")).to_be_hidden()
    page.evaluate("""() => {
      const held = new KeyboardEvent("keydown", { key: "Enter", repeat: true, bubbles: true, cancelable: true });
      window.wasStopped = !document.getElementById("guessCommit").dispatchEvent(held);
    }""")
    assert page.evaluate("wasStopped")
    assert not saves


def test_a_new_name_never_gets_the_id_of_a_player_joined_away(page: Page, match: Match) -> None:
    # Bug: the touches of someone joined into another player became the next new player's.
    _finish(match, "trim", "clips", "names")
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&mode=players&step=guesses")
    page.wait_for_function("roster.players.length === 3 && playerTracks")
    joined = page.evaluate("roster.players[2].id")
    page.evaluate("mergeInto(roster.players[2], roster.players[0])")
    assert page.evaluate("playerNamed('Someone new').id") != joined


def test_joining_two_players_brings_touches_and_marks_along(page: Page, match: Match) -> None:
    # Bug: the touches of the one joined away belonged to nobody, in Label rallies and in the stats.
    _finish(match, "trim", "clips", "names")
    touches = [{"t": 6.0, "player": "p3"}, {"t": 9.0, "player": "p2"}, {"t": 12.0, "player": "p1"}]
    saved = json.dumps({"touches": touches, "checked": []})
    (match.review / "touches.json").write_text(saved)
    roster = json.loads((match.review / "roster.json").read_text())
    box = {"t": 7.0, "box": [1.0, 2.0, 30.0, 90.0]}
    # p3 isn't in clip 4; clip 1 was said not to be p3, and is p1's.
    roster |= {"not_them": [{"track": 4, "player": "p3"}, {"track": 1, "player": "p3"}], "drawn": [box | {"player": "p3"}]}
    (match.review / "roster.json").write_text(json.dumps(roster))

    def touchers() -> list[str]:
        labels = page.request.get(f"{match.address}/api/touches").json()
        return [touch["player"] for touch in labels["rallies"][0]["touches"] if touch["t"] in (6.0, 9.0, 12.0)]

    def marks() -> tuple[object, object]:
        now = json.loads((match.review / "roster.json").read_text())
        return now["not_them"], [drawn["player"] for drawn in now["drawn"]]

    page.goto(f"{match.address}/edit?video={VIDEO_ID}&mode=players&step=guesses")
    page.wait_for_function("roster.players.length === 3 && playerTracks")
    before = touchers(), marks()
    assert before[0] == ["p3", "p2", "p1"]
    page.evaluate("mergeInto(roster.players[2], roster.players[1]); mergeInto(roster.players[1], roster.players[0]); latestSave")
    assert touchers() == ["p1", "p1", "p1"]
    assert marks() == ([{"track": 4, "player": "p1"}], ["p1"])
    for _ in range(2):
        page.keyboard.press("ControlOrMeta+z")
    page.wait_for_function("roster.players.length === 3")
    page.evaluate("latestSave")
    assert (touchers(), marks()) == before
    assert (match.review / "touches.json").read_text() == saved


def test_a_name_changed_by_hand_is_no_longer_one_filled_in(page: Page, match: Match) -> None:
    _finish(match, "trim", "clips", "names")
    page.goto(f"{match.address}/edit?video={VIDEO_ID}&mode=players&step=guesses")
    page.wait_for_function("roster.players.length === 3 && playerTracks")
    left = page.evaluate("""async () => {
      const [first, second] = playerTracks;
      roster.filled = [first.id, second.id];
      nameTrack(first, roster.players[0]);
      await saveRoster();
      return [second.id];
    }""")
    assert json.loads((match.review / "roster.json").read_text())["filled"] == left
