import pytest

from vball_footage.dead_time import Span
from vball_footage.export import (
    ExportOptions,
    Segment,
    atempo_chain,
    options_from,
    plan_segments,
)

TRIM = (0.0, 60.0)
CLIPS = [Span(10.0, 20.0), Span(24.0, 30.0)]


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        pytest.param(ExportOptions(dead_time="remove"),
                     [Segment(10.0, 20.0, 1.0), Segment(24.0, 30.0, 1.0)], id="remove dead time"),
        pytest.param(ExportOptions(dead_time="remove", padding_seconds=2.0),
                     [Segment(8.0, 32.0, 1.0)], id="padding makes clips overlap, so the gap is kept"),
        pytest.param(ExportOptions(dead_time="speed", speed=4.0),
                     [Segment(0.0, 10.0, 4.0), Segment(10.0, 20.0, 1.0), Segment(20.0, 24.0, 4.0),
                      Segment(24.0, 30.0, 1.0), Segment(30.0, 60.0, 4.0)], id="speed up dead time"),
        pytest.param(ExportOptions(dead_time="speed", speed=4.0, padding_seconds=1.0),
                     [Segment(0.0, 9.0, 4.0), Segment(9.0, 21.0, 1.0), Segment(21.0, 23.0, 4.0),
                      Segment(23.0, 31.0, 1.0), Segment(31.0, 60.0, 4.0)], id="speed up with padding"),
        pytest.param(ExportOptions(dead_time="keep"), [Segment(0.0, 60.0, 1.0)], id="keep everything"),
    ],
)
def test_plan_segments(options: ExportOptions, expected: list[Segment]) -> None:
    assert plan_segments(CLIPS, TRIM, options) == expected


def test_padding_stays_inside_the_trim() -> None:
    plan = plan_segments([Span(1.0, 59.0)], TRIM, ExportOptions(padding_seconds=3.0))
    assert plan == [Segment(0.0, 60.0, 1.0)]


VALID = {"height": 720, "quality": "high", "format": "webm", "dead_time": "speed", "speed": 8, "padding_seconds": 3}


@pytest.mark.parametrize(
    ("change", "valid"),
    [
        pytest.param({}, True, id="valid"),
        pytest.param({"padding_seconds": 3.5}, False, id="padding over 3 s"),
        pytest.param({"speed": 40}, False, id="speed too high"),
        pytest.param({"height": 1440}, False, id="unknown height"),
        pytest.param({"format": "avi"}, False, id="unknown format"),
        pytest.param({"dead_time": "skip"}, False, id="unknown dead-time mode"),
    ],
)
def test_options_from(change: dict[str, object], valid: bool) -> None:
    assert (options_from({**VALID, **change}) is not None) == valid


def test_atempo_chain_multiplies_to_the_speed() -> None:
    assert atempo_chain(8.0) == "atempo=2.0000,atempo=2.0000,atempo=2.0000"
    assert atempo_chain(3.0) == "atempo=2.0000,atempo=1.5000"
