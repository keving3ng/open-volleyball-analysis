"""Command-line entry point.

Workflow: trim the recording in the editor (--edit-only), then process it. Processing runs
intake, dead-time cutting limited to the saved trim, and writes review files. --track adds player tracking.
"""

import argparse
import json
import shlex
import subprocess
import sys
from pathlib import Path

from vball_footage.add_sound import add_sound_to_library
from vball_footage.ball import (
    RallySettings,
    read_ball_track,
    track_ball,
    write_ball_track,
)
from vball_footage.ball_spots import SPOTS_FILE_NAME, write_spots
from vball_footage.carry_names import replace_tracks
from vball_footage.court import (
    COURT_FILE_NAME,
    GUESS_FILE_NAME,
    GUESS_SECONDS_INTO_MATCH,
    frame_at,
    guess_court,
    read_court_maps,
    write_court_maps,
)
from vball_footage.dead_time import (
    Span,
    active_spans,
    merge_overlapping,
    motion_scores,
    pad_spans,
    video_duration,
)
from vball_footage.earlier_names import names_from_earlier, read_people
from vball_footage.edited_video import edited_clips
from vball_footage.editor import EditorFiles, EditorSession, serve
from vball_footage.find_players_job import FINISHED
from vball_footage.games import read_games, split_recording
from vball_footage.intake import resolve_source
from vball_footage.library import FolderLibrary
from vball_footage.pipeline import (
    Step,
    cut_with_weak,
    enabled_factors,
    read_factor_overrides,
    run_steps,
    video_minutes,
)
from vball_footage.player_suggest import on_court_tracks
from vball_footage.reid import EMBEDDINGS_FILE_NAME
from vball_footage.review import (
    BALL_TRACK_FILE_NAME,
    PROXY_FILE_NAME,
    SOURCE_FILE_NAME,
    TRIM_FILE_NAME,
    read_trim,
    render_kept_video,
    render_scrub_proxy,
    write_spans_csv,
    write_spans_json,
)
from vball_footage.roster import (
    BOXES_FILE_NAME,
    ROSTER_FILE_NAME,
    TRACKS_FILE_NAME,
    write_named_boxes,
    write_roster,
)
from vball_footage.tracking import run_tracking, select_device

DEFAULT_PORT = 8765
DEFAULT_BALL_WEIGHTS = Path("work/models/tracknet_best.pt")
WEIGHTS_HELP = (
    "Ball weights not found at {path}. Run `uv run open-volleyball-weights` to download them "
    "(checked by SHA-256), or pass --cutter motion."
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="open-volleyball")
    parser.add_argument("source", nargs="?", help="local video file path or http(s) URL")
    parser.add_argument("--library", type=Path,
                        help="open the editor on every processed video under this folder (no source needed)")
    parser.add_argument("--work-dir", type=Path, default=Path("work"), help="where intermediate files go")
    parser.add_argument("--games", type=Path, metavar="GAMES_JSON",
                        help="split a long recording into one folder per game under --work-dir, without cutting rallies")
    parser.add_argument("--edit-only", action="store_true",
                        help="open the trim editor first, without processing (run this before processing)")
    parser.add_argument("--edit", action="store_true", help="after processing, open the trim editor")
    parser.add_argument("--render-only", action="store_true",
                        help="rebuild kept_spans.mp4 from the clips saved in spans.json (after editing clips)")
    parser.add_argument("--track-only", action="store_true",
                        help="find and follow players in the clips saved in spans.json, without cutting again")
    parser.add_argument("--track", action="store_true",
                        help="after processing, detect and track people on the play spans")
    parser.add_argument("--names-from", type=Path, metavar="WORK_DIR",
                        help="name the players found in --work-dir from an earlier set of the same day, already named")
    parser.add_argument("--add-sound", action="store_true",
                        help="with --library: give videos processed before the editor had sound the sound of their originals")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="port for the trim editor")
    parser.add_argument("--cutter", choices=["ball", "motion"], default="ball",
                        help="how to find rallies: ball tracking (default) or whole-frame motion")
    parser.add_argument("--max-y", type=float, default=RallySettings().max_y,
                        help="the ball counts as in play only above this line, in 1080p pixels from the top "
                             "(default %(default)s, about 100 px below the net top in the tested gym)")
    parser.add_argument("--ball-weights", type=Path, default=DEFAULT_BALL_WEIGHTS,
                        help="TrackNet weights file for the ball cutter")
    return parser


def _review_dir(work_dir: Path) -> Path:
    return work_dir / "review"


def _analysis_video(source: Path, work_dir: Path) -> Path:
    """The preprocessed 1080p H.264 copy. Cutting, tracking and the editor all read this, not the 4K VP9 source."""
    review_dir = _review_dir(work_dir)
    review_dir.mkdir(parents=True, exist_ok=True)
    proxy = review_dir / PROXY_FILE_NAME
    if not proxy.exists():
        print("preprocessing to 1080p H.264 (one-time)", flush=True)
        render_scrub_proxy(source, proxy)
    return proxy


def _editor_files(video: Path, work_dir: Path) -> EditorFiles:
    review_dir = _review_dir(work_dir)
    proxy = _analysis_video(video, work_dir)
    return EditorFiles(
        video=video,
        proxy=proxy,
        duration=video_duration(video),
        spans_json=review_dir / "spans.json",
        trim_json=review_dir / TRIM_FILE_NAME,
        ball_track=review_dir / BALL_TRACK_FILE_NAME,
    )


def _trim_window(video: Path, work_dir: Path) -> tuple[float, float]:
    return read_trim(_review_dir(work_dir) / TRIM_FILE_NAME) or (0.0, video_duration(video))


def _motion_spans(video: Path, window: tuple[float, float]) -> list[Span]:
    """Whole-frame motion cutter. Weak on real footage; kept as a fallback when ball weights are missing."""
    scores, sample_seconds = motion_scores(video, window[0], window[1])
    spans = active_spans(scores, sample_seconds, offset_seconds=window[0])
    return merge_overlapping(pad_spans(spans, window[1], floor_seconds=window[0]))


def _track_ball_step(video: Path, window: tuple[float, float], work_dir: Path, weights: Path) -> None:
    if not weights.exists():
        raise FileNotFoundError(WEIGHTS_HELP.format(path=weights))
    track = track_ball(video, window, weights, select_device())
    write_ball_track(track.samples, _review_dir(work_dir) / BALL_TRACK_FILE_NAME)
    write_spots(track.spots, _review_dir(work_dir) / SPOTS_FILE_NAME)


def _cut_step(video: Path, window: tuple[float, float], work_dir: Path, cutter: str, settings: RallySettings) -> None:
    review_dir = _review_dir(work_dir)
    weak: list[Span] = []
    if cutter == "ball":
        factors = enabled_factors(read_factor_overrides(review_dir))
        spans = edited_clips(review_dir / PROXY_FILE_NAME, window)
        if spans is None:
            cut = cut_with_weak(read_ball_track(review_dir / BALL_TRACK_FILE_NAME), window, settings, factors)
            spans, weak = cut.clips, cut.weak
    else:
        spans = _motion_spans(video, window)
    write_spans_csv(spans, review_dir / "spans.csv")
    write_spans_json(spans, video_duration(video), review_dir / "spans.json", weak=weak)
    print(f"{len(spans)} play spans written to {review_dir}", flush=True)


def _guess_court_step(video: Path, window: tuple[float, float], work_dir: Path) -> None:
    """Save a first court guess, so later court fitting can be scored against it."""
    frame = frame_at(video, window[0] + GUESS_SECONDS_INTO_MATCH)
    if frame is None:
        frame = frame_at(video, window[0])
    if frame is None:
        return
    write_court_maps([guess_court(frame)], _review_dir(work_dir) / GUESS_FILE_NAME)


def _render_step(video: Path, work_dir: Path) -> None:
    review_dir = _review_dir(work_dir)
    saved = json.loads((review_dir / "spans.json").read_text())
    spans = [Span(float(item["start"]), float(item["end"])) for item in saved["spans"]]
    render_kept_video(video, spans, review_dir / "kept_spans.mp4")


def _processing_steps(video: Path, work_dir: Path, options: argparse.Namespace) -> list[Step]:
    window = _trim_window(video, work_dir)
    settings = RallySettings(max_y=options.max_y)
    steps = [
        Step("cut_rallies", (BALL_TRACK_FILE_NAME,) if options.cutter == "ball" else (), ("spans.json", "spans.csv"),
             lambda: _cut_step(video, window, work_dir, options.cutter, settings)),
        Step("render_kept", ("spans.json",), ("kept_spans.mp4",), lambda: _render_step(video, work_dir)),
        Step("guess_court", (), (GUESS_FILE_NAME,), lambda: _guess_court_step(video, window, work_dir)),
    ]
    if options.cutter == "ball":
        steps.append(Step("track_ball", (), (BALL_TRACK_FILE_NAME, SPOTS_FILE_NAME),
                          lambda: _track_ball_step(video, window, work_dir, options.ball_weights)))
    if options.track:
        steps.append(Step("track_players", ("spans.json",), ("tracks.json",), lambda: _run_tracking(video, work_dir)))
        steps.append(Step("recognise_players", ("tracks.json",), (EMBEDDINGS_FILE_NAME,),
                          lambda: _embed_players(video, work_dir)))
    return steps


def _process(video: Path, work_dir: Path, options: argparse.Namespace) -> None:
    review_dir = _review_dir(work_dir)
    review_dir.mkdir(parents=True, exist_ok=True)
    minutes = video_minutes(_trim_window(video, work_dir))
    run_steps(_processing_steps(video, work_dir, options), set(), review_dir, minutes)


def _run_tracking(video: Path, work_dir: Path) -> None:
    review_dir = _review_dir(work_dir)
    fresh = review_dir / "tracks_new.json"
    count = run_tracking(video, _trim_window(video, work_dir), fresh)
    replace_tracks(review_dir, fresh)
    print(f"{count} tracks written to {review_dir / 'tracks.json'}", flush=True)


def _embed_players(video: Path, work_dir: Path) -> None:
    from vball_footage.reid import run_track_embeddings

    count = run_track_embeddings(video, _review_dir(work_dir))
    print(f"appearance vectors written for {count} tracks", flush=True)


def _find_poses(video: Path, work_dir: Path) -> None:
    """Left out when the pose model isn't installed: guesses at who touched the ball then do without the hands."""
    from vball_footage.find_body_poses import can_find_poses, run_find_poses

    if not can_find_poses():
        print("no body pose model, so guesses won't use hands (see the README)", flush=True)
        return
    count = run_find_poses(video, _review_dir(work_dir))
    print(f"arms looked at in {count} frames around the proposed touches", flush=True)


def _render_saved_clips(work_dir: Path) -> None:
    """Render the clip list as saved by the editor, so hand edits are kept."""
    review_dir = _review_dir(work_dir)
    saved = json.loads((review_dir / "spans.json").read_text())
    spans = [Span(float(item["start"]), float(item["end"])) for item in saved["spans"]]
    write_spans_csv(spans, review_dir / "spans.csv")
    render_kept_video(review_dir / PROXY_FILE_NAME, spans, review_dir / "kept_spans.mp4")
    print(f"{len(spans)} clips rendered to {review_dir / 'kept_spans.mp4'}", flush=True)


def _name_from_earlier(review_dir: Path, earlier_dir: Path) -> int:
    if (review_dir / ROSTER_FILE_NAME).exists():
        print(f"{review_dir} already has names; they are left alone", file=sys.stderr)
        return 2
    found, earlier = read_people(review_dir), read_people(earlier_dir)
    if found is None or earlier is None:
        print("Both sets need their players found first (--track-only)", file=sys.stderr)
        return 2
    maps = read_court_maps(review_dir / COURT_FILE_NAME)
    roster = names_from_earlier(found, earlier, on_court_tracks(found.tracks, maps) if maps else None)
    write_roster(roster, review_dir / ROSTER_FILE_NAME)
    write_named_boxes(review_dir / TRACKS_FILE_NAME, roster, review_dir / BOXES_FILE_NAME)
    print(f"{len(roster.accepted)} stretches named, {len(roster.other_team)} given to the other team", flush=True)
    return 0


def _split_games(source: str, games_file: Path, work_dir: Path) -> int:
    try:
        games = read_games(games_file)
        video = resolve_source(source, work_dir)
        folders = split_recording(video, games, work_dir)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2
    print("To cut each game's rallies:", flush=True)
    for folder in folders:
        print(shlex.join(["uv", "run", "open-volleyball", str(video), "--work-dir", str(folder)]), flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.library and args.add_sound:
        for name in add_sound_to_library(args.library.expanduser().resolve()):
            print(f"sound added: {name}", flush=True)
        return 0
    if args.library:
        serve(EditorSession(None, FolderLibrary(args.library.expanduser().resolve())), args.port)
        return 0
    if args.track_only:
        video = _review_dir(args.work_dir) / PROXY_FILE_NAME
        _run_tracking(video, args.work_dir)
        _embed_players(video, args.work_dir)
        _find_poses(video, args.work_dir)
        print(FINISHED, flush=True)
        return 0
    if args.names_from:
        return _name_from_earlier(_review_dir(args.work_dir), _review_dir(args.names_from))
    if args.source is None:
        parser.error("a source video is required unless --library is given")
    if args.games:
        return _split_games(args.source, args.games, args.work_dir)
    if args.edit_only:
        if args.source.startswith(("http://", "https://")):
            print("--edit-only needs the local video path, not a URL", file=sys.stderr)
            return 2
        video = Path(args.source).expanduser().resolve()
        serve(EditorSession(_editor_files(video, args.work_dir)), args.port)
        return 0
    if args.render_only:
        _render_saved_clips(args.work_dir)
        return 0
    source = resolve_source(args.source, args.work_dir)
    print(f"intake ok: {source}", flush=True)
    _review_dir(args.work_dir).mkdir(parents=True, exist_ok=True)
    (_review_dir(args.work_dir) / SOURCE_FILE_NAME).write_text(f"{source}\n")
    try:
        analysis = _analysis_video(source, args.work_dir)
    except subprocess.CalledProcessError:
        print(f"ffmpeg could not read {source}. Check that it is a video that plays.", file=sys.stderr)
        return 1
    _process(analysis, args.work_dir, args)
    if args.edit:
        serve(EditorSession(_editor_files(source, args.work_dir)), args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
