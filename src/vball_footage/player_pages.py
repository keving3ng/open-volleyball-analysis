"""Players across the library: each person, found by the name they were given in each video, with their time on
court, rallies, touches and serves in every game they appear in.

The same name (ignoring case and spacing) in two videos is the same person. Nothing new is labelled: this reads
each video's roster, tracks, clips, court and touches.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from vball_footage.court import COURT_FILE_NAME
from vball_footage.player_stats import player_stats
from vball_footage.roster import (
    PLACEHOLDER_NAME,
    ROSTER_FILE_NAME,
    TRACKS_FILE_NAME,
    read_roster,
)
from vball_footage.touches import TOUCHES_FILE_NAME, read_touches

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


def _touch_times(review: Path, spans: list[tuple[float, float]]) -> tuple[dict[str, list[float]], dict[str, int]]:
    """Each player id's labelled touch times, and how many rallies they served (a rally's first touch)."""
    touches = sorted(read_touches(review / TOUCHES_FILE_NAME).touches, key=lambda touch: touch.t)
    times: dict[str, list[float]] = {}
    serves: dict[str, int] = {}
    for start, end in spans:
        in_rally = [touch for touch in touches if start <= touch.t <= end and touch.player]
        for touch in in_rally:
            times.setdefault(str(touch.player), []).append(round(touch.t, 2))
        if in_rally:
            server = str(in_rally[0].player)
            serves[server] = serves.get(server, 0) + 1
    return times, serves


def video_games(video: LibraryVideo) -> list[dict[str, object]]:
    """One row per named player in this video: their name and numbers in it."""
    review = video.review_dir
    roster = read_roster(review / ROSTER_FILE_NAME)
    tracks_path = review / TRACKS_FILE_NAME
    if not roster.players or not tracks_path.exists():
        return []
    spans = _spans(review)
    stats = {entry["id"]: entry for entry in
             player_stats(json.loads(tracks_path.read_text())["tracks"], roster, spans, review / COURT_FILE_NAME)}
    touch_times, serves = _touch_times(review, spans)
    games = []
    for player in roster.players:
        if PLACEHOLDER_NAME.fullmatch(player.name):
            continue
        seen = stats.get(player.id, {})
        games.append({"name": player.name, "video_id": video.video_id, "title": video.title,
                      "seconds": seen.get("seconds", 0), "rallies": seen.get("rallies", 0), "of_rallies": len(spans),
                      "touches": touch_times.get(player.id, []), "serves": serves.get(player.id, 0)})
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
