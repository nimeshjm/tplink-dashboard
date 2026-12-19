---
name: verify-all
description: Runs the full local verification matrix for tplink-dashboard matching .github/workflows/ci.yml — deterministic guardrails and hook tests, shellcheck, actionlint, zizmor, Dependabot YAML validation, Python ruff/format/pytest (once pyproject.toml exists), and optional --demo smoke checks.
---

# Verify All

Run the complete local deterministic verification suite matching `.github/workflows/ci.yml`. Execute from the repository root (`/Users/admin/repos/tplink-dashboard`).

## 1. Deterministic guardrails & hook tests

```sh
python3 scripts/check_guardrails.py --mode repo
python3 -m unittest scripts/test_guardrails.py -v
if command -v gitleaks >/dev/null 2>&1; then
  gitleaks dir --redact --no-banner .
fi
```

`gitleaks` is optional locally (`brew install gitleaks`) and runs automatically in CI (`secret-scan`).

Covers secrets/real MACs/PEM keys, Node/Docker bans, Python 3.15 pin, `.env.example` & `config.py` polling floor (`>= 15`), config centralization, `from __future__ import annotations`, secret logging, SQL parameterization & WAL pragmas, `finally: logout()`, read-only Deco ops, retry-lib bans, explicit `httpx` timeouts, scheduler `Lock`, zero-CDN & vendored `echarts.min.js`, XSS sinks / `innerHTML` escapes, semantic HTML, skipped tests, `chmod 600 .env`, Antigravity customization & context-budget checks, and hook behavior.

## 2. Shell, workflow, JSON & Dependabot lint

```sh
shell_files=(.agents/hooks/*.sh .githooks/*)
if compgen -G 'deploy/*.sh' >/dev/null; then
  shell_files+=(deploy/*.sh)
fi
shellcheck -x "${shell_files[@]}"
actionlint
if command -v zizmor >/dev/null 2>&1; then
  zizmor --offline --no-progress .
fi
jq empty .agents/hooks.json
yq -o=json '.' .github/dependabot.yml >/dev/null
```

`zizmor` is optional locally (`brew install zizmor`) and runs automatically in CI (`repo-checks`).

## 3. Python lint, format & tests (skipped cleanly on Day 0)

```sh
if [ -f pyproject.toml ]; then
  uv run ruff check src tests
  uv run ruff format --check src tests
  uv run pytest -v
else
  echo "SKIP: pyproject.toml not present yet (Issue #3 pending)"
fi
```

- Offline/sandboxed fallback when `.venv` is already synced: `.venv/bin/ruff check src tests && .venv/bin/ruff format --check src tests && .venv/bin/pytest -v`.

## 4. Optional `--demo` smoke check (once CLI & API exist)

Boot `uv run deco-dash serve --demo --host 127.0.0.1 --port <free-port>` briefly in the background, verify HTTP `200` on `/`, `/api/overview`, and `/api/health` (confirming `DECO_PASSWORD` is redacted), then cleanly terminate the test process. Never run non-demo `serve`, `discover`, or `speedtest` during automated verification.
