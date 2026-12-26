"""Fill in the rest: once each person has been named on one card, name their other cards and clips.

A card nobody answered is first checked for being a repeat: someone already named, seen again on a second card. Any
other unanswered card is a stranger, and stays one, so nobody left unnamed is called a teammate. On two videos checked
by eye, naming one card per person and filling in the rest named 89% to 98% of the players' time on court, depending
on which card was named, and 96% to nearly 100% of it was right.
"""

from collections import defaultdict

from vball_footage.people import Card, Clip, people_cards
from vball_footage.whole_video import (
    SURE_MARGIN,
    UNKNOWN,
    Guess,
    WholeVideo,
    sure_names,
    unknown_as,
)

REPEAT_SHARE = 0.8  # of a card's time that must look like one named person: 45 of 45 such cards were them
SET_ASIDE = f"{UNKNOWN}aside"


def _repeat_of(card: Card, guesses: dict[int, Guess]) -> str | None:
    """Who this unanswered card shows again, when nearly all of it is surely one person already named."""
    seconds: dict[str, int] = defaultdict(int)
    sureness: dict[str, float] = defaultdict(float)
    for clip in card.clips:
        if clip.track in guesses:
            guess = guesses[clip.track]
            seconds[guess.who] += len(clip.times)
            sureness[guess.who] += guess.margin * len(clip.times)
    if not seconds:
        return None
    who = max(seconds, key=seconds.__getitem__)
    total = sum(len(clip.times) for clip in card.clips)
    alike = seconds[who] >= REPEAT_SHARE * total and sureness[who] >= SURE_MARGIN * seconds[who]
    return who if alike and not who.startswith(UNKNOWN) else None


def _apart(first: list[float], second: list[float]) -> bool:
    """Boxes that share no area: two people, where one person boxed twice would overlap."""
    return (first[2] <= second[0] or second[2] <= first[0] or first[3] <= second[1] or second[3] <= first[1])


def _in_two_places(first: Clip, second: Clip) -> bool:
    return any(_apart(first.places[time], second.places[time]) for time in first.places.keys() & second.places.keys())


def _without_doubles(clips: list[Clip], names: dict[int, str], filled: dict[int, str]) -> dict[int, str]:
    """`filled` without the clips that would put one name on two people at the same moment. At least one of the two is
    wrong and nothing says which, so both are left blank; a clip already named keeps its name."""
    by_name: dict[str, list[Clip]] = defaultdict(list)
    for clip in clips:
        name = names.get(clip.track) or filled.get(clip.track)
        if name is not None:
            by_name[name].append(clip)
    return {track: name for track, name in filled.items()
            if not any(_in_two_places(mine, other) for mine in by_name[name] if mine.track == track
                       for other in by_name[name] if other.track != track)}


def names_to_fill(clips: list[Clip], names: dict[int, str], aside: set[int]) -> dict[int, str]:
    """A name for each clip that surely shows someone already named. `names` are the clips named so far; clips in
    `aside` (the other team, people not playing) are never named, and their people never called someone else."""
    known = names | {track: SET_ASIDE for track in aside}
    unanswered = {}
    for number, card in enumerate(people_cards(clips)):
        if not any(clip.track in names for clip in card.clips):
            unanswered[number] = card
            known |= {clip.track: unknown_as(number) for clip in card.clips}
    video = WholeVideo(clips)
    filled: dict[int, str] = {}
    for card in unanswered.values():
        tracks = {clip.track for clip in card.clips}
        if tracks & aside:
            continue
        others = {track: name for track, name in known.items() if track not in tracks}
        again = _repeat_of(card, video.solve(others))
        if again is not None:
            filled |= dict.fromkeys(tracks, again)
    return _without_doubles(clips, names, filled | sure_names(video.solve(known | filled)))
