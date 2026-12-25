"""Players across the library: each person, found by the name they were given in each video, with their time on
court, rallies, touches and serves in every game they appear in.

The same name (ignoring case and spacing) in two videos is the same person. Nothing new is labelled: this reads
each video's roster, tracks, clips, court and touches.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from vball_footage.player_stats import player_stats, rallies_seen
from vball_footage.roster import (
    PLACEHOLDER_NAME,
    ROSTER_FILE_NAME,
    TRACKS_FILE_NAME,
    read_roster,
)
from vball_footage.touches import (
    SAME_CLIP_SECONDS,
    TOUCHES_FILE_NAME,
    TouchLabels,
    read_touches,
)

SPANS_FILE_NAME = "spans.json"


@dataclass(frozen=True)
class LibraryVideo:
    video_id: str
    title: str
    review_dir: Path


def name_key(name: str) -> str:
    """The same person's name however it was typed: case and spacing ignored."""
    return " ".join(name.split()).casefold()


def _spans(review: Path) -> list[tuple[float, float]]:
    saved = json.loads((review / SPANS_FILE_NAME).read_text()) if (review / SPANS_FILE_NAME).exists() else {}
    return [(float(span["start"]), float(span["end"])) for span in saved.get("spans", [])]


def _rally_touches(labels: TouchLabels, spans: list[tuple[float, float]]) -> list[list[tuple[float, str]]]:
    """Each rally's touches with a known toucher, in time order, as (time, player id)."""
    touches = sorted(labels.touches, key=lambda touch: touch.t)
    return [[(round(touch.t, 2), str(touch.player)) for touch in touches if start <= touch.t <= end and touch.player]
            for start, end in spans]


def _labelled_rallies(labels: TouchLabels, spans: list[tuple[float, float]]) -> int:
    """How many rallies a person has gone through to the end."""
    return sum(any(abs(start - checked) <= SAME_CLIP_SECONDS for checked, _ in labels.checked) for start, _ in spans)


def _clips_of(owner: str, spans: list[tuple[float, float]], touches: list[list[tuple[float, str]]],
              seen: set[int]) -> list[dict[str, object]]:
    """The rallies this player was on court for: seen in them, or with a labelled touch in them."""
    clips = []
    for index, (start, end) in enumerate(spans):
        times = [time for time, player in touches[index] if player == owner]
        if times or index in seen:
            clips.append({"number": index + 1, "start": start, "end": end, "touches": times})
    return clips


def video_games(video: LibraryVideo) -> list[dict[str, object]]:
    """One row per named player in this video: their name, numbers and clips in it."""
    review = video.review_dir
    roster = read_roster(review / ROSTER_FILE_NAME)
    tracks_path = review / TRACKS_FILE_NAME
    if not roster.players or not tracks_path.exists():
        return []
    spans = _spans(review)
    tracks = json.loads(tracks_path.read_text())["tracks"]
    stats = {entry["id"]: entry for entry in player_stats(tracks, roster, spans)}
    seen_in = rallies_seen(tracks, roster, spans)
    labels = read_touches(review / TOUCHES_FILE_NAME)
    touches = _rally_touches(labels, spans)
    labelled = _labelled_rallies(labels, spans)
    games = []
    for player in roster.players:
        if PLACEHOLDER_NAME.fullmatch(player.name):
            continue
        seen = stats.get(player.id, {})
        clips = _clips_of(player.id, spans, touches, seen_in.get(player.id, set()))
        games.append({"name": player.name, "video_id": video.video_id, "title": video.title,
                      "seconds": seen.get("seconds", 0), "rallies": seen.get("rallies", 0), "of_rallies": len(spans),
                      "labelled_rallies": labelled, "clips": clips,
                      "touches": [time for clip in clips for time in clip["touches"]],
                      "serves": sum(bool(rally) and rally[0][1] == player.id for rally in touches)})
    return games


def players_across(videos: list[LibraryVideo]) -> list[dict[str, object]]:
    """Every named person in the library with their games, the person in most games first."""
    people: dict[str, dict[str, object]] = {}
    for video in videos:
        for game in video_games(video):
            person = people.setdefault(name_key(str(game["name"])), {"name": game["name"], "games": []})
            person["games"].append(game)
    summaries = [_with_totals(person) for person in people.values()]
    return sorted(summaries, key=lambda person: (-len(person["games"]), str(person["name"]).casefold()))


def _with_totals(person: dict[str, object]) -> dict[str, object]:
    games = person["games"]
    return person | {"key": name_key(str(person["name"])),
                     "seconds": sum(game["seconds"] for game in games),
                     "rallies": sum(game["rallies"] for game in games),
                     "touches": sum(len(game["touches"]) for game in games),
                     "serves": sum(game["serves"] for game in games)}
