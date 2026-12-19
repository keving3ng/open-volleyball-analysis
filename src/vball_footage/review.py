"""Review outputs: a CSV of play spans and a trimmed video of only those spans."""

import json
import subprocess
from pathlib import Path

from vball_footage.dead_time import Span

REVIEW_WIDTH = 1920
VIDEO_CRF = "30"


def write_spans_csv(spans: list[Span], out_path: Path) -> None:
    lines = ["index,start_seconds,end_seconds,duration_seconds"]
    for number, span in enumerate(spans, start=1):
        duration = span.end - span.start
        lines.append(f"{number},{span.start:.1f},{span.end:.1f},{duration:.1f}")
    out_path.write_text("\n".join(lines) + "\n")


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


def write_spans_json(spans: list[Span], total_seconds: float, out_path: Path) -> None:
    """Write spans and the source duration as JSON for the timeline editor."""
    payload = {
        "duration": total_seconds,
        "spans": [{"start": span.start, "end": span.end} for span in spans],
    }
    out_path.write_text(json.dumps(payload, indent=2) + "\n")


SCRUB_WIDTH = 640
SCRUB_KEYFRAME_SECONDS = 1


def render_scrub_proxy(video: Path, out_path: Path) -> None:
    """Low-resolution copy with frequent keyframes, so the editor can seek smoothly while dragging."""
    command = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(video),
               "-vf", f"scale={SCRUB_WIDTH}:-2", "-an",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
               "-g", str(SCRUB_KEYFRAME_SECONDS * 30), "-keyint_min", "30",
               "-movflags", "+faststart", str(out_path)]
    subprocess.run(command, check=True)
