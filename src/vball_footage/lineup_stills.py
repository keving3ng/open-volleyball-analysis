"""A few stills with everybody in them, to say at a glance who is who and who plays with whom.

Teams stand furthest apart as a rally starts: six on each side of the net, few of them overlapping. The best such
moments are picked, and each person is given with their clip and the side of the net their feet are on.
"""

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import cv2

from vball_footage.court import CourtMap, frame_at, map_at, side_of_net, to_court
from vball_footage.dead_time import Span
from vball_footage.player_suggest import is_near_court
from vball_footage.tracking import iou

START_SECONDS = 3.0  # into a rally: after that, people are on the move
TEAM_SIZE = 6
HIDDEN_OVERLAP = 0.15
HIDDEN_COST = 0.5  # of a person: someone half hidden is hard to name
EXTRA_COST = 0.7  # of a person: a seventh on one side is a referee, a spectator or a wrong box
APART_SECONDS = 60.0  # so that a later still has other people and another rotation
MAX_STILLS = 4
STILL_WIDTH = 1600
SIDES = ("near", "far")


@dataclass(frozen=True)
class Standing:
    track: int
    box: tuple[float, float, float, float]
    side: str  # "near" or "far"


@dataclass(frozen=True)
class Still:
    t: float
    people: list[Standing]


def _is_at_a_start(time: float, spans: list[Span]) -> bool:
    return any(span.start <= time <= min(span.end, span.start + START_SECONDS) for span in spans)


def _standing(track: int, box: list[float], court: CourtMap) -> Standing | None:
    left, top, right, bottom = box
    feet = to_court(court, ((left + right) / 2, bottom))
    return Standing(track, (left, top, right, bottom), side_of_net(feet)) if is_near_court(feet) else None


def _worth(people: list[Standing]) -> float:
    counts = [sum(person.side == side for person in people) for side in SIDES]
    hidden = sum(any(iou(person.box, other.box) > HIDDEN_OVERLAP for other in people if other is not person) for person in people)
    extra = sum(max(count - TEAM_SIZE, 0) for count in counts)
    return sum(min(count, TEAM_SIZE) for count in counts) - HIDDEN_COST * hidden - EXTRA_COST * extra


def lineup_stills(tracks: list[dict], spans: list[Span], maps: list[CourtMap]) -> list[Still]:
    """The best stills, best first; none without a court, as nobody can then be put on a side."""
    at: dict[float, list[Standing]] = defaultdict(list)
    for track in tracks:
        for sample in track["samples"]:
            court = map_at(maps, sample["t"]) if _is_at_a_start(sample["t"], spans) else None
            person = _standing(int(track["id"]), sample["box"], court) if court else None
            if person is not None:
                at[sample["t"]].append(person)
    picked: list[Still] = []
    for time in sorted(at, key=lambda moment: (-_worth(at[moment]), moment)):
        if all(abs(time - still.t) >= APART_SECONDS for still in picked):
            picked.append(Still(time, sorted(at[time], key=lambda person: person.box[0])))
        if len(picked) == MAX_STILLS:
            break
    return picked


def still_picture(video: Path, time: float) -> bytes | None:
    frame = frame_at(video, time)
    if frame is None:
        return None
    height = round(frame.shape[0] * STILL_WIDTH / frame.shape[1])
    encoded, picture = cv2.imencode(".jpg", cv2.resize(frame, (STILL_WIDTH, height), interpolation=cv2.INTER_AREA))
    return picture.tobytes() if encoded else None
