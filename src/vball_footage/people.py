"""Group a video's clips into people, so each person is named once instead of clip by clip.

A clip is summed up by what its boxes show on average (look and colours down the body, from person_change.py),
leaving out boxes that overlap someone else, and measured from the average clip of its team. The longer clips are
joined, most alike first, never two seen at the same moment (those are two people) and never one in the other team's
bright shirt with one who isn't. Each group is shown as one card; shorter clips then join the card they are clearly
most like. On a tournament video with a team mostly in black, 94% of the hand-checked boxes on
a card were its main person's (about 65% before clips were cut where the person changes); on 12 hand-named home gym
rallies, 95%.
"""

from collections import defaultdict
from dataclasses import dataclass, field, replace
from pathlib import Path

import cv2
import numpy as np

from vball_footage.court import frame_at
from vball_footage.person_change import box_details, box_key
from vball_footage.tracking import CLEAR_OVERLAP, HUE_BINS, Detection, load_frames

SAMPLE_SECONDS = 0.25
MIN_SEED_SAMPLES = 16  # 4 seconds: shorter clips are too unsure to start a person from
SAME_PERSON = 0.45  # likeness, both measured from the average person, that joins two clips
MIN_JOIN = 0.45  # a short clip less alike than this to every card is left unnamed
MIN_JOIN_MARGIN = 0.15  # so is one nearly as alike to a second card: a wrong name costs more than none
TOGETHER_SHARE = 0.3  # clips sharing this much of the shorter one are two people
MAX_CARDS = 30
MIN_CARD_SHARE = 0.08  # of the time followed: a smaller card is a scrap of someone, not worth a name
MIN_MISSED_SHARE = 0.04  # once others are named, a smaller card may be someone the first cards missed
MIN_LEFT_SECONDS = 8  # less than this left to name on a card isn't worth asking about
PICTURES = 6
PICTURE_HEIGHT = 260
MIN_SHIRT_SHARE = 0.4  # a card's shirt has a colour of its own when one hue fills this much of the chest
TEAM_SHIRT_SHARE = 0.25  # a clip is in a bright shirt when one hue fills this much of the chest
TEAM_TIME_SHARE = 0.25  # a bright shirt worn for this much of everyone's time is a team's, not one person's
TINY = 1e-6
NEVER = -9.0


@dataclass(frozen=True, eq=False)
class Clip:
    track: int
    look: np.ndarray
    shirt: np.ndarray  # shares of the chest per colour, as appearance_signature in tracking.py
    times: frozenset[float]
    best_time: float  # its clearest moment: the biggest box with nobody overlapping
    best_box: list[float]
    places: dict[float, list[float]] = field(default_factory=dict)  # its box at each of its moments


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
    name: str | None = None  # who it looks to be, from clips already named


def _unit(vectors: np.ndarray) -> np.ndarray:
    return vectors / np.maximum(np.linalg.norm(vectors, axis=-1, keepdims=True), TINY)


def _weights(clips: list[Clip]) -> np.ndarray:
    return np.array([len(clip.times) for clip in clips], dtype=float)


def _from_average(clips: list[Clip]) -> list[Clip]:
    """The clips with each look measured from the average one."""
    average = np.average([clip.look for clip in clips], axis=0, weights=_weights(clips))
    return [replace(clip, look=_unit(clip.look - average)) for clip in clips]


def _most_overlaps(found: list[Detection]) -> np.ndarray:
    """As most_overlap in person_change.py, for every box of a frame at once: a match has a million pairs."""
    if len(found) < 2:
        return np.zeros(len(found))
    boxes = np.array([box.box for box in found])
    sides = np.minimum(boxes[:, None, 2:], boxes[None, :, 2:]) - np.maximum(boxes[:, None, :2], boxes[None, :, :2])
    shared = np.maximum(sides, 0.0).prod(axis=2)
    areas = (boxes[:, 2:] - boxes[:, :2]).prod(axis=1)
    union = areas[:, None] + areas[None, :] - shared
    overlaps = np.where(union > 0, shared / np.maximum(union, TINY), 0.0)
    np.fill_diagonal(overlaps, 0.0)
    return overlaps.max(axis=1)


def _boxes_shown(detections: Path) -> dict[tuple[float, tuple[float, ...]], _BoxLook]:
    """What every detected box shows, for videos tracked since body colours were saved."""
    frames = load_frames(detections)
    details = box_details(frames)
    if not details:
        return {}
    return {box_key(time, box.box): _BoxLook(details[box_key(time, box.box)], box.appearance, bool(overlap < CLEAR_OVERLAP))
            for time, found in frames for box, overlap in zip(found, _most_overlaps(found), strict=True)}


def clips_from(stretches: list[dict], detections: Path) -> list[Clip]:
    """The stretches with their looks; none when the video was tracked before body colours were saved."""
    looks = _boxes_shown(detections)
    clips = []
    for stretch in stretches:
        keyed = [(sample, box_key(sample["t"], sample["box"])) for sample in stretch["samples"]]
        seen = [(sample, looks[key]) for sample, key in keyed if key in looks]
        if not seen:
            continue
        clear = [(sample, box) for sample, box in seen if box.clear] or seen
        shirt = np.median([box.shirt for _, box in clear], axis=0)
        biggest = max((sample for sample, _ in clear), key=lambda sample: sample["box"][3] - sample["box"][1])
        clips.append(Clip(int(stretch["id"]), _unit(np.mean([box.look for _, box in clear], axis=0)),
                          shirt / max(float(shirt.sum()), TINY),
                          frozenset(round(sample["t"], 2) for sample in stretch["samples"]), float(biggest["t"]), biggest["box"],
                          {round(sample["t"], 2): sample["box"] for sample in stretch["samples"]}))
    return clips


def seen_together(first: frozenset[float], second: frozenset[float]) -> bool:
    shared = len(first & second)
    return shared > 1 and shared >= TOGETHER_SHARE * min(len(first), len(second))


def clips_together(clips: list[Clip]) -> list[set[int]]:
    """For each clip, the places in the list of those on screen with it. Only clips sharing a moment are compared."""
    at: dict[float, list[int]] = defaultdict(list)
    for index, clip in enumerate(clips):
        for time in clip.times:
            at[time].append(index)
    pairs = {(first, second) for present in at.values() for first in present for second in present if first < second}
    together: list[set[int]] = [set() for _ in clips]
    for first, second in pairs:
        if seen_together(clips[first].times, clips[second].times):
            together[first].add(second)
            together[second].add(first)
    return together


def _join_alike(seeds: list[Clip]) -> list[list[Clip]]:
    """Average-link grouping, most alike first, that never joins two people seen together."""
    count = len(seeds)
    if count == 0:
        return []
    looks = np.stack([clip.look for clip in seeds])
    apart = np.array([[seen_together(first.times, second.times) for second in seeds] for first in seeds])
    alike = np.where(apart, NEVER, looks @ looks.T)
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
    alike = {clip.track: looks @ clip.look for clip in leftovers}
    everyone = [*leftovers, *(clip for group in groups for clip in group)]
    together = {everyone[index].track: {everyone[other].track for other in others}
                for index, others in enumerate(clips_together(everyone))}
    members = [{clip.track for clip in group} for group in groups]
    for clip in sorted(leftovers, key=lambda clip: -float(alike[clip.track].max())):
        free = sorted(((float(likeness), index) for index, likeness in enumerate(alike[clip.track])
                       if together[clip.track].isdisjoint(members[index])), reverse=True)
        if not free or free[0][0] < MIN_JOIN:
            continue
        if len(free) > 1 and free[0][0] - free[1][0] < MIN_JOIN_MARGIN:
            continue
        groups[free[0][1]].append(clip)
        members[free[0][1]].add(clip.track)


def _shirt_hue(group: list[Clip]) -> int | None:
    chest = np.average([clip.shirt for clip in group], axis=0, weights=_weights(group))
    main = int(np.argmax(chest))
    return main if main < HUE_BINS and chest[main] >= MIN_SHIRT_SHARE else None


def _clip_hue(clip: Clip) -> int | None:
    main = int(np.argmax(clip.shirt[:HUE_BINS]))
    return main if clip.shirt[main] >= TEAM_SHIRT_SHARE else None


def by_team(clips: list[Clip]) -> list[list[Clip]]:
    """The clips in each bright team shirt, and everyone else together."""
    time_in: dict[int | None, int] = {}
    for clip in clips:
        time_in[_clip_hue(clip)] = time_in.get(_clip_hue(clip), 0) + len(clip.times)
    team_hues = {hue for hue, time in time_in.items() if hue is not None and time >= TEAM_TIME_SHARE * _size(clips)}
    teams: dict[int | None, list[Clip]] = {}
    for clip in clips:
        hue = _clip_hue(clip)
        teams.setdefault(hue if hue in team_hues else None, []).append(clip)
    return list(teams.values())


def _group_team(team: list[Clip], fewest: float) -> list[list[Clip]]:
    clips = _from_average(team)
    groups = _join_alike([clip for clip in clips if len(clip.times) >= MIN_SEED_SAMPLES])
    groups = [group for group in groups if _size(group) >= fewest]
    kept = {clip.track for group in groups for clip in group}
    _add_leftovers(groups, [clip for clip in clips if clip.track not in kept])
    return groups


def people_cards(found: list[Clip], smallest: float = MIN_CARD_SHARE) -> list[Card]:
    """One card per person found, the most seen first; within a card, its longest clips first."""
    if not found:
        return []
    fewest = smallest * len(frozenset().union(*(clip.times for clip in found)))
    groups = sorted((group for team in by_team(found) for group in _group_team(team, fewest)), key=_size, reverse=True)
    return [Card(sorted(group, key=lambda clip: -len(clip.times)), _size(group) * SAMPLE_SECONDS, _shirt_hue(group))
            for group in groups[:MAX_CARDS]]


def cards_left(clips: list[Clip], name_of: dict[int, str]) -> list[Card]:
    """Cards for the clips without a name. Named clips are grouped with the rest, so a card that is mostly someone
    already named says who, and only needs a yes. Once some are named, clips on no card are grouped on their own:
    that finds people seen too little, or too like a teammate, to stand out among everyone. On a video never tuned
    on, 3 more cards took the time named from 88% to 92%."""
    cards = people_cards(clips)
    if name_of:
        on_cards = {clip.track for card in cards for clip in card.clips} | set(name_of)
        cards += people_cards([clip for clip in clips if clip.track not in on_cards], MIN_MISSED_SHARE)
    left = []
    for card in cards:
        unnamed = [clip for clip in card.clips if clip.track not in name_of]
        if _size(unnamed) * SAMPLE_SECONDS < MIN_LEFT_SECONDS:
            continue
        time_as: dict[str, int] = {}
        for clip in card.clips:
            if clip.track in name_of:
                time_as[name_of[clip.track]] = time_as.get(name_of[clip.track], 0) + len(clip.times)
        name = max(time_as, key=time_as.__getitem__) if time_as else None
        left.append(Card(unnamed, _size(unnamed) * SAMPLE_SECONDS, card.shirt, name))
    return left


def cards_by_guess(clips: list[Clip], guesses: dict[int, str]) -> list[Card]:
    """One card per person guessed, the most seen first, with every clip guessed to be them."""
    groups: dict[str, list[Clip]] = defaultdict(list)
    for clip in _from_average(clips):
        if clip.track in guesses:
            groups[guesses[clip.track]].append(clip)
    cards = [Card(sorted(group, key=lambda clip: -len(clip.times)), _size(group) * SAMPLE_SECONDS, _shirt_hue(group), name)
             for name, group in groups.items()]
    return sorted((card for card in cards if card.seconds >= MIN_LEFT_SECONDS), key=lambda card: -card.seconds)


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
    return {"shirt": card.shirt, "name": card.name,
            "pictures": [{"track": clip.track, "t": clip.best_time, "box": clip.best_box, "clips": [other.track for other in like],
                          "seconds": _size(like) * SAMPLE_SECONDS} for clip, like in zip(pictured, stands_for, strict=True)]}
