# Conventions

Every machine-checkable convention below is enforced deterministically by `scripts/check_guardrails.py`, `.agents/hooks/post-edit-check.sh`, `.githooks/`, and `.github/workflows/ci.yml` — never by LLM review alone.

## Commits and PRs

- Imperative subject under 72 chars, no trailing period, issue reference in parentheses when linked (`Add WAN ping parser (#8)`). Enforced by `.githooks/commit-msg` and CI `pr-guardrails`.
- Short body explaining why; one concern per commit.
- PR body includes `Closes #N`, plan reference, checks run, and risk level. `Closes #N` enforced by CI `pr-guardrails`.
- Branches: `feat/<N>-<slug>`, `fix/<N>-<slug>`, `chore/<N>-<slug>`, `docs/<N>-<slug>`. Enforced by CI `pr-guardrails`.
- Keep diffs at or under **300 changed lines** and **8 files** (excluding `uv.lock`, `src/deco_dash/web/static/vendor/*`, and deleted files), structured as a vertical slice (code + test + doc). Enforced by CI `pr-guardrails` (label `size:override` bypasses intentionally).

## Python 3.15 code

- `from __future__ import annotations` at top of modules; full type hints across public functions and models.
- Package management via `uv` (`pyproject.toml`, `.python-version` pinned to `3.15`, `uv.lock`).
- Formatting & linting via `ruff` (`uv run ruff check src tests`, `uv run ruff format --check src tests`).
- **Config centralization:** read env/`.env` only in `src/deco_dash/config.py` (`Settings(BaseSettings)`). Never read `os.environ`/`os.getenv` or `dotenv` directly elsewhere.
- **SQL safety:** parameterized `aiosqlite` queries only (`?` placeholders). Never interpolate values into SQL strings. Always set WAL pragmas (`WAL`, `NORMAL`, `busy_timeout=5000`) on connection open.
- **Deco session safety:** wrap every authenticated session in `try ... finally: await logout()`. Enforce `httpx` explicit `timeout=`. Serialize polls with a lock and back off on HTTP `403` / auth errors (no retry libraries).
- **Credential hygiene:** never log, print, return, or serialize `DECO_PASSWORD`, `sysauth` cookies, or `stok` tokens. Redact sensitive settings in `/api/health`.
- **No external runtime dependencies in UI:** do not add Node.js build steps (`package.json`), Dockerfiles, or CDN URLs.
- Keep comments short and explain *why*, not *what*.

## Tests and checks

Standard check command:
```sh
python3 scripts/check_guardrails.py --mode repo && python3 -m unittest scripts/test_guardrails.py -v
uv run ruff check src tests && uv run ruff format --check src tests && uv run pytest -v  # once pyproject.toml exists
```
- Pure logic (`config.py`, `deco/crypto.py`, `deco/models.py`, `wan_probe.py` parser): unit tests with plain synthetic data.
- Router HTTP (`deco/client.py`): mock full `keys -> auth -> login -> read -> logout` lifecycle and HTTP `403` / `500` cases with `respx`. Verify `logout()` executes even when a read raises.
- Storage & API (`db.py`, `web/app.py`): isolated temporary SQLite databases via pytest `tmp_path`.
- Never use real LAN MAC addresses (locally administered `02:..` or RFC 7042 `00:00:5E:00:53:..` only), router passwords, or live network calls in automated tests.
- Never delete, skip (`@pytest.mark.skip`/`xfail`), or weaken assertions to make checks pass.

## Safe vs forbidden commands (enforced by `.agents/hooks/guard-owner-actions.sh`)

- **Auto-allowed:** `uv sync`, `uv run ruff`, `uv run pytest`, `uv run deco-dash serve --demo`, `deco-dash --help`, `python3 scripts/check_guardrails.py`, `python3 -m unittest scripts/test_guardrails.py`, `shellcheck -x`, `actionlint`, `yq`, `jq`, local non-commit/non-push `git` (`status`, `diff`, `log`, `show`, `add`, etc.), read-only `gh` (`issue list/view`, `pr list/view/checks/diff/status`, `run list/view/watch`, `label list`, `repo view`).
- **Owner-approval required (`force_ask`):** `deco-dash discover`, `deco-dash speedtest`, non-demo `deco-dash serve`, HTTP/network probes to `192.168.1.1`, `install-macos.sh`, `uninstall-macos.sh`, `launchctl`, `git commit`, `git push`, `gh pr create`, `gh pr merge`, `gh workflow run`, `gh api`, mutating `gh` commands, and edits to hook/guardrail/CI files.
- **Hard-denied (`deny`):** reading/editing/sourcing/staging `.env` (other than `.env.example`), `*.pem`/`*.key`/SSH private keys, `printenv`, `$DECO_PASSWORD`/`$SYSAUTH`, `gh secret`, `git push --force`.
