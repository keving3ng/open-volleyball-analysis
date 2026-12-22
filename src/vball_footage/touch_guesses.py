"""What the Label rallies page shows: each clip's proposed and labelled touches, with likely touchers for each."""

from vball_footage.ball import BallSample
from vball_footage.rally_outcomes import RallyOutcome, label_for
from vball_footage.roster import Roster
from vball_footage.servers import PastRally, likely_servers
from vball_footage.touches import (
    SAME_CLIP_SECONDS,
    TOUCHER_CHOICES,
    Sightings,
    Touch,
    TouchLabels,
    ball_at,
    likely_touchers,
    propose_touches,
    sightings_of,
)

MID_RALLY_SECONDS = 1.0  # a clip starting this near the video's start may have missed the serve


def _touches_in(span: tuple[float, float], labels: TouchLabels) -> list[Touch]:
    return [touch for touch in labels.touches if span[0] <= touch.t <= span[1]]


def _is_checked(span: tuple[float, float], labels: TouchLabels) -> bool:
    return any(abs(span[0] - done[0]) <= SAME_CLIP_SECONDS for done in labels.checked)


def past_rallies(spans: list[tuple[float, float]], labels: TouchLabels, outcomes: list[RallyOutcome]) -> list[PastRally]:
    """Who served and who won each clip, as far as labelled."""
    past = []
    for span in spans:
        touches = _touches_in(span, labels)
        served = touches[0].player if touches and _is_checked(span, labels) and span[0] >= MID_RALLY_SECONDS else None
        outcome = label_for(span, outcomes)
        past.append(PastRally(served, outcome.winner if outcome else None))
    return past


def server_choices(past: list[PastRally], sightings: Sightings, time: float) -> list[str]:
    return likely_servers(past, sightings, time)[:TOUCHER_CHOICES]


def touches_state(spans: list[tuple[float, float]], ball: list[BallSample], tracks: list[dict], roster: Roster,
                  labels: TouchLabels, outcomes: list[RallyOutcome]) -> dict[str, object]:
    sightings = sightings_of(tracks, roster)
    past = past_rallies(spans, labels, outcomes)

    def choices(time: float) -> list[str]:
        place = ball_at(ball, time)
        return likely_touchers(sightings, place, time) if place else []

    rallies = []
    for index, span in enumerate(spans):
        labelled = [{"t": touch.t, "player": touch.player, "choices": choices(touch.t)} for touch in _touches_in(span, labels)]
        proposed = [{"t": time, "choices": choices(time)} for time in propose_touches(ball, *span)]
        for touches in (labelled, proposed):
            if touches and span[0] >= MID_RALLY_SECONDS:
                touches[0]["choices"] = server_choices(past[:index], sightings, float(touches[0]["t"]))
        rallies.append({"start": span[0], "end": span[1], "touches": labelled, "proposed": proposed,
                        "checked": _is_checked(span, labels)})
    return {"rallies": rallies, "players": {player.id: player.name for player in roster.players}}
