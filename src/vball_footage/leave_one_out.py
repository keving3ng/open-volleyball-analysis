"""Leave-one-video-out scoring: tune rally settings on all labelled videos but one, score on that one.

The score on a video the settings were not tuned on is the honest one. A settings change ships only if no
video's held-out score is worse than with the default settings.
"""

import itertools
from dataclasses import dataclass, fields, replace

from vball_footage.ball import RallySettings


@dataclass(frozen=True)
class CutterScore:
    """What a settings change is judged on, most important first."""

    missed: int  # real rallies with no clip, failed serves included
    cut_short: int  # clips that end before play does
    fixes: int  # every edit a person would make
    extra_seconds: float  # kept beyond the hand-edited clips: an upper bound on dead footage, as ends are loose
    kept_seconds: float

    def rank(self) -> tuple[int, int, int, float]:
        return (self.missed, self.cut_short, self.fixes, self.extra_seconds)


ScoresFor = dict[str, dict[RallySettings, CutterScore]]
DEAD_SHARE_TARGET = 0.10


@dataclass(frozen=True)
class HeldOutRow:
    video: str
    chosen: RallySettings
    tuned: CutterScore
    default: CutterScore

    def summary(self, default: RallySettings) -> str:
        return (f"{self.video:<16} held out: tuned missed {self.tuned.missed}, cut short {self.tuned.cut_short}, "
                f"fixes {self.tuned.fixes} (defaults {self.default.missed}, {self.default.cut_short}, "
                f"{self.default.fixes}), extra {_share(self.tuned):.0%} of kept (defaults {_share(self.default):.0%}), "
                f"chosen {changed_fields(self.chosen, default)}")


def _share(score: CutterScore) -> float:
    return score.extra_seconds / score.kept_seconds if score.kept_seconds else 0.0


def parse_grid(specs: list[str]) -> dict[str, list[float]]:
    """Parse --grid values like 'min_density=0.1,0.15,0.2' into {field: [values]}."""
    names = {field.name for field in fields(RallySettings)}
    grid: dict[str, list[float]] = {}
    for spec in specs:
        name, _, values = spec.partition("=")
        if name not in names:
            raise ValueError(f"unknown rally setting {name!r}; choose from {sorted(names)}")
        if not values:
            raise ValueError(f"no values given for {name}")
        grid[name] = [float(value) for value in values.split(",")]
    return grid


def candidate_settings(grid: dict[str, list[float]], default: RallySettings) -> list[RallySettings]:
    """Every combination in the grid, defaults first so ties keep the defaults."""
    names = list(grid)
    combos = [replace(default, **dict(zip(names, values, strict=True))) for values in itertools.product(*grid.values())]
    return [default] + [combo for combo in combos if combo != default]


def changed_fields(settings: RallySettings, default: RallySettings) -> str:
    changes = [f"{field.name}={getattr(settings, field.name)}" for field in fields(RallySettings)
               if getattr(settings, field.name) != getattr(default, field.name)]
    return ", ".join(changes) or "defaults"


def best_settings(scores: ScoresFor, videos: list[str], candidates: list[RallySettings]) -> RallySettings:
    """The candidate with the fewest missed rallies over the given videos, then fewest cut short, then fewest
    fixes, then least extra footage; earlier candidates win ties."""
    def total(settings: RallySettings) -> tuple[int, int, int, float]:
        ranks = [scores[video][settings].rank() for video in videos]
        return (sum(r[0] for r in ranks), sum(r[1] for r in ranks), sum(r[2] for r in ranks), sum(r[3] for r in ranks))

    return min(candidates, key=total)


def held_out_rows(scores: ScoresFor, candidates: list[RallySettings], default: RallySettings) -> list[HeldOutRow]:
    """For each video: tune on the others, then score on it. Needs at least two videos."""
    videos = list(scores)
    if len(videos) < 2:  # noqa: PLR2004 - one to tune on and one to hold out
        raise ValueError("leave-one-out needs at least two videos with full ground truth")
    rows = []
    for video in videos:
        others = [other for other in videos if other != video]
        chosen = best_settings(scores, others, candidates)
        rows.append(HeldOutRow(video, chosen, scores[video][chosen], scores[video][default]))
    return rows


def verdict(rows: list[HeldOutRow]) -> str:
    """Ship only if, on every held-out video, nothing gets worse, in this order: missed rallies, play cut
    short, fixes. Fewer fixes never make up for a newly missed rally. Extra footage is reported against the
    under-10% target but does not block."""
    checks = [("misses a rally it used to find", lambda row: row.tuned.missed > row.default.missed),
              ("cuts play short more", lambda row: row.tuned.cut_short > row.default.cut_short),
              ("needs more fixes", lambda row: row.tuned.fixes > row.default.fixes)]
    for reason, worse in checks:
        videos = [row.video for row in rows if worse(row)]
        if videos:
            return f"do not ship: {reason} on {', '.join(videos)}"
    kept = sum(row.tuned.kept_seconds for row in rows)
    extra = sum(row.tuned.extra_seconds for row in rows)
    share = extra / kept if kept else 0.0
    target = "within" if share < DEAD_SHARE_TARGET else "above"
    return f"ok to ship: no video worse; extra footage {share:.0%} of kept, {target} the {DEAD_SHARE_TARGET:.0%} target"
