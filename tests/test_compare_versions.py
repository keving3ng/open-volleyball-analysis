from pathlib import Path

import pytest

from vball_footage.compare_versions import (
    LabelledTouch,
    ProposedTouch,
    Rally,
    compare,
    corrections,
    log_comparison,
)

TOUCHES = [LabelledTouch(1.0, "ann"), LabelledTouch(2.0, "other_team"), LabelledTouch(3.0, None)]
RIGHT = [ProposedTouch(1.0, ["ann"]), ProposedTouch(2.0, ["bea"]), ProposedTouch(3.0, ["bea"])]


@pytest.mark.parametrize(("proposed", "expected"), [
    (RIGHT, 0),  # the rules say the other team is next, and a touch nobody could name is never wrong
    (RIGHT[1:], 2),  # one to add and name
    ([*RIGHT, ProposedTouch(5.0, [])], 1),  # one to take out
    ([ProposedTouch(1.0, ["bea", "ann"]), *RIGHT[1:]], 1),  # one name to change
    ([RIGHT[0], ProposedTouch(2.0, ["bea"], is_theirs=False), RIGHT[2]], 1),  # a version may overrule whose turn it is
    ([ProposedTouch(1.0, ["ann"], is_theirs=True), *RIGHT[1:]], 1),
])
def test_corrections_are_what_a_person_would_do(proposed: list[ProposedTouch], expected: int) -> None:
    assert corrections(TOUCHES, proposed) == expected


def _rallies(video: str, late: float, held_back: bool = False) -> list[Rally[float]]:
    """In this video the proposals come `late`, so only a version that allows for that finds the touches."""
    return [Rally(video, number, [LabelledTouch(5.0, None)], 5.0 + late, held_back) for number in range(1, 9)]


def _as_seen(rally: Rally, _settings: object) -> list[ProposedTouch]:
    return [ProposedTouch(rally.clues, [])]


def _earlier(rally: Rally, by: object) -> list[ProposedTouch]:
    assert isinstance(by, float)
    return [ProposedTouch(rally.clues - by, [])]


def test_a_version_against_itself_saves_nothing() -> None:
    result = compare("same", _rallies("a", 1.0), _as_seen, _as_seen)
    assert (result.saved, result.low, result.high, result.is_beyond_chance) == (0, 0, 0, False)


def test_a_video_is_never_scored_with_settings_chosen_on_itself() -> None:
    rallies = [*_rallies("a", 1.0), *_rallies("b", 1.0), *_rallies("odd", 2.0)]
    result = compare("earlier", rallies, _as_seen, _earlier, [0.0, 1.0, 2.0])
    assert {each.video: each.settings for each in result.videos}["odd"] == "1.0"  # 2.0 would suit it, but only it


def test_held_back_rallies_are_scored_only_when_asked_and_each_use_is_counted(tmp_path: Path) -> None:
    rallies = [*_rallies("a", 1.0), *_rallies("a", 1.0, held_back=True)[:3]]
    usual = compare("earlier", rallies, _as_seen, _earlier, [1.0])
    held = compare("earlier", rallies, _as_seen, _earlier, [0.0, 1.0], use_held_back=True)
    assert (usual.videos[0].rallies, held.videos[0].rallies, held.saved) == (8, 3, 3.0)
    log = tmp_path / "log.jsonl"
    assert [log_comparison(each, log) for each in (held, usual, held)] == [1, 1, 2]
