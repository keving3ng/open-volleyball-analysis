"""Which rallies make the best highlights: each scored from its length, net crossings and touches, and as many of the
best as fit the time asked for, kept in the order they were played.

The weights are first values that nobody has fitted: a touch counts about as much as four seconds of rally, and a
ball sent over the net as much again.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

from vball_footage.ball import BallSample
from vball_footage.ball_path import read_ball_path
from vball_footage.dead_time import Span
from vball_footage.export import ExportOptions, output_seconds, plan_segments
from vball_footage.roster import ROSTER_FILE_NAME, read_roster
from vball_footage.touches import (
    OTHER_TEAM,
    TOUCHES_FILE_NAME,
    Touch,
    propose_touches,
    read_touches,
)
from vball_footage.turn_rules import TOUCHES_A_TURN
from vball_footage.two_teams import opponents_in

SECOND_WEIGHT = 1.0
CROSSING_WEIGHT = 4.0
TOUCH_WEIGHT = 4.0
SECONDS_A_MINUTE = 60


@dataclass(frozen=True)
class RallyMeasures:
    seconds: float
    crossings: int
    touches: int


def score(rally: RallyMeasures) -> float:
    return SECOND_WEIGHT * rally.seconds + CROSSING_WEIGHT * rally.crossings + TOUCH_WEIGHT * rally.touches


def measure(clip: Span, labelled: Sequence[Touch], ball: list[BallSample], opponents: Collection[str]) -> RallyMeasures:
    """A rally's labelled touches when it has them, else the bends in the ball's path. Crossings are the times the side
    touching changed; where the touchers aren't all known, one for every full turn of touches."""
    touches = sorted((touch for touch in labelled if clip.start <= touch.t <= clip.end), key=lambda touch: touch.t)
    count = len(touches) if touches else len(propose_touches(ball, clip.start, clip.end))
    theirs = [touch.player == OTHER_TEAM or touch.player in opponents for touch in touches if touch.player]
    is_every_toucher_known = bool(touches) and len(theirs) == len(touches)
    crossings = sum(before != after for before, after in pairwise(theirs)) if is_every_toucher_known \
        else count // TOUCHES_A_TURN
    return RallyMeasures(clip.end - clip.start, crossings, count)


def best_that_fit(scored: Sequence[tuple[float, Span]], trim: tuple[float, float], options: ExportOptions) -> list[Span]:
    """The highest scoring clips whose export, padding and all, is no longer than asked, in the order they were played.
    A clip too long for the room left is passed over for the next best."""
    limit = options.highlight_minutes * SECONDS_A_MINUTE
    chosen: list[Span] = []
    for _, clip in sorted(scored, key=lambda entry: (-entry[0], entry[1].start)):
        longer = sorted([*chosen, clip], key=lambda span: span.start)
        if output_seconds(plan_segments(longer, trim, options)) <= limit:
            chosen = longer
    return chosen


def highlight_clips(review: Path, ball_track: Path | None, clips: list[Span], trim: tuple[float, float],
                    options: ExportOptions) -> list[Span]:
    """This video's clips for a highlights export. Rallies outside the trim aren't in the video, so they don't count."""
    ball = read_ball_path(ball_track) if ball_track and ball_track.exists() else []
    labelled = read_touches(review / TOUCHES_FILE_NAME).touches
    opponents = opponents_in(review, read_roster(review / ROSTER_FILE_NAME))
    inside = [clip for clip in clips if clip.end > trim[0] and clip.start < trim[1]]
    return best_that_fit([(score(measure(clip, labelled, ball, opponents)), clip) for clip in inside], trim, options)
