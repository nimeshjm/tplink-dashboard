# TP-Link Deco XE75 Pro Local Metrics Dashboard

## Overview

Self-contained LAN monitoring app for a **TP-Link Deco XE75 Pro** mesh (Main router + Office, Bedroom, Kitchen nodes; 1 Gbps / 1 Gbps ONT), deployed on a Mac M4 Pro as a macOS `launchd` service.

- **Stack:** Python 3.15 (`uv`), SQLite (WAL mode via `aiosqlite`), FastAPI, offline dark-mode ECharts SPA (zero Node.js, zero Docker, zero external CDNs).
- **Visibility:** `nimeshjm/tplink-dashboard` is a **public** repository. Never commit, log, or paste `.env` values, `DECO_PASSWORD`, `sysauth` cookies, tokens, or real LAN device MACs/serials.

## Working in this repo

Read these before changing anything:
1. `.agents/architecture.md` — module map, data flow, SQLite WAL tables, scheduler rules.
2. `.agents/conventions.md` — Python 3.15 / `uv` / `ruff` / `pytest` rules, commit/PR style, test patterns.
3. `.agents/design.md` — offline dark-mode SPA rules (zero CDN, XSS safety, accessibility).
4. `docs/product-spec.md` — purpose, safety invariants, config tiers.
5. `CONTRACTS.md` — shared shapes across config, DB, Deco client, collectors, API, and CLI.
6. `HANDOFF.md` — current status, verification log, and next slice.

Before opening a PR (once `pyproject.toml` exists), run:
```sh
uv run ruff check src tests && uv run pytest -v
```
When editing `.agents/hooks/*.sh`, `deploy/*.sh`, or `.github/workflows/*.yml`, also run `shellcheck -x` and `actionlint`.

Keep diffs at or under **300 changed lines** and **8 files** (excluding lockfiles and deleted files), structured as one vertical slice (code + test + doc). PR bodies must include `Closes #N`.

## Forbidden for agents

A human may run these deliberately; agents and automation must not:
- Read, print, log, source, or commit `.env`, `.env.*` (other than `.env.example`), `DECO_PASSWORD`, `sysauth` cookies, or `*.pem`/`*.key` files.
- Run live router commands (`deco-dash discover`, `deco-dash speedtest`, or `deco-dash serve` without `--demo`) without explicit human approval (the router allows only one active admin session).
- Run `deploy/install-macos.sh`, `deploy/uninstall-macos.sh`, or `launchctl` commands.
- Lower `DECO_POLL_INTERVAL_SEC` below `15`, remove `finally: logout()` from Deco sessions, or add retry storms on HTTP `403` / auth errors.
- Add external CDN, font, script, or image URLs to `src/deco_dash/web/static/`.
- Force-push (`git push --force`), run `gh secret`, or perform unrequested `gh` write actions.
