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
from vball_footage.touches import OTHER_TEAM, SAME_CLIP_SECONDS, TouchLabels

WON_BY = {"kill": "kills", "block": "blocks"}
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


@dataclass(frozen=True)
class Rally:
    number: int  # as shown in the app, from 1
    start: float
    touchers: Touchers
    won: bool
    how: str

    @property
    def is_our_serve(self) -> bool | None:
        server = self.touchers[0] if self.touchers else None
        return None if server is None else server != OTHER_TEAM


def played_rallies(spans: list[tuple[float, float]], labels: TouchLabels, outcomes: list[RallyOutcome]) -> list[Rally]:
    """The finished rallies someone won, from the named team's side of the net."""
    touchers = [[touch.player for touch in labels.touches if start <= touch.t <= end] for start, end in spans]
    found = [label_for(span, outcomes) for span in spans]
    winners = {index: outcome.winner for index, outcome in enumerate(found) if outcome and outcome.winner in SIDES}
    sides = our_sides(touchers, winners)
    rallies = []
    for index, (start, _) in enumerate(spans):
        our_side = our_side_at(index, sides)
        is_done = any(abs(start - checked[0]) <= SAME_CLIP_SECONDS for checked in labels.checked)
        if index in winners and is_done and our_side is not None:
            rallies.append(Rally(index + 1, start, touchers[index], winners[index] == our_side, found[index].how))
    return rallies


def _is_ours(toucher: str | None) -> bool:
    return toucher is not None and toucher != OTHER_TEAM


def _credit_ending(rally: Rally, numbers: dict[str, PlayerNumbers]) -> None:
    """Give the point, won or lost, to the player whose touch ended it, if one of ours did."""
    ours = [index for index, toucher in enumerate(rally.touchers) if _is_ours(toucher)]
    if not ours:
        return
    server, last = rally.touchers[0], ours[-1]
    if rally.how == "ace" and rally.won and _is_ours(server):
        numbers[str(server)].aces += 1
    elif rally.how == "serve_error" and not rally.won and _is_ours(server):
        numbers[str(server)].serve_errors += 1
    credit = (WON_BY if rally.won else LOST_BY).get(rally.how)
    if credit is None or last == 0:  # ours touched it only to serve: whoever ended it wasn't labelled
        return
    player = numbers[str(rally.touchers[last])]
    setattr(player, credit, getattr(player, credit) + 1)
    before = rally.touchers[last - 1] if last > 1 else None
    if credit == "kills" and _is_ours(before) and before != rally.touchers[last]:
        numbers[str(before)].assists += 1


def player_numbers(rallies: Sequence[Rally]) -> dict[str, dict[str, int]]:
    numbers = {str(toucher): PlayerNumbers() for rally in rallies for toucher in rally.touchers if _is_ours(toucher)}
    for rally in rallies:
        for toucher in filter(_is_ours, rally.touchers):
            numbers[str(toucher)].touches += 1
        if rally.is_our_serve:
            server = numbers[str(rally.touchers[0])]
            server.serves += 1
            server.serves_won += rally.won
        elif rally.is_our_serve is False and len(rally.touchers) > 1 and _is_ours(rally.touchers[1]):
            numbers[str(rally.touchers[1])].receives += 1
        _credit_ending(rally, numbers)
    return {player: asdict(counted) for player, counted in numbers.items()}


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
