"""Score the touch guesses against a video's own hand labels: python -m vball_footage.touch_report work/review

Three questions, scored apart: was the touch found, who touched it when the exact moment is known (the labelled time),
and who touched it with no help (the proposed time, where a touch nobody proposed counts as missed).

Each touch is guessed as the page would have when it was labelled: from the names, and only the rallies before it.
Serves are scored apart, since the server is often outside the picture. Rallies not gone through to the end are left out.
"""

import json
import sys
from dataclasses import dataclass
from pathlib import Path

from vball_footage.ball import read_ball_track
from vball_footage.ball_path import without_misreads
from vball_footage.camera_file import CAMERA_FILE_NAME, read_camera
from vball_footage.court import COURT_FILE_NAME, read_court_maps
from vball_footage.rally_outcomes import OUTCOMES_FILE_NAME, read_outcomes
from vball_footage.review import BALL_TRACK_FILE_NAME
from vball_footage.roster import ROSTER_FILE_NAME, TRACKS_FILE_NAME, read_roster
from vball_footage.touch_guesses import TouchGuesser, touches_state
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
    unaided: Tally  # all the named players' touches, guessed at the proposed time
    theirs_found: int  # the other team's touches with a proposal
    theirs_as_ours: int  # of those, how many had a named player as the first guess
    found: int  # labelled touches with a proposal of their own beside them
    labelled: int
    proposed: int

    def summary(self) -> str:
        return "\n".join([
            f"serves, both teams: {self.serves.summary()}",
            f"serves, named players: {self.our_serves.summary()}",
            f"other touches, named players: {self.rally_touches.summary()}",
            f"named players' touches with no help: {self.unaided.summary()}",
            f"other team's touches: a named player guessed first {self.theirs_as_ours} of {self.theirs_found}",
            f"touches found {self.found} of {self.labelled}, from {self.proposed} proposals",
            f"proposals that were not touches: {self.proposed - self.found}",
        ])


def match_proposals(touch_times: list[float], proposed_times: list[float]) -> dict[int, int]:
    """Which proposal found each touch, closest pairs first, each proposal used once: two touches close together
    (a block, a joust) need two proposals."""
    pairs = sorted((abs(proposed - touch), touch_index, proposed_index)
                   for touch_index, touch in enumerate(touch_times)
                   for proposed_index, proposed in enumerate(proposed_times)
                   if abs(proposed - touch) < SAME_TOUCH_SECONDS)
    matches: dict[int, int] = {}
    used: set[int] = set()
    for _, touch_index, proposed_index in pairs:
        if touch_index not in matches and proposed_index not in used:
            matches[touch_index] = proposed_index
            used.add(proposed_index)
    return matches


def score_touches(state: dict[str, object]) -> TouchReport:
    serves, our_serves, rally_touches, unaided = Tally(), Tally(), Tally(), Tally()
    found = labelled = proposed = theirs_found = theirs_as_ours = 0
    for rally in state["rallies"]:
        if not rally["checked"]:
            continue
        proposals = rally["proposed"]
        matches = match_proposals([touch["t"] for touch in rally["touches"]], [proposal["t"] for proposal in proposals])
        proposed += len(proposals)
        found += len(matches)
        for index, touch in enumerate(rally["touches"]):
            labelled += 1
            player = touch["player"]
            if player is None:
                continue
            if index == 0:
                serves.add(touch["choices"], player)
            guesses = proposals[matches[index]]["choices"] if index in matches else []
            if player != OTHER_TEAM:
                (our_serves if index == 0 else rally_touches).add(touch["choices"], player)
                unaided.add(guesses, player)
            elif index in matches:
                theirs_found += 1
                theirs_as_ours += bool(guesses) and guesses[0] != OTHER_TEAM
    return TouchReport(serves, our_serves, rally_touches, unaided, theirs_found, theirs_as_ours, found, labelled, proposed)


def report_for(review: Path) -> TouchReport:
    saved = json.loads((review / "spans.json").read_text())
    spans = [(float(span["start"]), float(span["end"])) for span in saved["spans"]]
    tracks = json.loads((review / TRACKS_FILE_NAME).read_text())["tracks"]
    roster = read_roster(review / ROSTER_FILE_NAME)
    ball = without_misreads(read_ball_track(review / BALL_TRACK_FILE_NAME))
    guesser = TouchGuesser(spans, ball, tracks, roster, read_court_maps(review / COURT_FILE_NAME),
                           read_camera(review / CAMERA_FILE_NAME))
    return score_touches(touches_state(
        spans, guesser, roster, read_touches(review / TOUCHES_FILE_NAME), read_outcomes(review / OUTCOMES_FILE_NAME)))


if __name__ == "__main__":
    print(report_for(Path(sys.argv[1])).summary())
