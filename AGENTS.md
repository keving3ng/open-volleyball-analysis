# Agent instructions

Read this whole file before changing anything. A ticket tells you what to build; this file tells you how
work is done here.

## Commits

- Commit as the repository's configured git identity. Do not pass `-c user.name` or `-c user.email`, and do not commit as a different author.
- When an AI assistant helped write a change, add this trailer to the commit message: `Co-Authored-By: Claude <noreply@anthropic.com>`.
- Do not put model names in commit messages.
- Never rewrite or force-push shared history without the maintainer's explicit go-ahead.

## Commands

- Tests: `uv run --extra dev pytest -q tests` (no GPU, weights or footage needed; mock anything that would).
- Browser tests, for any change to a page: `uv run --extra dev --extra browser pytest -q tests/browser` (needs Chrome and
  ffmpeg). They label a made-up match, never the videos in `work/`.
- Lint: `uvx ruff check src tests --ignore RUF100`. CI runs both; both must pass before you push.
- Process a video: `uv run open-volleyball VIDEO_OR_URL --work-dir work/NAME` (add `--track` for players).
- Open the editor and library: `uv run open-volleyball --library work` (serves http://127.0.0.1:8765).
- Score the rally cutter on every labelled video: `uv run open-volleyball-score work/benchmark.json`.

## Repository layout

- `src/vball_footage/` is the package. One concept per module: `ball.py` (ball tracking, rally rule),
  `tracking.py` (player detection and tracks), `dead_time.py` (`Span`, span maths), `review.py` (review
  files), `rally_report.py` (compare clips with ground truth), `benchmark.py` (the scoring command),
  `compare_versions.py` (is a new way of guessing touches better than today's, or luck?),
  `find_body_poses.py` / `body_poses.py` (whose hand was nearest the ball),
  `editor.py` (local HTTP server), `library.py` / `add_video.py` (library page), `export.py` (Export dialog).
- `src/vball_footage/static/editor.html` and `library.html` are single-file pages, no build step.
  `loading.js` is the one look for anything a person waits for: `showWorking` while it goes on, `showFailed` with a way to try again.
- `tests/` has one test file per module. Tests use small synthetic inputs, never real footage.

## Data on disk (`work/`, git-ignored)

Each processed video has a work dir (the `--work-dir` it was processed with) with a `review/` folder inside.
The library finds every `review/` folder under `work/`:

| File | What it holds |
|---|---|
| `scrub_proxy.mp4` | 1080p H.264 copy, with sound, that the pages play and every analysis step reads |
| `source.txt` | path of the original file |
| `trim.json` | the range of the recording that is a match |
| `ball_track.csv` | `time,x,y,detected` per frame, 1080p pixel coordinates, `-1` when not seen |
| `spans.json` | the clips: `{"duration", "spans": [{"start","end"}], "rejected": [...], "reviewed": [...]}` |
| `court.json` / `court_guess.json` | the court a person fitted (see `court.py`), and the first guess |
| `video_id.txt` | the video's lasting id, used in editor links (`/edit?video=<id>`); made on first listing |
| `court_frame.json` | the clearest moment for fitting the court (`court_frame.py`), found again when the trim changes |
| `tracks.json` | player tracks: `{"tracks": [{"id", "group", "samples": [{"t", "box": [x1,y1,x2,y2]}]}]}`; ids change on every tracker run |
| `person_detections.npz` | cached people detections with shirt colours, so linking and grouping can be re-run without the detector (`tracking.load_frames`) |
| `roster.json` | player names by track and shirt group (see `roster.py`); holds real names, never commit or copy out of `work/` |
| `player_boxes.json` | names box by box, rewritten on every roster save; the labels for scoring a tracker (`players_report.py`). Freeze a dated copy before scoring |
| `ground_truth_<labeller>_<date>.json` | a frozen copy of hand-corrected `spans.json`, never edited again |
| `title.txt` | library title, `N · name`; N is the labelling order |

`work/button_use.json` counts how often each button is used, only with `OPEN_VOLLEYBALL_COUNT_BUTTONS` set (`button_use.py`).

`work/benchmark.json` lists the labelled videos the scoring command reads (format in `benchmark.py`).
New label files follow the same rule as ground truth: a dated file beside the clips, frozen once used for scoring.

## How models are improved: one labelled video at a time

Every model (rallies, players, court, touches, outcomes, touch types) improves the same way:

1. A person labels video N in the editor, by correcting the current model's output.
2. Score the current model on video N **before** changing anything. This is the honest number: report it.
3. Tune on videos 1 to N. Keep a change only if no labelled video gets worse, and never if it drops a real rally.
4. Re-run the tuned model on video N+1 only, so it is ready for the next label pass.

Rules that follow from this:

- Never tune on a video that has no labels. Never invent labels, and never treat model output as labels.
- If a ticket needs labels that do not exist yet, build the tool, the label format and the scoring first,
  test them on synthetic data, then stop and say exactly which video needs labelling and how.
- A missed rally is worse than a false clip. Up to 10% extra dead time is fine. Failed serves are rallies.
  Clip ends may be loose.
- Courts are not always regulation size and the camera can be moved or knocked over mid-game: never
  hard-code court dimensions, and never assume a calibration holds for a whole video.

## Licences and safety

- The repo is MIT. Never copy code from GPL, AGPL or unlicensed projects. Ultralytics (AGPL) is not allowed.
  Such projects may be run only from `work/external/` for comparison, never imported by the package.
- New dependencies must have a permissive licence (MIT, BSD, Apache-2.0). Heavy ones (torch, models) go in
  an optional extra in `pyproject.toml`, imported lazily, so tests run without them.
- Load model files with `torch.load(..., weights_only=True)`. Download weights only through a checked
  SHA-256, like `weights.py`.
- Never commit footage, frames, screenshots of real people, or real player names. Player names live only
  in `work/`.

## Editor conventions

- Every new action gets a keyboard shortcut in the `SHORTCUTS` list in `editor.html` (it drives the `?`
  sheet). Global keys taken: K, Space, arrows, comma, full stop, 0, Home, G, Shift+P, Shift+N, U, C, Q, W,
  E, R, A, S, I, O, L, N, X, Z, Enter, Escape, ?. Also taken: P (Players mode, built), V (Court
  overlay, built). Reserved by planned tickets: T (Touch mode), Y (Outcome panel). F is fullscreen and M is mute (V in Label rallies, where M moves a touch). H is Players: next unnamed; J is Court: find lines in this frame. No free letters are left: add new
  actions as mode-scoped keys or ask before taking a shifted key.
- Labelling modes and panels may reuse keys while they are open (the adjust panel reuses Q, W, E, R, S).
  Players mode uses 1-9 and Shift+1-9 (matched by `event.code`). Touch mode uses D, Backspace, comma, full stop, 1-9 and Shift+S/R/E/A/B/D/F; the Outcome panel uses 1, 2,
  K, E, A, O, H; the Split into games mode uses B. Use the keys a ticket names.
- Dialog and panel markup goes before the `<script>` tag; the key handler ignores keys while a dialog is open.
- Routes that change state (POST, PUT) require `Content-Type: application/json` and pass the existing
  Host and Origin checks in `editor.py`. Validate every payload like `_valid_payload` does, with a test.
- After editor changes, open the editor in a browser and use the feature once before calling it done.

## Code

- Type annotations everywhere, no `Any`, no bare or swallowed `except`, small flat functions, named
  constants instead of magic numbers, absolute imports.
- Tests go through public functions, one per behaviour, table-driven when only inputs differ. A new test
  must fail without its change.
  First look for a test that would already catch the failure, and add a case to it when one is close. When
  nothing new could break unnoticed, add no test and name the one that covers it. There is no target count.
- Update the README when a user-visible command, key or file changes.
