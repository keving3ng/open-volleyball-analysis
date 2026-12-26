# The browser side: single-file pages, no build step

Inputs: the page you are changing, the scripts its `<script src>` tags name, and the route in `../editor.py`.

## What is here

| File | What it is |
|---|---|
| `library.html`, `collections.html` | the video list, and named sets of videos |
| `editor.html` | the editor: clips, court, players |
| `people.html`, `lineup.js` | naming people |
| `rallies.html` | Label rallies |
| `check.html` | Check guesses |
| `stats.html`, `players.html` | match stats, and players across the library |
| `guide.js` | the step bar: the order to work through a video |
| `dock.js`, `teams.js`, `positions.js`, `sound.js`, `court_camera.js` | shared pieces |
| `loading.js` | the one look for anything a person waits for: `showWorking` while it goes on, `showFailed` with a way to try again |
| `newer_version.js` | tells a page opened before an update |
| `button_use.js` | counts which buttons get used, only when asked to |

A new script has to be added to the route list in `../editor.py`, or the page gets no file.

## Editor conventions

- No screen explains itself in more than one sentence: make the button, label or picture say it instead, and put the rest in the README.
- Every new action gets a keyboard shortcut in the `SHORTCUTS` list in `editor.html` (it drives the `?`
  sheet). Global keys taken: K, Space, arrows, comma, full stop, 0, Home, G, Shift+P, Shift+N, U, C, Q, W,
  E, R, A, S, I, O, L, N, X, Z, Enter, Escape, ?. Also taken: P (Players mode, built), V (Court
  overlay, built). Reserved by planned tickets: T (Touch mode), Y (Outcome panel). F is fullscreen and M is mute (V in Label rallies, where M moves a touch). H is Players: next unnamed; J is Court: find lines in this frame, and H, while the court is being fitted, hides the people. No free letters are left: add new
  actions as mode-scoped keys or ask before taking a shifted key.
- Labelling modes and panels may reuse keys while they are open (the adjust panel reuses Q, W, E, R, S).
  Players mode uses 1-9 and Shift+1-9 (matched by `event.code`). Touch mode uses D, Backspace, comma, full stop, 1-9 and Shift+S/R/E/A/B/D/F; Label rallies uses H to look at a missed-touch hint, and then Enter to add it and J to take it away; the Outcome panel uses 1, 2,
  K, E, A, O, H; the Split into games mode uses B. Use the keys a ticket names.
- Dialog and panel markup goes before the `<script>` tag; the key handler ignores keys while a dialog is open.
- Routes that change state (POST, PUT) require `Content-Type: application/json` and pass the existing
  Host and Origin checks in `editor.py`. Validate every payload like `_valid_payload` does, with a test.
- After editor changes, open the editor in a browser and use the feature once before calling it done.

## Check

`uv run --extra dev --extra browser pytest -q tests/browser`, then use the feature once in a browser.
