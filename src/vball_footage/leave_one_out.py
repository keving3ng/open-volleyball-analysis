"""Leave-one-video-out scoring: tune rally settings on all labelled videos but one, score on that one.

The score on a video the settings were not tuned on is the honest one. A settings change ships only if no
video's held-out score is worse than with the default settings.
"""

import itertools
from dataclasses import dataclass, fields, replace

from vball_footage.ball import RallySettings

FixesFor = dict[str, dict[RallySettings, int]]


@dataclass(frozen=True)
class HeldOutRow:
    video: str
    chosen: RallySettings
    fixes_tuned: int
    fixes_default: int

    def summary(self, default: RallySettings) -> str:
        return (f"{self.video:<16} held out: tuned on the others {self.fixes_tuned} fixes, "
                f"defaults {self.fixes_default} fixes, chosen {changed_fields(self.chosen, default)}")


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


def best_settings(fixes: FixesFor, videos: list[str], candidates: list[RallySettings]) -> RallySettings:
    """The candidate with the fewest total fixes over the given videos; earlier candidates win ties."""
    return min(candidates, key=lambda settings: sum(fixes[video][settings] for video in videos))


def held_out_rows(fixes: FixesFor, candidates: list[RallySettings], default: RallySettings) -> list[HeldOutRow]:
    """For each video: tune on the others, then score on it. Needs at least two videos."""
    videos = list(fixes)
    if len(videos) < 2:  # noqa: PLR2004 - one to tune on and one to hold out
        raise ValueError("leave-one-out needs at least two videos with full ground truth")
    rows = []
    for video in videos:
        others = [other for other in videos if other != video]
        chosen = best_settings(fixes, others, candidates)
        rows.append(HeldOutRow(video, chosen, fixes[video][chosen], fixes[video][default]))
    return rows


def verdict(rows: list[HeldOutRow]) -> str:
    worse = [row.video for row in rows if row.fixes_tuned > row.fixes_default]
    tuned = sum(row.fixes_tuned for row in rows)
    default = sum(row.fixes_default for row in rows)
    if worse:
        return f"do not ship: worse on {', '.join(worse)} (held-out total {tuned} vs defaults {default})"
    return f"ok to ship: no video worse (held-out total {tuned} vs defaults {default})"
