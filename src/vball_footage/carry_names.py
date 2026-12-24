"""Keep names when a video is tracked again: new track ids mean nothing to the old roster.

Each new track takes the name most of its boxes had, matched to the old named boxes by time and overlap. A track
whose boxes had several names stays unnamed rather than guessed. People set aside (not playing, nobody, the other
team) are carried the same way. Splits, cuts and marks on single boxes described the old tracks, so they are left
behind; the old files are kept as *_before_retrack.json.
"""

import json
import shutil
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from pathlib import Path

from vball_footage.roster import (
    BOXES_FILE_NAME,
    ROSTER_FILE_NAME,
    Player,
    Roster,
    is_verified,
    player_for,
    read_roster,
    stretches_of,
    write_named_boxes,
    write_roster,
)
from vball_footage.tracking import iou

SAME_BOX_IOU = 0.5
AGREE_SHARE = 0.8  # of a new track's matched boxes must carry one name
MIN_MATCHED_SHARE = 0.25  # of a new track's boxes must match an old named box at all
SAME_MOMENT = 0.13  # seconds: two runs sample every quarter second from different starting points
SET_ASIDE = ("not_person", "not_player", "other_team")


@dataclass(frozen=True)
class _OldBox:
    box: tuple[float, ...]
    label: str  # a player id, or the name of a set-aside list
    verified: bool


def _old_boxes(tracks: list[dict], roster: Roster) -> dict[float, list[_OldBox]]:
    aside = {track_id: name for name in SET_ASIDE for track_id in getattr(roster, name)}
    boxes: dict[float, list[_OldBox]] = defaultdict(list)
    for stretch in stretches_of(tracks, roster):
        track_id = int(stretch["id"])
        label = aside.get(track_id) or player_for(stretch, roster)
        if label is None:
            continue
        for sample in stretch["samples"]:
            boxes[round(sample["t"], 2)].append(_OldBox(tuple(sample["box"]), label, is_verified(track_id, roster)))
    return boxes


def _nearest(times: list[float], time: float) -> float | None:
    index = bisect_left(times, time)
    near = [other for other in times[max(0, index - 1):index + 1] if abs(other - time) <= SAME_MOMENT]
    return min(near, key=lambda other: abs(other - time), default=None)


def _matches(track: dict, old: dict[float, list[_OldBox]], times: list[float]) -> list[_OldBox]:
    found = []
    for sample in track["samples"]:
        moment = _nearest(times, sample["t"])
        nearby = old[moment] if moment is not None else []
        best = max(nearby, key=lambda item: iou(tuple(sample["box"]), item.box), default=None)
        if best is not None and iou(tuple(sample["box"]), best.box) >= SAME_BOX_IOU:
            found.append(best)
    return found


def _agreed(track: dict, matches: list[_OldBox]) -> str | None:
    if not matches or len(matches) < MIN_MATCHED_SHARE * len(track["samples"]):
        return None
    label, count = Counter(match.label for match in matches).most_common(1)[0]
    return label if count >= AGREE_SHARE * len(matches) else None


def _with_tracks(player: Player, tracks: list[int]) -> Player:
    # The chosen photo pointed at an old track; without one the editor picks a clear picture itself.
    return replace(player, tracks=tracks, groups=[], photo_track=None, photo_time=None)


def carry_names(old_tracks: list[dict], roster: Roster, new_tracks: list[dict]) -> Roster:
    """The roster for the new tracks. Every player is kept, even one no new track could be given to."""
    old = _old_boxes(old_tracks, roster)
    times = sorted(old)
    given: dict[str, list[int]] = defaultdict(list)
    accepted: list[int] = []
    for track in new_tracks:
        matches = _matches(track, old, times)
        label = _agreed(track, matches)
        if label is None:
            continue
        given[label].append(int(track["id"]))
        checked = sum(match.verified for match in matches)
        if label not in SET_ASIDE and 2 * checked < len(matches):
            accepted.append(int(track["id"]))
    players = [_with_tracks(player, given[player.id]) for player in roster.players]
    return Roster(players, [], accepted=accepted, not_person=given["not_person"], not_player=given["not_player"],
                  other_team=given["other_team"], drawn=roster.drawn, joined=roster.joined)


def _keep_aside(path: Path) -> None:
    """Copy a file aside once, so the first (hand-made) version is never overwritten by a later run."""
    kept = path.with_name(f"{path.stem}_before_retrack{path.suffix}")
    if path.exists() and not kept.exists():
        shutil.copy2(path, kept)


def replace_tracks(review: Path, new_tracks: Path) -> None:
    """Put a new tracks.json in place, carrying over any names given to the old one."""
    tracks_path, roster_path, boxes_path = review / "tracks.json", review / ROSTER_FILE_NAME, review / BOXES_FILE_NAME
    if tracks_path.exists() and roster_path.exists():
        for path in (tracks_path, roster_path, boxes_path):
            _keep_aside(path)
        old = json.loads(tracks_path.read_text())["tracks"]
        carried = carry_names(old, read_roster(roster_path), json.loads(new_tracks.read_text())["tracks"])
        new_tracks.replace(tracks_path)
        write_roster(carried, roster_path)
        write_named_boxes(tracks_path, carried, boxes_path)
        return
    new_tracks.replace(tracks_path)
