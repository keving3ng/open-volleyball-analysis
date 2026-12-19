# Agent instructions

## Commits

- Commit as the repository's configured git identity. Do not pass `-c user.name` or `-c user.email`, and do not commit as a different author.
- When an AI assistant helped write a change, add this trailer to the commit message: `Co-Authored-By: Claude <noreply@anthropic.com>`.
- Never rewrite or force-push shared history without the maintainer's explicit go-ahead.

## Repository

- Python package in `src/vball_footage`, tests in `tests/`. Run with `uv run --with pytest --with-editable . pytest -q tests`.
- Source footage and generated files live in `work/`, which is git-ignored. Never commit footage.
