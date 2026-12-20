from dataclasses import replace

import pytest

from vball_footage.ball import RallySettings
from vball_footage.leave_one_out import (
    CutterScore,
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


def _fixes(fixes: int, missed: int = 0, cut_short: int = 0) -> CutterScore:
    return CutterScore(missed, cut_short, fixes, extra_seconds=5.0, kept_seconds=100.0)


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
    fixes = {"a": {DEFAULT: _fixes(3), LOOSE: _fixes(3)}}
    assert best_settings(fixes, ["a"], [DEFAULT, LOOSE]) == DEFAULT


def test_held_out_rows_tune_on_the_other_videos_only() -> None:
    fixes = {
        "a": {DEFAULT: _fixes(5), LOOSE: _fixes(2), STRICT: _fixes(9)},
        "b": {DEFAULT: _fixes(4), LOOSE: _fixes(7), STRICT: _fixes(1)},
    }
    rows = held_out_rows(fixes, [DEFAULT, LOOSE, STRICT], DEFAULT)
    assert [(row.video, row.chosen) for row in rows] == [("a", STRICT), ("b", LOOSE)]  # b prefers STRICT, hurting a


def test_best_settings_never_trade_a_missed_rally_for_fewer_fixes() -> None:
    scores = {"a": {DEFAULT: _fixes(8), LOOSE: _fixes(2, missed=1)}}
    assert best_settings(scores, ["a"], [DEFAULT, LOOSE]) == DEFAULT


def test_held_out_rows_need_two_videos() -> None:
    with pytest.raises(ValueError, match="at least two"):
        held_out_rows({"a": {DEFAULT: _fixes(1)}}, [DEFAULT], DEFAULT)


@pytest.mark.parametrize(
    ("tuned", "start"),
    [
        pytest.param(_fixes(2), "ok to ship", id="fewer fixes"),
        pytest.param(_fixes(6), "do not ship: needs more fixes on a", id="more fixes"),
        pytest.param(_fixes(1, missed=1), "do not ship: misses a rally it used to find on a",
                     id="a newly missed rally outweighs fewer fixes"),
        pytest.param(_fixes(1, cut_short=1), "do not ship: cuts play short more on a", id="cut short"),
    ],
)
def test_verdict(tuned: CutterScore, start: str) -> None:
    assert verdict([HeldOutRow("a", LOOSE, tuned, _fixes(4))]).startswith(start)
