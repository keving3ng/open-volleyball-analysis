"""Per-player numbers from the names alone: time on court and rallies played."""

from statistics import median

from vball_footage.roster import Roster, player_for, stretches_of
from vball_footage.touches import Sightings, Touch, box_near, sightings_of

SAMPLE_SECONDS = 0.25  # the tracker samples people four times a second
LITTLE_SEEN = 0.5  # less than this share of the middle player's time: a substitute, or someone the names miss


def _in_rallies(time: float, spans: list[tuple[float, float]]) -> int | None:
    return next((index for index, (start, end) in enumerate(spans) if start <= time <= end), None)


def _followed(owner: str, sightings: Sightings, touches: list[Touch]) -> dict[str, int]:
    """Of a player's labelled touches, how many they were named and in view at."""
    theirs = [touch.t for touch in touches if touch.player == owner]
    seen = [box_near(sightings.get(owner, []), time) for time in theirs]
    return {"touches": len(theirs), "touches_seen": sum(found is not None and found[1] == 0 for found in seen)}


def _seen_in_rallies(tracks: list[dict], roster: Roster,
                     spans: list[tuple[float, float]]) -> tuple[dict[str, set[float]], dict[str, set[int]]]:
    """Each named player's moments seen during rallies, and which rallies those were."""
    moments: dict[str, set[float]] = {}
    rallies: dict[str, set[int]] = {}
    for track in stretches_of(tracks, roster):
        owner = player_for(track, roster)
        if owner is None:
            continue
        for sample in track["samples"]:
            rally = _in_rallies(sample["t"], spans)
            if rally is None:
                continue
            moments.setdefault(owner, set()).add(round(sample["t"], 2))
            rallies.setdefault(owner, set()).add(rally)
    return moments, rallies


def rallies_seen(tracks: list[dict], roster: Roster, spans: list[tuple[float, float]]) -> dict[str, set[int]]:
    """Which rallies (by place in the clip list) each named player was seen in."""
    return _seen_in_rallies(tracks, roster, spans)[1]


def player_stats(tracks: list[dict], roster: Roster, spans: list[tuple[float, float]],
                 touches: list[Touch] | None = None) -> list[dict[str, object]]:
    """One entry per named player, most time on court first, with how well they were followed: how many of their
    labelled touches they were seen at, and whether they were seen far less than their teammates."""
    moments, rallies = _seen_in_rallies(tracks, roster, spans)
    names = {player.id: player.name for player in roster.players}
    stats = []
    sightings = sightings_of(tracks, roster)
    usual = median(len(seen) for seen in moments.values()) if moments else 0
    for owner, seen in moments.items():
        stats.append({"id": owner, "name": names.get(owner, owner), "seconds": round(len(seen) * SAMPLE_SECONDS),
                      "rallies": len(rallies[owner]), **_followed(owner, sightings, touches or []), "seen_little": len(seen) < usual * LITTLE_SEEN})
    return sorted(stats, key=lambda entry: -int(entry["seconds"]))
