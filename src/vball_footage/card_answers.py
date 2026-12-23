"""Save who a person card is: a name, or one of the set-aside lists, for all of the card's clips at once. Also saves
the names filled in from those answers."""

from dataclasses import dataclass, replace

from vball_footage.roster import Player, Roster

ASIDE_LISTS = ("other_team", "not_player")
MAX_NAME_LENGTH = 60


@dataclass(frozen=True)
class CardAnswer:
    tracks: list[int]
    pictured: list[int]  # the clips whose pictures were on the card, so a person looked at them
    name: str | None
    aside: str | None


def _is_track_list(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(item, int) and not isinstance(item, bool) for item in value)


def answer_from(payload: object) -> CardAnswer | None:
    """An answer with either a name or a set-aside list; None when it isn't one. Neither clears the card."""
    if not isinstance(payload, dict):
        return None
    tracks, pictured = payload.get("tracks"), payload.get("pictured")
    name, aside = payload.get("name"), payload.get("aside")
    if not _is_track_list(tracks) or not tracks or not _is_track_list(pictured):
        return None
    if name is not None and (not isinstance(name, str) or not name.strip() or len(name) > MAX_NAME_LENGTH):
        return None
    if aside is not None and (aside not in ASIDE_LISTS or name is not None):
        return None
    return CardAnswer(tracks, pictured, name.strip() if name else None, aside)


def ids_in_marks(roster: Roster) -> set[str]:
    """Players that "not them" marks and boxes drawn by hand still speak of, though they may have been joined away."""
    return {pair.player for pair in roster.not_them} | {box.player for box in roster.drawn}


def _new_id(players: list[Player], in_use: set[str]) -> str:
    taken = {player.id for player in players} | in_use
    number = len(players) + 1
    while f"p{number}" in taken:
        number += 1
    return f"p{number}"


def _named(players: list[Player], name: str, tracks: list[int], in_use: set[str]) -> list[Player]:
    """`in_use`: ids a new player must not get, as touches or marks of someone since joined away still have them."""
    if not any(player.name.lower() == name.lower() for player in players):
        return [*players, Player(_new_id(players, in_use), name, tracks=tracks)]
    return [replace(player, tracks=[*player.tracks, *tracks]) if player.name.lower() == name.lower() else player
            for player in players]


def fill_in(roster: Roster, names: dict[int, str]) -> Roster:
    """The roster with these clips named by the computer: they count as accepted guesses, not as checked."""
    ruled_out = {(pair.track, pair.player) for pair in roster.not_them}
    ids = {player.name: player.id for player in roster.players}
    given = {track: name for track, name in names.items() if (track, ids[name]) not in ruled_out}
    players = [replace(player, tracks=[*player.tracks, *(track for track, name in given.items() if name == player.name)])
               for player in roster.players]
    # not_named stays: it only says not to take the name of the clip's group, and must still say so after an undo.
    return replace(roster, players=players, accepted=[*roster.accepted, *given])


def filled_from(payload: object) -> dict[str, list[int]] | None:
    """The clips a fill named, by player id; None when it isn't that."""
    filled = payload.get("filled") if isinstance(payload, dict) else None
    if not isinstance(filled, dict) or not all(_is_track_list(tracks) for tracks in filled.values()):
        return None
    return filled


def undo_fill(roster: Roster, filled: dict[str, list[int]]) -> Roster:
    """The roster without the names a fill gave, less those a person has since confirmed or changed."""
    guessed = set(roster.accepted)
    still_here = {player.id for player in roster.players}
    # Of someone joined into another player since, the clips are the other's now.
    moved = {track for player, tracks in filled.items() if player not in still_here for track in tracks}
    taken_off = {player.id: guessed & set(player.tracks) & (moved | set(filled.get(player.id, [])))
                 for player in roster.players}
    every = set().union(*taken_off.values())
    players = [replace(player, tracks=[track for track in player.tracks if track not in taken_off[player.id]])
               for player in roster.players]
    return replace(roster, players=players, accepted=[track for track in roster.accepted if track not in every])


def apply_answer(roster: Roster, answer: CardAnswer, labelled: frozenset[str] = frozenset()) -> Roster:
    """The roster with this card's clips named or set aside, whatever they were before. Clips that were pictured
    count as checked; the rest were only grouped with them, so they count as accepted guesses.
    A name corrected to another goes away once nothing has it, unless touches are labelled with it (`labelled`)."""
    moved = set(answer.tracks)

    def without(tracks: list[int]) -> list[int]:
        return [track for track in tracks if track not in moved]

    players = [replace(player, tracks=without(player.tracks)) for player in roster.players]
    accepted, checked = without(roster.accepted), without(roster.batch_checked)
    aside = {name: without(getattr(roster, name)) for name in ASIDE_LISTS}
    if answer.name is not None:
        had_clips = {player.id for player in roster.players if player.tracks}
        players = _named(players, answer.name, answer.tracks, labelled | ids_in_marks(roster))
        players = [player for player in players if player.tracks or player.id not in had_clips or player.id in labelled]
        looked_at = set(answer.pictured)
        checked += [track for track in answer.tracks if track in looked_at]
        accepted += [track for track in answer.tracks if track not in looked_at]
    if answer.aside is not None:
        aside[answer.aside] += answer.tracks
    return replace(roster, players=players, accepted=accepted, batch_checked=checked, **aside)
