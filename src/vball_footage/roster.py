"""Player names for one video: which tracks and appearance groups belong to which player.

review/roster.json (names never leave the computer; work/ is git-ignored):
    {"players": [{"id": "p1", "name": "Sam", "groups": [3, 7], "tracks": [120]}],
     "splits": [{"track": 12, "at": 431.5, "new_track": 3002}], "not_named": [44], "skipped": [51], "accepted": [130],
     "mixed": [77], "not_person": [80], "not_player": [91], "other_team": [95]}

A player owns whole appearance groups (every track the tracker grouped together) and single tracks.
A track named directly wins over its group; a track in `not_named` has no name even if its group has one.
A track in `skipped` was looked at and left unnamed on purpose (someone unknown, or not playing): it has
no name, and the editor's Next unnamed passes over it.
A track in `mixed` follows more than one person (the tracker swapped who it follows) and was set aside rather
than split: it has no name, is never guessed, and is counted as a tracker identity switch.
A track in `not_person` is a box with nobody in it (the detector saw a person in a post, a bag or a shadow):
it has no name, is never guessed, and marks a false detection for tuning the detector.
A track in `not_player` is a real person who isn't playing (a scorekeeper, someone waiting, a spectator) that
the on-court check let through: no name, never guessed, and a label for tuning that check.
A track in `other_team` is an opponent nobody needs named (set aside by shirt, see shirts.py): a real player, but
with no name and never guessed.
A box in `bad_boxes` ({"track": 12, "t": 431.5}) is one moment where the box missed its person (it sits between
people or on empty floor): the stretch keeps its name, and the box is a label for tuning the detector.
A pair in `not_them` ({"track": 12, "player": "p3"}) is a guess a person took out: that stretch is not that
player, so they are never guessed for it again.
A track in `batch_checked` was named by keeping it among a player's pictures in Check guesses by player, not
one at a time: it counts as checked, and is listed so how far such names can be trusted can be measured.
A track in `filled` got its name from Fill in the rest and no person has answered for it since: what undoing that
takes off. Any answer about the track, or about its name, takes it off this list.
A box in `drawn` ({"t": 431.5, "box": [x1, y1, x2, y2], "player": "p3"}) is a person the detector missed,
drawn and named by hand at one moment: ground truth that doesn't depend on any tracker.
`joined` ({"p5": "p3"}) says who a player was joined into: labels in other files that still say p5 mean p3
(touches.read_touches), so taking a join back is only this file as it was before.
A split cuts a track at a time: samples from then on become `new_track`, which can be named on its own.

Track and group ids change whenever the tracker changes, so every save also writes the names box by box
(review/player_boxes.json). Scores for a new tracker are measured against those boxes, not the ids.
"""

import json
import math
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

from vball_footage.whole_file import write_whole

ROSTER_FILE_NAME = "roster.json"
TRACKS_FILE_NAME = "tracks.json"
BOXES_FILE_NAME = "player_boxes.json"
MAX_NAME_LENGTH = 60
MAX_ID_LENGTH = 32
MAX_PLAYERS = 200
# Skip in the editor names unknown people A, B, ... Z, AA, AB...: those mean nothing outside their own video.
PLACEHOLDER_NAME = re.compile(r"[A-Z]{1,2}")


@dataclass(frozen=True)
class Player:
    id: str
    name: str
    groups: list[int] = field(default_factory=list)
    tracks: list[int] = field(default_factory=list)
    # A reminder for someone without a real name yet ("purple shorts"); shown beside their letter.
    nickname: str = ""
    # The picture that stands for them on guesses and cards: a stretch and a moment in it, chosen in the player
    # list. None means the middle of their longest stretch.
    photo_track: int | None = None
    photo_time: float | None = None


@dataclass(frozen=True)
class Split:
    track: int
    at: float
    new_track: int


@dataclass(frozen=True)
class Removal:
    """A part of a stretch taken out because it showed someone else (the × on a strip picture): samples from
    `start` up to `end` move to `new_track`, that other person's own stretch, and the rest stays one stretch.
    None means from its start or to its end; with no `new_track` the part is dropped."""

    track: int
    start: float | None
    end: float | None
    new_track: int | None = None


@dataclass(frozen=True)
class BadBox:
    """One moment of a stretch where the box missed its person (marked from a strip picture)."""

    track: int
    t: float


@dataclass(frozen=True)
class DrawnBox:
    """A person the detector missed, boxed and named by hand at one moment."""

    t: float
    box: list[float]
    player: str


@dataclass(frozen=True)
class NotThem:
    """A guess a person took out: this stretch is not this player."""

    track: int
    player: str


@dataclass(frozen=True)
class Roster:
    players: list[Player]
    splits: list[Split]
    not_named: list[int] = field(default_factory=list)
    skipped: list[int] = field(default_factory=list)
    # Named by "Accept guesses for this rally" and not looked at one by one since: kept apart from names a
    # person checked, so they neither count as ground truth nor teach the guesses.
    accepted: list[int] = field(default_factory=list)
    mixed: list[int] = field(default_factory=list)
    not_person: list[int] = field(default_factory=list)
    not_player: list[int] = field(default_factory=list)
    removed: list[Removal] = field(default_factory=list)
    bad_boxes: list[BadBox] = field(default_factory=list)
    not_them: list[NotThem] = field(default_factory=list)
    batch_checked: list[int] = field(default_factory=list)
    drawn: list[DrawnBox] = field(default_factory=list)
    other_team: list[int] = field(default_factory=list)
    filled: list[int] = field(default_factory=list)
    joined: dict[str, str] = field(default_factory=dict)


def is_verified(track_id: int, roster: Roster) -> bool:
    """Named directly by a person, one stretch at a time: not by a guess accepted in bulk, nor through a group."""
    return track_id not in roster.accepted and any(track_id in player.tracks for player in roster.players)


def _int_list(value: object) -> list[int] | None:
    if not isinstance(value, list) or not all(isinstance(item, int) and not isinstance(item, bool) for item in value):
        return None
    return list(value)


def _text(value: object, limit: int) -> str | None:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        return None
    return value.strip()


def _player_from(item: object) -> Player | None:
    if not isinstance(item, dict):
        return None
    player_id, name = _text(item.get("id"), MAX_ID_LENGTH), _text(item.get("name"), MAX_NAME_LENGTH)
    groups, tracks = _int_list(item.get("groups", [])), _int_list(item.get("tracks", []))
    nickname, photo_track = item.get("nickname", ""), item.get("photo_track")
    bad_nickname = not isinstance(nickname, str) or len(nickname) > MAX_NAME_LENGTH
    photo_time = _time_or_none(item.get("photo_time"))
    bad_photo = (photo_track is not None and not _is_int(photo_track)) or photo_time is False
    if player_id is None or name is None or groups is None or tracks is None or bad_nickname or bad_photo:
        return None
    return Player(player_id, name, groups, tracks, nickname.strip(), photo_track, photo_time)


def _split_from(item: object) -> Split | None:
    if not isinstance(item, dict):
        return None
    track, at, new_track = item.get("track"), item.get("at"), item.get("new_track")
    ints = all(isinstance(v, int) and not isinstance(v, bool) for v in (track, new_track))
    number = isinstance(at, int | float) and not isinstance(at, bool) and math.isfinite(at) and at >= 0
    if not ints or not number:
        return None
    return Split(int(track), float(at), int(new_track))


def _time_or_none(value: object) -> float | None | bool:
    """A time in seconds, None for an open end, or False when malformed."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value) or value < 0:
        return False
    return float(value)


def _removal_from(item: object) -> Removal | None:
    if not isinstance(item, dict):
        return None
    track, new_track = item.get("track"), item.get("new_track")
    start, end = _time_or_none(item.get("start")), _time_or_none(item.get("end"))
    if not _is_int(track) or not (new_track is None or _is_int(new_track)) or start is False or end is False:
        return None
    return Removal(track, start, end, new_track)


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _removals_from(value: object) -> list[Removal] | None:
    if not isinstance(value, list):
        return None
    removals = [_removal_from(item) for item in value]
    if any(removal is None for removal in removals):
        return None
    return [removal for removal in removals if removal is not None]


def _bad_boxes_from(value: object) -> list[BadBox] | None:
    if not isinstance(value, list):
        return None
    boxes: list[BadBox] = []
    for item in value:
        if not isinstance(item, dict) or not _is_int(item.get("track")):
            return None
        time = item.get("t")
        if isinstance(time, bool) or not isinstance(time, (int, float)) or not math.isfinite(time):
            return None
        boxes.append(BadBox(item["track"], float(time)))
    return boxes


def _not_them_from(value: object) -> list[NotThem] | None:
    if not isinstance(value, list):
        return None
    pairs: list[NotThem] = []
    for item in value:
        if not isinstance(item, dict) or not _is_int(item.get("track")):
            return None
        player = _text(item.get("player"), MAX_ID_LENGTH)
        if player is None:
            return None
        pairs.append(NotThem(item["track"], player))
    return pairs


def _drawn_from(value: object) -> list[DrawnBox] | None:
    if not isinstance(value, list):
        return None
    drawn: list[DrawnBox] = []
    for item in value:
        if not isinstance(item, dict):
            return None
        time, box, player = _time_or_none(item.get("t")), item.get("box"), _text(item.get("player"), MAX_ID_LENGTH)
        numbers = isinstance(box, list) and len(box) == 4 and all(
            isinstance(edge, int | float) and not isinstance(edge, bool) and math.isfinite(edge) for edge in box)
        if not isinstance(time, float) or not numbers or player is None or box[2] <= box[0] or box[3] <= box[1]:
            return None
        drawn.append(DrawnBox(time, [float(edge) for edge in box], player))
    return drawn


def _joined_from(value: object, players: list[Player]) -> dict[str, str] | None:
    """Who each joined player is now. Nobody joined away can still be listed, or be who another was joined into."""
    if not isinstance(value, dict) or not all(_text(each, MAX_ID_LENGTH) == each for pair in value.items() for each in pair):
        return None
    gone = set(value)
    return None if gone & {player.id for player in players} or gone & set(value.values()) else dict(value)


def _owned_once(players: list[Player]) -> bool:
    """Each group and each track belongs to at most one player, and ids are unique."""
    groups = [group for player in players for group in player.groups]
    tracks = [track for player in players for track in player.tracks]
    ids = [player.id for player in players]
    return len(set(groups)) == len(groups) and len(set(tracks)) == len(tracks) and len(set(ids)) == len(ids)


def roster_from(payload: object) -> Roster | None:
    """A Roster from roster.json content, or None if anything is malformed."""
    if not isinstance(payload, dict):
        return None
    raw_players, raw_splits = payload.get("players"), payload.get("splits", [])
    not_named = _int_list(payload.get("not_named", []))
    skipped = _int_list(payload.get("skipped", []))
    accepted = _int_list(payload.get("accepted", []))
    mixed = _int_list(payload.get("mixed", []))
    not_person = _int_list(payload.get("not_person", []))
    not_player = _int_list(payload.get("not_player", []))
    removed = _removals_from(payload.get("removed", []))
    bad_boxes = _bad_boxes_from(payload.get("bad_boxes", []))
    not_them = _not_them_from(payload.get("not_them", []))
    batch_checked = _int_list(payload.get("batch_checked", []))
    drawn = _drawn_from(payload.get("drawn", []))
    other_team = _int_list(payload.get("other_team", []))
    filled = _int_list(payload.get("filled", []))
    lists = (not_named, skipped, accepted, mixed, not_person, not_player, removed, bad_boxes, not_them, batch_checked,
             drawn, other_team, filled)
    if any(value is None for value in lists):
        return None
    if not isinstance(raw_players, list) or not isinstance(raw_splits, list) or len(raw_players) > MAX_PLAYERS:
        return None
    players = [_player_from(item) for item in raw_players]
    splits = [_split_from(item) for item in raw_splits]
    if any(player is None for player in players) or any(split is None for split in splits):
        return None
    valid_players = [player for player in players if player is not None]
    if not _owned_once(valid_players):
        return None
    joined = _joined_from(payload.get("joined", {}), valid_players)
    if joined is None:
        return None
    new_tracks = [split.new_track for split in splits if split is not None]
    new_tracks += [removal.new_track for removal in removed or [] if removal.new_track is not None]
    if len(set(new_tracks)) != len(new_tracks):
        return None
    return Roster(valid_players, [split for split in splits if split is not None], not_named, skipped, accepted, mixed,
                  not_person, not_player, removed or [], bad_boxes or [], not_them or [], batch_checked or [],
                  drawn or [], other_team or [], filled or [], joined)


def read_roster(path: Path) -> Roster:
    if not path.exists():
        return Roster([], [])
    roster = roster_from(json.loads(path.read_text()))
    if roster is None:
        raise ValueError(f"{path} is not a valid roster")
    return roster


def write_roster(roster: Roster, out_path: Path) -> None:
    write_whole(out_path, json.dumps(asdict(roster), indent=2) + "\n")


def apply_splits(tracks: list[dict], splits: list[Split]) -> list[dict]:
    """Tracks from tracks.json with each split applied: samples at or after `at` move to `new_track`,
    which keeps no appearance group (so it is named on its own)."""
    result = [dict(track) for track in tracks]
    for split in splits:
        for track in list(result):
            if track["id"] != split.track:
                continue
            before = [sample for sample in track["samples"] if sample["t"] < split.at]
            after = [sample for sample in track["samples"] if sample["t"] >= split.at]
            if not before or not after:
                continue
            track["samples"] = before
            result.append({"id": split.new_track, "group": None, "samples": after})
    return result


def stretches_of(tracks: list[dict], roster: Roster) -> list[dict]:
    """The stretches a person names: tracks with the roster's splits applied and removed parts taken out."""
    result = apply_splits(tracks, roster.splits)
    for removal in roster.removed:
        track = next((track for track in result if track["id"] == removal.track), None)
        if track is None:
            continue
        taken = [sample for sample in track["samples"] if _in_removal(sample["t"], removal)]
        track["samples"] = [sample for sample in track["samples"] if not _in_removal(sample["t"], removal)]
        if taken and removal.new_track is not None:
            result.append({"id": removal.new_track, "group": None, "samples": taken})
    return [track for track in result if track["samples"]]


def _in_removal(time: float, removal: Removal) -> bool:
    after_start = removal.start is None or time >= removal.start
    before_end = removal.end is None or time < removal.end
    return after_start and before_end


def player_for(track: dict, roster: Roster) -> str | None:
    """The id of the player a track belongs to: named directly, else through its group."""
    for player in roster.players:
        if track["id"] in player.tracks:
            return player.id
    if track["id"] in roster.not_named:
        return None
    for player in roster.players:
        if track.get("group") is not None and track["group"] in player.groups:
            return player.id
    return None


def named_boxes(tracks: list[dict], roster: Roster) -> list[dict]:
    """Every box that has a name, as {"t", "box", "player", "verified"}, plus "drawn": true for boxes drawn by
    hand: the labels that outlive track ids. Only verified boxes (named one by one by a person) are ground truth."""
    boxes = []
    for track in stretches_of(tracks, roster):
        player = player_for(track, roster)
        if player is None:
            continue
        verified = is_verified(int(track["id"]), roster)
        boxes.extend({"t": sample["t"], "box": sample["box"], "player": player, "verified": verified}
                     for sample in track["samples"])
    # Drawn by hand where the detector saw nobody: always checked, and marked so a scorer knows no tracker made it.
    boxes.extend({"t": drawn.t, "box": drawn.box, "player": drawn.player, "verified": True, "drawn": True}
                 for drawn in roster.drawn)
    return sorted(boxes, key=lambda item: item["t"])


def write_named_boxes(tracks_path: Path, roster: Roster, out_path: Path) -> None:
    tracks = json.loads(tracks_path.read_text())["tracks"] if tracks_path.exists() else []
    write_whole(out_path, json.dumps({"boxes": named_boxes(tracks, roster)}) + "\n")


def known_names(roster_paths: list[Path]) -> list[str]:
    """Real names used in any of these rosters, the ones in most videos first, for the editor to suggest."""
    counts: Counter[str] = Counter()
    for path in roster_paths:
        if not path.exists():
            continue
        roster = roster_from(json.loads(path.read_text()))
        if roster is None:
            continue
        counts.update({player.name for player in roster.players if not PLACEHOLDER_NAME.fullmatch(player.name)})
    return sorted(counts, key=lambda name: (-counts[name], name.lower()))
