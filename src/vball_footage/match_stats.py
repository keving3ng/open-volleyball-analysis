"""What the labelled touches and rally endings say about the match: each player's numbers, and the team's.

Every ending goes to one touch: an ace or a missed serve to the server, anything else to the last touch of the team
that won or lost the point by it (never the serve, which has its own endings). A kill the other team got a hand to is therefore still the hitter's.
Only rallies marked done count. Points stopped and replayed don't.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from itertools import groupby

from vball_footage.ending_guess import Touchers, our_side_at, our_sides
from vball_footage.rally_outcomes import SIDES, RallyOutcome, label_for
from vball_footage.touch_types import touch_types
from vball_footage.touches import OTHER_TEAM, SAME_CLIP_SECONDS, TouchLabels
from vball_footage.two_teams import is_theirs

WON_BY = {"kill": "kills", "block": "blocks"}
SERVE_ENDINGS = {("ace", True): "aces", ("serve_error", False): "serve_errors"}
TYPE_CREDITS = {"attack": "attacks", "set": "sets", "block": "block_touches"}
LOST_BY = {"attack_error": "attack_errors", "other_error": "other_errors", "block": "blocked"}


@dataclass
class PlayerNumbers:
    touches: int = 0
    serves: int = 0
    serves_won: int = 0  # points the team won with them serving
    aces: int = 0
    serve_errors: int = 0
    receives: int = 0
    kills: int = 0
    assists: int = 0
    blocks: int = 0
    attack_errors: int = 0
    blocked: int = 0
    other_errors: int = 0
    attacks: int = 0  # every ball sent over on a side's last contact, kills and errors included
    sets: int = 0
    digs: int = 0  # attacks kept in play
    block_touches: int = 0
    receive_errors: int = 0  # serves they touched that were aces
    block_jumps: int = 0  # times they went up to block, whether or not they touched the ball


@dataclass(frozen=True)
class BlockJump:
    """Someone of the named team going up at the net when the other team attacked."""

    attack: float  # when
    time: float
    player: str | None  # None when it can't be told who


@dataclass(frozen=True)
class Rally:
    number: int  # as shown in the app, from 1
    start: float
    touch_times: tuple[float, ...]
    touchers: Touchers
    won: bool
    how: str
    opponents: frozenset[str] = frozenset()  # those on the other team known by name
    our_side: str = ""
    block_jumps: tuple[BlockJump, ...] = ()
    watched_attacks: tuple[float, ...] = ()  # the other team's, at which it was looked for who went up

    @property
    def is_our_serve(self) -> bool | None:
        server = self.touchers[0] if self.touchers else None
        return None if server is None else not is_theirs(server, self.opponents)


def played_rallies(spans: list[tuple[float, float]], labels: TouchLabels, outcomes: list[RallyOutcome],
                   opponents: frozenset[str] = frozenset()) -> list[Rally]:
    """The finished rallies someone won, from the named team's side of the net."""
    touches = [[touch for touch in labels.touches if start <= touch.t <= end] for start, end in spans]
    touchers = [[touch.player for touch in within] for within in touches]
    found = [label_for(span, outcomes) for span in spans]
    winners = {index: outcome.winner for index, outcome in enumerate(found) if outcome and outcome.winner in SIDES}
    sides = our_sides([[OTHER_TEAM if is_theirs(toucher, opponents) else toucher for toucher in each] for each in touchers], winners)
    rallies = []
    for index, (start, _) in enumerate(spans):
        our_side = our_side_at(index, sides)
        is_done = any(abs(start - checked[0]) <= SAME_CLIP_SECONDS for checked in labels.checked)
        if index in winners and is_done and our_side is not None:
            rallies.append(Rally(index + 1, start, tuple(touch.t for touch in touches[index]), touchers[index], winners[index] == our_side, found[index].how,
                                 opponents, our_side))
    return rallies


def touch_credits(rally: Rally) -> list[set[str]]:
    """What each touch of the rally counts as: names of PlayerNumbers' fields. The other team is credited like ours."""
    credits: list[set[str]] = [set() for _ in rally.touchers]
    for is_other_team in (False, True):
        places = [place for place, toucher in enumerate(rally.touchers) 
                  if toucher is not None and is_theirs(toucher, rally.opponents) == is_other_team]
        if places:
            _credit_team(rally, places, rally.won != is_other_team, credits)
    _credit_types(rally, credits)
    return credits


def _stayed_down(rally: Rally) -> set[int]:
    """Our touches right after an attack at which everyone who went up is known, and their player isn't one of them."""
    up = {attack: {jump.player for jump in rally.block_jumps if jump.attack == attack} for attack in rally.watched_attacks}
    return {place for place, toucher in enumerate(rally.touchers) if place and toucher is not None
            and not is_theirs(toucher, rally.opponents) and rally.touch_times[place - 1] in up
            and up[rally.touch_times[place - 1]].isdisjoint({toucher, None})}


def their_attacks(rally: Rally) -> list[float]:
    """When the other team sent the ball over."""
    return [time for time, toucher, credited in zip(rally.touch_times, rally.touchers, touch_credits(rally), strict=True)
            if "attacks" in credited and toucher is not None and is_theirs(toucher, rally.opponents)]


def _last_type(rally: Rally, credits: list[set[str]]) -> str | None:
    if credits[-1] & {"kills", "attack_errors", "blocked"}:
        return "attack"
    return "block" if "blocks" in credits[-1] else None


def _credit_types(rally: Rally, credits: list[set[str]]) -> None:
    """Credit what each touch was by the rules. A dig or a receive only counts when the ball stayed in play."""
    if not credits:
        return
    sides = [None if toucher is None else is_theirs(toucher, rally.opponents) for toucher in rally.touchers]
    types = touch_types(rally.touch_times, sides, _last_type(rally, credits), _stayed_down(rally))
    for place, kind in enumerate(types):
        if credits[place] & {"kills", "attack_errors", "blocked"}:
            kind = "attack"  # noqa: PLW2901 - the result says so, whatever came after
        if kind in TYPE_CREDITS:
            credits[place].add(TYPE_CREDITS[kind])
        if kind == "dig" and place + 1 < len(types):
            credits[place].add("digs")
    if rally.how == "ace":
        for credited in credits:
            if "receives" in credited:
                credited.add("receive_errors")


def _credit_team(rally: Rally, places: list[int], won: bool, credits: list[set[str]]) -> None:
    """Credit one team's touches, at these places in the rally, and the one that won or lost it the point."""
    for place in places:
        credits[place].add("touches")
    first, last = places[0], places[-1]
    if first == 0:
        credits[0] |= {"serves", "serves_won"} if won else {"serves"}
        if (rally.how, won) in SERVE_ENDINGS:
            credits[0].add(SERVE_ENDINGS[rally.how, won])
    elif first == 1 and rally.touchers[0] is not None:
        credits[1].add("receives")
    ending = (WON_BY if won else LOST_BY).get(rally.how)
    if ending is None or last == 0:  # they touched it only to serve: whoever ended it wasn't labelled
        return
    credits[last].add(ending)
    is_set_by_another = last - 1 in places and last > 1 and rally.touchers[last - 1] != rally.touchers[last]
    if ending == "kills" and is_set_by_another:
        credits[last - 1].add("assists")


def player_numbers(rallies: Sequence[Rally]) -> dict[str, dict[str, int]]:
    """How often each player was credited with each thing, those of the other team nobody named counted as one player."""
    counts: dict[str, Counter[str]] = {}
    for rally in rallies:
        for toucher, credited in zip(rally.touchers, touch_credits(rally), strict=True):
            if toucher is not None:
                counts.setdefault(toucher, Counter()).update(credited)
        for jump in rally.block_jumps:
            if jump.player is not None:
                counts.setdefault(jump.player, Counter()).update(["block_jumps"])
    return {player: asdict(PlayerNumbers(**counted)) for player, counted in counts.items()}


def rotations(rallies: Sequence[Rally]) -> dict[int, str]:
    """For each rally, by its number, whose turn to serve it was on our team, which says where all of them stood: whoever
    served last while the other team serves. Before our first serve it is the last to serve before the first comes round
    again, and left out while that isn't known."""
    turns: list[str] = []
    before_first, found = [], {}
    for rally in rallies:
        server = rally.touchers[0] if rally.is_our_serve else None
        if server is not None and (not turns or turns[-1] != server):
            turns.append(server)
        if turns:
            found[rally.number] = turns[-1]
        else:
            before_first.append(rally.number)
    if turns and turns[0] in turns[1:]:
        found.update(dict.fromkeys(before_first, turns[turns.index(turns[0], 1) - 1]))
    return found


def _won_of(rallies: Sequence[Rally]) -> dict[str, int]:
    return {"won": sum(rally.won for rally in rallies), "of": len(rallies)}


def team_numbers(rallies: Sequence[Rally]) -> dict[str, object] | None:
    if not rallies:
        return None
    lengths = {rally.number: len(rally.touchers) for rally in rallies}
    longest = max(lengths, key=lengths.__getitem__)
    runs = [len(list(run)) for won, run in groupby(rallies, key=lambda rally: rally.won) if won]
    return {
        "score": [sum(rally.won for rally in rallies), sum(not rally.won for rally in rallies)],
        "serving": _won_of([rally for rally in rallies if rally.is_our_serve]),
        "receiving": _won_of([rally for rally in rallies if rally.is_our_serve is False]),
        "won_by": dict(Counter(rally.how for rally in rallies if rally.won).most_common()),
        "lost_by": dict(Counter(rally.how for rally in rallies if not rally.won).most_common()),
        "best_run": max(runs, default=0),
        "touches_per_rally": round(sum(lengths.values()) / len(rallies), 1),
        "longest": {"rally": longest, "touches": lengths[longest]},
        "rallies": [{"number": rally.number, "start": rally.start, "won": rally.won, "how": rally.how} for rally in rallies],
    }
