"""Whose names to offer while naming a video: everyone ever named, until everybody at its run is known.

A run is one session with the same people, filmed as several games. Its videos say so in their titles: the same date
and name, apart from which game it is ("2026-08-18 · Tuesday run Game 1" and "... Game 2"). Once everybody in one of
its games has a name, nobody from other runs is offered in any of them. Someone missed can still be typed.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from vball_footage.lineup_stills import TEAM_SIZE
from vball_footage.roster import ROSTER_FILE_NAME, known_names, read_roster
from vball_footage.two_teams import TeamSheet, read_sheet

GAME_IN_TITLE = re.compile(r"(?P<run>\d{4}-\d{2}-\d{2} · .*?\w)[\s,·-]+(?:game|set|g|s) ?\d+(?:/\d+)?", re.IGNORECASE)


@dataclass(frozen=True)
class NamesOffered:
    names: list[str]
    elsewhere: list[str]  # known from other runs only: never offered, but how to spell them if they are typed


@dataclass(frozen=True)
class _Game:
    named: list[str]
    sheet: TeamSheet | None
    has_strangers: bool  # opponents were set aside without a name

    @property
    def people(self) -> set[str]:
        return {*self.named, *(self.sheet.everyone if self.sheet else [])}

    @property
    def names_both_teams(self) -> bool:
        return self.sheet is not None and (self.sheet.knows_both or bool(self.sheet.opponents))

    @property
    def is_own_team_named(self) -> bool:
        """For someone who names only their own team. Until opponents are set aside, they may still name both."""
        return self.has_strangers and not self.names_both_teams and len(self.named) >= TEAM_SIZE

    @property
    def is_everyone_named(self) -> bool:
        if self.sheet is None or not self.names_both_teams:
            return len(self.named) >= 2 * TEAM_SIZE
        named = {name.lower() for name in self.named}
        return all(len(named & {name.lower() for name in side}) >= TEAM_SIZE for side in (self.sheet.team, self.sheet.opponents))


def run_of(title: str) -> str:
    """What the titles of one run's games share; the whole title when it doesn't say which game of what it is."""
    found = GAME_IN_TITLE.fullmatch(title.strip())
    return (found["run"] if found else title.strip()).lower()


def _game_in(review: Path) -> _Game:
    path = review / ROSTER_FILE_NAME
    return _Game(known_names([path]), read_sheet(review), bool(read_roster(path).other_team))


@dataclass(frozen=True)
class NamedGame:
    """A game of the run to know its other games' people from."""

    review: Path
    names: list[str]
    sheet: TeamSheet | None
    is_both_teams: bool  # or only the person's own team


def named_game(run: Iterable[Path]) -> NamedGame | None:
    """The last of these games where everybody has a name, or failing that everybody on the person's own team."""
    games = [(review, _game_in(review)) for review in run]
    both = [NamedGame(review, game.named, game.sheet, is_both_teams=True) for review, game in games if game.is_everyone_named]
    ours = [NamedGame(review, game.named, game.sheet, is_both_teams=False) for review, game in games if game.is_own_team_named]
    return (both or ours or [None])[-1]


def names_to_offer(review: Path, run: Iterable[Path], everywhere: list[str]) -> NamesOffered:
    """`review` is the open video's folder, `run` those of its run's other games, `everywhere` every name in the library."""
    game = _game_in(review)
    games = [game, *(_game_in(other) for other in run)]
    is_known = any(each.is_everyone_named or (each.is_own_team_named and not game.names_both_teams) for each in games)
    if not is_known:
        return NamesOffered(everywhere, [])
    here = {name.lower() for each in games for name in each.people}
    return NamesOffered([name for name in everywhere if name.lower() in here], [name for name in everywhere if name.lower() not in here])
