import pytest

from vball_footage.body_outline import best_match


@pytest.mark.parametrize(("found", "expected"), [
    ([(40, 0, 50, 20), (1, 0, 11, 20)], 1),  # the person whose box fits, not the one beside them
    ([(8, 0, 18, 20)], None),  # only a neighbour who barely overlaps: no outline rather than the wrong one
    ([], None),
])
def test_best_match_picks_the_person_the_box_follows(found: list[tuple[float, float, float, float]],
                                                     expected: int | None) -> None:
    assert best_match(found, (0, 0, 10, 20)) == expected
