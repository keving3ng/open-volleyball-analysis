"""What the Label rallies page shows: each clip's proposed and labelled touches, with likely touchers for each."""

from vball_footage.ball import BallSample
from vball_footage.ball_path import without_misreads
from vball_footage.rally_outcomes import RallyOutcome, label_for
from vball_footage.roster import Roster
from vball_footage.servers import (
    SURE_CHANCE,
    UNSURE_CHANCE,
    PastRally,
    is_sure_server,
    likely_servers,
)
from vball_footage.touches import (
    SAME_CLIP_SECONDS,
    TOUCHER_CHOICES,
    Box,
    Sightings,
    Touch,
    TouchLabels,
    ball_at,
    beside_someone,
    boxes_by_tenth,
    boxes_near,
    chance_of_nearest,
    nearest_first,
    propose_touches,
    sightings_of,
    toucher_distances,
    unnamed_boxes,
)

MID_RALLY_SECONDS = 1.0  # a clip starting this near the video's start may have missed the serve


def _touches_in(span: tuple[float, float], labels: TouchLabels) -> list[Touch]:
    return [touch for touch in labels.touches if span[0] <= touch.t <= span[1]]


def _is_checked(span: tuple[float, float], labels: TouchLabels) -> bool:
    return any(abs(span[0] - done[0]) <= SAME_CLIP_SECONDS for done in labels.checked)


def _left_in(span: tuple[float, float], labels: TouchLabels) -> list[float] | None:
    """The moments still to name in a clip already begun, or None when it wasn't: then the proposals are."""
    clip = next((clip for clip in labels.unfinished if abs(span[0] - clip.start) <= SAME_CLIP_SECONDS), None)
    return None if clip is None else [time for time in clip.left if span[0] <= time <= span[1]]


def past_rallies(spans: list[tuple[float, float]], labels: TouchLabels, outcomes: list[RallyOutcome]) -> list[PastRally]:
    """Who served and who won each clip, as far as labelled."""
    past = []
    for span in spans:
        touches = _touches_in(span, labels)
        served = touches[0].player if touches and _is_checked(span, labels) and span[0] >= MID_RALLY_SECONDS else None
        outcome = label_for(span, outcomes)
        past.append(PastRally(served, outcome.winner if outcome else None))
    return past


def guess_at(ball: list[BallSample], sightings: Sightings, unnamed: dict[int, list[Box]], time: float) -> dict[str, object]:
    """Our likeliest touchers at this moment, and the chance that the first is right (None when there is no guess)."""
    place = ball_at(ball, time)
    distances = toucher_distances(sightings, place, time, boxes_near(unnamed, time)) if place else {}
    return {"choices": nearest_first(distances),
            "chance": chance_of_nearest(distances.values())}


def server_choices(past: list[PastRally], sightings: Sightings, time: float) -> list[str]:
    return likely_servers(past, sightings, time)[:TOUCHER_CHOICES]


def touches_state(spans: list[tuple[float, float]], ball: list[BallSample], tracks: list[dict], roster: Roster,
                  labels: TouchLabels, outcomes: list[RallyOutcome]) -> dict[str, object]:
    ball = without_misreads(ball)
    sightings = sightings_of(tracks, roster)
    past = past_rallies(spans, labels, outcomes)
    unnamed = unnamed_boxes(tracks, roster)
    everyone = boxes_by_tenth(tracks)

    def guess(time: float) -> dict[str, object]:
        return guess_at(ball, sightings, unnamed, time)

    rallies = []
    for index, span in enumerate(spans):
        labelled = [{"t": touch.t, "player": touch.player, **guess(touch.t)} for touch in _touches_in(span, labels)]
        proposed = [{"t": time, **guess(time)} for time in beside_someone(propose_touches(ball, *span), ball, everyone)]
        left_times = _left_in(span, labels)
        left = None if left_times is None else [{"t": time, **guess(time)} for time in left_times]
        serve_is_left = bool(left) and (not labelled or left[0]["t"] < labelled[0]["t"])
        for touches in (labelled, proposed, left if serve_is_left else None):
            if touches and span[0] >= MID_RALLY_SECONDS:
                serve = float(touches[0]["t"])
                touches[0]["choices"] = server_choices(past[:index], sightings, serve)
                touches[0]["chance"] = SURE_CHANCE if is_sure_server(past[:index], sightings, serve) else UNSURE_CHANCE
        rallies.append({"start": span[0], "end": span[1], "touches": labelled, "proposed": proposed, "left": left,
                        "checked": _is_checked(span, labels)})
    return {"rallies": rallies, "players": {player.id: player.name for player in roster.players}}
