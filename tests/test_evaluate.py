from vball_footage.dead_time import Span
from vball_footage.evaluate import score_spans


def test_perfect_prediction_scores_one() -> None:
    labels = [Span(10.0, 20.0)]
    score = score_spans(labels, labels, window=(0.0, 30.0))
    assert score.f1 == 1.0
    assert score.serves_caught == 1


def test_prediction_that_misses_the_serve() -> None:
    score = score_spans([Span(15.0, 20.0)], [Span(10.0, 20.0)], window=(0.0, 30.0), tolerance=0.0)
    assert score.precision == 1.0
    assert score.recall < 1.0
    assert score.serves_caught == 0


def test_small_boundary_errors_are_forgiven() -> None:
    score = score_spans([Span(11.0, 19.0)], [Span(10.0, 20.0)], window=(0.0, 30.0), tolerance=1.5)
    assert score.f1 == 1.0
    assert score.serves_caught == 1
