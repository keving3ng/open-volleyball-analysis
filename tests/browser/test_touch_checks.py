import json
from urllib.request import urlopen

import pytest
from conftest import Match
from playwright.sync_api import Page, expect

NOTE = "Someone else seems to reach the ball."


def test_a_doubted_guess_asks_to_be_checked_until_it_is_named(page: Page, match: Match) -> None:
    page.goto(f"{match.address}/rallies?video=made-up-match")  # opens the video
    with urlopen(f"{match.address}/api/touches") as response:
        first = json.load(response)["rallies"][0]["proposed"][0]["t"]
    (match.review / "touch_checks.json").write_text(json.dumps({"checks": [{"t": first + 0.1, "note": NOTE}]}))
    page.reload()
    expect(page.locator("#touchCheck")).to_have_text(f"Please check this one. {NOTE}")
    page.keyboard.press("1")
    expect(page.locator("#touchCheck")).to_be_hidden()  # on to the next touch, which nobody doubts
    page.wait_for_function("items[0].player !== undefined")
    assert match.saved_touches()["touches"][0]["player"] != "unknown"


@pytest.mark.parametrize("content", ["{}", "not json", '{"checks": [{"t": "soon", "note": "x"}]}'])
def test_a_broken_checks_file_doesnt_stop_labelling(page: Page, match: Match, content: str) -> None:
    (match.review / "touch_checks.json").write_text(content)
    page.goto(f"{match.address}/rallies?video=made-up-match")
    expect(page.locator("#choices button")).not_to_have_count(0)
    expect(page.locator("#touchCheck")).to_be_hidden()
