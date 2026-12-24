"""Every spot the ball might be in each frame, and the path through them a ball could most likely have flown.

The network often sees both the ball and something like it (a shoe, a light), and the likelier-looking one of a single
frame is not always the ball. A person tells them apart by where the ball was before and went after, so the choice is made
over the whole flight: the path that takes in the most and the clearest spots, without moving faster than a ball does.

On three labelled games this sees the ball in 12% more frames; of 32 of those looked at, about 25 were on the ball. It finds
444 of 514 touches instead of 433, with 88 false ones instead of 60, about half of them after the point is over.
"""

import csv
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

SPOTS_FILE_NAME = "ball_spots.csv"
BLOB_HEAT = 0.08  # a spot spreads out to where the heat falls below this
FAINTEST = 0.3  # peak heat of a spot worth keeping. From 0.25 to 0.33 found touches about equally well
MAX_GAP_SECONDS = 0.4  # a ball unseen for longer may turn up anywhere
MAX_SPEED = 4000.0  # pixels per second. 99.9% of steps in three games were under 3400; a cap below 2500 lost touches
EASY_SPEED = 2000.0  # pixels per second: up to this nothing counts against a path
COSTLY_PIXELS = 300.0  # this far beyond what the easy speed covers undoes one perfectly clear spot


@dataclass(frozen=True)
class Spot:
    time: float
    x: float
    y: float
    heat: float  # the network's certainty, 0 to 1


def spots_in(heatmap: np.ndarray, time: float, scale: tuple[float, float]) -> list[Spot]:
    """Every spot in one frame's heatmap, with places multiplied by `scale` (across, down)."""
    count, labels = cv2.connectedComponents((heatmap > BLOB_HEAT).astype(np.uint8))
    spots: list[Spot] = []
    for label in range(1, count):
        rows, columns = np.nonzero(labels == label)
        heat = heatmap[rows, columns]
        if heat.max() > FAINTEST:
            x, y = np.average(columns, weights=heat), np.average(rows, weights=heat)
            spots.append(Spot(time, float(x * scale[0]), float(y * scale[1]), float(heat.max())))
    return spots


def likeliest_path(spots: Sequence[Spot]) -> list[Spot]:
    """At most one spot per frame. `spots` are in time order."""
    if not spots:
        return []
    times = np.array([spot.time for spot in spots])
    places = np.array([(spot.x, spot.y) for spot in spots])
    worth = np.zeros(len(spots))  # of the best path that ends at each spot
    came_from = np.full(len(spots), -1)
    oldest = 0  # the first spot still within the gap
    best_before, best_before_worth = -1, 0.0  # the best path that ended longer ago than the gap
    for index, spot in enumerate(spots):
        while times[index] - times[oldest] > MAX_GAP_SECONDS:
            if worth[oldest] > best_before_worth:
                best_before, best_before_worth = oldest, worth[oldest]
            oldest += 1
        previous, so_far = best_before, best_before_worth
        if oldest < index:
            carried_on = worth[oldest:index] - _flight_costs(times[oldest:index + 1], places[oldest:index + 1])
            likeliest = int(np.argmax(carried_on))
            if carried_on[likeliest] > so_far:
                previous, so_far = oldest + likeliest, carried_on[likeliest]
        worth[index] = so_far + spot.heat - FAINTEST
        came_from[index] = previous
    return _followed_back(spots, came_from, int(np.argmax(worth)))


def _flight_costs(times: np.ndarray, places: np.ndarray) -> np.ndarray:
    """What it counts against a path to fly from each spot to the last of them; infinite where no ball could."""
    seconds = times[-1] - times[:-1]
    pixels = np.hypot(*(places[:-1] - places[-1]).T)
    can_fly = (seconds > 0) & (pixels <= MAX_SPEED * seconds)
    return np.where(can_fly, np.maximum(0.0, pixels - EASY_SPEED * seconds) / COSTLY_PIXELS, np.inf)


def _followed_back(spots: Sequence[Spot], came_from: np.ndarray, last: int) -> list[Spot]:
    path: list[Spot] = []
    index = last
    while index >= 0:
        path.append(spots[index])
        index = int(came_from[index])
    return path[::-1]


def write_spots(spots: Sequence[Spot], out_path: Path) -> None:
    unfinished = out_path.with_suffix(".part")
    with unfinished.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["time", "x", "y", "heat"])
        writer.writerows([f"{spot.time:.3f}", f"{spot.x:.1f}", f"{spot.y:.1f}", f"{spot.heat:.3f}"] for spot in spots)
    unfinished.replace(out_path)


def read_spots(path: Path) -> list[Spot]:
    with path.open() as handle:
        return [Spot(float(row["time"]), float(row["x"]), float(row["y"]), float(row["heat"])) for row in csv.DictReader(handle)]
