# Tests: small synthetic inputs, never real footage

One test file per module. `browser/` drives the pages against a made-up match.

## Check

Both CI checks must pass before you push:

- Tests: `uv run --extra dev pytest -q tests` (no GPU, weights or footage needed; mock anything that would).
- Lint: `uvx ruff check src tests --ignore RUF100`.

For any change to a page, also run `uv run --extra dev --extra browser pytest -q tests/browser` (needs Chrome and
ffmpeg). They label a made-up match, never the videos in `work/`.

## Writing tests

Tests go through public functions, one per behaviour, table-driven when only inputs differ. A new test must fail
without its change. First look for a test that would already catch the failure, and add a case to it when one is close.
When nothing new could break unnoticed, add no test and name the one that covers it. There is no target count.
