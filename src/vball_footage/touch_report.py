"""Score the touch guesses against a video's own hand labels: python -m vball_footage.touch_report work/review
[--rallies 29-42]

Three questions, scored apart: was the touch found, who touched it when the exact moment is known (the labelled time),
and who touched it with no help (the proposed time, where a touch nobody proposed counts as missed).

Each touch is guessed as the page would have when it was labelled: from the names, only the rallies before it, and whose
turn it was after the touches already named in its own rally.
Serves are scored apart, since the server is often outside the picture. Rallies not gone through to the end are left out.
"""

import argparse
import hashlib
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

from vball_footage.ball_path import read_ball_path
from vball_footage.ball_spots import SPOTS_FILE_NAME
from vball_footage.body_poses import POSES_FILE_NAME, read_body_poses
from vball_footage.camera_file import CAMERA_FILE_NAME, read_camera
from vball_footage.court import COURT_FILE_NAME, read_court_maps
from vball_footage.rally_outcomes import OUTCOMES_FILE_NAME, read_outcomes
from vball_footage.review import BALL_TRACK_FILE_NAME
from vball_footage.roster import ROSTER_FILE_NAME, TRACKS_FILE_NAME, read_roster
from vball_footage.touch_guesses import TouchGuesser, touches_state
from vball_footage.touches import (
    SAME_TOUCH_SECONDS,
    TOUCHES_FILE_NAME,
    read_touches,
)
from vball_footage.turn_rules import shown_guesses
from vball_footage.two_teams import is_theirs, opponents_in

HASH_LENGTH = 12
MICROSECONDS = 1_000_000
SCORED_FILES = (TOUCHES_FILE_NAME, ROSTER_FILE_NAME, OUTCOMES_FILE_NAME, "spans.json", BALL_TRACK_FILE_NAME, SPOTS_FILE_NAME, TRACKS_FILE_NAME,
                COURT_FILE_NAME, CAMERA_FILE_NAME, POSES_FILE_NAME)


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
    their_touches: Tally  # the other team's touches after the serve
    shown: Tally  # everyone's touches, guessed at the proposed time: what a person labelling the video meets
    found: int  # labelled touches with a proposal of their own beside them
    labelled: int
    proposed: int

    def summary(self) -> str:
        return "\n".join([
            f"serves, both teams: {self.serves.summary()}",
            f"serves, named players: {self.our_serves.summary()}",
            f"other touches, named players: {self.rally_touches.summary()}",
            f"named players' touches with no help: {self.unaided.summary()}",
            f"other touches, other team: {self.their_touches.summary()}",
            f"everyone's touches with no help: {self.shown.summary()}",
            f"touches found {self.found} of {self.labelled}, from {self.proposed} proposals",
            f"proposals that were not touches: {self.proposed - self.found}",
        ])


def match_proposals(touch_times: list[float], proposed_times: list[float]) -> dict[int, int]:
    """Which proposal found each touch, one each and both kept in time order: as many touches found as possible, then the
    least time between them in total. Two touches close together (a block, a joust) need two proposals. Of two matchings
    as good, the one that matches the earlier touch, with the earlier proposal, is taken."""
    touch_order = sorted(range(len(touch_times)), key=touch_times.__getitem__)
    proposed_order = sorted(range(len(proposed_times)), key=proposed_times.__getitem__)
    gaps = [[abs(proposed_times[proposed] - touch_times[touch]) for proposed in proposed_order] for touch in touch_order]
    # best[i][j]: (touches found, minus the microseconds between them) from the i-th touch and j-th proposal on.
    # Whole microseconds, so that rounding in the times cannot break a tie.
    best = [[(0, 0)] * (len(proposed_order) + 1) for _ in range(len(touch_order) + 1)]

    def paired(i: int, j: int) -> tuple[int, int] | None:
        if gaps[i][j] >= SAME_TOUCH_SECONDS:
            return None
        found, closeness = best[i + 1][j + 1]
        return found + 1, closeness - round(gaps[i][j] * MICROSECONDS)

    for i in reversed(range(len(touch_order))):
        for j in reversed(range(len(proposed_order))):
            best[i][j] = max(best[i + 1][j], best[i][j + 1], paired(i, j) or (0, 0))
    matches: dict[int, int] = {}
    i = j = 0
    while i < len(touch_order) and j < len(proposed_order):
        if paired(i, j) == best[i][j]:
            matches[touch_order[i]] = proposed_order[j]
            i, j = i + 1, j + 1
        elif best[i][j + 1] == best[i][j]:
            j += 1
        else:
            i += 1
    return matches


def _shown(before: list[str | None], guess: dict[str, object], opponents: frozenset[str]) -> list[str]:
    return shown_guesses(before, guess["choices"], guess.get("their_choices", ()), opponents)


def score_touches(state: dict[str, object]) -> TouchReport:
    opponents = frozenset(state.get("opponents", []))
    serves, our_serves, rally_touches, unaided, their_touches, shown = (Tally() for _ in range(6))
    found = labelled = proposed = 0
    for rally in state["rallies"]:
        if not rally["checked"]:
            continue
        proposals = rally["proposed"]
        matches = match_proposals([touch["t"] for touch in rally["touches"]], [proposal["t"] for proposal in proposals])
        proposed += len(proposals)
        found += len(matches)
        touchers = [touch["player"] for touch in rally["touches"]]
        for index, touch in enumerate(rally["touches"]):
            labelled += 1
            player = touch["player"]
            if player is None:
                continue
            is_ours = not is_theirs(player, opponents)
            at_the_moment = _shown(touchers[:index], touch, opponents)
            with_no_help = _shown(touchers[:index], proposals[matches[index]], opponents) if index in matches else []
            shown.add(with_no_help, player)
            if is_ours:
                unaided.add(with_no_help, player)
            if index == 0:
                serves.add(at_the_moment, player)
            if index == 0 and is_ours:
                our_serves.add(at_the_moment, player)
            if index > 0:
                (rally_touches if is_ours else their_touches).add(at_the_moment, player)
    return TouchReport(serves, our_serves, rally_touches, unaided, their_touches, shown, found, labelled, proposed)


def report_for(review: Path, first: int = 1, last: int | None = None) -> TouchReport:
    """Scores rallies `first` to `last`, counted from 1; the rallies before them are still learned from."""
    saved = json.loads((review / "spans.json").read_text())
    spans = [(float(span["start"]), float(span["end"])) for span in saved["spans"]]
    tracks = json.loads((review / TRACKS_FILE_NAME).read_text())["tracks"]
    roster = read_roster(review / ROSTER_FILE_NAME)
    ball = read_ball_path(review / BALL_TRACK_FILE_NAME)
    guesser = TouchGuesser(spans, ball, tracks, roster, read_court_maps(review / COURT_FILE_NAME),
                           read_camera(review / CAMERA_FILE_NAME), read_body_poses(review / POSES_FILE_NAME), opponents_in(review, roster))
    state = touches_state(
        spans, guesser, roster, read_touches(review / TOUCHES_FILE_NAME), read_outcomes(review / OUTCOMES_FILE_NAME))
    return score_touches({**state, "rallies": state["rallies"][first - 1:last]})


def inputs_of(review: Path) -> list[str]:
    """What a score rests on, so that two scores can be told apart: the code, and each file read."""
    git = ["git", "-C", str(Path(__file__).parent), "describe", "--always", "--dirty"]
    version = subprocess.run(git, capture_output=True, text=True, check=False).stdout.strip() or "unknown"
    files = [review / name for name in SCORED_FILES if (review / name).exists()]
    return [f"code: {version}", *(f"{file.name}: {hashlib.sha256(file.read_bytes()).hexdigest()[:HASH_LENGTH]}" for file in files)]


def _rally_range(text: str) -> tuple[int, int]:
    first, _, last = text.partition("-")
    chosen = (int(first), int(last or first))
    if not 1 <= chosen[0] <= chosen[1]:
        raise argparse.ArgumentTypeError(f"{text} is not a range of rallies such as 29-42")
    return chosen


def main() -> None:
    parser = argparse.ArgumentParser(description="Score the touch guesses against a video's own hand labels.")
    parser.add_argument("review", type=Path)
    parser.add_argument("--rallies", type=_rally_range, default=(1, None), metavar="FIRST-LAST", help="score only these, counted from 1")
    options = parser.parse_args()
    first, last = options.rallies
    print("\n".join([*inputs_of(options.review), f"rallies: {first} to {last or 'the last'}", ""]))
    print(report_for(options.review, first, last).summary())


if __name__ == "__main__":
    main()
