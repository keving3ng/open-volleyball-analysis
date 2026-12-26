"""Review outputs: a CSV of play spans and a trimmed video of only those spans."""

import json
import math
import subprocess
from pathlib import Path

from vball_footage.dead_time import Span
from vball_footage.whole_file import write_whole

REVIEW_WIDTH = 1920
VIDEO_CRF = "30"


def write_spans_csv(spans: list[Span], out_path: Path) -> None:
    lines = ["index,start_seconds,end_seconds,duration_seconds"]
    for number, span in enumerate(spans, start=1):
        duration = span.end - span.start
        lines.append(f"{number},{span.start:.1f},{span.end:.1f},{duration:.1f}")
    write_whole(out_path, "\n".join(lines) + "\n")


def render_kept_video(video: Path, spans: list[Span], out_path: Path) -> None:
    """Concatenate the kept spans into one 1080p, video-only MP4 for comparison."""
    command = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(video),
               "-filter_complex", _filter_graph(spans), "-map", "[v]", "-an",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", VIDEO_CRF, str(out_path)]
    subprocess.run(command, check=True)


def _filter_graph(spans: list[Span]) -> str:
    parts: list[str] = []
    labels: list[str] = []
    for index, span in enumerate(spans):
        parts.append(f"[0:v]trim={span.start:.2f}:{span.end:.2f},setpts=PTS-STARTPTS,"
                     f"scale={REVIEW_WIDTH}:-2[v{index}]")
        labels.append(f"[v{index}]")
    parts.append("".join(labels) + f"concat=n={len(spans)}:v=1:a=0[v]")
    return ";".join(parts)


def _saved_weak(spans_json: Path) -> list[dict[str, float]]:
    return json.loads(spans_json.read_text()).get("weak", []) if spans_json.exists() else []


def weak_clips_left(saved: dict[str, list[dict[str, float]]], trim: tuple[float, float] | None) -> list[Span]:
    """The weak clips nobody has kept or rejected yet, cut to the trim: one that was is among the clips or the rejected
    ones, perhaps with its edges moved."""
    answered = [*saved.get("spans", []), *saved.get("rejected", [])]
    low, high = trim or (0.0, math.inf)
    inside = [Span(max(low, float(clip["start"])), min(high, float(clip["end"]))) for clip in saved.get("weak", [])]
    return [span for span in inside if span.start < span.end
            and not any(float(clip["start"]) < span.end and span.start < float(clip["end"]) for clip in answered)]


def write_spans_json(spans: list[Span], total_seconds: float, out_path: Path,
                     rejected: list[Span] | None = None, reviewed: list[Span] | None = None,
                     assumed: list[Span] | None = None, weak: list[Span] | None = None) -> None:
    """Write clips, clips marked "not a clip", clips a person has reviewed, clips they took as right without looking,
    clips the cutter left out as too weak, and the source duration. Without `weak`, those already in the file stay."""
    payload = {
        "duration": total_seconds,
        "spans": [{"start": span.start, "end": span.end} for span in spans],
        "rejected": [{"start": span.start, "end": span.end} for span in rejected or []],
        "reviewed": [{"start": span.start, "end": span.end} for span in reviewed or []],
    }
    if assumed:
        payload["assumed"] = [{"start": span.start, "end": span.end} for span in assumed]
    kept_weak = _saved_weak(out_path) if weak is None else [{"start": span.start, "end": span.end} for span in weak]
    if kept_weak:
        payload["weak"] = kept_weak
    write_whole(out_path, json.dumps(payload, indent=2) + "\n")


SCRUB_WIDTH = 1920
SCRUB_KEYFRAME_SECONDS = 1
SOUND_ARGUMENTS = ("-c:a", "aac", "-b:a", "128k", "-ac", "2")


def render_scrub_proxy(video: Path, out_path: Path) -> None:
    """Low-resolution copy with frequent keyframes, so the editor can seek smoothly while dragging. Keeps the sound, if any."""
    unfinished = out_path.with_name(f"{out_path.stem}.partial{out_path.suffix}")
    command = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(video),
               "-vf", f"scale={SCRUB_WIDTH}:-2", *SOUND_ARGUMENTS,
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
               "-g", str(SCRUB_KEYFRAME_SECONDS * 30), "-keyint_min", "30",
               "-movflags", "+faststart", str(unfinished)]
    subprocess.run(command, check=True)
    unfinished.replace(out_path)


TRIM_FILE_NAME = "trim.json"
PROXY_FILE_NAME = "scrub_proxy.mp4"
BALL_TRACK_FILE_NAME = "ball_track.csv"
SOURCE_FILE_NAME = "source.txt"


def write_trim_json(duration: float, trim_start: float, trim_end: float, out_path: Path) -> None:
    payload = {"duration": duration, "trim_start": trim_start, "trim_end": trim_end}
    write_whole(out_path, json.dumps(payload, indent=2) + "\n")


def read_trim(path: Path) -> tuple[float, float] | None:
    """Return the saved (start, end) trim in seconds, or None when no trim has been saved."""
    if not path.exists():
        return None
    payload = json.loads(path.read_text())
    return float(payload["trim_start"]), float(payload["trim_end"])
