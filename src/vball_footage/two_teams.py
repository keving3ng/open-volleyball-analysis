"""Who plays for which team in one video, as a person said: their own team, and any opponents they know by name.

A touch keeps the id of whoever made it. Everything that goes by sides (whose turn it is, who serves next, how a rally
ended) treats a named opponent just like the rest of the other team, so naming one changes no guess about the others.
Anyone named who isn't said to be an opponent is on the person's own team.
"""

import json
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from vball_footage.roster import Roster
from vball_footage.touches import OTHER_TEAM, TouchLabels
from vball_footage.whole_file import write_whole

TEAM_FILE_NAME = "team.json"
MAX_TEAM = 30
MAX_NAME_LENGTH = 60
POSITIONS = ("setter", "outside", "middle", "opposite", "libero")


@dataclass(frozen=True)
class TeamSheet:
    team: list[str]
    opponents: list[str] = field(default_factory=list)
    positions: dict[str, str] = field(default_factory=dict)  # by name, for those whose position was said
    knows_both: bool = False  # the person can name everyone, not only their own team

    @property
    def everyone(self) -> list[str]:
        return [*self.team, *self.opponents]


def read_sheet(review: Path) -> TeamSheet | None:
    """None when nobody has said."""
    path = review / TEAM_FILE_NAME
    if not path.exists():
        return None
    saved = json.loads(path.read_text())
    return TeamSheet(list(saved["team"]), list(saved.get("opponents", [])), dict(saved.get("positions", {})),
                     bool(saved.get("knows_both", False)))


def write_sheet(review: Path, sheet: TeamSheet) -> None:
    write_whole(review / TEAM_FILE_NAME, json.dumps(asdict(sheet)) + "\n")


def _names_from(names: object) -> list[str] | None:
    if not isinstance(names, list) or len(names) > MAX_TEAM:
        return None
    if not all(isinstance(name, str) and name.strip() and len(name) <= MAX_NAME_LENGTH for name in names):
        return None
    return list(dict.fromkeys(name.strip() for name in names))


def _positions_from(positions: object, names: set[str]) -> dict[str, str] | None:
    if not isinstance(positions, dict) or not all(position in POSITIONS for position in positions.values()):
        return None
    return {name: position for name, position in positions.items() if name in names}  # not of someone taken off the teams


def sheet_from(payload: object) -> TeamSheet | None:
    """The two teams in a request; None for anything else, or for someone on both."""
    if not isinstance(payload, dict):
        return None
    team, opponents = _names_from(payload.get("team")), _names_from(payload.get("opponents", []))
    if team is None or opponents is None or {name.lower() for name in team} & {name.lower() for name in opponents}:
        return None
    positions = _positions_from(payload.get("positions", {}), {*team, *opponents})
    knows_both = payload.get("knows_both", False)
    return None if positions is None or not isinstance(knows_both, bool) else TeamSheet(team, opponents, positions, knows_both)


def opponents_in(review: Path, roster: Roster) -> frozenset[str]:
    """The ids of the named players who are on the other team."""
    sheet = read_sheet(review)
    names = {name.lower() for name in sheet.opponents} if sheet else set()
    return frozenset(player.id for player in roster.players if player.name.lower() in names)


def keep_sides_of_renamed(review: Path, before: Roster, after: Roster) -> None:
    """The sheet goes by name, so someone given another name takes their side along."""
    sheet = read_sheet(review)
    if sheet is None:
        return
    names = {player.id: player.name for player in after.players}
    renamed = {player.name.lower(): names[player.id] for player in before.players
               if player.id in names and names[player.id] != player.name}
    team, opponents = (list(dict.fromkeys(renamed.get(name.lower(), name) for name in side)) for side in (sheet.team, sheet.opponents))
    if (team, opponents) != (sheet.team, sheet.opponents):
        positions = {renamed.get(name.lower(), name): position for name, position in sheet.positions.items()}
        write_sheet(review, replace(sheet, team=team, opponents=opponents, positions=positions))


def is_theirs(toucher: str | None, opponents: frozenset[str]) -> bool:
    return toucher == OTHER_TEAM or toucher in opponents


def by_side(labels: TouchLabels, opponents: frozenset[str]) -> TouchLabels:
    """The touches with every named opponent as just the other team."""
    if not opponents:
        return labels
    return replace(labels, touches=[replace(touch, player=OTHER_TEAM) if touch.player in opponents else touch for touch in labels.touches])


def from_their_side(labels: TouchLabels, opponents: frozenset[str]) -> TouchLabels:
    """The touches as the opponents would label them: our team is the other one, and whoever they didn't name is unknown."""
    seen = {None: None, OTHER_TEAM: None} | {player: player for player in opponents}
    return replace(labels, touches=[replace(touch, player=seen.get(touch.player, OTHER_TEAM)) for touch in labels.touches])


def only_our_team(roster: Roster, opponents: frozenset[str]) -> Roster:
    """The names with every named opponent set aside, as if they had been marked Other team."""
    if not opponents:
        return roster
    theirs = [track for player in roster.players if player.id in opponents for track in player.tracks]
    return replace(roster, players=[player for player in roster.players if player.id not in opponents],
                   other_team=sorted({*roster.other_team, *theirs}))
