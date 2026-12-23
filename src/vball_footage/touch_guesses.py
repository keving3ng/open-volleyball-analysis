"""What the Label rallies page shows: each clip's proposed and labelled touches, with likely touchers for each."""

from collections.abc import Iterable

from vball_footage.ball import BallSample
from vball_footage.ball_depth import BallDepth
from vball_footage.body_poses import BodyPoses, hand_distances
from vball_footage.camera_file import SolvedCamera
from vball_footage.court import CourtMap, map_at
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
    CHANCE_BY_LEAD,
    CHANCE_BY_LEAD_WITH_CAMERA,
    CHANCE_BY_LEAD_WITH_DEPTH,
    CHANCE_BY_LEAD_WITH_HANDS,
    CHANCE_WITH_NO_FLIGHT,
    SAME_CLIP_SECONDS,
    TOUCHER_CHOICES,
    Box,
    Touch,
    TouchLabels,
    ball_at,
    beside_someone,
    box_near,
    boxes_by_tenth,
    boxes_near,
    chance_of_nearest,
    nearest_first,
    propose_touches,
    sightings_of,
    toucher_distances,
    unnamed_boxes,
)

DEPTH_WEIGHT = 0.4  # box heights in the picture that one metre on the floor counts for
HAND_WEIGHT = 2.0  # box heights that one body height between hand and ball counts for
JUMP_SECONDS = 0.3  # a jumper is placed where they stood this long before or after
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


class TouchGuesser:
    """Who of ours likely touched the ball at any moment of one video."""

    def __init__(self, spans: list[tuple[float, float]], ball: list[BallSample], tracks: list[dict], roster: Roster,
                 maps: list[CourtMap] | None, solved: SolvedCamera | None = None,
                 poses: BodyPoses | None = None) -> None:
        """`ball` has had its misreads taken out."""
        everyone = boxes_by_tenth(tracks)
        self._ball = ball
        self._maps = maps or []
        self._poses = poses
        self.sightings = sightings_of(tracks, roster)
        self._unnamed = unnamed_boxes(tracks, roster)
        self.proposed = [beside_someone(propose_touches(ball, *span), ball, everyone) for span in spans]
        moments = [time for times in self.proposed for time in times]
        self._told: dict[float, dict[str, object]] = {}  # every rally's guesses are asked for again after each one labelled
        self._depth = BallDepth(ball, maps, moments, everyone, solved) if maps else None

    def servers_at(self, past: list[PastRally], time: float) -> dict[str, object]:
        """Who likely served at this moment, and the chance that the first did."""
        court = map_at(self._maps, time)
        is_sure = is_sure_server(past, self.sightings, time, court)
        return {"choices": likely_servers(past, self.sightings, time, court)[:TOUCHER_CHOICES],
                "chance": SURE_CHANCE if is_sure else UNSURE_CHANCE}

    def at(self, time: float) -> dict[str, object]:
        """What _guess says of this moment, worked out once."""
        if time not in self._told:
            self._told[time] = self._guess(time)
        return self._told[time]

    def _guess(self, time: float) -> dict[str, object]:
        """Our likeliest touchers, the chance that the first is right, and the chance that the second is once the first is
        ruled out (None when there is no guess)."""
        place = ball_at(self._ball, time)
        costs = toucher_distances(self.sightings, place, time, boxes_near(self._unnamed, time)) if place else {}
        found = {player: box_near(self.sightings[player], time) for player in costs}
        boxes = {player: None if seen is None else seen[0] for player, seen in found.items()}
        far = self._depth.far_from(boxes, time, self._lately(costs, time)) if self._depth is not None and costs else None
        if far is not None:
            costs = {player: cost + DEPTH_WEIGHT * far[player] for player, cost in costs.items()}
        hands = hand_distances(self._poses, self._ball, boxes, time) if self._poses is not None else {}
        costs = {player: cost + HAND_WEIGHT * hands.get(player, 0.0) for player, cost in costs.items()}
        ordered = sorted(costs.values())
        chances = CHANCE_BY_LEAD_WITH_HANDS if hands else self._chances(time, far is not None)
        return {"choices": nearest_first(costs), "chance": chance_of_nearest(ordered, chances),
                "chance_of_second": chance_of_nearest(ordered[1:], chances)}

    def _lately(self, players: Iterable[str], time: float) -> dict[str, list[Box]]:
        return {player: [box for at, box in self.sightings[player] if abs(at - time) <= JUMP_SECONDS] for player in players}

    def _chances(self, time: float, has_place: bool) -> tuple[tuple[float, float], ...]:
        """How often guesses were right when as much was known about the ball's place as at this moment."""
        if self._depth is None or not self._depth.is_trusted(time):
            return CHANCE_BY_LEAD
        if not has_place:
            return CHANCE_WITH_NO_FLIGHT
        return CHANCE_BY_LEAD_WITH_CAMERA if self._depth.is_solved(time) else CHANCE_BY_LEAD_WITH_DEPTH


def touches_state(spans: list[tuple[float, float]], guesser: TouchGuesser, roster: Roster, labels: TouchLabels,
                  outcomes: list[RallyOutcome]) -> dict[str, object]:
    """`guesser` was made for these same clips."""
    guess = guesser.at
    past = past_rallies(spans, labels, outcomes)
    rallies = []
    for index, span in enumerate(spans):
        labelled = [{"t": touch.t, "player": touch.player, **guess(touch.t)} for touch in _touches_in(span, labels)]
        proposed = [{"t": time, **guess(time)} for time in guesser.proposed[index]]
        left_times = _left_in(span, labels)
        left = None if left_times is None else [{"t": time, **guess(time)} for time in left_times]
        serve_is_left = bool(left) and (not labelled or left[0]["t"] < labelled[0]["t"])
        for touches in (labelled, proposed, left if serve_is_left else None):
            if touches and span[0] >= MID_RALLY_SECONDS:
                touches[0].update(guesser.servers_at(past[:index], float(touches[0]["t"])))
        rallies.append({"start": span[0], "end": span[1], "touches": labelled, "proposed": proposed, "left": left,
                        "checked": _is_checked(span, labels)})
    return {"rallies": rallies, "players": {player.id: player.name for player in roster.players}}
