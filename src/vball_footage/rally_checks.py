"""What in a finished match can't be right, or rarely is, so a person can look at just those moments.

Three things are compared: the order of the touches with the rules of volleyball, how each rally was said to end with
who touched the ball last, and who served with who won the rally before. A label can be right all the same (a net
touch, a whistle), so each doubt can be answered "right as it is"; the answer holds until that rally's labels change.

review/final_check.json (git-ignored with the rest of work/): {"right_as_is": ["<doubt key>", ...]}
"""

import hashlib
import json
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field, replace
from itertools import groupby, pairwise
from pathlib import Path

from vball_footage.ending_guess import our_side_at, our_sides
from vball_footage.rally_outcomes import (
    OUTCOMES_FILE_NAME,
    SIDES,
    RallyOutcome,
    label_for,
    read_outcomes,
)
from vball_footage.roster import ROSTER_FILE_NAME, read_roster
from vball_footage.touches import (
    OTHER_TEAM,
    SAME_CLIP_SECONDS,
    TOUCHES_FILE_NAME,
    Touch,
    TouchLabels,
    read_touches,
)
from vball_footage.two_teams import by_side, opponents_in
from vball_footage.whole_file import write_whole

CHECKS_FILE_NAME = "final_check.json"
KEY_LENGTH = 16
MOST_TOUCHES = 3
SHORT_RALLY = 3  # touches: an ace is a serve, and at most a pass and one more that couldn't save it
BLOCK_SECONDS = 0.6  # a block follows the hit it stops by less than this
LONGEST_FLIGHT = 3.0  # seconds: hardly any ball stays up longer between two touches
BEFORE_SECONDS = 1.0  # shown before the first doubtful touch
AFTER_SECONDS = 1.5
AFTER_LAST_TOUCH = 3.0  # how a rally ended shows after its last touch


ENDING_NAMES = {"kill": "Kill", "ace": "Ace", "block": "Block", "serve_error": "Serve error", "attack_error": "Attack error",
                "other_error": "Other error"}

Names = dict[str, str]  # by player id


@dataclass(frozen=True)
class LabelledRally:
    """What a person said about one clip. One not gone through yet has no touches and no result."""

    start: float
    end: float
    touches: list[Touch]
    winner: str | None
    how: str | None


@dataclass(frozen=True)
class Clip:
    """A part of the video that shows a doubt."""

    rally: int  # from 0
    start: float
    end: float
    touches: list[int]  # which of the rally's touches it is about


@dataclass(frozen=True)
class Doubt:
    """One thing to look at: what is odd, and the parts of the video that show it, the rally in doubt last."""

    title: str
    detail: str
    clips: list[Clip]
    endings: list[str] = field(default_factory=list)  # endings that would fit the touches
    key: str = ""
    asked_as: str = ""  # the wording answers were saved under: changing it asks every one of them again

    @property
    def rally(self) -> int:
        return self.clips[-1].rally


@dataclass(frozen=True)
class _Named:
    """A rally with what is known about whose side is whose."""

    index: int
    rally: LabelledRally
    our_side: str | None

    @property
    def sides(self) -> list[str | None]:
        """The side of the net of each touch."""
        if self.our_side is None:
            return [None] * len(self.rally.touches)
        theirs = SIDES[1 - SIDES.index(self.our_side)]
        return [None if touch.player is None else theirs if touch.player == OTHER_TEAM else self.our_side
                for touch in self.rally.touches]

    def clip(self, touches: list[int], after: float = AFTER_SECONDS) -> Clip:
        times = [self.rally.touches[index].t for index in touches]
        start = max(self.rally.start, times[0] - BEFORE_SECONDS) if times else self.rally.start
        end = min(self.rally.end, times[-1] + after) if times else self.rally.end
        return Clip(self.index, start, end, touches)

    def last_clip(self) -> Clip:
        """How the rally ended."""
        return self.clip([len(self.rally.touches) - 1] if self.rally.touches else [], AFTER_LAST_TOUCH)


def _team_name(is_theirs: bool) -> str:
    return "The other team" if is_theirs else "Your team"


def _teams(rally: LabelledRally) -> list[bool | None]:
    """Whether each touch was the other team's; None when nobody could tell."""
    return [None if touch.player is None else touch.player == OTHER_TEAM for touch in rally.touches]


def _runs(teams: list[bool | None]) -> Iterator[tuple[bool | None, list[int]]]:
    for team, members in groupby(range(len(teams)), key=teams.__getitem__):
        yield team, list(members)


def _may_be_block(rally: LabelledRally, index: int) -> bool:
    """Whether this touch comes straight after the other side's hit. A serve can't be blocked."""
    return index > 1 and rally.touches[index].t - rally.touches[index - 1].t <= BLOCK_SECONDS


def _too_many_touches(named: _Named, names: Names) -> Iterator[Doubt]:  # noqa: ARG001 - every check takes the same
    for is_theirs, run in _runs(_teams(named.rally)):
        most = MOST_TOUCHES + _may_be_block(named.rally, run[0])
        if is_theirs is None or len(run) <= most:
            continue
        missing = "yours" if is_theirs else "theirs"
        yield Doubt(f"{_team_name(is_theirs)} touched it {len(run)} times in a row",
                    f"One of {missing} may be missing in between, or a touch may be marked twice or have the wrong name.", [named.clip(run)],
                    asked_as=f"Three is the most, or four when the first is a block. One of {missing} may be missing in between, such as a "
                             "block, a touch may be marked twice, or one may have the wrong name.")


def _twice_in_a_row(named: _Named, names: Names) -> Iterator[Doubt]:
    touches = named.rally.touches
    for first, second in pairwise(range(len(touches))):
        player = touches[first].player
        if player in (None, OTHER_TEAM) or player != touches[second].player or _may_be_block(named.rally, first):
            continue
        yield Doubt(f"{names.get(str(player), str(player))} touched it twice in a row",
                    "One of the two may be someone else, or not a touch.", [named.clip([first, second])],
                    asked_as="That's only allowed after a block. One of the two may be someone else, or not a touch.")


def _long_flight(named: _Named, names: Names) -> Iterator[Doubt]:  # noqa: ARG001 - every check takes the same
    touches = named.rally.touches
    for first, second in pairwise(range(len(touches))):
        seconds = touches[second].t - touches[first].t
        if seconds > LONGEST_FLIGHT:
            yield Doubt(f"{seconds:.1f} seconds between two touches",
                        "A touch in between may be missing.", [named.clip([first, second])],
                        asked_as="The ball hardly ever stays up that long. A touch in between may be missing.")


def _ending(named: _Named) -> Doubt | None:
    """How the rally is said to have ended, if its last touches say otherwise."""
    rally, sides = named.rally, named.sides
    if rally.winner not in SIDES:
        return None
    if not rally.touches:
        return Doubt("No touches in this rally", "It has a result, but nobody touched the ball, not even to serve.", [named.clip([])])
    if sides[0] is None or sides[-1] is None or rally.how not in ENDING_NAMES:
        return None
    fits = _fitting_endings(sides, rally.winner)
    if rally.how in fits:
        return None
    last = f"{_team_name(rally.touches[-1].player == OTHER_TEAM)} touched it last and {'won' if sides[-1] == rally.winner else 'lost'} the point"
    return Doubt(f"“{ENDING_NAMES[rally.how]}” doesn’t fit the touches",
                 f"{last}.", [named.last_clip()], fits,
                 asked_as=f"{last}. Pick the ending that fits, or fix the touches or the winner.")


def _fitting_endings(sides: list[str | None], winner: str) -> list[str]:
    """Endings these touches allow, likeliest first."""
    served, last = sides[0], sides[-1]
    if len(sides) == 1:
        return ["ace"] if served == winner else ["serve_error"]
    if last == winner:
        return ["kill", "block", "other_error"]  # a net touch by the losers ends it wherever the ball is
    if served == winner and all(side != winner for side in sides[1:]):
        return ["ace", "attack_error", "other_error"] if len(sides) <= SHORT_RALLY else ["attack_error", "other_error"]
    return ["kill", "attack_error", "other_error", "block"]


def _serve_after(before: _Named, after: _Named, names: Names) -> Doubt | None:
    """Whether the right side, and the right one of us, served after the rally before."""
    if before.rally.winner not in SIDES or not after.rally.touches or after.sides[0] is None:
        return None
    clips = [before.last_clip(), after.clip([0])]
    server = after.rally.touches[0].player
    if after.sides[0] != before.rally.winner:
        is_theirs = server == OTHER_TEAM
        return Doubt(f"{_team_name(is_theirs)} served rally {after.index + 1}, but {_team_name(not is_theirs).lower()} won rally {before.index + 1}",
                     "The server or the winner may be wrong, or a rally in between is missing.", clips,
                     asked_as="Whoever wins a rally serves the next. The server or the winner may be wrong, or a rally in between is missing.")
    last_server = before.rally.touches[0].player if before.rally.touches else None
    if server == last_server or last_server is None or OTHER_TEAM in (server, last_server):
        return None
    return Doubt(f"{names.get(str(server), str(server))} served rally {after.index + 1}, but {names.get(last_server, last_server)} "
                 f"served and won rally {before.index + 1}",
                 "One of the two names may be wrong.", clips,
                 asked_as="A server keeps serving until their team loses a rally. One of the two names may be wrong.")


TOUCH_CHECKS: tuple[Callable[[_Named, Names], Iterator[Doubt]], ...] = (_too_many_touches, _twice_in_a_row, _long_flight)


def _doubts_in(named: _Named, names: Names) -> list[Doubt]:
    """What is odd within one rally. An ending is only doubted once the touches before it are in order."""
    found = [doubt for check in TOUCH_CHECKS for doubt in check(named, names)]
    ending = _ending(named)
    last = len(named.rally.touches) - 1
    if ending is not None and not any(last in doubt.clips[-1].touches for doubt in found):
        found.append(ending)
    return found


def _key(doubt: Doubt, rallies: list[LabelledRally]) -> str:
    """Names a doubt together with the labels it is about, so that changing them asks again."""
    about = [asdict(rallies[clip.rally]) for clip in doubt.clips]
    return hashlib.sha256(json.dumps([doubt.asked_as or doubt.detail, doubt.clips[-1].touches, about]).encode()).hexdigest()[:KEY_LENGTH]


def find_doubts(rallies: list[LabelledRally], names: Names) -> list[Doubt]:
    """Everything odd about these rallies, in the order they were played."""
    touchers = [[touch.player for touch in rally.touches] for rally in rallies]
    sides = our_sides(touchers, {index: rally.winner for index, rally in enumerate(rallies) if rally.winner in SIDES})
    named = [_Named(index, rally, our_side_at(index, sides)) for index, rally in enumerate(rallies)]
    found: list[Doubt] = []
    for index, rally in enumerate(named):
        serve = _serve_after(named[index - 1], rally, names) if index else None
        found += [serve] if serve is not None else []
        found += _doubts_in(rally, names)
    return [replace(doubt, key=_key(doubt, rallies)) for doubt in found]


def labelled_rallies(spans: list[tuple[float, float]], labels: TouchLabels, outcomes: list[RallyOutcome]) -> list[LabelledRally]:
    rallies = []
    for start, end in spans:
        result = label_for((start, end), outcomes)
        is_done = any(abs(start - checked[0]) <= SAME_CLIP_SECONDS for checked in labels.checked)
        if result is None or not is_done:
            rallies.append(LabelledRally(start, end, [], None, None))
        else:
            touches = [touch for touch in labels.touches if start <= touch.t <= end]
            rallies.append(LabelledRally(start, end, touches, result.winner, result.how))
    return rallies


def read_right_as_is(review: Path) -> set[str]:
    path = review / CHECKS_FILE_NAME
    return set(json.loads(path.read_text())["right_as_is"]) if path.exists() else set()


def answer_doubt(review: Path, key: str, is_right: bool) -> None:
    """Remember that a person looked at this and it is right, or take that back."""
    kept = read_right_as_is(review) - {key} | ({key} if is_right else set())
    write_whole(review / CHECKS_FILE_NAME, json.dumps({"right_as_is": sorted(kept)}) + "\n")


def _read_rallies(review: Path, spans: list[tuple[float, float]]) -> list[LabelledRally]:
    opponents = opponents_in(review, read_roster(review / ROSTER_FILE_NAME))
    labels = by_side(read_touches(review / TOUCHES_FILE_NAME), opponents)
    return labelled_rallies(spans, labels, read_outcomes(review / OUTCOMES_FILE_NAME))


def doubts_left(review: Path, spans: list[tuple[float, float]]) -> int:
    answered = read_right_as_is(review)
    return sum(doubt.key not in answered for doubt in find_doubts(_read_rallies(review, spans), {}))


def doubts_state(review: Path, spans: list[tuple[float, float]]) -> dict[str, object]:
    """Everything the Final check page shows."""
    rallies = _read_rallies(review, spans)
    names = {player.id: player.name for player in read_roster(review / ROSTER_FILE_NAME).players}
    answered = read_right_as_is(review)
    doubts = [asdict(doubt) | {"rally": doubt.rally, "is_right": doubt.key in answered} for doubt in find_doubts(rallies, names)]
    return {"doubts": doubts, "rallies": [asdict(rally) for rally in rallies], "names": names | {OTHER_TEAM: "Other team"},
            "ending_names": ENDING_NAMES}
