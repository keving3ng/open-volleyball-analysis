"""The order to work through a video in, and how far along it is, worked out from its saved files.

Court first, so people off it never need a name; clips next, since everything after works rally by rally; then
finding, naming and checking players; then what happened in each rally (touches and who won), which needs the names. What the
files can't show (nothing to trim, no guesses left to check) is kept in guide.json once the page says so.
"""

import json
import zipfile
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

from vball_footage.ball import fast_ball_seconds, read_ball_track
from vball_footage.court import COURT_FILE_NAME, read_court_maps
from vball_footage.dead_time import Span
from vball_footage.player_suggest import on_court_tracks
from vball_footage.rally_checks import doubts_left
from vball_footage.rally_outcomes import OUTCOMES_FILE_NAME, label_for, read_outcomes
from vball_footage.review import TRIM_FILE_NAME, read_trim, weak_clips_left
from vball_footage.roster import (
    ROSTER_FILE_NAME,
    TRACKS_FILE_NAME,
    Roster,
    player_for,
    read_roster,
    stretches_of,
)
from vball_footage.touches import SAME_CLIP_SECONDS, TOUCHES_FILE_NAME, read_touches
from vball_footage.tracking import DETECTIONS_FILE_NAME

GUIDE_FILE_NAME = "guide.json"
CHECK_FAST_BALL_SECONDS = 1.5
TRIMMED_SECONDS = 1.0  # cutting less than this off either end isn't a trim
MOST_NAMED = 0.8  # of the time on court: enough to go from naming people to checking the leftovers
STEP_TITLES = {"court": "Fit the court", "trim": "Trim start and end", "clips": "Check clips", "find": "Find players", "names": "Name everyone",
               "guesses": "Check guesses", "rallies": "Label rallies",
               "check": "Final check", "stats": "Match view"}
OLD_RALLY_STEPS = {"outcomes", "touches"}  # one step now; both called finished before means it is
COLOURS_ENTRY = "colours.npy"  # in person_detections.npz only when it was made by the current player finder


@dataclass(frozen=True)
class Progress:
    """What a video's saved files say has been done."""

    court_saved: bool
    trimmed: bool  # the start or end of the video was cut off
    clips: int
    clips_to_check: int
    players_found: bool
    share_named: float  # of the time on court, named or set aside
    rallies: int  # clips with their touches gone through and a winner
    doubts: int  # odd things in the labels nobody has answered yet
    clips_assumed: int = 0  # taken as right together, without looking at each


@dataclass(frozen=True)
class Step:
    name: str
    title: str
    done: bool
    progress: str


def settled_clips(saved: dict[str, list[dict[str, float]]]) -> list[dict[str, float]]:
    """The saved clips nobody is asked about any more: those a person reviewed, and those they took as right together."""
    return [*saved.get("reviewed", []), *saved.get("assumed", [])]


def unsure_clips(ball_track: Path | None, spans: list[dict[str, float]],
                   reviewed: list[dict[str, float]]) -> list[dict[str, float]]:
    """Saved clips with little fast ball that nobody has reviewed yet; empty when there is no ball track."""
    if ball_track is None or not ball_track.exists():
        return []
    done = {(float(span["start"]), float(span["end"])) for span in reviewed}
    unreviewed = [span for span in spans if (float(span["start"]), float(span["end"])) not in done]
    as_spans = [Span(float(span["start"]), float(span["end"])) for span in unreviewed]
    seconds = fast_ball_seconds(read_ball_track(ball_track), as_spans)
    return [span for span, fast in zip(unreviewed, seconds, strict=True) if fast < CHECK_FAST_BALL_SECONDS]


def clips_to_check(review: Path, ball_track: Path | None, saved: dict[str, list[dict[str, float]]]) -> list[dict[str, float | bool]]:
    """Clips a person still has to look at: the weak ones, marked so, and every saved one not settled yet. Once people
    are named the clips are settled, as they were in videos finished when only the unsure ones were asked about, so then
    of the saved ones it is only those."""
    spans, settled = saved.get("spans", []), settled_clips(saved)
    weak = [{"start": span.start, "end": span.end, "weak": True} for span in weak_clips_left(saved, read_trim(review / TRIM_FILE_NAME))]
    if read_roster(review / ROSTER_FILE_NAME).players:
        return [*unsure_clips(ball_track, spans, settled), *weak]
    done = {(float(span["start"]), float(span["end"])) for span in settled}
    return [*(span for span in spans if (float(span["start"]), float(span["end"])) not in done), *weak]


def _has_colours(detections: Path) -> bool:
    if not detections.exists():
        return False
    with zipfile.ZipFile(detections) as saved:
        return COLOURS_ENTRY in saved.namelist()


def _share_named(tracks: list[dict], spans: list[dict[str, float]], roster: Roster, court_json: Path) -> float:
    """Of the time people are on court during rallies; players are followed between rallies too."""
    stretches = stretches_of(tracks, roster)
    maps = read_court_maps(court_json)
    on_court = on_court_tracks(stretches, maps) if maps else {int(stretch["id"]) for stretch in stretches}
    aside = {*roster.skipped, *roster.mixed, *roster.not_person, *roster.not_player, *roster.other_team}
    total = settled = 0
    for stretch in stretches:
        if int(stretch["id"]) not in on_court:
            continue
        seen = sum(any(span["start"] <= sample["t"] <= span["end"] for span in spans) for sample in stretch["samples"])
        total += seen
        if int(stretch["id"]) in aside or player_for(stretch, roster) is not None:
            settled += seen
    return settled / total if total else 0.0


def _is_trimmed(trim_json: Path) -> bool:
    if not trim_json.exists():
        return False
    saved = json.loads(trim_json.read_text())
    return saved["trim_start"] >= TRIMMED_SECONDS or saved["duration"] - saved["trim_end"] >= TRIMMED_SECONDS


def _version_of(file: Path) -> tuple[str, int, int] | None:
    try:
        told = file.stat()
    except FileNotFoundError:  # a half-written copy that has just taken the real file's place
        return None
    return file.name, told.st_mtime_ns, told.st_size


def read_progress(review: Path, ball_track: Path | None) -> Progress:
    """Worked out again only when a file beside the video changes: the home page asks for every video at once."""
    files = [*review.glob("*"), *([ball_track] if ball_track is not None else [])]
    return _progress_as_of(review, ball_track, frozenset(_version_of(file) for file in files))


@lru_cache(maxsize=128)
def _progress_as_of(review: Path, ball_track: Path | None, changed: frozenset[tuple[str, int, int] | None]) -> Progress:  # noqa: ARG001 - only tells versions apart
    spans_json, tracks_json = review / "spans.json", review / TRACKS_FILE_NAME
    saved = json.loads(spans_json.read_text()) if spans_json.exists() else {}
    spans = saved.get("spans", [])
    found = tracks_json.exists() and _has_colours(review / DETECTIONS_FILE_NAME)
    share = 0.0
    if tracks_json.exists():
        tracks = json.loads(tracks_json.read_text())["tracks"]
        share = _share_named(tracks, spans, read_roster(review / ROSTER_FILE_NAME), review / COURT_FILE_NAME)
    outcomes = read_outcomes(review / OUTCOMES_FILE_NAME)
    checked = read_touches(review / TOUCHES_FILE_NAME).checked
    ends = [(float(span["start"]), float(span["end"])) for span in spans]
    return Progress(
        court_saved=(review / COURT_FILE_NAME).exists(),
        trimmed=_is_trimmed(review / TRIM_FILE_NAME),
        clips=len(spans),
        clips_to_check=len(clips_to_check(review, ball_track, saved)),
        clips_assumed=len(saved.get("assumed", [])),
        players_found=found,
        share_named=share,
        rallies=sum(label_for((float(span["start"]), float(span["end"])), outcomes) is not None
                    and any(abs(float(span["start"]) - start) <= SAME_CLIP_SECONDS for start, _ in checked) for span in spans),
        doubts=doubts_left(review, ends),
    )


def _checked_text(progress: Progress) -> str:
    return f"{progress.clips_assumed} not looked at" if progress.clips_assumed else "all checked"


def steps_for(progress: Progress, finished: set[str]) -> list[Step]:
    """Every step in order. One counts as done when its files say so, or when a person called it finished."""
    named = f"{round(progress.share_named * 100)}% of time on court named"
    left = progress.clips_to_check
    all_labelled = 0 < progress.clips <= progress.rallies
    measured = {
        "court": (progress.court_saved, "saved" if progress.court_saved else "not saved yet"),
        # Videos checked before this step existed count as trimmed: their clips are already settled.
        "trim": (progress.trimmed or "clips" in finished or (progress.clips > 0 and left == 0), "trimmed" if progress.trimmed else "not trimmed"),
        "clips": (progress.clips > 0 and left == 0, f"{left} left to check" if left else _checked_text(progress)),
        "find": (progress.players_found, "found" if progress.players_found else "not found yet"),
        "names": (progress.players_found and progress.share_named >= MOST_NAMED, named),
        "guesses": (False, named),  # only its page knows whether pictures are left, and says so through finish_step
        "rallies": (all_labelled or finished >= OLD_RALLY_STEPS,
                    f"{progress.rallies} of {progress.clips} rallies"),
        "check": (all_labelled and progress.doubts == 0, f"{progress.doubts} left to look at" if progress.doubts else "nothing odd"),
        "stats": (False, ""),
    }
    return [Step(name, title, measured[name][0] or name in finished, measured[name][1]) for name, title in STEP_TITLES.items()]


def read_finished(review: Path) -> set[str]:
    path = review / GUIDE_FILE_NAME
    return set(json.loads(path.read_text())["finished"]) if path.exists() else set()


def finish_step(review: Path, name: str) -> bool:
    """Remember that a person called this step finished. False for a step that doesn't exist."""
    if name not in STEP_TITLES:
        return False
    finished = sorted(read_finished(review) | {name})
    (review / GUIDE_FILE_NAME).write_text(json.dumps({"finished": finished}) + "\n")
    return True


def guide_state(review: Path, ball_track: Path | None) -> list[dict[str, object]]:
    return [asdict(step) for step in steps_for(read_progress(review, ball_track), read_finished(review))]
