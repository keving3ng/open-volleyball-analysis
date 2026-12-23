import json
from pathlib import Path

import pytest

from vball_footage import pipeline
from vball_footage.ball import BallSample, RallySettings
from vball_footage.dead_time import Span
from vball_footage.pipeline import (
    Factor,
    Step,
    cut_rallies,
    enabled_factors,
    read_factor_overrides,
    register_factor,
    run_steps,
    step_order,
)

FPS = 30.0
SHIPPED_FACTORS = pipeline.all_factors()


def _rally_track(start: float, seconds: float) -> list[BallSample]:
    """A ball moving fast and high for `seconds`, with still, low ball before and after."""
    samples = []
    for index in range(int((start + seconds + 5) * FPS)):
        time = index / FPS
        if start <= time < start + seconds:
            samples.append(BallSample(time, 100.0 + (index % 2) * 40.0, 200.0, True))
        else:
            samples.append(BallSample(time, 500.0, 900.0, True))
    return samples


@pytest.fixture(autouse=True)
def no_registered_factors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pipeline, "FACTORS", [])


def _noop() -> None:
    return None


def test_step_order_runs_producers_before_consumers() -> None:
    render = Step("render", ("spans.json",), ("kept.mp4",), _noop)
    cut = Step("cut", ("ball.csv",), ("spans.json",), _noop)
    track = Step("track", (), ("ball.csv",), _noop)
    assert [step.name for step in step_order([render, cut, track], set())] == ["track", "cut", "render"]


def test_step_order_names_missing_inputs() -> None:
    with pytest.raises(ValueError, match="ball.csv"):
        step_order([Step("cut", ("ball.csv",), ("spans.json",), _noop)], set())


def test_step_order_accepts_files_already_on_disk() -> None:
    cut = Step("cut", ("ball.csv",), ("spans.json",), _noop)
    assert step_order([cut], {"ball.csv"}) == [cut]


def test_run_steps_writes_timings_per_minute(tmp_path: Path) -> None:
    ran: list[str] = []
    steps = [Step("only", (), ("out",), lambda: ran.append("only"))]
    timings = run_steps(steps, set(), tmp_path, video_minutes=2.0)
    assert ran == ["only"]
    saved = json.loads((tmp_path / pipeline.TIMINGS_FILE_NAME).read_text())
    assert saved["steps"] == timings
    assert set(timings) == {"only"}


def test_cut_rallies_without_factors_finds_the_rally() -> None:
    spans = cut_rallies(_rally_track(10.0, 4.0), (0.0, 30.0), RallySettings(), [])
    assert len(spans) == 1
    assert spans[0].start < 10.0
    assert spans[0].end > 14.0


def test_cut_rallies_clips_to_the_window() -> None:
    spans = cut_rallies(_rally_track(10.0, 4.0), (9.0, 12.0), RallySettings(), [])
    assert spans == [Span(9.0, 12.0)]


def test_sample_filter_runs_before_the_rally_rule() -> None:
    hide_ball = Factor("hide", "drops every sample", True, filter_samples=lambda samples: [])
    assert cut_rallies(_rally_track(10.0, 4.0), (0.0, 30.0), RallySettings(), [hide_ball]) == []


def test_span_adjuster_runs_after_the_rally_rule() -> None:
    shorten = Factor("shorten", "ends every clip 1 s after it starts", True,
                     adjust_spans=lambda samples, spans: [Span(s.start, s.start + 1.0) for s in spans])
    spans = cut_rallies(_rally_track(10.0, 4.0), (0.0, 30.0), RallySettings(), [shorten])
    assert len(spans) == 1
    assert spans[0].end - spans[0].start == pytest.approx(1.0)


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        pytest.param({}, ["on"], id="defaults"),
        pytest.param({"on": False}, [], id="switch a default off"),
        pytest.param({"off": True}, ["on", "off"], id="switch an optional on"),
    ],
)
def test_enabled_factors(overrides: dict[str, bool], expected: list[str]) -> None:
    register_factor(Factor("on", "", True, filter_samples=list))
    register_factor(Factor("off", "", False, filter_samples=list))
    assert [factor.name for factor in enabled_factors(overrides)] == expected


def test_enabled_factors_rejects_unknown_names() -> None:
    with pytest.raises(ValueError, match="nope"):
        enabled_factors({"nope": True})


@pytest.mark.parametrize(
    "factor",
    [
        pytest.param(Factor("neither", "", True), id="neither hook"),
        pytest.param(Factor("both", "", True, filter_samples=list, adjust_spans=lambda s, p: p), id="both hooks"),
    ],
)
def test_register_factor_needs_exactly_one_hook(factor: Factor) -> None:
    with pytest.raises(ValueError, match="exactly one"):
        register_factor(factor)


def test_register_factor_rejects_duplicate_names() -> None:
    register_factor(Factor("same", "", True, filter_samples=list))
    with pytest.raises(ValueError, match="already registered"):
        register_factor(Factor("same", "", True, filter_samples=list))


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        pytest.param(None, {}, id="no file"),
        pytest.param('{"factors": {"mask": false}}', {"mask": False}, id="switches"),
        pytest.param("{}", {}, id="no factors key"),
    ],
)
def test_read_factor_overrides(tmp_path: Path, content: str | None, expected: dict[str, bool]) -> None:
    if content is not None:
        (tmp_path / pipeline.PIPELINE_FILE_NAME).write_text(content)
    assert read_factor_overrides(tmp_path) == expected


def test_read_factor_overrides_rejects_non_boolean(tmp_path: Path) -> None:
    (tmp_path / pipeline.PIPELINE_FILE_NAME).write_text('{"factors": {"mask": "yes"}}')
    with pytest.raises(ValueError, match="true or false"):
        read_factor_overrides(tmp_path)


def _flat_serve(start: float, seconds: float) -> list[BallSample]:
    """A ball moving fast at the height of a net filmed from further back, never up high."""
    return [BallSample(sample.time, sample.x, 520.0 if sample.y < RallySettings().max_y else sample.y, True)
            for sample in _rally_track(start, seconds)]


def test_a_rally_whose_serve_never_flew_high_is_kept() -> None:
    # Bug: 16 of 72 rallies in two playoff sets were missed, all of them serve errors or aces.
    window = (0.0, 30.0)
    assert cut_rallies(_flat_serve(10.0, 2.0), window, RallySettings(), []) == []
    assert len(cut_rallies(_flat_serve(10.0, 2.0), window, RallySettings(), SHIPPED_FACTORS)) == 1


def test_low_serves_leave_the_clips_already_found_alone() -> None:
    track = _rally_track(10.0, 4.0)
    track += [BallSample(sample.time + 19.0, sample.x, sample.y, True) for sample in _flat_serve(10.0, 2.0)]
    window = (0.0, 60.0)
    found = cut_rallies(track, window, RallySettings(), [])
    assert len(found) == 1
    both = cut_rallies(track, window, RallySettings(), SHIPPED_FACTORS)
    assert both[0] == found[0]
    assert len(both) == 2
