"""Labels belong to clips by their times, so they must follow a clip whose edges move, and stay in the file when
no clip matches them: the clip may come back, and a person's work is never dropped without their say."""

from dataclasses import replace

from vball_footage.rally_outcomes import RallyOutcome, label_for
from vball_footage.touches import SAME_CLIP_SECONDS, Touch, TouchLabels, UnfinishedClip

Clip = tuple[float, float]
MOST_OF_A_CLIP = 0.5  # a clip that moved this far from where it was is another clip


def _overlap(first: Clip, second: Clip) -> float:
    return min(first[1], second[1]) - max(first[0], second[0])


def moved_clips(before: list[Clip], after: list[Clip]) -> dict[Clip, Clip]:
    """Each clip whose times changed, and what it is now. A clip that is gone is not in it."""
    moved: dict[Clip, Clip] = {}
    taken = set(before) & set(after)
    for old in before:
        if old in after:
            continue
        free = [new for new in after if new not in taken and _overlap(old, new) > MOST_OF_A_CLIP * min(old[1] - old[0], new[1] - new[0])]
        if not free:
            continue
        near = [new for new in free if abs(new[0] - old[0]) <= SAME_CLIP_SECONDS]  # of a split's parts, the one it starts
        moved[old] = max(near or free, key=lambda new: _overlap(old, new))
        taken.add(moved[old])
    return moved


def _starts_at(start: float, clip: Clip) -> bool:
    return abs(start - clip[0]) <= SAME_CLIP_SECONDS


def follow_outcomes(outcomes: list[RallyOutcome], before: list[Clip], moved: dict[Clip, Clip]) -> list[RallyOutcome]:
    """The results, those of a moved clip now at its new times."""
    new_times = {}
    for old, new in moved.items():
        label = label_for(old, outcomes)
        if label is not None:
            new_times[label] = new
    return [replace(each, start=new_times[each][0], end=new_times[each][1]) if each in new_times else each for each in outcomes]


def follow_touch_labels(labels: TouchLabels, moved: dict[Clip, Clip]) -> TouchLabels:
    """Which clips are gone through or begun, at their new times. Touches are moments, so they stay where they are."""
    def now(start: float, end: float) -> Clip:
        return next((new for old, new in moved.items() if _starts_at(start, old)), (start, end))

    checked = [now(start, end) for start, end in labels.checked]
    unfinished = [UnfinishedClip(*now(clip.start, clip.end), clip.left) for clip in labels.unfinished]
    return TouchLabels(labels.touches, checked, unfinished)


def unmatched_outcomes(stored: list[RallyOutcome], clips: list[Clip]) -> list[RallyOutcome]:
    """Results no clip shows, which a page that saves what it shows would leave out."""
    shown = [label_for(clip, stored) for clip in clips]
    return [each for each in stored if each not in shown]


def _outside(touches: list[Touch], clips: list[Clip]) -> list[Touch]:
    return [touch for touch in touches if not any(start <= touch.t <= end for start, end in clips)]


def with_unshown_touches(saved: TouchLabels, stored: TouchLabels, clips_before: list[Clip], clips_after: list[Clip]) -> TouchLabels:
    """What a page saved, and what it could not show: touches outside every clip, and marks on clips that are gone."""
    sent = {touch.t for touch in saved.touches}
    kept = [touch for touch in _outside(stored.touches, clips_after) if touch.t not in sent]
    checked = [(start, end) for start, end in stored.checked if not any(_starts_at(start, clip) for clip in clips_before)]
    unfinished = [mark for mark in stored.unfinished if not any(_starts_at(mark.start, clip) for clip in clips_before)]
    return TouchLabels(sorted([*saved.touches, *kept], key=lambda touch: touch.t),
                       [*saved.checked, *checked], [*saved.unfinished, *unfinished])
