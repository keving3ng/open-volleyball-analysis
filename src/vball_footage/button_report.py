"""The page at /buttons: every counted control by step, least used first."""

import re
from html import escape
from html.parser import HTMLParser
from pathlib import Path

from vball_footage.button_use import Use

VOID_TAGS = frozenset({"area", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"})
RECOVERY_PATTERN = re.compile(r"undo|cancel|restart|start over|clear|remove|delete|⌘Z", re.IGNORECASE)
HARDLY_SHOWN_VISITS = 3
STYLE = """
  body { font: 14px/1.45 system-ui, sans-serif; margin: 0; background: #15171a; color: #e8e8e8; }
  header { position: sticky; top: 0; z-index: 2; display: flex; align-items: baseline; gap: 16px; padding: 12px 24px; background: #15171a; border-bottom: 1px solid #23262a; }
  h1 { font-size: 18px; font-weight: 600; margin: 0; }
  a { color: #8ab4f8; }
  main { max-width: 920px; margin: 0 auto; padding: 20px 24px 48px; }
  .muted, .id { color: #9aa0a6; font-size: 13px; }
  .intro { margin: 0; }
  h2 { margin: 32px 0 8px; font-size: 15px; font-weight: 600; }
  h2::first-letter { text-transform: uppercase; }
  table { border-collapse: collapse; width: 100%; table-layout: fixed; font-variant-numeric: tabular-nums; }
  th, td { padding: 8px; border-bottom: 1px solid #23262a; text-align: right; vertical-align: top; }
  th { width: 60px; color: #9aa0a6; font-size: 12px; font-weight: 500; vertical-align: bottom; }
  th:first-child { width: auto; }
  th:first-child, td:first-child { text-align: left; overflow-wrap: anywhere; }
  td { color: #9aa0a6; }
  td:first-child, td.uses { color: #e8e8e8; }
  td.uses { font-weight: 600; }
  tbody tr:hover { background: #1d2024; }
  .id { margin-left: 6px; font-size: 12px; }
  .unused td:first-child { box-shadow: inset 3px 0 #ffd166; }
  .unused td.uses, .key { color: #ffd166; }
  .noted td:first-child, .noted td.uses { color: #9aa0a6; font-weight: 400; }
  .note { display: inline-block; margin-left: 8px; padding: 1px 7px; border: 1px solid #3a3d42; border-radius: 4px; color: #c4c7cc; font-size: 12px; }
  .never { display: flex; flex-wrap: wrap; gap: 6px; margin: 10px 0 0; padding: 0; list-style: none; }
  .never li { padding: 3px 9px; border: 1px solid #23262a; border-radius: 6px; color: #c4c7cc; font-size: 13px; overflow-wrap: anywhere; }
  @media (max-width: 600px) { main { padding: 16px 12px 40px; } header { padding: 12px; } th { width: 40px; } th, td { padding: 8px 4px; } }
"""


class _Buttons(HTMLParser):
    """Collects the wording of buttons with an id, leaving out any the pages never show."""

    def __init__(self) -> None:
        super().__init__()
        self.words: dict[str, list[str]] = {}
        self._open: list[tuple[str, bool]] = []
        self._button: str | None = None
        self._in_key = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        given = dict(attrs)
        is_retired = "retired" in (given.get("class") or "").split() or any(retired for _, retired in self._open)
        if tag not in VOID_TAGS:
            self._open.append((tag, is_retired))
        self._in_key = self._in_key or tag == "kbd"
        button_id = given.get("id")
        if tag == "button" and button_id and not is_retired:
            self._button = f"#{button_id}"
            self.words[self._button] = []

    def handle_endtag(self, tag: str) -> None:
        while self._open and self._open.pop()[0] != tag:
            pass
        self._in_key = self._in_key and tag != "kbd"
        self._button = None if tag == "button" else self._button

    def handle_data(self, data: str) -> None:
        if self._button is not None and not self._in_key:
            self.words[self._button].append(data)


def button_labels(static_dir: Path) -> dict[str, str]:
    """The wording each button with an id has in the pages as written, by '#id'."""
    labels = {}
    for page in sorted(static_dir.glob("*.html")):
        buttons = _Buttons()
        buttons.feed(page.read_text())
        labels.update({control: " ".join(" ".join(words).split()) for control, words in buttons.words.items()})
    return labels


def least_used_first(uses: list[Use]) -> list[Use]:
    """Fewest uses first; among equals, the one that was on screen longest, which says the most."""
    return sorted(uses, key=lambda use: (use.clicks + use.keys, -use.seconds, use.control))


def _title(words: str, control: str) -> str:
    return f'{escape(words)} <span class="id">{escape(control)}</span>' if words else escape(control)


def _row(use: Use, labels: dict[str, str]) -> str:
    words = labels.get(use.control, "")
    name = f"{words} ({use.control})" if words else use.control
    notes = []
    if not use.clicks + use.keys and use.visits < HARDLY_SHOWN_VISITS:
        notes.append("hardly shown, too soon to say")
    if RECOVERY_PATTERN.search(name):
        notes.append("for mistakes: rare is normal")
    total = use.clicks + use.keys
    state = "" if total else "noted" if notes else "unused"
    chips = "".join(f'<span class="note">{escape(note)}</span>' for note in notes)
    cells = "".join(f"<td>{value}</td>" for value in (use.clicks, use.keys, use.visits, round(use.seconds / 60)))
    return f'<tr class="{state}"><td>{_title(words, use.control)}{chips}</td><td class="uses">{total}</td>{cells}</tr>'


def report_page(since: str | None, uses: list[Use], labels: dict[str, str]) -> str:
    sections = []
    for step in sorted({use.step for use in uses}):
        rows = "".join(_row(use, labels) for use in least_used_first([use for use in uses if use.step == step]))
        sections.append(f'<h2>{escape(step)}</h2><table><thead><tr><th scope="col">Button</th><th scope="col">Uses</th>'
                        '<th scope="col">Clicks</th><th scope="col">Keys</th><th scope="col">Visits shown</th>'
                        f'<th scope="col">Minutes shown</th></tr></thead><tbody>{rows}</tbody></table>')
    seen = {use.control for use in uses}
    never = sorted((words, control) for control, words in labels.items() if control not in seen)
    if never:
        items = "".join(f"<li>{_title(words, control)}</li>" for words, control in never)
        sections.append('<h2>Never on screen yet</h2><p class="intro muted">Nothing to judge until these have been shown.</p>'
                        f'<ul class="never">{items}</ul>')
    heading = f"Counting since {escape(since)}." if since else "Nothing counted yet."
    guide = ('<p class="intro muted">Least used first. <span class="key">Yellow</span> buttons were shown but never used: '
             'look at these first. Low use in a row with a note is not a sign that the button can go.</p>') if uses else ""
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f'<title>Button use</title><style>{STYLE}</style></head><body><header><h1>Button use</h1>'
            f'<span class="muted">{heading}</span><a href="/">Videos</a></header>'
            f'<main>{guide}{"".join(sections)}</main></body></html>')
