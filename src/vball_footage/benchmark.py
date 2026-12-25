"""Score the rally rule on every labelled video listed in a manifest, from saved ball tracks.

Two kinds of labels are supported:

- ground_truth: a full set of rallies for the video (the editor's spans.json format, with optional
  "rejected"). Scored with rally_report.compare, including fixes needed per clip.
- spot_checks: short windows a person judged by eye, each with the play inside it. Scored as seconds of
  play kept and seconds of dead time kept.

A video may also name "naming": a copy of its review folder, to replay naming rally by rally (naming_replay.py).

Manifest (paths relative to the manifest file):

    {"videos": [
      {"name": "gym-a", "ball_track": "a/review/ball_track.csv", "window": [64.6, 1077.3],
       "ground_truth": "a/ground_truth.json", "held_out_from": 571},
      {"name": "gym-b", "ball_track": "b/review/ball_track.csv", "window": [0, 480],
       "spot_checks": "answers.json", "video_id": "b"}
    ]}
"""

import argparse
import json
import time
from dataclasses import dataclass, replace
from pathlib import Path

from vball_footage.ball import RallySettings, read_ball_track
from vball_footage.court import read_court_maps
from vball_footage.court_report import compare_courts, foot_points
from vball_footage.dead_time import Span
from vball_footage.leave_one_out import (
    CutterScore,
    candidate_settings,
    held_out_rows,
    parse_grid,
    verdict,
)
from vball_footage.naming_replay import naming_lines
from vball_footage.pipeline import Factor, all_factors, cut_rallies, enabled_factors
from vball_footage.players_report import score_players
from vball_footage.rally_report import RallyReport, compare, read_ground_truth

SPOT_CHECK_SECONDS = 16.0
MOSTLY_KEPT = 0.5


@dataclass(frozen=True)
class SpotCheck:
    start: float
    end: float
    play: list[Span]
    has_untimed_play: bool


@dataclass(frozen=True)
class SpotCheckScore:
    checks: int
    play_seconds: float
    play_kept: float
    dead_kept: float
    missed_checks: int

    def summary(self) -> str:
        return (
            f"spot checks {self.checks}: play kept {self.play_kept:.0f}/{self.play_seconds:.0f}s, "
            f"dead kept {self.dead_kept:.0f}s, checks with play mostly missed {self.missed_checks}"
        )


def predicted_spans(track_path: Path, window: tuple[float, float], settings: RallySettings,
                    factors: list[Factor]) -> list[Span]:
    """Rally spans from a saved ball track, cut exactly as processing cuts them."""
    return cut_rallies(read_ball_track(track_path), window, settings, factors)


def read_spot_checks(path: Path, video_id: str) -> list[SpotCheck]:
    saved = json.loads(path.read_text())
    checks = []
    for item in saved["clips"]:
        if item["video"] != video_id:
            continue
        start = float(item["clip0"])
        end = start + float(item.get("seconds", SPOT_CHECK_SECONDS))
        play = [Span(float(a), float(b) if b is not None else end) for a, b in item["rallies"]]
        checks.append(SpotCheck(start, end, play, bool(item.get("untimed_play", False))))
    return checks


def _kept(spans: list[Span], start: float, end: float) -> float:
    return sum(max(0.0, min(s.end, end) - max(s.start, start)) for s in spans)


def score_spot_checks(predicted: list[Span], checks: list[SpotCheck]) -> SpotCheckScore:
    """Untimed-play checks count toward play kept only; their dead time is unknown, so it is not scored."""
    play_seconds = play_kept = dead_kept = 0.0
    missed = 0
    for check in checks:
        kept_play = sum(_kept(predicted, p.start, p.end) for p in check.play)
        total_play = sum(p.end - p.start for p in check.play)
        play_seconds += total_play
        play_kept += kept_play
        if not check.has_untimed_play:
            dead_kept += _kept(predicted, check.start, check.end) - kept_play
        if total_play and kept_play < MOSTLY_KEPT * total_play:
            missed += 1
    return SpotCheckScore(len(checks), play_seconds, play_kept, dead_kept, missed)


def score_video(entry: dict, base: Path, settings: RallySettings, factors: list[Factor]) -> list[str]:
    window = (float(entry["window"][0]), float(entry["window"][1]))
    predicted = predicted_spans(base / entry["ball_track"], window, settings, factors)
    lines = []
    if "ground_truth" in entry:
        truth = read_ground_truth(base / entry["ground_truth"])
        lines.append("all       " + compare(predicted, truth, window).summary())
        if "held_out_from" in entry:
            held_out = (float(entry["held_out_from"]), window[1])
            lines.append("held out  " + compare(predicted, truth, held_out).summary())
    if "court" in entry:
        lines.append(court_line(entry["court"], base))
    if "players" in entry:
        lines.append(players_line(entry["players"], base))
    if "naming" in entry:
        lines += naming_lines(base / entry["naming"])
    if "spot_checks" in entry:
        checks = read_spot_checks(base / entry["spot_checks"], entry.get("video_id", entry["name"]))
        lines.append(score_spot_checks(predicted, checks).summary())
    return lines


def players_line(players: dict, base: Path) -> str:
    """Player tracks against names a person gave: {"tracks": tracks.json, "labels": player_boxes.json} paths.
    Freeze a copy of player_boxes.json before scoring; the editor rewrites it on every save."""
    tracks = json.loads((base / players["tracks"]).read_text())["tracks"]
    boxes = json.loads((base / players["labels"]).read_text())["boxes"]
    # Only names a person checked one by one are truth; files from before the flag existed count as checked.
    labels = [box for box in boxes if box.get("verified", True)]
    return score_players(tracks, labels).summary()


def court_line(court: dict, base: Path) -> str:
    """Court guess against the court a person fitted: {"guess": ..., "person": ..., "tracks": ...} paths."""
    guess = read_court_maps(base / court["guess"])
    person = read_court_maps(base / court["person"])
    if guess is None or person is None:
        return "court: guess or fitted court missing or invalid"
    feet = foot_points(base / court["tracks"]) if "tracks" in court else []
    return compare_courts(guess[0], person, feet).summary()


def ground_truth_reports(manifest: Path, settings: RallySettings, factors: list[Factor]) -> list[RallyReport]:
    """Whole-window reports for every video with full ground truth (for totals)."""
    entries = json.loads(manifest.read_text())["videos"]
    reports = []
    for entry in entries:
        if "ground_truth" not in entry:
            continue
        window = (float(entry["window"][0]), float(entry["window"][1]))
        predicted = predicted_spans(manifest.parent / entry["ball_track"], window, settings, factors)
        reports.append(compare(predicted, read_ground_truth(manifest.parent / entry["ground_truth"]), window))
    return reports


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="open-volleyball-score", description=__doc__.split("\n\n")[0])
    parser.add_argument("manifest", type=Path, help="JSON file listing labelled videos")
    parser.add_argument("--min-density", type=float, help="override RallySettings.min_density")
    parser.add_argument("--max-y", type=float, help="override RallySettings.max_y")
    parser.add_argument("--leave-one-out", action="store_true",
                        help="tune the --grid settings on all videos but one and score on that one, for each video")
    parser.add_argument("--grid", action="append", default=[], metavar="SETTING=V1,V2",
                        help="rally setting values to try with --leave-one-out, e.g. min_density=0.1,0.15,0.2")
    parser.add_argument("--ablate", action="store_true",
                        help="score every factor with and without it and print a scorecard")
    return parser


def settings_from(args: argparse.Namespace) -> RallySettings:
    overrides = {}
    if args.min_density is not None:
        overrides["min_density"] = args.min_density
    if args.max_y is not None:
        overrides["max_y"] = args.max_y
    return replace(RallySettings(), **overrides)


@dataclass(frozen=True)
class AblationRow:
    factor: str
    default_on: bool
    fixes_default: int
    fixes_flipped: int
    seconds: float

    def summary(self) -> str:
        state = "on" if self.default_on else "off"
        flipped = "off" if self.default_on else "on"
        change = self.fixes_flipped - self.fixes_default
        return (f"{self.factor:<24} default {state:<3} fixes {self.fixes_default} -> {self.fixes_flipped} "
                f"when {flipped} ({change:+d}), scored in {self.seconds:.1f}s")


def ablation_rows(manifest: Path, settings: RallySettings) -> list[AblationRow]:
    """For each registered factor: total fixes needed with the defaults, and with that one factor flipped."""
    defaults = enabled_factors({})
    baseline = _total_fixes(manifest, settings, defaults)
    rows = []
    for factor in all_factors():
        flipped = enabled_factors({factor.name: not factor.default_on})
        started = time.monotonic()
        fixes = _total_fixes(manifest, settings, flipped)
        rows.append(AblationRow(factor.name, factor.default_on, baseline, fixes, time.monotonic() - started))
    return rows


def _total_fixes(manifest: Path, settings: RallySettings, factors: list[Factor]) -> int:
    return sum(report.fixes_needed for report in ground_truth_reports(manifest, settings, factors))


def _print_scores(manifest: Path, settings: RallySettings) -> None:
    factors = enabled_factors({})
    for entry in json.loads(manifest.read_text())["videos"]:
        print(f"== {entry['name']}")
        for line in score_video(entry, manifest.parent, settings, factors):
            print("   " + line)
    reports = ground_truth_reports(manifest, settings, factors)
    if reports:
        fixes = sum(r.fixes_needed for r in reports)
        clips = sum(r.clips for r in reports)
        print(f"== total: {fixes} fixes needed over {clips} clips")


def cutter_scores(manifest: Path, settings: RallySettings, factors: list[Factor]) -> dict[str, CutterScore]:
    """Cutter score per video, for every video with full ground truth."""
    scores = {}
    for entry in json.loads(manifest.read_text())["videos"]:
        if "ground_truth" not in entry:
            continue
        window = (float(entry["window"][0]), float(entry["window"][1]))
        predicted = predicted_spans(manifest.parent / entry["ball_track"], window, settings, factors)
        report = compare(predicted, read_ground_truth(manifest.parent / entry["ground_truth"]), window)
        scores[entry["name"]] = CutterScore(report.rallies - report.found, report.cut_short, report.fixes_needed,
                                            report.extra_seconds, report.kept_seconds)
    return scores


def _print_leave_one_out(manifest: Path, grid_specs: list[str], default: RallySettings) -> None:
    candidates = candidate_settings(parse_grid(grid_specs), default)
    factors = enabled_factors({})
    by_settings = {settings: cutter_scores(manifest, settings, factors) for settings in candidates}
    videos = list(by_settings[default])
    scores = {video: {settings: by_settings[settings][video] for settings in candidates} for video in videos}
    rows = held_out_rows(scores, candidates, default)
    print(f"{len(candidates)} settings tried on {len(videos)} videos with full ground truth")
    for row in rows:
        print(row.summary(default))
    print(verdict(rows))


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = settings_from(args)
    if args.leave_one_out:
        _print_leave_one_out(args.manifest, args.grid, settings)
        return 0
    if not args.ablate:
        _print_scores(args.manifest, settings)
        return 0
    rows = ablation_rows(args.manifest, settings)
    if not rows:
        print("no optional factors registered")
    for row in rows:
        print(row.summary())
    return 0
