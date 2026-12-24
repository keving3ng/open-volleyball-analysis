"""Who won each rally and how, labelled by a person, with a first guess from who serves next.

review/rally_outcomes.json (git-ignored with the rest of work/):
    {"rallies": [{"start": 64.59, "end": 70.83, "winner": "near", "how": "kill"}]}

`winner` is the side of the net, as the camera sees it, whose team won the point. `how` is one of HOW.
A point stopped and replayed (a ball rolled on court, say) has winner "none" and how "replayed".
A label belongs to the clip whose start is within MATCH_SECONDS of its own, so small edits to a clip's ends
keep it.

The guess: the team that wins a rally serves the next one, and the ball's height at the serve tells from which end that
was (see serving_side.py).
"""

import json
import math
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from vball_footage.ball_path import read_ball_path
from vball_footage.court import read_court_maps
from vball_footage.serving_side import serving_sides
from vball_footage.whole_file import write_whole

OUTCOMES_FILE_NAME = "rally_outcomes.json"
SIDES = ("near", "far")
HOW = ("kill", "ace", "block", "serve_error", "attack_error", "other_error", "unsure")
NO_POINT = "none"  # the winner of a point stopped and replayed
REPLAYED = "replayed"
MATCH_SECONDS = 1.5


@dataclass(frozen=True)
class RallyOutcome:
    start: float
    end: float
    winner: str
    how: str


def _is_result(winner: object, how: object) -> bool:
    """A side and how it won, or no point because it was replayed."""
    if winner == NO_POINT:
        return how == REPLAYED
    return winner in SIDES and how in HOW


def _outcome_from(item: object) -> RallyOutcome | None:
    if not isinstance(item, dict):
        return None
    start, end = item.get("start"), item.get("end")
    times_ok = all(isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v) for v in (start, end))
    if not times_ok or not _is_result(item.get("winner"), item.get("how")):
        return None
    return RallyOutcome(float(start), float(end), str(item["winner"]), str(item["how"]))


def outcomes_from(payload: object) -> list[RallyOutcome] | None:
    """The labels in a rally_outcomes.json payload, or None if anything is malformed."""
    if not isinstance(payload, dict) or not isinstance(payload.get("rallies"), list):
        return None
    outcomes = [_outcome_from(item) for item in payload["rallies"]]
    if any(outcome is None for outcome in outcomes):
        return None
    return [outcome for outcome in outcomes if outcome is not None]


def read_outcomes(path: Path) -> list[RallyOutcome]:
    if not path.exists():
        return []
    outcomes = outcomes_from(json.loads(path.read_text()))
    if outcomes is None:
        raise ValueError(f"{path} is not a valid rally outcomes file")
    return outcomes


def write_outcomes(outcomes: list[RallyOutcome], path: Path) -> None:
    write_whole(path, json.dumps({"rallies": [asdict(outcome) for outcome in outcomes]}, indent=2) + "\n")


def set_ending(path: Path, start: float, how: object) -> bool:
    """Change how the rally starting here ended, keeping its winner. False if there is no such rally or ending."""
    outcomes = read_outcomes(path)
    ours = label_for((start, start), outcomes)
    if ours is None or ours.winner not in SIDES or how not in HOW:
        return False
    write_outcomes([replace(outcome, how=str(how)) if outcome is ours else outcome for outcome in outcomes], path)
    return True


def label_for(span: tuple[float, float], outcomes: list[RallyOutcome]) -> RallyOutcome | None:
    """The label whose clip starts closest to this one, within MATCH_SECONDS."""
    near = [outcome for outcome in outcomes if abs(outcome.start - span[0]) <= MATCH_SECONDS]
    return min(near, key=lambda outcome: abs(outcome.start - span[0])) if near else None


def outcomes_state(spans_json: Path, ball_track: Path | None, court_json: Path) -> dict[str, object]:
    """Every saved clip with its label, if any, and the guess from who serves next, for the outcomes page.
    The labels live beside spans.json."""
    saved = json.loads(spans_json.read_text()) if spans_json.exists() else {}
    spans = [(float(span["start"]), float(span["end"])) for span in saved.get("spans", [])]
    ball = read_ball_path(ball_track) if ball_track is not None and ball_track.exists() else []
    served_from = serving_sides([start for start, _ in spans], ball, read_court_maps(court_json) or [])
    outcomes = read_outcomes(spans_json.parent / OUTCOMES_FILE_NAME)
    rallies = []
    for (start, end), guess in zip(spans, [*served_from[1:], None], strict=False):
        label = label_for((start, end), outcomes)
        rallies.append({"start": start, "end": end, "winner": label.winner if label else None,
                        "how": label.how if label else None, "guess": guess})
    return {"rallies": rallies, "how": list(HOW), "no_point": NO_POINT, "replayed": REPLAYED}
