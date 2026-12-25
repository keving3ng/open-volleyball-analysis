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
        moved[old] = max(free, key=lambda new: _overlap(old, new))
        taken.add(moved[old])
    return moved


def _parts_of(whole: Clip, clips: list[Clip]) -> list[Clip]:
    """The clips that lie mostly within this one, when there are at least two."""
    inside = sorted(clip for clip in clips if _overlap(whole, clip) > MOST_OF_A_CLIP * (clip[1] - clip[0]))
    return inside if len(inside) > 1 else []


def follow_clips(outcomes: list[RallyOutcome], labels: TouchLabels, before: list[Clip],
                 after: list[Clip]) -> tuple[list[RallyOutcome], TouchLabels]:
    """The labels of clips that were moved, split or joined, at the times those clips have now."""
    gone, new = [clip for clip in before if clip not in after], [clip for clip in after if clip not in before]
    splits = {old: parts for old in gone if (parts := _parts_of(old, new))}
    joins = {whole: parts for whole in new if (parts := _parts_of(whole, gone))}
    for old, parts in splits.items():
        outcomes, labels = _split_labels(outcomes, labels, old, parts)
    for whole, parts in joins.items():
        outcomes, labels = _join_labels(outcomes, labels, whole, parts)
    told_before = {*splits, *(part for parts in joins.values() for part in parts)}
    told_after = {*joins, *(part for parts in splits.values() for part in parts)}
    others = [clip for clip in before if clip not in told_before]
    moved = moved_clips(others, [clip for clip in after if clip not in told_after])
    return follow_outcomes(outcomes, others, moved), follow_touch_labels(labels, moved)


def _touched(clip: Clip, labels: TouchLabels) -> bool:
    return any(clip[0] <= touch.t <= clip[1] for touch in labels.touches)


def _split_labels(outcomes: list[RallyOutcome], labels: TouchLabels, old: Clip,
                  parts: list[Clip]) -> tuple[list[RallyOutcome], TouchLabels]:
    """The result goes to the part with the last named touch, which is what ended the rally. A part with nothing named in
    it hasn't been gone through, as Edit rally in Label rallies has it too."""
    named = [part for part in parts if _touched(part, labels)]
    ended = named[-1] if named else parts[-1]
    checked = [mark for start, end in labels.checked
               for mark in ((named or [ended]) if _starts_at(start, old) else [(start, end)])]
    unfinished: list[UnfinishedClip] = []
    for mark in labels.unfinished:
        if not _starts_at(mark.start, old):
            unfinished.append(mark)
            continue
        left = {part: [time for time in mark.left if part[0] <= time <= part[1]] for part in parts}
        unfinished += [UnfinishedClip(*part, left[part]) for part in parts if left[part] or part in named]
    return follow_outcomes(outcomes, [old], {old: ended}), TouchLabels(labels.touches, checked, unfinished)


def _join_labels(outcomes: list[RallyOutcome], labels: TouchLabels, whole: Clip,
                 parts: list[Clip]) -> tuple[list[RallyOutcome], TouchLabels]:
    """Undoing a split gives the labels back as they were. When more than one part has a result, the first is shown."""
    def is_in_a_part(start: float) -> bool:
        return any(_starts_at(start, part) for part in parts)

    with_result = next((part for part in parts if label_for(part, outcomes) is not None), parts[0])
    begun = [mark for mark in labels.unfinished if is_in_a_part(mark.start)]
    is_checked = not begun and any(is_in_a_part(start) for start, _ in labels.checked)
    checked = [mark for mark in labels.checked if not is_in_a_part(mark[0])] + [whole] * is_checked
    unfinished = [mark for mark in labels.unfinished if mark not in begun]
    if begun:
        unfinished.append(UnfinishedClip(*whole, sorted(time for mark in begun for time in mark.left)))
    return (follow_outcomes(outcomes, [with_result], {with_result: whole}),
            TouchLabels(labels.touches, sorted(checked), sorted(unfinished, key=lambda mark: mark.start)))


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
    shown = [*clips_before, *clips_after]
    checked = [(start, end) for start, end in stored.checked if not any(_starts_at(start, clip) for clip in shown)]
    unfinished = [mark for mark in stored.unfinished if not any(_starts_at(mark.start, clip) for clip in shown)]
    return TouchLabels(sorted([*saved.touches, *kept], key=lambda touch: touch.t),
                       [*saved.checked, *checked], [*saved.unfinished, *unfinished])
