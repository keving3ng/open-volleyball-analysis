import pytest

from vball_footage.stretch_cut import dropped_run


@pytest.mark.parametrize(
    ("looks_dropped", "drop", "run"),
    [
        pytest.param([False, True, True, False], 2, (1, 2), id="run inside the stretch"),
        pytest.param([True, True, False], 0, (0, 1), id="run from the start"),
        pytest.param([False, False, True], 2, (2, 2), id="only the removed picture"),
        pytest.param([False, True, False, True], 1, (1, 1), id="stops at the first kept sample"),
    ],
)
def test_dropped_run(looks_dropped: list[bool], drop: int, run: tuple[int, int]) -> None:
    assert dropped_run(looks_dropped, drop) == run
