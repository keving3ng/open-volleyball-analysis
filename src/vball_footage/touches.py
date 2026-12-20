"""Touches: the moments someone plays the ball, labelled by a person, proposed from the ball track.

review/touches.json (git-ignored with the rest of work/):
    {"touches": [{"t": 99.81, "player": "p3"}], "checked": [{"start": 96.49, "end": 140.6}]}

`player` is a roster player id, or null when the toucher isn't known yet. `checked` lists clips gone through
to the end (see TouchLabels).

A touch is proposed where the ball's path bends sharply: between two short runs of sightings, its velocity
changes by far more than gravity alone could in that time. The top of an arc bends slowly and is left out.
The likeliest toucher is the named person whose upper body is nearest the ball at that moment.
"""

import json
import math
from dataclasses import asdict, dataclass
from itertools import pairwise
from pathlib import Path

import numpy as np

from vball_footage.ball import BallSample
from vball_footage.roster import Roster, player_for, stretches_of

TOUCHES_FILE_NAME = "touches.json"
# Untuned first values, chosen so the home gym gets about one proposal every two seconds of clip (live play has
# a touch about every second, and clips include dead time); touches labelled in the editor will tune them.
MAX_GAP_SECONDS = 0.4  # sightings further apart than this don't give a velocity
MIN_SPEED = 150.0  # pixels per second: slower is the ball held or rolling, not in play
MIN_TURN_DEGREES = 30.0
MIN_KICK = 500.0  # pixels per second of sudden velocity change
SAME_TOUCH_SECONDS = 0.35
SAME_CLIP_SECONDS = 1.5  # a checked clip whose start moved this little is still the same clip
TOUCHER_CHOICES = 3
TOUCHER_SECONDS = 0.3  # a box sample this close to the touch counts as there
UPPER_BODY = 0.5  # the top half of a box: hands and arms


@dataclass(frozen=True)
class Touch:
    t: float
    player: str | None


@dataclass(frozen=True)
class TouchLabels:
    touches: list[Touch]
    # Clips a person went through to the end: there, a proposed touch left unlabelled was wrong, and a labelled
    # touch nothing proposed was missed. Elsewhere, unlabelled proposals are just not looked at yet.
    checked: list[tuple[float, float]]


def _is_time(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def _touch_from(item: object) -> Touch | None:
    if not isinstance(item, dict) or not _is_time(item.get("t")):
        return None
    player = item.get("player")
    if player is not None and (not isinstance(player, str) or not player):
        return None
    return Touch(float(item["t"]), player)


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
    if len(checked) != len(raw_checked):
        return None
    return TouchLabels(sorted((touch for touch in touches if touch is not None), key=lambda touch: touch.t), checked)


def read_touches(path: Path) -> TouchLabels:
    if not path.exists():
        return TouchLabels([], [])
    labels = touches_from(json.loads(path.read_text()))
    if labels is None:
        raise ValueError(f"{path} is not a valid touches file")
    return labels


def write_touches(labels: TouchLabels, path: Path) -> None:
    payload = {"touches": [asdict(touch) for touch in labels.touches],
               "checked": [{"start": start, "end": end} for start, end in labels.checked]}
    path.write_text(json.dumps(payload, indent=2) + "\n")


def _velocities(seen: list[BallSample]) -> list[tuple[float, float, float] | None]:
    """Velocity (vx, vy) at each sighting from the one before it, with its time; None across a gap."""
    result: list[tuple[float, float, float] | None] = [None]
    for before, after in pairwise(seen):
        gap = after.time - before.time
        if gap <= 0 or gap > MAX_GAP_SECONDS:
            result.append(None)
            continue
        result.append(((after.x - before.x) / gap, (after.y - before.y) / gap, after.time))
    return result


def _is_bend(before: tuple[float, float, float], after: tuple[float, float, float]) -> bool:
    speed_before, speed_after = math.hypot(before[0], before[1]), math.hypot(after[0], after[1])
    if min(speed_before, speed_after) < MIN_SPEED:
        return False
    cosine = (before[0] * after[0] + before[1] * after[1]) / (speed_before * speed_after)
    turn = math.degrees(math.acos(max(-1.0, min(1.0, cosine))))
    kick = math.hypot(after[0] - before[0], after[1] - before[1])
    return turn >= MIN_TURN_DEGREES and kick >= MIN_KICK


def propose_touches(ball: list[BallSample], start: float, end: float) -> list[float]:
    """The serve (the ball's first sighting) and the times the ball's path bends sharply, at most one per
    SAME_TOUCH_SECONDS."""
    seen = [sample for sample in ball if sample.detected and start <= sample.time <= end]
    velocities = _velocities(seen)
    times: list[float] = [seen[0].time] if seen else []
    for index in range(1, len(velocities) - 1):
        before, after = velocities[index], velocities[index + 1]
        if before is None or after is None or not _is_bend(before, after):
            continue
        time = seen[index].time
        if times and time - times[-1] < SAME_TOUCH_SECONDS:
            continue
        times.append(time)
    return times


def ball_at(ball: list[BallSample], time: float) -> tuple[float, float] | None:
    """Where the ball was seen nearest this time, within MAX_GAP_SECONDS."""
    seen = [sample for sample in ball if sample.detected and abs(sample.time - time) <= TOUCHER_SECONDS]
    if not seen:
        return None
    nearest = min(seen, key=lambda sample: abs(sample.time - time))
    return nearest.x, nearest.y


def named_stretches(tracks: list[dict], roster: Roster) -> list[tuple[str, dict]]:
    """Each named stretch with its player id."""
    return [(owner, track) for track in stretches_of(tracks, roster) if (owner := player_for(track, roster))]


def likely_touchers(named: list[tuple[str, dict]], place: tuple[float, float], time: float) -> list[str]:
    """Named players whose upper body is nearest the ball at this moment, nearest first, measured in box heights
    so people far from the camera aren't favoured."""
    distance: dict[str, float] = {}
    for owner, track in named:
        sample = min(track["samples"], key=lambda item: abs(item["t"] - time))
        if abs(sample["t"] - time) > TOUCHER_SECONDS:
            continue
        left, top, right, bottom = sample["box"]
        height = max(bottom - top, 1.0)
        dx = max(left - place[0], 0.0, place[0] - right)
        dy = max(top - place[1], 0.0, place[1] - (top + height * UPPER_BODY))
        distance[owner] = min(distance.get(owner, np.inf), math.hypot(dx, dy) / height)
    return sorted(distance, key=distance.__getitem__)[:TOUCHER_CHOICES]


def touches_state(spans: list[tuple[float, float]], ball: list[BallSample], tracks: list[dict], roster: Roster,
                  labels: TouchLabels) -> dict[str, object]:
    """For the touches page: each clip's proposed and labelled touches, with likely touchers for each."""
    names = {player.id: player.name for player in roster.players}
    named = named_stretches(tracks, roster)

    def choices(time: float) -> list[str]:
        place = ball_at(ball, time)
        return likely_touchers(named, place, time) if place else []

    rallies = []
    for start, end in spans:
        labelled = [{"t": touch.t, "player": touch.player, "choices": choices(touch.t)}
                    for touch in labels.touches if start <= touch.t <= end]
        proposed = [{"t": time, "choices": choices(time)} for time in propose_touches(ball, start, end)]
        checked = any(abs(start - done[0]) <= SAME_CLIP_SECONDS for done in labels.checked)
        rallies.append({"start": start, "end": end, "touches": labelled, "proposed": proposed, "checked": checked})
    return {"rallies": rallies, "players": names}
