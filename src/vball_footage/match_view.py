"""Everything the match view shows beside the video: every rally with its result and touches, and the numbers.

A touch carries what it counts as (match_stats.touch_credits), and the numbers are sums of the same, so the moments
behind any number are the touches that carry it. Rallies not labelled yet are there too, without a result.
"""

from collections.abc import Callable
from dataclasses import replace

from vball_footage.match_stats import (
    BlockJump,
    Rally,
    played_rallies,
    player_numbers,
    rotations,
    team_numbers,
    their_attacks,
    touch_credits,
)
from vball_footage.rally_outcomes import NO_POINT, RallyOutcome, label_for
from vball_footage.roster import Roster
from vball_footage.touches import TouchLabels

Blockers = Callable[[float, bool], list[tuple[str | None, float]]]  # who went up at an attack, given if we're on the near side

SERVED_BY = {True: "ours", False: "theirs", None: None}


def _result(rally: Rally | None, outcome: RallyOutcome | None) -> str | None:
    if rally is not None:
        return "won" if rally.won else "lost"
    return "replayed" if outcome is not None and outcome.winner == NO_POINT else None


def _touches(rally: Rally) -> list[dict[str, object]]:
    return [{"t": time, "player": toucher, "credits": sorted(credited)}
            for time, toucher, credited in zip(rally.touch_times, rally.touchers, touch_credits(rally), strict=True)]


def _with_jumps(rally: Rally, blockers: Blockers) -> Rally:
    attacks = tuple(their_attacks(rally))
    jumps = tuple(BlockJump(attack, time, player) for attack in attacks for player, time in blockers(attack, rally.our_side == "near"))
    return replace(rally, block_jumps=jumps, watched_attacks=attacks)


def _jumps(rally: Rally) -> list[dict[str, object]]:
    return [{"t": jump.time, "player": jump.player, "credits": ["block_jumps"]} for jump in rally.block_jumps]


def match_view(spans: list[tuple[float, float]], labels: TouchLabels, outcomes: list[RallyOutcome], roster: Roster,
               opponents: frozenset[str] = frozenset(), blockers: Blockers | None = None) -> dict[str, object]:
    """`blockers` is None when nobody's joints were found in this video, so nothing says who went up."""
    finished = played_rallies(spans, labels, outcomes, opponents)
    if blockers is not None:
        finished = [_with_jumps(rally, blockers) for rally in finished]
    played = {rally.number: rally for rally in finished}
    rotation = rotations(finished)
    rallies = []
    score = [0, 0]
    for number, (start, end) in enumerate(spans, start=1):
        rally = played.get(number)
        if rally is not None:
            score[0 if rally.won else 1] += 1
        rallies.append({
            "number": number, "start": start, "end": end, "result": _result(rally, label_for((start, end), outcomes)),
            "how": rally.how if rally else None, "served": SERVED_BY[rally.is_our_serve] if rally else None,
            "score": list(score) if rally else None, "touches": _touches(rally) if rally else [],
            "block_jumps": _jumps(rally) if rally else [], "rotation": rotation.get(number),
        })
    return {"rallies": rallies, "knows_block_jumps": blockers is not None, "numbers": player_numbers(finished), "team": team_numbers(finished),
            "players": [{"id": player.id, "name": player.name, "is_opponent": player.id in opponents} for player in roster.players]}
