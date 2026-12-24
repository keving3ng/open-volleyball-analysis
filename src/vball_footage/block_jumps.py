"""Who went up to block each attack, whether or not they touched the ball.

A blocker stands at the net with both hands above it. The camera says how high the hands are, for someone at the net, and
where the feet were before and after the jump. Tracking often loses a player's name in the air, so a jumper is named by
what they wear, among those who were near enough and are seen nowhere else.

On one game checked by eye, it counted the right number of blockers at 24 of 30 attacks, and named 34 of 38 of them.
"""

from bisect import bisect_left, bisect_right
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from vball_footage.ball_depth import CourtView
from vball_footage.body_poses import ARMS, HIPS, PAST_THE_WRIST, SHOULDERS, BodyPoses
from vball_footage.camera_file import SolvedCamera
from vball_footage.clothing import Wardrobe
from vball_footage.court import CourtMap, map_at
from vball_footage.touches import Box, Sightings, sightings_around
from vball_footage.tracking import iou

NET_ALONG, COURT_WIDTH = 9.0, 9.0  # metres
FROM_THE_NET = 0.6  # where a blocker jumps
BEFORE_ATTACK, AFTER_ATTACK = 0.27, 0.4  # seconds looked at around the hit
HANDS_UP = 2.0  # metres: the lower hand of a blocker. Hands that aren't up measured under 1.8
TORSO_METRES = (0.36, 0.68)  # someone nearer the camera than the net looks bigger than this, someone behind it smaller
OUTSIDE_COURT = 0.6  # metres past a sideline: the referee stands further out
SURE_HAND, SURE_BODY = 0.25, 0.3
STOOD_SECONDS = (1.0, 1.2)  # before and after, when the feet show where they stood
FARTHEST_STOOD = 2.3  # metres from the net
SAME_PLACE_PIXELS, SAME_SIZE = 60.0, (0.6, 1.25)
STANDING_SHARE = 0.15  # feet in the air look further away, so the nearest places are where they stood
SAME_PERSON = 0.35
SAME_JUMPER = 0.7  # metres across, from one frame to another: two blockers side by side stand further apart
FOUND_TWICE = 0.4  # metres: nearer than this in one frame, two findings are of one person
FEWEST_FRAMES = 2
NAMED_SECONDS = 0.2
LOST_SECONDS = 1.6  # someone unseen for longer could be anywhere
RUN_SPEED, NEAR_ENOUGH = 3.5, 1.0  # metres a second, and metres
WORN_NAME = 2.0  # what a name tracking still has in the air counts for, beside the clothes (a log chance)
FEWEST_CHANCES = -3.0  # clothes that fit worse than this aren't theirs
FOLLOWED_TWICE = 1.2  # metres: an unnamed jumper this near a named one, in the same clothes, is them again


@dataclass(frozen=True)
class Jumper:
    time: float  # when the hands were highest
    across: float  # metres from the left sideline
    along: float  # where they stood, metres from the near end line
    reach: float  # metres, the higher hand
    box: Box
    rows: tuple[int, ...]  # of the joints


class BlockFinder:
    def __init__(self, poses: BodyPoses, tracks: list[dict], sightings: Sightings, wardrobe: Wardrobe, maps: list[CourtMap],
                 solved: SolvedCamera | None) -> None:
        self._poses = poses
        self._sightings = sightings  # of the team whose blockers are wanted
        self._wardrobe = wardrobe
        self._maps = maps
        self._views = {court: CourtView(court, solved if solved is not None and solved.valid_from == court.valid_from else None)
                       for court in maps}
        everyone = sorted(((float(sample["t"]), sample["box"]) for track in tracks for sample in track["samples"]), key=lambda seen: seen[0])
        self._times = [time for time, _ in everyone]
        self._boxes = [box for _, box in everyone]

    def _view_at(self, time: float) -> CourtView | None:
        court = map_at(self._maps, time)
        return None if court is None else self._views[court]

    def _stood_along(self, box: Box, time: float, view: CourtView) -> float | None:
        """How far along the court someone in the air had stood, or came down."""
        first, last = bisect_left(self._times, time - STOOD_SECONDS[0]), bisect_right(self._times, time + STOOD_SECONDS[1])
        middle, height = (box[0] + box[2]) / 2, box[3] - box[1]
        same = [other for other in self._boxes[first:last] if abs((other[0] + other[2]) / 2 - middle) < SAME_PLACE_PIXELS
                and SAME_SIZE[0] < (other[3] - other[1]) / height < SAME_SIZE[1]]
        places = [along for along in (float(view.feet(other)[1]) for other in same) if abs(along - NET_ALONG) < FARTHEST_STOOD * 2]
        return float(np.quantile(places, STANDING_SHARE)) if places else None

    def _with_hands_up(self, row: int, view: CourtView, plane: float) -> tuple[float, float] | None:
        """How far across the court this person was and how high they reached, if they had both hands above the net."""
        joints = self._poses.joints[row]
        wrists = [wrist for wrist, _ in ARMS]
        if joints[wrists, 2].min() < SURE_HAND or joints[[*SHOULDERS, *HIPS], 2].min() < SURE_BODY:
            return None
        hands = [joints[wrist, :2] + PAST_THE_WRIST * (joints[wrist, :2] - joints[elbow, :2]) for wrist, elbow in ARMS]
        places = view.on_upright(np.array([*hands, joints[SHOULDERS, :2].mean(axis=0), joints[HIPS, :2].mean(axis=0)]), plane)
        torso = places[2, 1] - places[3, 1]
        is_there = TORSO_METRES[0] < torso < TORSO_METRES[1] and -OUTSIDE_COURT < places[3, 0] < COURT_WIDTH + OUTSIDE_COURT
        return (float(places[3, 0]), float(places[:2, 1].max())) if is_there and places[:2, 1].min() >= HANDS_UP else None

    def jumpers(self, attack: float, is_near_side: bool) -> list[Jumper]:
        """Everyone at the net on this side with both hands up around the time of the other side's attack."""
        view = self._view_at(attack)
        if view is None:
            return []
        plane = NET_ALONG - FROM_THE_NET if is_near_side else NET_ALONG + FROM_THE_NET
        first, last = (int(row) for row in np.searchsorted(self._poses.times, [attack - BEFORE_ATTACK, attack + AFTER_ATTACK]))
        people: list[list[Jumper]] = []
        for row in range(first, last):
            up = self._with_hands_up(row, view, plane)
            box = [float(edge) for edge in self._poses.boxes[row]]
            stood = self._stood_along(box, attack, view) if up else None
            if up is None or stood is None:
                continue
            seen = Jumper(float(self._poses.times[row]), up[0], stood, up[1], box, (row,))
            if any(person[-1].time == seen.time and abs(person[-1].across - seen.across) < FOUND_TWICE for person in people):
                continue
            same = min((person for person in people if person[-1].time != seen.time and abs(person[-1].across - seen.across) < SAME_JUMPER),
                       key=lambda person: abs(person[-1].across - seen.across), default=None)
            if same is None:
                people.append([seen])
            else:
                same.append(seen)
        found = []
        for person in people:
            along = float(np.median([seen.along for seen in person]))
            from_net = NET_ALONG - along if is_near_side else along - NET_ALONG
            if len(person) >= FEWEST_FRAMES and 0 <= from_net <= FARTHEST_STOOD:
                best = max(person, key=lambda seen: seen.reach)
                found.append(Jumper(best.time, best.across, along, best.reach, best.box, tuple(row for seen in person for row in seen.rows)))
        return found

    def blockers(self, attack: float, is_near_side: bool) -> list[tuple[str | None, float]]:
        """Everyone on this side who went up at the other side's attack: who, or None when it can't be told, and when."""
        jumpers = self.jumpers(attack, is_near_side)
        named = self.names(jumpers)
        found = []
        for jumper, player in zip(jumpers, named, strict=True):
            fits = self._wardrobe.fits(jumper.rows) if player is None else {}
            likeliest = max(fits, key=fits.__getitem__, default=None)
            is_again = any(other == likeliest and other is not None and abs(jumpers[place].across - jumper.across) < FOLLOWED_TWICE
                           for place, other in enumerate(named))
            if not is_again:
                found.append((player, jumper.time))
        return found

    def names(self, jumpers: Sequence[Jumper]) -> list[str | None]:
        """Who each jumper was, nobody twice: whoever's clothes fit best, of those who could have been there."""
        chances = sorted(((chance, place, player) for place, jumper in enumerate(jumpers)
                          for player, chance in self._chances(jumper).items()), reverse=True)
        named: list[str | None] = [None] * len(jumpers)
        for chance, place, player in chances:
            if chance >= FEWEST_CHANCES and named[place] is None and player not in named:
                named[place] = player
        return named

    def _chances(self, jumper: Jumper) -> dict[str, float]:
        fits = self._wardrobe.fits(jumper.rows)
        return {player: fit + bonus for player, fit in fits.items() if (bonus := self._tracking_says(player, jumper)) is not None}

    def _tracking_says(self, player: str, jumper: Jumper) -> float | None:
        """None when they were seen elsewhere at the time, or too far off just before or after."""
        overlap = max((iou(tuple(box), tuple(jumper.box)) for _, box in sightings_around(self._sightings[player], jumper.time, NAMED_SECONDS)),
                      default=None)
        if overlap is not None:
            return WORN_NAME if overlap >= SAME_PERSON else None
        too_far = self._way_to(player, jumper)
        return None if too_far is not None and too_far > NEAR_ENOUGH else 0.0

    def _way_to(self, player: str, jumper: Jumper) -> float | None:
        """Metres further than they could have run since or before they were seen; None when that was too long ago."""
        view = self._view_at(jumper.time)
        seen = self._sightings[player]
        if view is None:
            return None
        near = sightings_around(seen, jumper.time, LOST_SECONDS)
        ways = [float(np.hypot(*(view.feet(box) - [jumper.across, jumper.along]))) - RUN_SPEED * abs(time - jumper.time) for time, box in near]
        return max(ways, default=None)
