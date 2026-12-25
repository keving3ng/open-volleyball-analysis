"""Which side of the net the ball's flight puts a touch on, as a second opinion on whose turn it is.

Only a touch well past or short of the net gets an answer. How far "well" is has to be fitted to labelled videos, and
that number isn't part of this project. Set OPEN_VOLLEYBALL_NET_SIDE to a JSON file holding {"margin_metres": ...};
without it nothing is said about any touch.
"""

import json
import os
from pathlib import Path

NET_SIDE_SETTING = "OPEN_VOLLEYBALL_NET_SIDE"
OURS, THEIRS = "ours", "theirs"


def read_margin() -> float | None:
    path = os.environ.get(NET_SIDE_SETTING)
    if not path:
        return None
    try:
        return float(json.loads(Path(path).read_text())["margin_metres"])
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"{path} doesn't hold the distance for telling which side a touch was on: {error}") from error


def side_by_ball(past_net: float | None, our_side: str | None, margin: float | None) -> str | None:
    """`past_net` is metres beyond the net from the near end; `our_side` is "near" or "far". None when too close to call."""
    if past_net is None or our_side is None or margin is None or abs(past_net) < margin:
        return None
    return THEIRS if (past_net > 0) == (our_side == "near") else OURS
