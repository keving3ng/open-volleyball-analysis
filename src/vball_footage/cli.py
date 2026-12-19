"""Command-line entry point. Stages run in order: intake, then cut dead time, then track players."""

import argparse
import sys
from pathlib import Path

from vball_footage.dead_time import Span, active_spans, merge_overlapping, motion_scores, pad_spans
from vball_footage.review import render_kept_video, write_spans_csv
from vball_footage.intake import resolve_source


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vball-footage")
    parser.add_argument("source", help="local video file path or http(s) URL")
    parser.add_argument("--work-dir", type=Path, default=Path("work"), help="where intermediate files go")
    return parser


def _merge_padded(spans: list[Span], total_seconds: float) -> list[Span]:
    return merge_overlapping(pad_spans(spans, total_seconds))


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    video = resolve_source(args.source, args.work_dir)
    print(f"intake ok: {video}", file=sys.stdout)
    scores, sample_seconds = motion_scores(video)
    total_seconds = len(scores) * sample_seconds
    spans = _merge_padded(active_spans(scores, sample_seconds), total_seconds)
    review_dir = args.work_dir / "review"
    review_dir.mkdir(parents=True, exist_ok=True)
    write_spans_csv(spans, review_dir / "spans.csv")
    render_kept_video(video, spans, review_dir / "kept_spans.mp4")
    print(f"{len(spans)} play spans written to {review_dir}", file=sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
