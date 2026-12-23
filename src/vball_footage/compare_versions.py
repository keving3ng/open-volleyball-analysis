"""Compare two versions of the touch and player guesses fairly, on hand-labelled rallies.

A version is a function from one rally's clues, and its settings if it has any, to the touches it would propose. Its
score is the corrections a person would make on the Label rallies page. Settings are always chosen on the other videos,
so a video is never scored with settings that saw it. The gain comes with the range that chance alone could explain,
from drawing whole rallies again and again: touches in one rally are not independent of each other.

Held-back rallies are left out unless asked for, and every comparison is logged with how often they have been used.
"""

import json
import random
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Generic, TypeVar

from vball_footage.touch_report import match_proposals
from vball_footage.touches import OTHER_TEAM
from vball_footage.turn_rules import Touchers, shown_guesses

ADD_AND_NAME = 2  # corrections for a touch nobody proposed
DRAWS = 4000
LOW_SHARE, HIGH_SHARE = 0.05, 0.95

Clues = TypeVar("Clues")


@dataclass(frozen=True)
class LabelledTouch:
    t: float
    player: str | None  # None when nobody could tell


@dataclass(frozen=True)
class ProposedTouch:
    t: float
    choices: Sequence[str]  # our own players, likeliest first, before the rules of the game have their say
    is_theirs: bool | None = None  # whether the other team touched it, when the version knows better than whose turn it is


@dataclass(frozen=True)
class Rally(Generic[Clues]):
    video: str
    number: int  # counted from 1
    touches: Sequence[LabelledTouch]
    clues: Clues
    is_held_back: bool = False


Version = Callable[[Rally, object], Sequence[ProposedTouch]]


def _first_guess(before: Touchers, proposed: ProposedTouch) -> str | None:
    if proposed.is_theirs:
        return OTHER_TEAM
    guesses = shown_guesses(before, proposed.choices)
    if proposed.is_theirs is False:
        guesses = [guess for guess in guesses if guess != OTHER_TEAM]
    return guesses[0] if guesses else None


def corrections(touches: Sequence[LabelledTouch], proposed: Sequence[ProposedTouch]) -> int:
    """What a person would do beyond pressing Enter: add and name each missed touch, take out each false one, and change
    each wrong name."""
    found = match_proposals([touch.t for touch in touches], [each.t for each in proposed])
    touchers = [touch.player for touch in touches]
    wrong_names = sum(
        _first_guess(touchers[:index], proposed[at]) != touchers[index]
        for index, at in found.items() if touchers[index] is not None
    )
    return ADD_AND_NAME * (len(touches) - len(found)) + len(proposed) - len(found) + wrong_names


@dataclass(frozen=True)
class VideoResult:
    video: str
    rallies: int
    today: int
    tried: int
    settings: str


@dataclass(frozen=True)
class Comparison:
    name: str
    videos: list[VideoResult]
    saved: float  # corrections saved per rally
    low: float
    high: float
    held_back: bool

    @property
    def is_beyond_chance(self) -> bool:
        return self.low > 0

    def summary(self) -> str:
        lines = [f"{each.video}: {each.today} to {each.tried} corrections over {each.rallies} rallies, settings {each.settings}"
                 for each in self.videos]
        verdict = "more than chance" if self.is_beyond_chance else "could be chance"
        return "\n".join([self.name, *lines, f"saved per rally: {self.saved:.2f} ({self.low:.2f} to {self.high:.2f}), {verdict}"])


def _total(rallies: Sequence[Rally], version: Version, settings: object) -> int:
    return sum(corrections(rally.touches, version(rally, settings)) for rally in rallies)


def best_settings(rallies: Sequence[Rally], version: Version, choices: Sequence[object]) -> object:
    """The settings needing the fewest corrections; the earlier of two as good."""
    return min(choices, key=lambda settings: _total(rallies, version, settings))


def _range_of(saved: Sequence[int]) -> tuple[float, float]:
    draw = random.Random(0)
    means = sorted(sum(draw.choices(saved, k=len(saved))) / len(saved) for _ in range(DRAWS))
    return means[int(LOW_SHARE * DRAWS)], means[int(HIGH_SHARE * DRAWS)]


def compare(name: str, rallies: Sequence[Rally], today: Version, tried: Version, choices: Sequence[object] = (None,),
            use_held_back: bool = False) -> Comparison:
    """Each video is scored with settings chosen on the others. With `use_held_back`, only the held-back rallies are
    scored, with settings chosen on all the rest."""
    tuning = [rally for rally in rallies if not rally.is_held_back]
    scored = [rally for rally in rallies if rally.is_held_back == use_held_back]
    if not scored:
        raise ValueError("there are no rallies to score")
    videos, saved = [], []
    for video in dict.fromkeys(rally.video for rally in scored):
        learned_from = tuning if use_held_back else [rally for rally in tuning if rally.video != video]
        if len(choices) > 1 and not learned_from:
            raise ValueError(f"no other rallies to choose the settings for {video} on")
        settings = best_settings(learned_from, tried, choices) if len(choices) > 1 else choices[0]
        mine = [rally for rally in scored if rally.video == video]
        before = [corrections(rally.touches, today(rally, None)) for rally in mine]
        after = [corrections(rally.touches, tried(rally, settings)) for rally in mine]
        saved += [old - new for old, new in zip(before, after, strict=True)]
        videos.append(VideoResult(video, len(mine), sum(before), sum(after), str(settings)))
    low, high = _range_of(saved)
    return Comparison(name, videos, sum(saved) / len(saved), low, high, use_held_back)


def log_comparison(comparison: Comparison, log: Path) -> int:
    """Adds it to the log, one per line, and says how many times held-back rallies have been scored so far."""
    with log.open("a") as out:
        out.write(json.dumps(asdict(comparison)) + "\n")
    return sum(json.loads(line)["held_back"] for line in log.read_text().splitlines())
