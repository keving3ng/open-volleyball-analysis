"""Score the touch guesses against a video's own hand labels: python -m vball_footage.touch_report work/review

Each touch is guessed as the page would have when it was labelled: from the names, and only the rallies before it.
Serves are scored apart, since the server is often outside the picture. Rallies not gone through to the end are left out.
"""

import json
import sys
from dataclasses import dataclass
from pathlib import Path

from vball_footage.ball import read_ball_track
from vball_footage.rally_outcomes import OUTCOMES_FILE_NAME, read_outcomes
from vball_footage.review import BALL_TRACK_FILE_NAME
from vball_footage.roster import ROSTER_FILE_NAME, TRACKS_FILE_NAME, read_roster
from vball_footage.touch_guesses import touches_state
from vball_footage.touches import (
    OTHER_TEAM,
    SAME_TOUCH_SECONDS,
    TOUCHES_FILE_NAME,
    read_touches,
)


@dataclass
class Tally:
    touches: int = 0
    first: int = 0
    offered: int = 0

    def add(self, choices: list[str], player: str) -> None:
        self.touches += 1
        self.first += choices[:1] == [player]
        self.offered += player in choices

    def summary(self) -> str:
        return f"first guess right {self.first} of {self.touches}, among the guesses {self.offered} of {self.touches}"


@dataclass(frozen=True)
class TouchReport:
    serves: Tally  # both teams' serves
    our_serves: Tally
    rally_touches: Tally  # the named players' touches after the serve
    found: int  # labelled touches with a proposal beside them
    labelled: int
    proposed: int

    def summary(self) -> str:
        return "\n".join([
            f"serves, both teams: {self.serves.summary()}",
            f"serves, named players: {self.our_serves.summary()}",
            f"other touches, named players: {self.rally_touches.summary()}",
            f"touches found {self.found} of {self.labelled}, from {self.proposed} proposals",
        ])


def score_touches(state: dict[str, object]) -> TouchReport:
    serves, our_serves, rally_touches = Tally(), Tally(), Tally()
    found = labelled = proposed = 0
    for rally in state["rallies"]:
        if not rally["checked"]:
            continue
        times = [proposal["t"] for proposal in rally["proposed"]]
        proposed += len(times)
        for index, touch in enumerate(rally["touches"]):
            labelled += 1
            found += any(abs(time - touch["t"]) < SAME_TOUCH_SECONDS for time in times)
            player = touch["player"]
            if player is None:
                continue
            if index == 0:
                serves.add(touch["choices"], player)
            if player != OTHER_TEAM:
                (our_serves if index == 0 else rally_touches).add(touch["choices"], player)
    return TouchReport(serves, our_serves, rally_touches, found, labelled, proposed)


def report_for(review: Path) -> TouchReport:
    saved = json.loads((review / "spans.json").read_text())
    spans = [(float(span["start"]), float(span["end"])) for span in saved["spans"]]
    tracks = json.loads((review / TRACKS_FILE_NAME).read_text())["tracks"]
    return score_touches(touches_state(
        spans, read_ball_track(review / BALL_TRACK_FILE_NAME), tracks, read_roster(review / ROSTER_FILE_NAME),
        read_touches(review / TOUCHES_FILE_NAME), read_outcomes(review / OUTCOMES_FILE_NAME)))


if __name__ == "__main__":
    print(report_for(Path(sys.argv[1])).summary())
