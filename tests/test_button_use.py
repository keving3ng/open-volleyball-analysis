"""Counting button use: what is accepted, kept and shown."""

from pathlib import Path

from vball_footage.button_report import least_used_first, report_page
from vball_footage.button_use import Use, add_uses, read_uses, uses_from


def test_totals_add_up_across_saves(tmp_path: Path) -> None:
    path = tmp_path / "button_use.json"
    add_uses(path, [Use("rallies", "#addTouch", 1, 0, 1, 4)])
    add_uses(path, [Use("rallies", "#addTouch", 0, 2, 1, 6)])
    assert read_uses(path)[1] == [Use("rallies", "#addTouch", 1, 2, 2, 10)]


def test_anything_but_plain_counts_is_refused() -> None:
    good = {"step": "rallies", "control": "#addTouch", "clicks": 1, "keys": 0, "visits": 1, "seconds": 2}
    assert uses_from({"counts": [good]}) is not None
    for bad in ({**good, "control": "x" * 200}, {**good, "clicks": -1}, {**good, "keys": "2"}, {**good, "step": None}):
        assert uses_from({"counts": [bad]}) is None


def test_least_used_come_first_and_the_longest_shown_before_others() -> None:
    often, unused_long, unused_brief = (Use("rallies", name, clicks, 0, 5, seconds)
                                        for name, clicks, seconds in [("#a", 3, 90), ("#b", 0, 90), ("#c", 0, 2)])
    assert least_used_first([often, unused_brief, unused_long]) == [unused_long, unused_brief, often]
    assert "Never on screen yet" in report_page("2026-12-24", [often], {"#z": "Zoom"})
