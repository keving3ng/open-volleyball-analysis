"""People at the net made from a known camera: who counts as going up to block, and who it was."""

import numpy as np
import pytest

from vball_footage.block_jumps import BlockFinder
from vball_footage.body_poses import BodyPoses
from vball_footage.camera_file import SolvedCamera
from vball_footage.clothing import PARTS, Wardrobe
from vball_footage.court import CourtMap
from vball_footage.match_view import match_view
from vball_footage.rally_outcomes import RallyOutcome
from vball_footage.roster import Player, Roster
from vball_footage.touches import OTHER_TEAM, Touch, TouchLabels

ATTACK = 10.0
RED, BLUE = (40.0, 40.0, 200.0), (200.0, 60.0, 40.0)
CAMERA = SolvedCamera(1600.0, (0.0, 0.0), (np.pi / 2, 0.0, 0.0), (4.5, -2.0, 1.5))
COURT = CourtMap(((0.0, 1080.0), (1920.0, 1080.0), (1200.0, 600.0), (700.0, 600.0)), ((600.0, 400.0), (1300.0, 400.0)), 0.0, None)


def _pixel(across: float, along: float, up: float) -> tuple[float, float]:
    x, y, depth = CAMERA.matrix() @ [across, along, up, 1.0]
    return x / depth, y / depth


def _person(across: float, along: float, jump: float, hands: float) -> tuple[list[float], np.ndarray]:
    """Box and joints of someone 1.8 m tall this far off the floor, with their hands this high."""
    heights = {5: 1.45, 6: 1.45, 7: hands - 0.5, 8: hands - 0.5, 9: hands - 0.2, 10: hands - 0.2, 11: 0.95, 12: 0.95, 13: 0.5, 14: 0.5, 15: 0.1, 16: 0.1}
    joints = np.zeros((17, 3))
    for joint in range(17):
        height = heights.get(joint, 1.7) + (0 if joint in (7, 8, 9, 10) else jump)
        joints[joint] = (*_pixel(across + (0.15 if joint % 2 else -0.15), along, height), 0.9)
    left, bottom = _pixel(across - 0.3, along, jump)
    right, top = _pixel(across + 0.3, along, max(hands, 1.8))
    return [left, top, right, bottom], joints


def _finder(people: list[tuple[float, float, float, float, tuple[float, float, float]]], named: dict[str, int]) -> BlockFinder:
    """Each person is across, along, jump, hands and what they wear; `named` says whose name tracking knows in earlier frames."""
    standing = [index / 10 for index in range(40)]
    times, boxes, joints, colours = [], [], [], []
    sightings: dict[str, list] = {player: [] for player in named}
    for time in [*standing, ATTACK, ATTACK + 0.07, ATTACK + 0.14]:
        for index, (across, along, jump, hands, wears) in enumerate(people):
            is_up = time >= ATTACK
            box, seen = _person(across, along, jump if is_up else 0.0, hands if is_up else 1.0)
            times.append(time)
            boxes.append(box)
            joints.append(seen)
            colours.append(np.tile(wears, (PARTS, 1)))
            for player, whose in named.items():
                if whose == index and not is_up:
                    sightings[player].append((time, box))
    on_floor = [{"id": index, "samples": [{"t": ATTACK - 0.5, "box": _person(across, along, 0.0, 1.0)[0]},
                                          {"t": ATTACK + 0.8, "box": _person(across, along, 0.0, 1.0)[0]}]}
                for index, (across, along, *_) in enumerate(people)]
    poses = BodyPoses(np.array(times), np.array(boxes), np.stack(joints))
    return BlockFinder(poses, on_floor, sightings, Wardrobe(poses, np.array(colours), sightings), [COURT], CAMERA)


@pytest.mark.parametrize(("across", "along", "hands", "went_up"), [
    (4.0, 8.4, 2.6, True),
    (4.0, 8.4, 1.6, False),  # at the net with their hands down
    (4.0, 3.0, 2.6, False),  # hands up at the back of the court
    (10.8, 8.4, 2.6, False),  # the referee, up beside the post
])
def test_only_someone_at_the_net_with_both_hands_above_it_went_up(across: float, along: float, hands: float, went_up: bool) -> None:
    finder = _finder([(across, along, 0.4, hands, RED)], {})
    assert len(finder.blockers(ATTACK, is_near_side=True)) == went_up


def test_whoever_went_up_is_told_by_what_they_wear() -> None:
    people = [(3.0, 8.4, 0.4, 2.6, RED), (6.0, 8.4, 0.4, 2.6, BLUE)]
    finder = _finder(people, {"sam": 0, "kim": 1})
    assert {player for player, _ in finder.blockers(ATTACK, is_near_side=True)} == {"sam", "kim"}
    only_blue = _finder([(3.0, 4.0, 0.0, 1.0, RED), (6.0, 8.4, 0.4, 2.6, BLUE)], {"sam": 0, "kim": 1})
    assert [player for player, _ in only_blue.blockers(ATTACK, is_near_side=True)] == ["kim"]


def test_going_up_counts_without_a_touch_and_only_at_their_attacks() -> None:
    spans = [(0.0, 9.0), (20.0, 30.0)]
    played = [["sam"], ["sam", OTHER_TEAM, OTHER_TEAM, OTHER_TEAM, "kim"]]
    touches = [Touch(start + 1 + place, player) for (start, _), players in zip(spans, played, strict=True) for place, player in enumerate(players)]
    outcomes = [RallyOutcome(0.0, 9.0, "near", "ace"), RallyOutcome(20.0, 30.0, "far", "kill")]
    asked = []

    def blockers(attack: float, is_near_side: bool) -> list[tuple[str | None, float]]:
        asked.append((attack, is_near_side))
        return [("sam", attack + 0.1), (None, attack + 0.1)]

    roster = Roster([Player("sam", "Sam", [], []), Player("kim", "Kim", [], [])], [])
    match = match_view(spans, TouchLabels(touches, spans), outcomes, roster, blockers=blockers)
    assert asked == [(24.0, True)]
    assert match["numbers"]["sam"]["block_jumps"] == 1
    assert [jump["player"] for jump in match["rallies"][1]["block_jumps"]] == ["sam", None]
    assert match["knows_block_jumps"]
