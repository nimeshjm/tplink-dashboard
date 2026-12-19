## Summary

<!-- What changed and why, in 2-4 lines. -->

Closes #N

## Plan

<!-- Brief link or summary of the approved plan, or "small direct fix". -->

## Checks run

- [ ] `uv run ruff check src tests`
- [ ] `uv run pytest -v`
- [ ] `shellcheck -x` (if `.agents/hooks/*.sh` or `deploy/*.sh` changed)
- [ ] `actionlint` (if `.github/workflows/*.yml` changed)
- [ ] Fresh-context review completed (for non-trivial slices)

## Risk & safety

<!-- risk:low or risk:high. Note any impact on Deco session/auth/logout, polling interval, SQLite schema, launchd, credentials, or offline UI guarantees. -->
