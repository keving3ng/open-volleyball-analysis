"""Touches: the moments someone plays the ball, labelled by a person, proposed from the ball track.

review/touches.json (git-ignored with the rest of work/):
    {"touches": [{"t": 99.81, "player": "p3"}], "checked": [{"start": 96.49, "end": 140.6}],
     "unfinished": [{"start": 150.2, "end": 161.0, "left": [153.4]}]}

`player` is a roster player id, or null when the toucher isn't known yet. `checked` lists clips gone through
to the end, and `unfinished` what is still to name in clips begun (see TouchLabels).

A touch is proposed where the ball's path bends sharply: between two short runs of sightings, its velocity
changes by far more than gravity alone could in that time. The top of an arc bends slowly and is left out.
The likeliest toucher is the named person whose upper body is nearest the ball at that moment.
"""

import json
import math
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from vball_footage.ball import BallSample
from vball_footage.ball_path import bend_times, gentle_bends, serve_time
from vball_footage.roster import (
    ROSTER_FILE_NAME,
    Roster,
    player_for,
    read_roster,
    stretches_of,
)
from vball_footage.whole_file import write_whole

TOUCHES_FILE_NAME = "touches.json"
# Untuned first values, chosen so the home gym gets about one proposal every two seconds of clip (live play has
# a touch about every second, and clips include dead time); touches labelled in the editor will tune them.
SAME_TOUCH_SECONDS = 0.35
SAME_CLIP_SECONDS = 1.5  # a checked clip whose start moved this little is still the same clip
TOUCHER_CHOICES = 3
TOUCHER_SECONDS = 0.3  # a box sample this close to the touch counts as there
BRIDGE_SECONDS = 2.0  # a player lost and found again within this is taken to have moved straight between the two
LINGER_SECONDS = 0.5  # one just lost, or about to be found, is taken to be about where they were seen
UNSEEN_COST = 0.3  # box heights added per second away from the nearest sighting: someone in view goes first
UNNAMED_COST = 0.1  # box heights added for a guess that someone unnamed at the ball is a player not seen elsewhere,
GONE_COST = 0.05  # and for each second since they were last seen,
AWAY_COST = 0.1  # and for each box height from where that was
# The likeliest player's lead over the next, in box heights, and how often they were then the one who touched it. Measured
# on 94 rallies of three videos, counting a proposal that was no touch as wrong.
CHANCE_BY_LEAD = ((0.3, 0.58), (0.15, 0.41), (-math.inf, 0.29))
CHANCE_BY_LEAD_WITH_DEPTH = ((1.0, 0.92), (0.6, 0.76), (0.3, 0.41), (-math.inf, 0.32))  # when ball_depth.py had its say
CHANCE_BY_LEAD_WITH_CAMERA = ((1.0, 0.93), (0.6, 0.63), (0.3, 0.46), (-math.inf, 0.22))  # and knew the camera from the lines
CHANCE_BY_LEAD_WITH_HANDS = ((1.5, 0.95), (1.0, 0.9), (-math.inf, 0.5))  # when body_poses.py saw their hands, on 189 rallies of five videos
CHANCE_WITH_NO_FLIGHT = ((-math.inf, 0.1),)  # when it usually has, but no falling ball fits this moment: most often it was no touch
REACH = 0.5  # box heights: a ball further than this from everyone wasn't touched
KNEES = 0.4  # of a person's height: a ball turning lower than this hit the floor. On 189 labelled rallies, 0.3 left 12 more false touches and found no more real ones
TENTHS = 10
NEAR_TENTHS = 2  # people are looked for a few times a second, so a box up to this long before or after counts
UPPER_BODY = 0.5  # the top half of a box: hands and arms
OTHER_TEAM = "other_team"  # stored as the toucher when someone on the other team touched the ball

Box = list[float]
Sightings = dict[str, list[tuple[float, Box]]]  # per player, when and where they were seen, in time order


@dataclass(frozen=True)
class Touch:
    t: float
    player: str | None


@dataclass(frozen=True)
class UnfinishedClip:
    """A clip begun but not gone through: the moments still to name, in place of what was proposed there."""

    start: float
    end: float
    left: list[float]


@dataclass(frozen=True)
class TouchLabels:
    touches: list[Touch]
    # Clips a person went through to the end: there, a proposed touch left unlabelled was wrong, and a labelled
    # touch nothing proposed was missed. Elsewhere, unlabelled proposals are just not looked at yet.
    checked: list[tuple[float, float]]
    # Without this, a proposal taken out or moved would come back each time the page loads.
    unfinished: list[UnfinishedClip] = field(default_factory=list)


def _is_time(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def _touch_from(item: object) -> Touch | None:
    if not isinstance(item, dict) or not _is_time(item.get("t")):
        return None
    player = item.get("player")
    if player is not None and (not isinstance(player, str) or not player):
        return None
    return Touch(float(item["t"]), player)


def _unfinished_from(item: object) -> UnfinishedClip | None:
    if not isinstance(item, dict) or not _is_time(item.get("start")) or not _is_time(item.get("end")):
        return None
    left = item.get("left")
    if not isinstance(left, list) or not all(_is_time(time) for time in left):
        return None
    return UnfinishedClip(float(item["start"]), float(item["end"]), sorted(float(time) for time in left))


def touches_from(payload: object) -> TouchLabels | None:
    """The labels in a touches.json payload, or None if anything is malformed."""
    if not isinstance(payload, dict) or not isinstance(payload.get("touches"), list):
        return None
    touches = [_touch_from(item) for item in payload["touches"]]
    raw_checked = payload.get("checked", [])
    if not isinstance(raw_checked, list) or any(touch is None for touch in touches):
        return None
    checked = [(float(item["start"]), float(item["end"])) for item in raw_checked
               if isinstance(item, dict) and _is_time(item.get("start")) and _is_time(item.get("end"))]
    raw_unfinished = payload.get("unfinished", [])
    if len(checked) != len(raw_checked) or not isinstance(raw_unfinished, list):
        return None
    unfinished = [clip for item in raw_unfinished if (clip := _unfinished_from(item)) is not None]
    if len(unfinished) != len(raw_unfinished):
        return None
    return TouchLabels(sorted((touch for touch in touches if touch is not None), key=lambda touch: touch.t),
                       checked, unfinished)


def read_touches(path: Path) -> TouchLabels:
    """The labels, with the touches of a player joined into another since given to that one."""
    if not path.exists():
        return TouchLabels([], [])
    labels = touches_from(json.loads(path.read_text()))
    if labels is None:
        raise ValueError(f"{path} is not a valid touches file")
    joined = read_roster(path.with_name(ROSTER_FILE_NAME)).joined
    return replace(labels, touches=[replace(touch, player=joined.get(touch.player, touch.player)) for touch in labels.touches]) if joined else labels


def write_touches(labels: TouchLabels, path: Path) -> None:
    payload = {"touches": [asdict(touch) for touch in labels.touches],
               "checked": [{"start": start, "end": end} for start, end in labels.checked],
               "unfinished": [asdict(clip) for clip in labels.unfinished]}
    write_whole(path, json.dumps(payload, indent=2) + "\n")


def propose_touches(ball: list[BallSample], start: float, end: float) -> list[float]:
    """The serve and the times the ball's path bends, sharp bends before gentle ones, at most one per SAME_TOUCH_SECONDS. `ball` has had its misreads taken out (ball_path.without_misreads)."""
    seen = [sample for sample in ball if sample.detected and start <= sample.time <= end]
    if not seen:
        return []
    serve = serve_time(seen)
    sharp = bend_times(seen, SAME_TOUCH_SECONDS)
    bends = sorted([*sharp, *gentle_bends(seen, SAME_TOUCH_SECONDS, sharp)])
    return [serve, *(time for time in bends if time - serve >= SAME_TOUCH_SECONDS)]


def ball_at(ball: list[BallSample], time: float) -> tuple[float, float] | None:
    """Where the ball was seen nearest this time, if it was seen close enough to it. `ball` is in time order."""
    first = bisect_left(ball, time - TOUCHER_SECONDS, key=lambda sample: sample.time)
    last = bisect_right(ball, time + TOUCHER_SECONDS, key=lambda sample: sample.time)
    seen = [sample for sample in ball[first:last] if sample.detected]
    if not seen:
        return None
    nearest = min(seen, key=lambda sample: abs(sample.time - time))
    return nearest.x, nearest.y


def boxes_by_tenth(tracks: list[dict]) -> dict[int, list[Box]]:
    """Everyone seen, by tenth of a second."""
    boxes: dict[int, list[Box]] = {}
    for track in tracks:
        for sample in track["samples"]:
            boxes.setdefault(round(float(sample["t"]) * TENTHS), []).append(sample["box"])
    return boxes


def _distance_from(box: Box, place: tuple[float, float]) -> float:
    """How far a place is from a person's box, in box heights; 0 inside it."""
    left, top, right, bottom = box
    dx = max(left - place[0], 0.0, place[0] - right)
    dy = max(top - place[1], 0.0, place[1] - bottom)
    return math.hypot(dx, dy) / max(bottom - top, 1.0)


def _height_above_feet(box: Box, place: tuple[float, float]) -> float:
    """How high a place is on a person, from 0 at their feet to 1 at the top of their head."""
    return (box[3] - place[1]) / max(box[3] - box[1], 1.0)


def beside_someone(times: list[float], ball: list[BallSample], everyone: dict[int, list[Box]]) -> list[float]:
    """The proposed times when the ball was within anyone's reach, named or not. A bend in the ball's path with
    nobody there is a misread sighting, or the ball going out of the picture and back; one below the knees of whoever
    is nearest is a bounce or a pick-up. The first time is the serve, often by someone out of the picture, so it always
    stays. `everyone` is boxes_by_tenth of all tracks."""
    if not everyone:
        return times

    def is_in_reach(time: float) -> bool:
        place = ball_at(ball, time)
        if place is None:
            return True
        nearest = min(boxes_near(everyone, time), key=lambda box: _distance_from(box, place), default=None)
        return nearest is not None and _distance_from(nearest, place) <= REACH and _height_above_feet(nearest, place) >= KNEES

    return times[:1] + [time for time in times[1:] if is_in_reach(time)]


def named_stretches(tracks: list[dict], roster: Roster) -> list[tuple[str, dict]]:
    """Each named stretch with its player id."""
    return [(owner, track) for track in stretches_of(tracks, roster) if (owner := player_for(track, roster))]


def sightings_of(tracks: list[dict], roster: Roster) -> Sightings:
    """Every named player's sightings, all their stretches together."""
    seen: Sightings = {}
    for owner, track in named_stretches(tracks, roster):
        seen.setdefault(owner, []).extend((float(sample["t"]), sample["box"]) for sample in track["samples"])
    return {owner: sorted(samples, key=lambda sample: sample[0]) for owner, samples in seen.items()}


def _between(before: tuple[float, Box], after: tuple[float, Box], time: float) -> Box:
    share = (time - before[0]) / (after[0] - before[0])
    return [start + (end - start) * share for start, end in zip(before[1], after[1], strict=True)]


def box_near(samples: list[tuple[float, Box]], time: float) -> tuple[Box, float] | None:
    """A player's box at this moment and how many seconds from a real sighting it is.

    A jump, a dive or a crowd at the net often loses someone just as they play the ball, so a short time unseen is
    bridged. None when they weren't seen near enough to say."""
    index = bisect_left(samples, time, key=lambda sample: sample[0])
    around = samples[max(index - 1, 0):index + 1]
    if not around:
        return None
    nearest = min(around, key=lambda sample: abs(sample[0] - time))
    away = abs(nearest[0] - time)
    if away <= TOUCHER_SECONDS:
        return nearest[1], 0.0
    if 0 < index < len(samples) and samples[index][0] - samples[index - 1][0] <= BRIDGE_SECONDS:
        return _between(samples[index - 1], samples[index], time), away
    return (nearest[1], away) if away <= LINGER_SECONDS else None


def sightings_between(samples: list[tuple[float, Box]], start: float, end: float) -> list[tuple[float, Box]]:
    """A player's sightings from one moment to another, found without reading the whole match."""
    return samples[bisect_left(samples, start, key=lambda sample: sample[0]):bisect_right(samples, end, key=lambda sample: sample[0])]


def sightings_around(samples: list[tuple[float, Box]], time: float, seconds: float) -> list[tuple[float, Box]]:
    """The last sighting before this moment and the first after it, if they are this near."""
    index = bisect_left(samples, time, key=lambda sample: sample[0])
    return [sample for sample in samples[max(index - 1, 0):index + 1] if abs(sample[0] - time) <= seconds]


def box_reach(box: Box, place: tuple[float, float]) -> float:
    """How far the ball is from a box's upper half, in box heights, so people far away aren't favoured."""
    left, top, right, bottom = box
    height = max(bottom - top, 1.0)
    dx = max(left - place[0], 0.0, place[0] - right)
    dy = max(top - place[1], 0.0, place[1] - (top + height * UPPER_BODY))
    return math.hypot(dx, dy) / height


def unnamed_boxes(tracks: list[dict], roster: Roster) -> dict[int, list[Box]]:
    """Everyone seen but not named, by tenth of a second."""
    return boxes_by_tenth([track for track in stretches_of(tracks, roster) if player_for(track, roster) is None])


def boxes_near(boxes: dict[int, list[Box]], time: float) -> list[Box]:
    tenth = round(time * TENTHS)
    return [box for at in range(tenth - NEAR_TENTHS, tenth + NEAR_TENTHS + 1) for box in boxes.get(at, [])]


def _cost_of_being_unnamed(samples: list[tuple[float, Box]], place: tuple[float, float], time: float) -> float:
    """How unlikely it is that an unnamed person at the ball is this player, from when and where they were last named."""
    seen_at, (left, top, right, bottom) = min(samples, key=lambda sample: abs(sample[0] - time))
    away = math.hypot((left + right) / 2 - place[0], (top + bottom) / 2 - place[1]) / max(bottom - top, 1.0)
    return UNNAMED_COST + GONE_COST * abs(seen_at - time) + AWAY_COST * away


def toucher_distances(sightings: Sightings, place: tuple[float, float], time: float,
                      unnamed: Sequence[Box] = ()) -> dict[str, float]:
    """How far each named player's upper body is from the ball at this moment. Someone unnamed there could be any
    player not seen anywhere else just then: tracking often loses people as they jump or dive for the ball."""
    distance: dict[str, float] = {}
    nearest_unnamed = min((box_reach(box, place) for box in unnamed), default=math.inf)
    for owner, samples in sightings.items():
        found = box_near(samples, time)
        if found is not None:
            distance[owner] = box_reach(found[0], place) + UNSEEN_COST * found[1]
        elif samples and nearest_unnamed < math.inf:
            distance[owner] = nearest_unnamed + _cost_of_being_unnamed(samples, place, time)
    return distance


def nearest_first(distances: dict[str, float]) -> list[str]:
    """The players offered as the toucher, likeliest first."""
    return sorted(distances, key=distances.__getitem__)[:TOUCHER_CHOICES]


def chance_of_nearest(distances: Iterable[float], chances: Sequence[tuple[float, float]] = CHANCE_BY_LEAD) -> float | None:
    """How often the nearest player was the toucher in hand-labelled rallies, by how much further the next one was."""
    nearest = sorted(distances)[:2]
    if not nearest:
        return None
    lead = nearest[1] - nearest[0] if len(nearest) > 1 else math.inf
    return next(chance for least, chance in chances if lead > least)
