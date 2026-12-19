import pytest

from vball_footage.dead_time import Span, active_spans


@pytest.mark.parametrize(
    ("scores", "expected"),
    [
        pytest.param([0.0] * 10, [], id="no motion"),
        pytest.param([10.0] * 10, [Span(0.0, 10.0)], id="all motion"),
        pytest.param([0.0] * 4 + [10.0] * 8 + [0.0] * 4, [Span(4.0, 12.0)], id="single burst"),
        pytest.param([10.0] * 3 + [0.0] * 2 + [10.0] * 6, [Span(0.0, 11.0)], id="short gap is merged"),
        pytest.param([10.0] * 2 + [0.0] * 30 + [10.0] * 8, [Span(32.0, 40.0)], id="short burst dropped"),
    ],
)
def test_active_spans(scores: list[float], expected: list[Span]) -> None:
    assert active_spans(scores, sample_seconds=1.0) == expected


def test_pad_spans_extends_both_ends_and_clamps() -> None:
    from vball_footage.dead_time import pad_spans

    padded = pad_spans([Span(1.0, 5.0), Span(40.0, 50.0)], total_seconds=51.0)
    assert padded == [Span(0.0, 6.0), Span(37.0, 51.0)]


def test_merge_overlapping_joins_padded_spans() -> None:
    from vball_footage.dead_time import merge_overlapping

    assert merge_overlapping([Span(0.0, 6.0), Span(5.0, 9.0), Span(20.0, 21.0)]) == [
        Span(0.0, 9.0),
        Span(20.0, 21.0),
    ]
