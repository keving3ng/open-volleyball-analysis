"""How often each button and shortcut is used, kept in button_use.json in the library folder. Off unless
OPEN_VOLLEYBALL_COUNT_BUTTONS is set. See static/button_use.js for what is counted."""

import json
import os
import re
import threading
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

from vball_footage.whole_file import write_whole

COUNTING_SETTING = "OPEN_VOLLEYBALL_COUNT_BUTTONS"
USE_FILE_NAME = "button_use.json"
NAME_PATTERN = re.compile(r"[\x20-\x7e⌘⇄←→↑↓]{1,80}")
MOST_ENTRIES = 3000
MOST_AT_ONCE = 1_000_000
TOTALS = ("clicks", "keys", "visits", "seconds")
_lock = threading.Lock()


@dataclass(frozen=True)
class Use:
    step: str
    control: str
    clicks: int
    keys: int
    visits: int  # page loads in which it was on screen
    seconds: int  # on screen with someone there


def is_counting() -> bool:
    return bool(os.environ.get(COUNTING_SETTING))


def _use_from(entry: object) -> Use | None:
    if not isinstance(entry, Mapping):
        return None
    step, control = entry.get("step"), entry.get("control")
    totals = [entry.get(total) for total in TOTALS]
    if not all(isinstance(name, str) and NAME_PATTERN.fullmatch(name) for name in (step, control)):
        return None
    if not all(type(total) is int and 0 <= total <= MOST_AT_ONCE for total in totals):
        return None
    return Use(str(step), str(control), *(int(str(total)) for total in totals))


def uses_from(payload: object) -> list[Use] | None:
    entries = payload.get("counts") if isinstance(payload, Mapping) else None
    if not isinstance(entries, list):
        return None
    uses = [_use_from(entry) for entry in entries]
    return None if None in uses else [use for use in uses if use is not None]


def read_uses(path: Path) -> tuple[str | None, list[Use]]:
    """The day counting started, and the totals since. A missing or damaged file counts as nothing yet."""
    try:
        saved = json.loads(path.read_text())
        uses = uses_from(saved)
        since = saved.get("since")
    except (OSError, ValueError, AttributeError):
        return None, []
    return (since if isinstance(since, str) else None), uses or []


def add_uses(path: Path, new: list[Use]) -> None:
    with _lock:
        since, old = read_uses(path)
        totals = {(use.step, use.control): use for use in old}
        for use in new:
            before = totals.get((use.step, use.control))
            if before is None and len(totals) >= MOST_ENTRIES:
                continue
            totals[use.step, use.control] = use if before is None else Use(
                use.step, use.control, *(getattr(before, total) + getattr(use, total) for total in TOTALS))
        saved = {"since": since or date.today().isoformat(), "counts": [asdict(use) for use in totals.values()]}
        write_whole(path, json.dumps(saved))
