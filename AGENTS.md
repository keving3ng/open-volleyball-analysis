# Agent instructions

open-volleyball-analysis turns a recording of a volleyball match into labelled rallies, stats and a match view, in a
local web app. A ticket tells you what to build; this file and the ones it points to tell you how work is done here.

## Route by task

Read this file, then only the rows that match your task.

| If you are changing | Read first |
|---|---|
| anything in the Python package | [src/vball_footage/CONTEXT.md](src/vball_footage/CONTEXT.md): where each module is, code rules |
| a page or script in the browser | [src/vball_footage/static/CONTEXT.md](src/vball_footage/static/CONTEXT.md): pages, shortcuts, routes |
| a test, or checking your work | [tests/CONTEXT.md](tests/CONTEXT.md) |
| a file under `work/`, or anything that reads one | [docs/work-data.md](docs/work-data.md), then [docs/changes.md](docs/changes.md) |
| rallies, players, court, touches, outcomes or touch types | [docs/models.md](docs/models.md), before touching a threshold |
| something shared, and you want to know what else moves | [docs/changes.md](docs/changes.md) |
| what a user types, clicks or sees | [README.md](README.md), and update it |

## Commands

- Tests: `uv run --extra dev pytest -q tests`. Browser tests and lint: [tests/CONTEXT.md](tests/CONTEXT.md).
- Process a video: `uv run open-volleyball VIDEO_OR_URL --work-dir work/NAME` (add `--track` for players).
- Open the editor and library: `uv run open-volleyball --library work` (serves http://127.0.0.1:8765).
- Score the rally cutter on every labelled video: `uv run open-volleyball-score work/benchmark.json`.

## Commits

- Commit as the repository's configured git identity. Do not pass `-c user.name` or `-c user.email`, and do not commit as a different author.
- When an AI assistant helped write a change, add this trailer to the commit message: `Co-Authored-By: Claude <noreply@anthropic.com>`.
- Do not put model names in commit messages.
- Never rewrite or force-push shared history without the maintainer's explicit go-ahead.

## Licences and safety

- The repo is MIT. Never copy code from GPL, AGPL or unlicensed projects. Ultralytics (AGPL) is not allowed.
  Such projects may be run only from `work/external/` for comparison, never imported by the package.
- New dependencies must have a permissive licence (MIT, BSD, Apache-2.0). Heavy ones (torch, models) go in
  an optional extra in `pyproject.toml`, imported lazily, so tests run without them.
- Load model files with `torch.load(..., weights_only=True)`. Download weights only through a checked
  SHA-256, like `weights.py`.
- Never commit footage, frames, screenshots of real people, or real player names. Player names live only
  in `work/`.
