# Conventions

## Commits and PRs

- Imperative subject under 72 chars, no trailing period, issue reference in parentheses when linked (`Add WAN ping parser (#8)`).
- Short body explaining why; one concern per commit.
- PR body includes `Closes #N`, plan reference, checks run, and risk level.
- Branches: `feat/<N>-<slug>`, `fix/<N>-<slug>`.
- Keep diffs at or under **300 changed lines** and **8 files** (excluding lockfiles and deleted files), structured as a vertical slice (code + test + doc).

## Python 3.15 code

- `from __future__ import annotations` at top of modules; full type hints across public functions and models.
- Package management via `uv` (`pyproject.toml`, `.python-version` pinned to `3.15`, `uv.lock`).
- Formatting & linting via `ruff` (`uv run ruff check src tests`, `uv run ruff format src tests`).
- **Config centralization:** read env/`.env` only in `src/deco_dash/config.py` (`Settings(BaseSettings)`). Never read `os.environ` directly in collectors, client, or web handlers.
- **SQL safety:** parameterized `aiosqlite` queries only (`?` placeholders). Never interpolate values into SQL strings. Always set WAL pragmas (`WAL`, `NORMAL`, `busy_timeout=5000`) on connection open.
- **Deco session safety:** wrap every authenticated session in `try ... finally: await logout()`. Enforce `httpx` explicit timeouts. Serialize polls and back off on HTTP `403` / auth errors.
- **Credential hygiene:** never log, print, return, or serialize `DECO_PASSWORD`, `sysauth` cookies, or `stok` tokens. Redact sensitive settings in `/api/health`.
- **No external runtime dependencies in UI:** do not add Node.js build steps, Dockerfiles, or CDN URLs.
- Keep comments short and explain *why*, not *what*.

## Tests and checks

Standard check command (once `pyproject.toml` exists):
```sh
uv run ruff check src tests && uv run pytest -v
```
Single test file:
```sh
uv run pytest tests/<name>.test.py -v  # or tests/test_<name>.py
```
- Pure logic (`config.py`, `deco/crypto.py`, `deco/models.py`, `wan_probe.py` parser): unit tests with plain synthetic data.
- Router HTTP (`deco/client.py`): mock full `keys -> auth -> login -> read -> logout` lifecycle and HTTP `403` / `500` cases with `respx`. Verify `logout()` executes even when a read raises.
- Storage & API (`db.py`, `web/app.py`): isolated temporary SQLite databases via pytest `tmp_path`.
- Never use real LAN MAC addresses, router passwords, or live network calls in automated tests.
- Never delete, skip, or weaken assertions to make checks pass.

## Safe vs forbidden commands

- **Safe:** `uv sync`, `uv run ruff check`, `uv run ruff format`, `uv run pytest`, `uv run deco-dash serve --demo`, `shellcheck -x`, `actionlint`, `yq`, `jq`, local non-force `git`, read-only `gh`.
- **Forbidden without explicit human approval:** reading/sourcing `.env` (other than `.env.example`), `uv run deco-dash discover`, `uv run deco-dash speedtest`, `uv run deco-dash serve` (without `--demo`), `deploy/install-macos.sh`, `deploy/uninstall-macos.sh`, `launchctl`, `gh secret`, `gh workflow run`, `gh pr merge`, `git push --force`.
