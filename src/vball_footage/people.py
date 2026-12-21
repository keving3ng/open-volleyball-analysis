"""Group a video's clips into people, so each person is named once instead of clip by clip.

A clip is summed up by its look (the average of its boxes' re-identification vectors, saved by --track) and its
shirt colours, leaving out boxes that overlap someone else. Looks are measured from the video's average person:
everyone in one gym looks alike to the model otherwise. The longer clips are joined, most alike first, never two
seen at the same moment: those are two people. Each group is shown as one card; shorter clips then join the card
they are clearly most like. On 12 hand-named home gym rallies, 14 cards for 12 people put the right name on 92% of
the named boxes in the longer clips. Without shirt colours, a team in bright pink got mixed with one in black.
"""

from dataclasses import dataclass, replace
from pathlib import Path

import cv2
import numpy as np

from vball_footage.court import frame_at
from vball_footage.tracking import CLEAR_OVERLAP, HUE_BINS, iou, load_frames

SAMPLE_SECONDS = 0.25
MIN_SEED_SAMPLES = 16  # 4 seconds: shorter clips are too unsure to start a person from
SHIRT_WEIGHT = 0.6  # how much two entirely different shirts count against two alike looks
SAME_PERSON = 0.15  # likeness (look minus shirt difference, both from the average person) that joins two clips
MIN_JOIN = 0.2  # a short clip less alike than this to every card is left unnamed
MIN_JOIN_MARGIN = 0.1  # so is one nearly as alike to a second card: a wrong name costs more than none
TOGETHER_SHARE = 0.3  # clips sharing this much of the shorter one are two people
MAX_CARDS = 30
MIN_CARD_SECONDS = 20  # a smaller card is a scrap of someone, not worth a name
PICTURES = 6
PICTURE_HEIGHT = 260
MIN_SHIRT_SHARE = 0.4  # a card's shirt has a colour of its own when one hue fills this much of the chest
TINY = 1e-6
NEVER = -9.0

BoxKey = tuple[float, tuple[float, ...]]


@dataclass(frozen=True, eq=False)
class Clip:
    track: int
    look: np.ndarray
    shirt: np.ndarray  # shares of the chest per colour, as appearance_signature in tracking.py
    times: frozenset[float]
    best_time: float  # its clearest moment: the biggest box with nobody overlapping
    best_box: list[float]


@dataclass(frozen=True)
class _BoxLook:
    look: np.ndarray
    shirt: np.ndarray
    clear: bool  # nobody overlapping


@dataclass(frozen=True)
class Card:
    clips: list[Clip]
    seconds: float
    shirt: int | None  # its shirt's hue, or None for black, grey and white


def _unit(vectors: np.ndarray) -> np.ndarray:
    return vectors / np.maximum(np.linalg.norm(vectors, axis=-1, keepdims=True), TINY)


def _weights(clips: list[Clip]) -> np.ndarray:
    return np.array([len(clip.times) for clip in clips], dtype=float)


def _from_average(clips: list[Clip]) -> list[Clip]:
    """The clips with each look measured from the average one."""
    average = np.average([clip.look for clip in clips], axis=0, weights=_weights(clips))
    return [replace(clip, look=_unit(clip.look - average)) for clip in clips]


def _likeness(looks: np.ndarray, shirts: np.ndarray, other_looks: np.ndarray, other_shirts: np.ndarray) -> np.ndarray:
    shirt_difference = np.abs(shirts[:, None] - other_shirts[None]).sum(axis=2) / 2
    return looks @ other_looks.T - SHIRT_WEIGHT * shirt_difference


def _box_key(time: float, box: list[float] | tuple[float, ...]) -> BoxKey:
    return round(time, 2), tuple(round(float(edge)) for edge in box)


def _looks_by_box(detections: Path) -> dict[BoxKey, _BoxLook]:
    """Every detected box's look and shirt, for videos tracked since looks were saved."""
    looks = {}
    for time, found in load_frames(detections):
        for index, detection in enumerate(found):
            if detection.look is None or detection.appearance is None:
                continue
            clear = all(iou(detection.box, other.box) < CLEAR_OVERLAP
                        for other_index, other in enumerate(found) if other_index != index)
            looks[_box_key(time, detection.box)] = _BoxLook(detection.look, detection.appearance, clear)
    return looks


def clips_from(stretches: list[dict], detections: Path) -> list[Clip]:
    """The stretches with their looks; none when the video was tracked before looks were saved."""
    looks = _looks_by_box(detections)
    clips = []
    for stretch in stretches:
        keyed = [(sample, _box_key(sample["t"], sample["box"])) for sample in stretch["samples"]]
        seen = [(sample, looks[key]) for sample, key in keyed if key in looks]
        if not seen:
            continue
        clear = [(sample, box) for sample, box in seen if box.clear] or seen
        shirt = np.median([box.shirt for _, box in clear], axis=0)
        biggest = max((sample for sample, _ in clear), key=lambda sample: sample["box"][3] - sample["box"][1])
        clips.append(Clip(int(stretch["id"]), _unit(np.mean([box.look for _, box in clear], axis=0)),
                          shirt / max(float(shirt.sum()), TINY),
                          frozenset(round(sample["t"], 2) for sample in stretch["samples"]), float(biggest["t"]), biggest["box"]))
    return clips


def _together(first: frozenset[float], second: frozenset[float]) -> bool:
    shared = len(first & second)
    return shared > 1 and shared >= TOGETHER_SHARE * min(len(first), len(second))


def _join_alike(seeds: list[Clip]) -> list[list[Clip]]:
    """Average-link grouping, most alike first, that never joins two people seen together."""
    count = len(seeds)
    if count == 0:
        return []
    looks, shirts = np.stack([clip.look for clip in seeds]), np.stack([clip.shirt for clip in seeds])
    apart = np.array([[_together(first.times, second.times) for second in seeds] for first in seeds])
    alike = np.where(apart, NEVER, _likeness(looks, shirts, looks, shirts))
    np.fill_diagonal(alike, NEVER)
    weight = _weights(seeds)
    groups = [[clip] for clip in seeds]
    while True:
        into, other = divmod(int(alike.argmax()), count)
        if alike[into, other] < SAME_PERSON:
            return [group for group in groups if group]
        merged = (weight[into] * alike[into] + weight[other] * alike[other]) / (weight[into] + weight[other])
        merged[(alike[into] == NEVER) | (alike[other] == NEVER)] = NEVER
        alike[into], alike[:, into] = merged, merged
        alike[other], alike[:, other] = NEVER, NEVER
        weight[into] += weight[other]
        groups[into] += groups[other]
        groups[other] = []


def _size(group: list[Clip]) -> int:
    return sum(len(clip.times) for clip in group)


def _add_leftovers(groups: list[list[Clip]], leftovers: list[Clip]) -> None:
    """Give each leftover clip to the group it looks most like, surest first, unless that person is elsewhere then."""
    if not groups:
        return
    looks = _unit(np.stack([np.average([clip.look for clip in group], axis=0, weights=_weights(group)) for group in groups]))
    shirts = np.stack([np.average([clip.shirt for clip in group], axis=0, weights=_weights(group)) for group in groups])
    alike = {clip.track: _likeness(clip.look[None], clip.shirt[None], looks, shirts)[0] for clip in leftovers}
    for clip in sorted(leftovers, key=lambda clip: -float(alike[clip.track].max())):
        free = sorted(((float(likeness), index) for index, likeness in enumerate(alike[clip.track])
                       if not any(_together(clip.times, other.times) for other in groups[index])), reverse=True)
        if not free or free[0][0] < MIN_JOIN:
            continue
        if len(free) > 1 and free[0][0] - free[1][0] < MIN_JOIN_MARGIN:
            continue
        groups[free[0][1]].append(clip)


def _shirt_hue(group: list[Clip]) -> int | None:
    chest = np.average([clip.shirt for clip in group], axis=0, weights=_weights(group))
    main = int(np.argmax(chest))
    return main if main < HUE_BINS and chest[main] >= MIN_SHIRT_SHARE else None


def people_cards(found: list[Clip]) -> list[Card]:
    """One card per person found, the most seen first; within a card, its longest clips first."""
    if not found:
        return []
    clips = _from_average(found)
    groups = sorted(_join_alike([clip for clip in clips if len(clip.times) >= MIN_SEED_SAMPLES]), key=_size, reverse=True)
    shown = groups[:MAX_CARDS]
    kept = {clip.track for group in shown for clip in group}
    _add_leftovers(shown, [clip for clip in clips if clip.track not in kept])
    return [Card(sorted(group, key=lambda clip: -len(clip.times)), _size(group) * SAMPLE_SECONDS, _shirt_hue(group))
            for group in shown if _size(group) * SAMPLE_SECONDS >= MIN_CARD_SECONDS]


def _pictured(clips: list[Clip]) -> list[Clip]:
    """The longest clip, then each time the one least like those picked: a second person on the card shows."""
    steady = [clip for clip in clips if len(clip.times) >= MIN_SEED_SAMPLES] or clips
    picked = [steady[0]]
    while len(picked) < min(PICTURES, len(steady)):
        shown = np.stack([clip.look for clip in picked])
        left = [clip for clip in steady if clip not in picked]
        picked.append(min(left, key=lambda clip: float((shown @ clip.look).max())))
    return picked


def person_picture(video: Path, time: float, box: list[float]) -> bytes | None:
    """Just the person's box as a JPEG: quick enough for a whole page of them, with little of anyone else in it."""
    frame = frame_at(video, time)
    if frame is None:
        return None
    left, top, right, bottom = (max(0, round(edge)) for edge in box)
    crop = frame[top:bottom, left:right]
    if crop.size == 0:
        return None
    scale = PICTURE_HEIGHT / crop.shape[0]
    resized = cv2.resize(crop, (max(1, round(crop.shape[1] * scale)), PICTURE_HEIGHT), interpolation=cv2.INTER_AREA)
    encoded, picture = cv2.imencode(".jpg", resized)
    return picture.tobytes() if encoded else None


def card_json(card: Card) -> dict[str, object]:
    """What the page shows. Each picture carries the clips most like it, so taking a picture off the card takes the
    clips it stands for."""
    pictured = _pictured(card.clips)
    looks = np.stack([clip.look for clip in pictured])
    stands_for: list[list[Clip]] = [[] for _ in pictured]
    for clip in card.clips:
        stands_for[int(np.argmax(looks @ clip.look))].append(clip)
    return {"shirt": card.shirt,
            "pictures": [{"track": clip.track, "t": clip.best_time, "box": clip.best_box, "clips": [other.track for other in like],
                          "seconds": _size(like) * SAMPLE_SECONDS} for clip, like in zip(pictured, stands_for, strict=True)]}
