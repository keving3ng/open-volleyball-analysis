"""Touches whose guess another look at the video disagrees with, for the person labelling to check.

review/touch_checks.json, written by hand or by another program; never a label, and never changes a guess:
    {"checks": [{"t": 99.81, "note": "Someone else seems to reach the ball"}]}
"""

import json
import math
from pathlib import Path

CHECKS_FILE_NAME = "touch_checks.json"


def _check_from(item: object) -> dict[str, object] | None:
    if not isinstance(item, dict):
        return None
    time, note = item.get("t"), item.get("note")
    if isinstance(time, bool) or not isinstance(time, int | float) or not math.isfinite(time) or not isinstance(note, str):
        return None
    return {"t": float(time), "note": note}


def read_touch_checks(path: Path) -> list[dict[str, object]]:
    """The touches to check; none without a file. A malformed file is a ValueError, not silently empty."""
    if not path.exists():
        return []
    payload = json.loads(path.read_text())
    items = payload.get("checks") if isinstance(payload, dict) else None
    checks = [_check_from(item) for item in items] if isinstance(items, list) else [None]
    if any(check is None for check in checks):
        raise ValueError(f"{path} is not a list of checks")
    return [check for check in checks if check is not None]
