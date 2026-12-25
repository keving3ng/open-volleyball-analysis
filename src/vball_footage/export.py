"""Export the match as a video: clips with padding, and dead time kept, sped up or removed."""

import subprocess
from dataclasses import dataclass
from pathlib import Path

from vball_footage.dead_time import Span, merge_overlapping

HEIGHTS = (1080, 720, 480)
QUALITIES = ("high", "standard", "small")
FORMATS = ("mp4", "webm")
DEAD_TIME_MODES = ("remove", "speed", "keep")
MIN_SPEED = 1.5
MAX_SPEED = 16.0
MAX_PADDING_SECONDS = 3.0
MAX_HIGHLIGHT_MINUTES = 60.0
MIN_SEGMENT_SECONDS = 0.1
MAX_ATEMPO_STEP = 2.0
X264_CRF = {"high": 18, "standard": 23, "small": 28}
VP9_CRF = {"high": 24, "standard": 32, "small": 40}
AAC_BITRATE = "160k"
OPUS_BITRATE = "128k"
VP9_CPU_USED = "4"


@dataclass(frozen=True)
class ExportOptions:
    height: int = 1080
    quality: str = "standard"
    format: str = "mp4"
    dead_time: str = "remove"
    speed: float = 4.0
    padding_seconds: float = 0.0
    highlight_minutes: float = 0.0  # 0: every clip; else only the best rallies, to at most this long


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    speed: float


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def options_from(payload: object) -> ExportOptions | None:
    """Validated options from the editor's JSON, or None when anything is missing or out of range."""
    if not isinstance(payload, dict):
        return None
    speed, padding, height = _number(payload.get("speed")), _number(payload.get("padding_seconds")), payload.get("height")
    if speed is None or padding is None or height not in HEIGHTS:
        return None
    if payload.get("quality") not in QUALITIES or payload.get("format") not in FORMATS:
        return None
    if payload.get("dead_time") not in DEAD_TIME_MODES:
        return None
    if not MIN_SPEED <= speed <= MAX_SPEED or not 0 <= padding <= MAX_PADDING_SECONDS:
        return None
    highlights = _number(payload.get("highlight_minutes", 0))
    if highlights is None or not 0 <= highlights <= MAX_HIGHLIGHT_MINUTES:
        return None
    if highlights and payload["dead_time"] != "remove":
        return None
    return ExportOptions(int(height), str(payload["quality"]), str(payload["format"]),
                         str(payload["dead_time"]), speed, padding, highlights)


def padded_clips(clips: list[Span], trim: tuple[float, float], padding: float) -> list[Span]:
    """Clips widened by the padding, kept inside the trim; clips that then touch become one."""
    widened = [Span(max(trim[0], clip.start - padding), min(trim[1], clip.end + padding)) for clip in clips]
    return merge_overlapping(sorted(widened, key=lambda span: span.start))


def plan_segments(clips: list[Span], trim: tuple[float, float], options: ExportOptions) -> list[Segment]:
    """The pieces of the output video in order, each with its playback speed."""
    if options.dead_time == "keep":
        return [Segment(trim[0], trim[1], 1.0)]
    kept = padded_clips(clips, trim, options.padding_seconds)
    if options.dead_time == "remove":
        return [Segment(span.start, span.end, 1.0) for span in kept]
    segments: list[Segment] = []
    position = trim[0]
    for span in kept:
        if span.start - position >= MIN_SEGMENT_SECONDS:
            segments.append(Segment(position, span.start, options.speed))
        segments.append(Segment(span.start, span.end, 1.0))
        position = span.end
    if trim[1] - position >= MIN_SEGMENT_SECONDS:
        segments.append(Segment(position, trim[1], options.speed))
    return segments


def output_seconds(segments: list[Segment]) -> float:
    return sum((segment.end - segment.start) / segment.speed for segment in segments)


def export_file_name(options: ExportOptions) -> str:
    dead = f"dead-{options.speed:g}x" if options.dead_time == "speed" else f"dead-{options.dead_time}"
    padding = f"_pad-{options.padding_seconds:g}s" if options.padding_seconds and options.dead_time != "keep" else ""
    best = f"_highlights-{options.highlight_minutes:g}min" if options.highlight_minutes else ""
    return f"export_{dead}{padding}{best}_{options.height}p_{options.quality}.{options.format}"


def has_audio(video: Path) -> bool:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0",
         str(video)],
        check=True, capture_output=True, text=True,
    )
    return bool(result.stdout.strip())


def atempo_chain(speed: float) -> str:
    """atempo filters whose product is `speed`, each at most 2x so older ffmpeg builds accept them."""
    steps: list[float] = []
    remaining = speed
    while remaining > MAX_ATEMPO_STEP:
        steps.append(MAX_ATEMPO_STEP)
        remaining /= MAX_ATEMPO_STEP
    steps.append(remaining)
    return ",".join(f"atempo={step:.4f}" for step in steps)


def filter_graph(segments: list[Segment], height: int, audio: bool) -> str:
    parts: list[str] = []
    inputs: list[str] = []
    for index, segment in enumerate(segments):
        parts.append(f"[0:v]trim={segment.start:.3f}:{segment.end:.3f},"
                     f"setpts=(PTS-STARTPTS)/{segment.speed:.4f},scale=-2:{height}[v{index}]")
        inputs.append(f"[v{index}]")
        if audio:
            tempo = "" if segment.speed == 1.0 else "," + atempo_chain(segment.speed)
            parts.append(f"[0:a]atrim={segment.start:.3f}:{segment.end:.3f},asetpts=PTS-STARTPTS{tempo}[a{index}]")
            inputs.append(f"[a{index}]")
    audio_flag = 1 if audio else 0
    parts.append("".join(inputs) + f"concat=n={len(segments)}:v=1:a={audio_flag}[v]" + ("[a]" if audio else ""))
    return ";".join(parts)


def codec_arguments(options: ExportOptions, audio: bool) -> list[str]:
    if options.format == "webm":
        video = ["-c:v", "libvpx-vp9", "-crf", str(VP9_CRF[options.quality]), "-b:v", "0",
                 "-row-mt", "1", "-cpu-used", VP9_CPU_USED]
        sound = ["-c:a", "libopus", "-b:a", OPUS_BITRATE]
    else:
        video = ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(X264_CRF[options.quality]),
                 "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
        sound = ["-c:a", "aac", "-b:a", AAC_BITRATE]
    return video + (sound if audio else ["-an"])


def export_command(video: Path, segments: list[Segment], options: ExportOptions, audio: bool,
                   out_path: Path) -> list[str]:
    maps = ["-map", "[v]"] + (["-map", "[a]"] if audio else [])
    return (["ffmpeg", "-y", "-loglevel", "error", "-i", str(video),
             "-filter_complex", filter_graph(segments, options.height, audio)]
            + maps + codec_arguments(options, audio) + ["-f", options.format, str(out_path)])


def render_export(video: Path, segments: list[Segment], options: ExportOptions, out_path: Path) -> None:
    subprocess.run(export_command(video, segments, options, has_audio(video), out_path), check=True)
