import json
from pathlib import Path

import pytest

from vball_footage.dead_time import Span
from vball_footage.review import weak_clips_left, write_spans_json

RALLY, WEAK, REJECTED = Span(0.0, 10.0), Span(12.0, 15.0), Span(20.0, 23.0)


@pytest.mark.parametrize(
    ("clips", "rejected", "trim", "left"),
    [
        pytest.param([RALLY], [REJECTED], None, [WEAK], id="not answered"),
        pytest.param([RALLY, WEAK], [], None, [], id="kept"),
        pytest.param([RALLY, Span(11.0, 14.0)], [], None, [], id="kept with its edges moved"),
        pytest.param([RALLY], [WEAK], None, [], id="rejected"),
        pytest.param([Span(0.0, 12.0)], [], None, [WEAK], id="only touching a clip"),
        pytest.param([RALLY], [], (0.0, 14.0), [Span(12.0, 14.0)], id="cut by the trim"),
        pytest.param([RALLY], [], (0.0, 11.0), [], id="outside the trim"),
    ],
)
def test_a_weak_clip_is_left_until_someone_answers_it(tmp_path: Path, clips: list[Span], rejected: list[Span],
                                                      trim: tuple[float, float] | None, left: list[Span]) -> None:
    path = tmp_path / "spans.json"
    write_spans_json([RALLY], 30.0, path, weak=[WEAK])
    write_spans_json(clips, 30.0, path, rejected=rejected)  # as the pages save, which don't send the weak ones
    assert weak_clips_left(json.loads(path.read_text()), trim) == left


def test_cutting_again_replaces_the_weak_clips(tmp_path: Path) -> None:
    path = tmp_path / "spans.json"
    write_spans_json([RALLY], 30.0, path, weak=[WEAK])
    write_spans_json([RALLY], 30.0, path, weak=[])
    assert "weak" not in json.loads(path.read_text())
