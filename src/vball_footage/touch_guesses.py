"""What the Label rallies page shows: each clip's proposed and labelled touches, with likely touchers for each."""

from collections.abc import Iterable, Sequence
from dataclasses import asdict

from vball_footage.ball import BallSample
from vball_footage.ball_depth import BallDepth
from vball_footage.body_poses import BodyPoses, hand_distances
from vball_footage.camera_file import SolvedCamera
from vball_footage.court import CourtMap, map_at
from vball_footage.missed_touches import MissedTouch, is_dismissed, missed_touches
from vball_footage.net_side import read_margin, side_by_ball
from vball_footage.rally_outcomes import RallyOutcome, label_for
from vball_footage.rally_over import chances_over, read_over_numbers
from vball_footage.rally_sides import our_sides_seen
from vball_footage.roster import Roster
from vball_footage.servers import (
    SURE_CHANCE,
    UNSURE_CHANCE,
    PastRally,
    is_sure_server,
    likely_servers,
)
from vball_footage.team_guess import TeamModel, evidence
from vball_footage.touches import (
    CHANCE_BY_LEAD,
    CHANCE_BY_LEAD_WITH_CAMERA,
    CHANCE_BY_LEAD_WITH_DEPTH,
    CHANCE_BY_LEAD_WITH_HANDS,
    CHANCE_WITH_NO_FLIGHT,
    OTHER_TEAM,
    SAME_CLIP_SECONDS,
    TOUCHER_CHOICES,
    Box,
    Sightings,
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
    sightings_between,
    sightings_of,
    toucher_distances,
    unnamed_boxes,
)
from vball_footage.two_teams import by_side, from_their_side, only_our_team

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
                 poses: BodyPoses | None = None, opponents: frozenset[str] = frozenset(),
                 team_model: TeamModel | None = None) -> None:
        """`ball` has had its misreads taken out. `opponents` are the named players on the other team."""
        self.spans = spans
        everyone = boxes_by_tenth(tracks)
        self._ball = ball
        self._maps = maps or []
        self._poses = poses
        self.opponents = opponents
        self.team_model = team_model
        self._everyone = everyone
        ours = only_our_team(roster, opponents)
        self.sightings = sightings_of(tracks, ours)
        self._unnamed = unnamed_boxes(tracks, ours)
        self._opponents_seen = {player: seen for player, seen in sightings_of(tracks, roster).items() if player in opponents}
        self._nobody_known = unnamed_boxes(tracks, roster) if opponents else {}
        self.proposed = [beside_someone(propose_touches(ball, *span), ball, everyone) for span in spans]
        moments = [time for times in self.proposed for time in times]
        numbers = read_over_numbers()
        self._over = {time: chance for times, (_, end) in zip(self.proposed, spans, strict=True)
                      for time, chance in chances_over(ball, times, end, self._maps, numbers).items()}
        self._told: dict[float, dict[str, object]] = {}  # every rally's guesses are asked for again after each one labelled
        self._depth = BallDepth(ball, maps, moments, everyone, solved) if maps else None
        self._missed: list[list[MissedTouch]] | None = None
        self._margin = read_margin()
        sides = our_sides_seen(spans, sightings_of(tracks, roster), opponents, maps) if self._margin is not None else []
        self._our_sides = list(zip(spans, sides, strict=False))

    def servers_at(self, past: list[PastRally], time: float) -> dict[str, object]:
        """Who likely served at this moment, and the chance that the first did."""
        court = map_at(self._maps, time)
        is_sure = is_sure_server(past, self.sightings, time, court)
        return {"choices": likely_servers(past, self.sightings, time, court)[:TOUCHER_CHOICES],
                "chance": SURE_CHANCE if is_sure else UNSURE_CHANCE}

    def opponents_serving_at(self, past: list[PastRally], time: float) -> list[str]:
        """Which named opponent likely served at this moment, once it is their serve. `past` is as seen from their side:
        whoever served the last rally serves again when they won it, even in full view behind the far end line."""
        if not self.opponents:
            return []
        last = past[-1].server if past else None
        servers = [last, *likely_servers(past, self._opponents_seen, time, map_at(self._maps, time))]
        return list(dict.fromkeys(player for player in servers if player in self.opponents))[:TOUCHER_CHOICES]

    def missed(self) -> list[list[MissedTouch]]:
        """Where each clip likely holds a touch nobody proposed, worked out once; see missed_touches.py."""
        if self._missed is None:
            self._missed = [missed_touches(self._depth, times) if self._depth is not None else [] for times in self.proposed]
        return self._missed

    def over_at(self, time: float) -> float | None:
        """The chance that the rally was already over by a proposed touch; None for the serve, or when it can't be told."""
        return self._over.get(time)

    def at(self, time: float) -> dict[str, object]:
        """What _guess says of this moment, worked out once."""
        if time not in self._told:
            self._told[time] = self._guess(time)
        return self._told[time]

    def _guess(self, time: float) -> dict[str, object]:
        """Our likeliest touchers, the chance that the first is right, and the chance that the second is once the first is
        ruled out (None when there is no guess)."""
        place = ball_at(self._ball, time)
        costs, has_far, has_hands = self._costs(self.sightings, self._unnamed, place, time)
        ordered = sorted(costs.values())
        chances = CHANCE_BY_LEAD_WITH_HANDS if has_hands else self._chances(time, has_far)
        guess = {"choices": nearest_first(costs), "chance": chance_of_nearest(ordered, chances),
                 "chance_of_second": chance_of_nearest(ordered[1:], chances)}
        guess["ball_says"] = self._ball_says(time)
        if self.team_model is not None:
            past = self._depth.past_net(time) if self._depth is not None else None
            guess["far"] = self.team_model.chance_far(evidence(self._ball, self._maps, self._everyone, past, time))
        return guess | {"their_choices": self._nearest_opponents(place, time)} if self.opponents else guess

    def _ball_says(self, time: float) -> str | None:
        """Whose side the ball's flight puts this touch on, when it is clear; see net_side.py."""
        if self._margin is None or self._depth is None:
            return None
        our_side = next((side for (start, end), side in self._our_sides if start <= time <= end), None)
        return side_by_ball(self._depth.past_net(time), our_side, self._margin)

    def _nearest_opponents(self, place: tuple[float, float] | None, time: float) -> list[str]:
        costs, _, _ = self._costs(self._opponents_seen, self._nobody_known, place, time)
        return nearest_first(costs)

    def _costs(self, sightings: Sightings, unnamed: dict[int, list[Box]], place: tuple[float, float] | None,
               time: float) -> tuple[dict[str, float], bool, bool]:
        """How far each of one side's players was from the ball, and whether its depth and anyone's hands counted."""
        costs = toucher_distances(sightings, place, time, boxes_near(unnamed, time)) if place else {}
        found = {player: box_near(sightings[player], time) for player in costs}
        boxes = {player: None if seen is None else seen[0] for player, seen in found.items()}
        far = self._depth.far_from(boxes, time, self._lately(sightings, costs, time)) if self._depth is not None and costs else None
        if far is not None:
            costs = {player: cost + DEPTH_WEIGHT * far[player] for player, cost in costs.items()}
        hands = hand_distances(self._poses, self._ball, boxes, time) if self._poses is not None else {}
        costs = {player: cost + HAND_WEIGHT * hands.get(player, 0.0) for player, cost in costs.items()}
        return costs, far is not None, bool(hands)

    def _lately(self, sightings: Sightings, players: Iterable[str], time: float) -> dict[str, list[Box]]:
        return {player: [box for at, box in sightings_between(sightings[player], time - 2 * JUMP_SECONDS, time + 2 * JUMP_SECONDS) if abs(at - time) <= JUMP_SECONDS]
                for player in players}

    def _chances(self, time: float, has_place: bool) -> tuple[tuple[float, float], ...]:
        """How often guesses were right when as much was known about the ball's place as at this moment."""
        if self._depth is None or not self._depth.is_trusted(time):
            return CHANCE_BY_LEAD
        if not has_place:
            return CHANCE_WITH_NO_FLIGHT
        return CHANCE_BY_LEAD_WITH_CAMERA if self._depth.is_solved(time) else CHANCE_BY_LEAD_WITH_DEPTH


def _name_their_server(serve: dict[str, object], servers: list[str]) -> None:
    """When it's the other team's serve, the opponents known by name come first. How often that is right isn't measured."""
    if servers and serve["choices"][:1] == [OTHER_TEAM]:
        serve.update({"choices": [*servers, *serve["choices"]], "chance": None})


def touches_state(spans: list[tuple[float, float]], guesser: TouchGuesser, roster: Roster, labels: TouchLabels,
                  outcomes: list[RallyOutcome], dismissed: Sequence[float] = ()) -> dict[str, object]:
    """`guesser` was made for these same clips. `dismissed` are the times of the missed-touch hints a person said no to.
    A hint is never among a clip's touches or proposals: it has its own list."""
    missed = guesser.missed()
    guess = guesser.at
    opponents = guesser.opponents
    past = past_rallies(spans, by_side(labels, opponents), outcomes)
    past_to_them = past_rallies(spans, from_their_side(labels, opponents), outcomes) if opponents else []
    rallies = []
    for index, span in enumerate(spans):
        labelled = [{"t": touch.t, "player": touch.player, **guess(touch.t)} for touch in _touches_in(span, labels)]
        proposed = [{"t": time, "over": guesser.over_at(time), **guess(time)} for time in guesser.proposed[index]]
        left_times = _left_in(span, labels)
        left = None if left_times is None else [{"t": time, "over": guesser.over_at(time), **guess(time)} for time in left_times]
        serve_is_left = bool(left) and (not labelled or left[0]["t"] < labelled[0]["t"])
        for touches in (labelled, proposed, left if serve_is_left else None):
            if touches and span[0] >= MID_RALLY_SECONDS:
                serve = float(touches[0]["t"])
                touches[0].update(guesser.servers_at(past[:index], serve))
                _name_their_server(touches[0], guesser.opponents_serving_at(past_to_them[:index], serve))
        rallies.append({"start": span[0], "end": span[1], "touches": labelled, "proposed": proposed, "left": left,
                        "checked": _is_checked(span, labels),
                        "hints": [asdict(hint) for hint in missed[index] if not is_dismissed(hint.t, dismissed)]})
    return {"rallies": rallies, "players": {player.id: player.name for player in roster.players}, "opponents": sorted(opponents)}
