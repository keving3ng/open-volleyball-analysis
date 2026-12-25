"""One video of a player's clips across games: each game's part rendered to the same size, then joined."""

import hashlib
import re
import subprocess
import tempfile
import unicodedata
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from vball_footage.dead_time import Span
from vball_footage.export import (
    ExportOptions,
    Segment,
    codec_arguments,
    has_audio,
    plan_segments,
)

WIDESCREEN = Fraction(16, 9)
MAX_FRAME_RATE = Fraction(60)
FALLBACK_FRAME_RATE = Fraction(30)
SAMPLE_RATE = 48000
SOUND_FORMAT = f"aresample={SAMPLE_RATE},aformat=channel_layouts=stereo"
EXPORTS_FOLDER = "player_exports"
NAME_HASH_LENGTH = 8
MAX_SLUG_LENGTH = 40


@dataclass(frozen=True)
class GamePart:
    """One video's share of the export."""

    video: Path
    segments: list[Segment]


def game_part(video: Path, clips: list[Span], trim: tuple[float, float], options: ExportOptions) -> GamePart | None:
    """This video's clips, padded and kept inside its trim. None when none of them are inside it."""
    inside = [clip for clip in clips if clip.end > trim[0] and clip.start < trim[1]]
    clipped = [Span(max(clip.start, trim[0]), min(clip.end, trim[1])) for clip in inside]
    if not clipped:
        return None
    return GamePart(video, plan_segments(clipped, trim, options))


def player_file_name(key: str, game_ids: list[str], on_court: bool, options: ExportOptions) -> str:
    """A plain-ASCII file name (it goes in a download header), different for each player, game choice and list."""
    plain = unicodedata.normalize("NFKD", key).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")[:MAX_SLUG_LENGTH] or "player"
    chosen = "\n".join([key, *sorted(game_ids), str(on_court)])
    digest = hashlib.sha256(chosen.encode()).hexdigest()[:NAME_HASH_LENGTH]
    padding = f"_pad-{options.padding_seconds:g}s" if options.padding_seconds else ""
    listed = "on-court" if on_court else "touches"
    return f"{slug}-{digest}_{listed}{padding}_{options.height}p_{options.quality}.{options.format}"


def _frame_rate(video: Path) -> Fraction:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=avg_frame_rate",
         "-of", "csv=p=0", str(video)],
        check=True, capture_output=True, text=True,
    )
    value = result.stdout.strip().rstrip(",")
    if not re.fullmatch(r"[1-9]\d*/[1-9]\d*", value):
        return FALLBACK_FRAME_RATE
    return min(Fraction(value), MAX_FRAME_RATE)


def _part_graph(segments: list[Segment], height: int, rate: Fraction, sound: bool) -> str:
    """Every part gets the same canvas, frame rate and sound layout, so the parts can be joined as they are."""
    width = round(height * WIDESCREEN / 2) * 2
    picture = (f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
               f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={rate}")
    parts: list[str] = []
    inputs = ""
    for index, segment in enumerate(segments):
        parts.append(f"[0:v]trim={segment.start:.3f}:{segment.end:.3f},setpts=PTS-STARTPTS,{picture}[v{index}]")
        source = "0:a" if sound else "1:a"
        cut = f"atrim={segment.start:.3f}:{segment.end:.3f}" if sound else f"atrim=0:{segment.end - segment.start:.3f}"
        parts.append(f"[{source}]{cut},asetpts=PTS-STARTPTS,{SOUND_FORMAT}[a{index}]")
        inputs += f"[v{index}][a{index}]"
    parts.append(f"{inputs}concat=n={len(segments)}:v=1:a=1[v][a]")
    return ";".join(parts)


def _render_part(part: GamePart, options: ExportOptions, rate: Fraction, out_path: Path) -> None:
    sound = has_audio(part.video)
    silence = [] if sound else ["-f", "lavfi", "-i", f"anullsrc=r={SAMPLE_RATE}:cl=stereo"]
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(part.video), *silence,
         "-filter_complex", _part_graph(part.segments, options.height, rate, sound), "-map", "[v]", "-map", "[a]",
         *codec_arguments(options, audio=True), "-f", options.format, str(out_path)],
        check=True,
    )


def render_games(parts: list[GamePart], options: ExportOptions, out_path: Path) -> None:
    """Render each part beside the output, then join them without encoding again."""
    rate = max(_frame_rate(part.video) for part in parts)
    with tempfile.TemporaryDirectory(dir=out_path.parent) as folder:
        names = [f"part{index}.{options.format}" for index in range(len(parts))]
        for part, name in zip(parts, names, strict=True):
            _render_part(part, options, rate, Path(folder) / name)
        listing = Path(folder) / "parts.txt"
        listing.write_text("".join(f"file '{name}'\n" for name in names))
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-i", str(listing), "-c", "copy",
             "-f", options.format, str(out_path)],
            check=True,
        )
