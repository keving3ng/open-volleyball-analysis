"""How much naming work a player tracker leaves, measured against names a person gave box by box.

Labels are review/player_boxes.json ({"boxes": [{"t", "box", "player"}]}), written whenever names are
saved in the editor. Track and group ids change with every tracker version, so a tracker's output is
matched to the labels by time and box overlap, never by id.

Naming one group or one ungrouped track costs one action. A track whose people differ from its group's
main person costs one more (it must be named on its own), and every extra person inside one track costs a
split. Over-merged groups are therefore expensive, as they are in the editor.
"""

from collections import Counter
from dataclasses import dataclass

from vball_footage.tracking import iou

SAME_BOX_IOU = 0.5
TIME_TOLERANCE = 0.01


@dataclass(frozen=True)
class PlayersScore:
    labelled_boxes: int
    matched_boxes: int
    corrections: int
    wrong_group_boxes: int

    def summary(self) -> str:
        matched = self.matched_boxes / self.labelled_boxes if self.labelled_boxes else 0.0
        wrong = self.wrong_group_boxes / self.matched_boxes if self.matched_boxes else 0.0
        return (f"players: {self.corrections} naming actions, {wrong:.0%} of named boxes grouped with someone else, "
                f"{matched:.0%} of {self.labelled_boxes} named boxes found")


def _label_for(sample: dict, labels_by_time: dict[float, list[dict]]) -> str | None:
    for label in labels_by_time.get(round(sample["t"], 2), []):
        if iou(tuple(sample["box"]), tuple(label["box"])) >= SAME_BOX_IOU:
            return label["player"]
    return None


def _people_per_track(tracks: list[dict], labels: list[dict]) -> dict[int, Counter]:
    labels_by_time: dict[float, list[dict]] = {}
    for label in labels:
        labels_by_time.setdefault(round(label["t"], 2), []).append(label)
    people = {}
    for track in tracks:
        found = [_label_for(sample, labels_by_time) for sample in track["samples"]]
        people[track["id"]] = Counter(player for player in found if player is not None)
    return people


def score_players(tracks: list[dict], labels: list[dict]) -> PlayersScore:
    """Score tracks.json-style tracks (with groups) against labelled boxes."""
    people = _people_per_track(tracks, labels)
    group_people: dict[object, Counter] = {}
    for track in tracks:
        key = track["group"] if track.get("group") is not None else ("track", track["id"])
        group_people.setdefault(key, Counter()).update(people[track["id"]])
    corrections = sum(1 for counts in group_people.values() if counts)
    wrong = 0
    for track in tracks:
        counts = people[track["id"]]
        if not counts:
            continue
        key = track["group"] if track.get("group") is not None else ("track", track["id"])
        group_main = group_people[key].most_common(1)[0][0]
        track_main = counts.most_common(1)[0][0]
        corrections += (track_main != group_main) + len(counts) - 1
        wrong += sum(count for player, count in counts.items() if player != group_main)
    matched = sum(sum(counts.values()) for counts in people.values())
    return PlayersScore(labelled_boxes=len(labels), matched_boxes=matched, corrections=corrections, wrong_group_boxes=wrong)
