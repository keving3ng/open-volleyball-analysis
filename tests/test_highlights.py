import json
from pathlib import Path

import pytest

from vball_footage.dead_time import Span
from vball_footage.export import ExportOptions, export_file_name, options_from
from vball_footage.highlights import best_that_fit, highlight_clips, measure
from vball_footage.touches import Touch

TRIM = (0.0, 300.0)
SHORT, LONG, MIDDLE = Span(10.0, 15.0), Span(20.0, 60.0), Span(70.0, 90.0)
SCORED = [(1.0, SHORT), (3.0, LONG), (2.0, MIDDLE)]


@pytest.mark.parametrize(
    ("minutes", "padding", "chosen"),
    [
        pytest.param(2.0, 0.0, [SHORT, LONG, MIDDLE], id="all fit, kept in the order played"),
        pytest.param(1.0, 0.0, [LONG, MIDDLE], id="the best that fit"),
        pytest.param(0.5, 0.0, [SHORT, MIDDLE], id="one too long is passed over"),
        pytest.param(1.0, 3.0, [SHORT, LONG], id="padding takes room"),
        pytest.param(0.05, 0.0, [], id="none fits"),
    ],
)
def test_the_best_rallies_that_fit(minutes: float, padding: float, chosen: list[Span]) -> None:
    options = ExportOptions(highlight_minutes=minutes, padding_seconds=padding)
    assert best_that_fit(SCORED, TRIM, options) == chosen


@pytest.mark.parametrize(
    ("touchers", "crossings"),
    [
        pytest.param(["p1", "p2", "other_team", "p9", "p1"], 2, id="each change of side"),
        pytest.param(["p1", None, "p2", "p1", None, "p2"], 2, id="not all known: one per turn of three"),
    ],
)
def test_crossings_come_from_who_touched_it(touchers: list[str | None], crossings: int) -> None:
    touches = [Touch(1.0 + place, player) for place, player in enumerate(touchers)]
    found = measure(Span(0.0, 10.0), touches, [], {"p9"})
    assert (found.touches, found.crossings, found.seconds) == (len(touchers), crossings, 10.0)


def test_a_rally_with_more_touches_beats_a_longer_quiet_one(tmp_path: Path) -> None:
    touches = [{"t": 41.0 + place, "player": None} for place in range(9)]
    (tmp_path / "touches.json").write_text(json.dumps({"touches": touches, "checked": []}))
    clips = [Span(0.0, 30.0), Span(40.0, 55.0)]
    options = ExportOptions(highlight_minutes=0.5)
    assert highlight_clips(tmp_path, None, clips, TRIM, options) == [Span(40.0, 55.0)]


@pytest.mark.parametrize(
    ("extra", "minutes"),
    [
        pytest.param({}, 0.0, id="not asked for"),
        pytest.param({"highlight_minutes": 3}, 3.0, id="asked for"),
        pytest.param({"highlight_minutes": 3, "dead_time": "keep"}, None, id="not with dead time kept"),
        pytest.param({"highlight_minutes": 61}, None, id="too long"),
        pytest.param({"highlight_minutes": "3"}, None, id="not a number"),
    ],
)
def test_the_highlights_option(extra: dict[str, object], minutes: float | None) -> None:
    payload = {"dead_time": "remove", "speed": 4, "padding_seconds": 0, "height": 720, "quality": "standard",
               "format": "mp4"} | extra
    options = options_from(payload)
    assert (options.highlight_minutes if options else None) == minutes
    if minutes:
        assert "_highlights-3min_" in export_file_name(options)
