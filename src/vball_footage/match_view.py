"""Everything the match view shows beside the video: every rally with its result and touches, and the numbers.

A touch carries what it counts as (match_stats.touch_credits), and the numbers are sums of the same, so the moments
behind any number are the touches that carry it. Rallies not labelled yet are there too, without a result.
"""

from vball_footage.match_stats import (
    Rally,
    played_rallies,
    player_numbers,
    team_numbers,
    touch_credits,
)
from vball_footage.rally_outcomes import NO_POINT, RallyOutcome, label_for
from vball_footage.roster import Roster
from vball_footage.touches import TouchLabels

SERVED_BY = {True: "ours", False: "theirs", None: None}


def _result(rally: Rally | None, outcome: RallyOutcome | None) -> str | None:
    if rally is not None:
        return "won" if rally.won else "lost"
    return "replayed" if outcome is not None and outcome.winner == NO_POINT else None


def _touches(rally: Rally) -> list[dict[str, object]]:
    return [{"t": time, "player": toucher, "credits": sorted(credited)}
            for time, toucher, credited in zip(rally.touch_times, rally.touchers, touch_credits(rally), strict=True)]


def match_view(spans: list[tuple[float, float]], labels: TouchLabels, outcomes: list[RallyOutcome], roster: Roster,
               opponents: frozenset[str] = frozenset()) -> dict[str, object]:
    played = {rally.number: rally for rally in played_rallies(spans, labels, outcomes, opponents)}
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
        })
    finished = list(played.values())
    return {"rallies": rallies, "numbers": player_numbers(finished), "team": team_numbers(finished),
            "players": [{"id": player.id, "name": player.name, "is_opponent": player.id in opponents} for player in roster.players]}
