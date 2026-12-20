# Contributing

Thanks for your interest in open-volleyball-analysis. The project is in an early MVP stage, so the interfaces may change quickly.

## Getting set up

```bash
uv sync --extra dev
uv run pytest
```

## Making a change

1. Open an issue first for anything larger than a small fix, so the direction can be agreed.
2. Create a branch from `main`.
3. Keep each change focused on one topic.
4. Add or update tests for behaviour you change.
5. Run `uv run pytest` before you open a pull request.
6. Open a pull request using the template. Describe what changed and why.

## Code style

- Keep functions small and names descriptive.
- Prefer explicit code over clever code.
- Do not add dependencies without saying why in the pull request.

## Footage and privacy

Do not commit video files, personal data or real names of people in footage. Downloaded footage belongs in `work/`, which is git-ignored.

## Licence

By contributing, you agree that your contributions are licensed under the MIT Licence in [LICENSE](LICENSE).

Every commit must carry a Developer Certificate of Origin sign-off, which certifies that you have the right to submit the change under that licence. Add it with `git commit -s`, which appends:

```
Signed-off-by: Your Name <you@example.com>
```

Pull requests with unsigned commits will be asked to sign off before they are merged.

## Conduct

Participation is governed by the [Code of Conduct](CODE_OF_CONDUCT.md).
