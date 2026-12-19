"""Score a court guess against the court a person fitted in the editor."""

import json
import math
from dataclasses import dataclass
from pathlib import Path

from vball_footage.court import CourtMap, map_at, side_of_net, to_court

FOOT_SAMPLE_LIMIT = 2000


@dataclass(frozen=True)
class CourtScore:
    mean_corner_error_px: float
    feet: int
    same_side: int

    def summary(self) -> str:
        share = self.same_side / self.feet if self.feet else 0.0
        return (f"court guess: corners off by {self.mean_corner_error_px:.0f} px on average, "
                f"feet on the same side of the net {self.same_side}/{self.feet} ({share:.0%})")


def foot_points(tracks_path: Path) -> list[tuple[float, tuple[float, float]]]:
    """(time, bottom-centre of the box) for player boxes in tracks.json, evenly thinned to a fixed limit."""
    tracks = json.loads(tracks_path.read_text())["tracks"]
    points = [(sample["t"], ((sample["box"][0] + sample["box"][2]) / 2, sample["box"][3]))
              for track in tracks for sample in track["samples"]]
    step = max(1, math.ceil(len(points) / FOOT_SAMPLE_LIMIT))
    return points[::step]


def compare_courts(guess: CourtMap, person: list[CourtMap],
                   feet: list[tuple[float, tuple[float, float]]]) -> CourtScore:
    """Corner error against the person's first map, and how often a foot lands on the same side of the net."""
    reference = person[0]
    errors = [math.dist(a, b) for a, b in zip(guess.corners, reference.corners, strict=True)]
    same = counted = 0
    for time, point in feet:
        truth = map_at(person, time)
        if truth is None:
            continue
        counted += 1
        same += side_of_net(to_court(guess, point)) == side_of_net(to_court(truth, point))
    return CourtScore(sum(errors) / len(errors), counted, same)
