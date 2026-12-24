"""Track the ball again in a video processed before every spot was kept: python -m vball_footage.find_ball_spots work/review

Only ball_spots.csv is written. The clips and everything labelled stay as they are.
"""

import argparse
from pathlib import Path

from vball_footage.ball import read_ball_track, track_ball
from vball_footage.ball_spots import SPOTS_FILE_NAME, write_spots
from vball_footage.review import BALL_TRACK_FILE_NAME, PROXY_FILE_NAME
from vball_footage.tracking import select_device
from vball_footage.weights import DEFAULT_WEIGHTS_PATH


def main() -> None:
    parser = argparse.ArgumentParser(description="Find every spot the ball might be, for a video already tracked.")
    parser.add_argument("review", type=Path)
    parser.add_argument("--ball-weights", type=Path, default=DEFAULT_WEIGHTS_PATH)
    parser.add_argument("--out", type=Path, help=f"where to write (default: {SPOTS_FILE_NAME} in the review folder)")
    options = parser.parse_args()
    tracked = read_ball_track(options.review / BALL_TRACK_FILE_NAME)
    window = (tracked[0].time, tracked[-1].time + tracked[1].time - tracked[0].time)
    track = track_ball(options.review / PROXY_FILE_NAME, window, options.ball_weights, select_device())
    write_spots(track.spots, options.out or options.review / SPOTS_FILE_NAME)


if __name__ == "__main__":
    main()
