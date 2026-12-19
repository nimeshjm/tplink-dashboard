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

## Deterministic guardrails (never LLM-enforced)

All repo guardrails are enforced deterministically by code, hooks, git hooks, and CI — never relied on via LLM review or memory:
- **Pre-tool guard:** `.agents/hooks/guard-owner-actions.sh` (`.agents/hooks.json`) hard-denies secrets/force-push/`gh secret` and gates live/deploy/mutating/guardrail-file edits with `force_ask`.
- **Post-edit check:** `.agents/hooks/post-edit-check.sh` runs linters plus `scripts/check_guardrails.py --file`.
- **Static checker & tests:** `scripts/check_guardrails.py` and `scripts/test_guardrails.py` (secrets, real MACs, Node/Docker bloat, Python 3.15 pin, polling floor, config centralization, SQL parameterization/WAL, `finally: logout()`, read-only Deco, explicit `httpx` timeout, mutex, zero-CDN/XSS/semantic HTML, skipped tests, `chmod 600 .env`, diff size, branch/`Closes #N`/commit-subject rules, customization budgets).
- **Local git hooks:** Enable once per clone with `git config core.hooksPath .githooks` (runs `pre-commit` and `commit-msg`).
- **CI:** `.github/workflows/ci.yml` runs `repo-checks`, `pr-guardrails`, and `python-checks`.

Before opening a PR:
```sh
python3 scripts/check_guardrails.py --mode repo
python3 -m unittest scripts/test_guardrails.py -v
uv run ruff check src tests && uv run pytest -v  # once pyproject.toml exists
```
When editing `.agents/hooks/*.sh`, `.githooks/*`, `deploy/*.sh`, or `.github/workflows/*.yml`, also run `shellcheck -x` and `actionlint`.

Keep diffs at or under **300 changed lines** and **8 files** (excluding `uv.lock`, `src/deco_dash/web/static/vendor/*`, and deleted files), structured as one vertical slice (code + test + doc). PR bodies must include `Closes #N`.

## Forbidden actions (enforced by hooks)

- **Hard-denied (`deny`):** reading/editing/sourcing/staging `.env` or `.env.*` (other than `.env.example`), `*.pem`/`*.key`/SSH private keys, `printenv`, `$DECO_PASSWORD`/`$SYSAUTH` expansion, `gh secret`, and force pushes (`git push -f/--force/--force-with-lease/--mirror/--delete/+refspec`).
- **Owner-approval required (`force_ask`):** live router commands (`deco-dash discover`, `deco-dash speedtest`, non-demo `deco-dash serve`, HTTP/network probes to `192.168.1.1`), `launchctl`, `install-macos.sh`/`uninstall-macos.sh`, `git commit`, `git push`, `gh pr create`/`gh pr merge`/`gh workflow run`/`gh api`/mutating `gh` commands, and edits to `.agents/hooks*`, `scripts/*guardrails.py`, `.githooks/*`, or `.github/workflows/*`.
