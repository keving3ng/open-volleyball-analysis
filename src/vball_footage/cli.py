"""Command-line entry point. Processing runs intake, then dead-time cutting, then writes review files."""

import argparse
import json
import sys
from pathlib import Path

from vball_footage.tracking import run_tracking
from vball_footage.dead_time import Span, active_spans, merge_overlapping, motion_scores, pad_spans
from vball_footage.editor import EditorFiles, serve
from vball_footage.intake import resolve_source
from vball_footage.review import render_kept_video, render_scrub_proxy, write_spans_csv, write_spans_json

DEFAULT_PORT = 8765


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="open-volleyball")
    parser.add_argument("source", help="local video file path or http(s) URL")
    parser.add_argument("--work-dir", type=Path, default=Path("work"), help="where intermediate files go")
    parser.add_argument("--edit-only", action="store_true",
                        help="skip processing and open the span editor on existing results")
    parser.add_argument("--edit", action="store_true", help="after processing, open the span editor")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="port for the span editor")
    parser.add_argument("--track", action="store_true",
                        help="after processing, detect and track people on the play spans")
    return parser


def _merge_padded(spans: list[Span], total_seconds: float) -> list[Span]:
    return merge_overlapping(pad_spans(spans, total_seconds))


def _process(source: str, work_dir: Path) -> Path:
    """Run intake and the cutter, write review files, and return the local video path."""
    video = resolve_source(source, work_dir)
    print(f"intake ok: {video}", file=sys.stdout)
    scores, sample_seconds = motion_scores(video)
    total_seconds = len(scores) * sample_seconds
    spans = _merge_padded(active_spans(scores, sample_seconds), total_seconds)
    review_dir = work_dir / "review"
    review_dir.mkdir(parents=True, exist_ok=True)
    write_spans_csv(spans, review_dir / "spans.csv")
    write_spans_json(spans, total_seconds, review_dir / "spans.json")
    render_kept_video(video, spans, review_dir / "kept_spans.mp4")
    render_scrub_proxy(video, review_dir / "scrub_proxy.mp4")
    print(f"{len(spans)} play spans written to {review_dir}", file=sys.stdout)
    return video


def _editor_files(video: Path, work_dir: Path) -> EditorFiles:
    review_dir = work_dir / "review"
    return EditorFiles(
        video=video,
        proxy=review_dir / "scrub_proxy.mp4",
        spans_json=review_dir / "spans.json",
        edited_json=review_dir / "spans_edited.json",
    )


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.edit_only:
        video = resolve_source(args.source, args.work_dir) if not args.source.startswith("http") else None
        if video is None:
            print("--edit-only needs the local video path, not a URL", file=sys.stderr)
            return 2
        serve(_editor_files(video, args.work_dir), args.port)
        return 0
    video = _process(args.source, args.work_dir)
    if args.track:
        review_dir = args.work_dir / "review"
        spans_payload = json.loads((review_dir / "spans.json").read_text())
        spans = [(span["start"], span["end"]) for span in spans_payload["spans"]]
        count = run_tracking(video, spans, review_dir / "tracks.json")
        print(f"{count} tracks written to {review_dir / 'tracks.json'}", file=sys.stdout)
    if args.edit:
        serve(_editor_files(video, args.work_dir), args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
