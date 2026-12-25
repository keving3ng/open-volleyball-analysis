import json
from pathlib import Path

import pytest

from vball_footage.run_names import named_game, names_to_offer, run_of
from vball_footage.two_teams import TeamSheet, write_sheet

OURS = ["Ana", "Bo", "Cy", "Di", "Eli", "Flo"]
THEIRS = ["Gus", "Hal", "Ida", "Jo", "Kit", "Lee"]
EVERYWHERE = [*OURS, *THEIRS, "Zed"]


@pytest.mark.parametrize(("title", "other", "is_same"), [
    ("2026-08-18 · Tuesday run 1 Game 1", "2026-08-18 · Tuesday run 1 Game 2", True),
    ("2026-08-18 · Tuesday run 1 Game 1", "2026-08-18 · Tuesday run 2 Game 1", False),
    ("2026-08-18 · Tuesday run Game 1", "2026-08-25 · Tuesday run Game 1", False),
    ("2026-04-18 · Playoffs S1", "2026-04-18 · Playoffs S2", True),
    ("2026-02-05 · Hall, Set 10/11", "2026-02-05 · Hall, Game 2", True),
    ("2026-02-05 · Game 1", "2026-02-05 · Game 2", False),  # nothing says they are the same people
    ("Tuesday run Game 1", "Tuesday run Game 2", False),  # nor on which day
])
def test_games_of_one_run_are_told_by_their_titles(title: str, other: str, is_same: bool) -> None:
    assert (run_of(title) == run_of(other)) is is_same


def _game(folder: Path, names: list[str], sheet: TeamSheet | None = None, strangers: tuple[int, ...] = ()) -> Path:
    folder.mkdir()
    players = [{"id": f"p{index}", "name": name} for index, name in enumerate(names)]
    (folder / "roster.json").write_text(json.dumps({"players": players, "other_team": list(strangers)}))
    if sheet:
        write_sheet(folder, sheet)
    return folder


BOTH = TeamSheet(OURS, THEIRS, knows_both=True)


@pytest.mark.parametrize(("names", "sheet", "strangers", "offered"), [
    ([*OURS, *THEIRS], BOTH, (), [*OURS, *THEIRS]),
    ([*OURS, *THEIRS], None, (), [*OURS, *THEIRS]),
    ([*OURS, *THEIRS[:5]], BOTH, (), EVERYWHERE),  # ticked on the sheet, but one isn't found yet
    ([*OURS, *THEIRS[:5], "A"], None, (), EVERYWHERE),  # a letter is nobody's name
    (OURS, None, (), EVERYWHERE),  # the other six may still be named
    (OURS, TeamSheet(OURS), (), EVERYWHERE),
    (OURS, TeamSheet(OURS), (7,), OURS),
    (OURS, None, (7,), OURS),
    (OURS, TeamSheet(OURS, knows_both=True), (7,), EVERYWHERE),
    (OURS, TeamSheet([*OURS, "Gus"]), (7,), [*OURS, "Gus"]),  # said to be there, though not found yet
])
def test_only_the_runs_people_are_offered_once_all_are_named(tmp_path: Path, names: list[str], sheet: TeamSheet | None,
                                                             strangers: tuple[int, ...], offered: list[str]) -> None:
    found = names_to_offer(_game(tmp_path / "one", names, sheet, strangers), [], EVERYWHERE)
    assert found.names == offered
    assert sorted([*found.names, *found.elsewhere]) == sorted(EVERYWHERE)


@pytest.mark.parametrize(("sheet", "earlier", "offered"), [
    (None, ([*OURS, *THEIRS], BOTH, ()), [*OURS, *THEIRS]),
    (None, (OURS, None, (7,)), OURS),
    (TeamSheet([], knows_both=True), (OURS, None, (7,)), EVERYWHERE),  # the earlier game says nothing of the other six
])
def test_an_earlier_game_of_the_run_says_who_is_there(tmp_path: Path, sheet: TeamSheet | None,
                                                      earlier: tuple[list[str], TeamSheet | None, tuple[int, ...]], offered: list[str]) -> None:
    game = _game(tmp_path / "two", [], sheet)
    assert names_to_offer(game, [_game(tmp_path / "one", *earlier)], EVERYWHERE).names == offered


def test_someone_new_in_one_game_is_offered_in_the_others(tmp_path: Path) -> None:
    late = _game(tmp_path / "two", ["Zed"])
    assert names_to_offer(_game(tmp_path / "one", [*OURS, *THEIRS], BOTH), [late], EVERYWHERE).names == EVERYWHERE


def test_the_last_game_with_both_teams_named_is_learned_from_before_any_with_only_ours(tmp_path: Path) -> None:
    ours = _game(tmp_path / "ours", OURS, None, (7,))
    both = [_game(tmp_path / name, [*OURS, *THEIRS], BOTH) for name in ("first", "second")]
    started = _game(tmp_path / "started", OURS[:2], BOTH)
    found = [named_game(run) for run in ([*both, ours, started], [ours, started], [started])]
    assert [game and (game.review, game.is_both_teams) for game in found] == [(both[1], True), (ours, False), None]
