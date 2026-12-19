from dataclasses import replace

import pytest

from vball_footage.ball import RallySettings
from vball_footage.leave_one_out import (
    HeldOutRow,
    best_settings,
    candidate_settings,
    held_out_rows,
    parse_grid,
    verdict,
)

DEFAULT = RallySettings()
LOOSE = replace(DEFAULT, min_density=0.1)
STRICT = replace(DEFAULT, min_density=0.25)


def test_parse_grid_reads_each_setting() -> None:
    assert parse_grid(["min_density=0.1,0.2", "max_y=400"]) == {"min_density": [0.1, 0.2], "max_y": [400.0]}


@pytest.mark.parametrize(
    ("spec", "message"),
    [
        pytest.param("speed=1", "unknown rally setting", id="unknown setting"),
        pytest.param("min_density=", "no values", id="no values"),
    ],
)
def test_parse_grid_rejects_bad_specs(spec: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_grid([spec])


def test_candidates_put_defaults_first_once() -> None:
    candidates = candidate_settings({"min_density": [0.1, DEFAULT.min_density]}, DEFAULT)
    assert candidates == [DEFAULT, LOOSE]


def test_best_settings_keeps_the_earlier_candidate_on_a_tie() -> None:
    fixes = {"a": {DEFAULT: 3, LOOSE: 3}}
    assert best_settings(fixes, ["a"], [DEFAULT, LOOSE]) == DEFAULT


def test_held_out_rows_tune_on_the_other_videos_only() -> None:
    fixes = {
        "a": {DEFAULT: 5, LOOSE: 2, STRICT: 9},
        "b": {DEFAULT: 4, LOOSE: 7, STRICT: 1},
    }
    rows = held_out_rows(fixes, [DEFAULT, LOOSE, STRICT], DEFAULT)
    assert rows == [
        HeldOutRow("a", STRICT, fixes_tuned=9, fixes_default=5),  # b prefers STRICT, which hurts a
        HeldOutRow("b", LOOSE, fixes_tuned=7, fixes_default=4),
    ]


def test_held_out_rows_need_two_videos() -> None:
    with pytest.raises(ValueError, match="at least two"):
        held_out_rows({"a": {DEFAULT: 1}}, [DEFAULT], DEFAULT)


@pytest.mark.parametrize(
    ("rows", "start"),
    [
        pytest.param([HeldOutRow("a", LOOSE, 2, 5), HeldOutRow("b", DEFAULT, 4, 4)], "ok to ship", id="none worse"),
        pytest.param([HeldOutRow("a", LOOSE, 2, 5), HeldOutRow("b", LOOSE, 6, 4)], "do not ship: worse on b",
                     id="one worse"),
    ],
)
def test_verdict(rows: list[HeldOutRow], start: str) -> None:
    assert verdict(rows).startswith(start)
