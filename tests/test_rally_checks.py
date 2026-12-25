import json
from pathlib import Path

import pytest

from vball_footage.rally_checks import (
    LabelledRally,
    answer_doubt,
    doubts_left,
    find_doubts,
)
from vball_footage.touches import OTHER_TEAM, Touch

A, B, C, THEM = "p1", "p2", "p3", OTHER_TEAM
NAMES = {A: "Ana", B: "Bo", C: "Cy"}
RALLY_SECONDS = 30.0


def _rally(touchers: list[str | None], winner: str, how: str, gaps: dict[int, float] | None = None) -> LabelledRally:
    """Touches a second and a half apart, except where `gaps` gives the seconds before one."""
    time, touches = 0.0, []
    for index, toucher in enumerate(touchers):
        time += (gaps or {}).get(index, 1.5)
        touches.append(Touch(time, toucher))
    return LabelledRally(0.0, RALLY_SECONDS, touches, winner, how)


# We are near: we win these on our own serve, so the rally after them is ours to serve too.
BEFORE = [_rally([A], "near", "ace")] * 3


def _titles(*rallies: LabelledRally) -> list[str]:
    return [doubt.title for doubt in find_doubts([*BEFORE, *rallies], NAMES)]


@pytest.mark.parametrize(("rally", "title"), [
    (_rally([A, THEM, THEM, THEM, THEM], "far", "kill"), "The other team touched it 4 times in a row"),
    (_rally([A, THEM, THEM, THEM, A, B, C, A], "near", "kill"), "Your team touched it 4 times in a row"),
    (_rally([A, THEM, B, B], "near", "kill"), "Bo touched it twice in a row"),
    (_rally([A, THEM, B], "near", "kill", {2: 3.4}), "3.4 seconds between two touches"),
    (_rally([], "near", "kill"), "No touches in this rally"),
    (_rally([A, THEM, THEM, THEM], "far", "attack_error"), "“Attack error” doesn’t fit the touches"),
    (_rally([A, THEM], "near", "kill"), "“Kill” doesn’t fit the touches"),
    (_rally([THEM], "far", "ace"), "The other team served rally 4, but your team won rally 3"),
    (_rally([B], "near", "ace"), "Bo served rally 4, but Ana served and won rally 3"),
])
def test_what_the_rules_do_not_allow_is_doubted(rally: LabelledRally, title: str) -> None:
    assert _titles(rally) == [title]


@pytest.mark.parametrize("rally", [
    _rally([A, THEM, THEM, THEM, B, C, A, B], "near", "kill", {4: 0.3}),  # a block isn't one of the three
    _rally([A, THEM, B, B], "near", "kill", {2: 0.3}),  # and the blocker may play it again
    _rally([A, THEM, THEM, THEM, B, C], "far", "kill"),  # bounced between two of us and out
    _rally([A, THEM, THEM, THEM], "far", "other_error"),  # we touched the net
    _rally([A, THEM, None], "near", "kill"),  # nobody could tell who touched it last
    _rally([A, THEM], "near", "unsure"),
    _rally([A, THEM], "none", "replayed"),
])
def test_what_the_rules_allow_is_left_alone(rally: LabelledRally) -> None:
    assert _titles(rally) == []


def test_a_doubtful_ending_waits_until_its_touches_are_in_order() -> None:
    assert _titles(_rally([A, THEM, THEM, THEM, THEM], "far", "attack_error")) == ["The other team touched it 4 times in a row"]


def test_a_doubt_called_right_stays_answered_until_its_rally_changes(tmp_path: Path) -> None:
    def save(how: str) -> None:
        (tmp_path / "rally_outcomes.json").write_text(json.dumps({"rallies": [
            {"start": 0.0, "end": 9.0, "winner": "near", "how": "ace"}, {"start": 10.0, "end": 19.0, "winner": "near", "how": how}]}))

    spans = [(0.0, 9.0), (10.0, 19.0)]
    checked = [{"start": start, "end": end} for start, end in spans]
    touches = [{"t": 1.0, "player": A}, {"t": 11.0, "player": A}, {"t": 12.0, "player": THEM}]
    (tmp_path / "touches.json").write_text(json.dumps({"touches": touches, "checked": checked}))
    save("kill")
    assert doubts_left(tmp_path, spans) == 1
    rallies = [LabelledRally(0.0, 9.0, [Touch(1.0, A)], "near", "ace"),
               LabelledRally(10.0, 19.0, [Touch(11.0, A), Touch(12.0, THEM)], "near", "kill")]
    key = find_doubts(rallies, NAMES)[0].key
    answer_doubt(tmp_path, key, is_right=True)
    assert doubts_left(tmp_path, spans) == 0
    save("block")
    assert doubts_left(tmp_path, spans) == 1


@pytest.mark.parametrize(("rally", "key"), [
    (_rally([A, THEM, THEM, THEM, THEM], "far", "kill"), "c1c0ed69dca45861"),
    (_rally([A, THEM, B, B], "near", "kill"), "eb417547294b964c"),
    (_rally([A, THEM, B], "near", "kill", {2: 3.4}), "26d11fd98dc7447f"),
    (_rally([], "near", "kill"), "0d0fbc66cbb8fcdf"),
    (_rally([A, THEM], "near", "kill"), "951abc2409640b81"),
    (_rally([THEM], "far", "ace"), "710f7241c6c60e25"),
    (_rally([B], "near", "ace"), "ce2ca6f3d4b993fb"),
])
def test_an_answer_saved_before_the_wording_changed_still_counts(rally: LabelledRally, key: str) -> None:
    assert find_doubts([*BEFORE, rally], NAMES)[0].key == key
