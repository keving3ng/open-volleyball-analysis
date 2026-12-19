"""Command-line entry point. Stages run in order: intake, then cut dead time, then track players."""

import argparse
import sys
from pathlib import Path

from vball_footage.dead_time import active_spans, motion_scores
from vball_footage.intake import resolve_source


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vball-footage")
    parser.add_argument("source", help="local video file path or http(s) URL")
    parser.add_argument("--work-dir", type=Path, default=Path("work"), help="where intermediate files go")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    video = resolve_source(args.source, args.work_dir)
    print(f"intake ok: {video}", file=sys.stdout)
    scores, sample_seconds = motion_scores(video)
    for span in active_spans(scores, sample_seconds):
        print(f"play {span.start:.1f}s - {span.end:.1f}s", file=sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
