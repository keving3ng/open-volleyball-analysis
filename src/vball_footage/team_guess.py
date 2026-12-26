"""How likely a touch was on the far side of the net, from the ball and who stood by it, given a private model file."""

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from vball_footage.ball import BallSample
from vball_footage.court import CourtMap, map_at, side_of_net, to_court
from vball_footage.touches import ball_at, boxes_near

FILE_NAME = "team_model.json"
FOLDERS_UP = 3
FLIGHT_SECONDS = 0.25
CLEAR_SECONDS = 0.02
FEWEST_SIGHTINGS = 3
FURTHEST = 5.0
NAMES = ("past_net", "above_net", "climb_in", "climb_out", "near_reach", "far_reach")


@dataclass(frozen=True)
class TeamModel:
    weights: tuple[float, ...]
    stays: tuple[float, ...]
    far_share: float
    serve_stays: float
    false_contact: float

    def chance_far(self, found: dict[str, float]) -> float:
        row = [1.0]
        for name in NAMES:
            value = found.get(name)
            row += [0.0 if value is None else max(-FURTHEST, min(FURTHEST, value)), float(value is not None)]
        both = "near_reach" in found and "far_reach" in found
        row.append(max(-FURTHEST, min(FURTHEST, found["near_reach"] - found["far_reach"])) if both else 0.0)
        return 1 / (1 + math.exp(-sum(weight * value for weight, value in zip(self.weights, row, strict=True))))

    def turns(self) -> dict[str, object]:
        return {"stays": list(self.stays), "far_share": self.far_share, "serve_stays": self.serve_stays,
                "false_contact": self.false_contact}


def path_near(review: Path) -> Path:
    places = [review, *list(review.parents)[:FOLDERS_UP]]
    return next((place / FILE_NAME for place in places if (place / FILE_NAME).is_file()), review / FILE_NAME)


def read_team_model(path: Path) -> TeamModel | None:
    if not path.is_file():
        return None
    saved = json.loads(path.read_text())
    return TeamModel(tuple(saved["weights"]), tuple(saved["stays"]), saved["far_share"], saved["serve_stays"], saved["false_contact"])


def _climb(ball: Sequence[BallSample], start: float, end: float, scale: float) -> float | None:
    seen = [sample for sample in ball if sample.detected and start <= sample.time <= end]
    if len(seen) < FEWEST_SIGHTINGS or seen[-1].time <= seen[0].time:
        return None
    return float(-np.polyfit([sample.time for sample in seen], [sample.y for sample in seen], 1)[0] / scale)


def _reach(box: Sequence[float], place: tuple[float, float]) -> float:
    across, down = (box[0] + box[2]) / 2, box[1] + (box[3] - box[1]) / 4
    return math.hypot(across - place[0], down - place[1]) / max(box[3] - box[1], 1.0)


def evidence(ball: list[BallSample], maps: list[CourtMap], everyone: dict[int, list], past_net: float | None,
             time: float) -> dict[str, float]:
    court, place = map_at(maps, time), ball_at(ball, time)
    if court is None or place is None:
        return {}
    (left, left_y), (right, right_y) = sorted(court.net)
    width = right - left
    found = {"above_net": float((np.interp(place[0], [left, right], [left_y, right_y]) - place[1]) / width)}
    if past_net is not None:
        found["past_net"] = float(past_net)
    for name, window in (("climb_in", (time - FLIGHT_SECONDS, time - CLEAR_SECONDS)),
                         ("climb_out", (time + CLEAR_SECONDS, time + FLIGHT_SECONDS))):
        climbed = _climb(ball, *window, width)
        if climbed is not None:
            found[name] = climbed
    reaches: dict[str, float] = {}
    for box in boxes_near(everyone, time):
        side = side_of_net(to_court(court, ((box[0] + box[2]) / 2, box[3])))
        reaches[f"{side}_reach"] = min(_reach(box, place), reaches.get(f"{side}_reach", math.inf))
    return found | reaches
