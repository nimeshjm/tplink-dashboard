# Handoff: `tplink-dashboard`

Updated 2026-12-20.

## Current state

- **Repository:** `nimeshjm/tplink-dashboard` (public, SHA-256 object format, branch `main`).
- **Python runtime:** `3.15` (pinned in `.python-version`, `cpython-3.15.3` installed locally).
- **Phase:** Day-0 workflow bootstrap complete — `README.md`, `AGENTS.md`, `GEMINI.md`, `CONTRACTS.md`, `.agents/` (context docs, skills, safety hooks), `scripts/` (deterministic guardrail engine + tests), `.githooks/` (`pre-commit`, `commit-msg`, enabled via `core.hooksPath`), `docs/` (`product-spec.md`, `backlog.md`, `device-monitoring-plan.md`), `.github/` (CI with `actions/checkout@v7` for SHA-256 support, `pr-guardrails`, Dependabot, templates) are in place.
- **Application code:** Issue [#3](https://github.com/nimeshjm/tplink-dashboard/issues/3) scaffold complete (`pyproject.toml`, `uv.lock`, `.gitignore`, `.env.example`, `src/deco_dash/config.py`, `tests/test_config.py`, SHA-pinned `.github/workflows/ci.yml`). Issue [#4](https://github.com/nimeshjm/tplink-dashboard/issues/4) (`src/deco_dash/db.py`, `tests/test_db.py`, `CONTRACTS.md`) is implemented and reviewed on branch `feat/4-sqlite-wal-schema-writes` (uncommitted; PR requires `size:override` label). Remaining slices are `#5`–`#14` (Phase 1), `#15`–`#23` (Phase 2, [docs/device-monitoring-plan.md](docs/device-monitoring-plan.md)), `#24`–`#28` (Phase 3, [docs/otel-honeycomb-plan.md](docs/otel-honeycomb-plan.md)), and [#30](https://github.com/nimeshjm/tplink-dashboard/issues/30) (MAC rotation).
- **Open Dependabot PRs:**
  - [#1](https://github.com/nimeshjm/tplink-dashboard/pull/1) (`actions/checkout` 4 -> 7): superseded by direct `v7` fix in `.github/workflows/ci.yml` so `main` CI stays green on SHA-256.
  - [#2](https://github.com/nimeshjm/tplink-dashboard/pull/2) (`astral-sh/setup-uv` 6 -> 7): closed/superseded by SHA-pinned `v7.6.0` in `.github/workflows/ci.yml`.

## Do next

Commit/PR [#4](https://github.com/nimeshjm/tplink-dashboard/issues/4) (`feat/4-sqlite-wal-schema-writes`, label `size:override`), then proceed with **[#9](https://github.com/nimeshjm/tplink-dashboard/issues/9)** (SQLite read queries/downsampling/retention) or parallel **[#5](https://github.com/nimeshjm/tplink-dashboard/issues/5)** (`crypto.py`), **[#6](https://github.com/nimeshjm/tplink-dashboard/issues/6)** (`models.py`), **[#7](https://github.com/nimeshjm/tplink-dashboard/issues/7)** (`wan_probe.py`), **[#8](https://github.com/nimeshjm/tplink-dashboard/issues/8)** (`speedtest.py`). Follow `plan-work` -> `build-orchestrate` -> `verify-all`.

Full dependency order (see [docs/backlog.md](docs/backlog.md)):
1. [#3](https://github.com/nimeshjm/tplink-dashboard/issues/3) Scaffold & `config.py` (`risk:low`)
2. Parallel after `#3`: [#4](https://github.com/nimeshjm/tplink-dashboard/issues/4) SQLite schema/writes (`risk:high`), [#5](https://github.com/nimeshjm/tplink-dashboard/issues/5) Deco crypto (`risk:high`), [#6](https://github.com/nimeshjm/tplink-dashboard/issues/6) Deco models (`risk:low`), [#7](https://github.com/nimeshjm/tplink-dashboard/issues/7) WAN probe (`risk:low`), [#8](https://github.com/nimeshjm/tplink-dashboard/issues/8) Speedtest (`risk:low`)
3. [#9](https://github.com/nimeshjm/tplink-dashboard/issues/9) SQLite queries/retention (`risk:low`, depends on `#4`) and [#10](https://github.com/nimeshjm/tplink-dashboard/issues/10) Deco LuCI client (`risk:high`, depends on `#5, #6`)
4. [#11](https://github.com/nimeshjm/tplink-dashboard/issues/11) Demo simulator & initial CLI (`risk:low`, depends on `#9, #10`)
5. [#12](https://github.com/nimeshjm/tplink-dashboard/issues/12) Scheduler & FastAPI REST API (`risk:high`, depends on `#7, #8, #9, #11`)
6. [#13](https://github.com/nimeshjm/tplink-dashboard/issues/13) Offline dark-mode NOC SPA (`risk:low`, depends on `#12`)
7. [#14](https://github.com/nimeshjm/tplink-dashboard/issues/14) Final CLI, macOS `launchd` kit & `README` (`risk:high`, depends on `#12, #13`)

**Phase 2 (multi-device monitoring, after Phase 1 MVP — see [docs/device-monitoring-plan.md](docs/device-monitoring-plan.md) and [docs/backlog.md](docs/backlog.md)):**
- [#15](https://github.com/nimeshjm/tplink-dashboard/issues/15) Guardrails, `config.py`, and `.env.example` (`risk:high`, depends on `#3`)
- [#16](https://github.com/nimeshjm/tplink-dashboard/issues/16) Generic device protocol & SQLite tables (`risk:high`, depends on `#9, #15`)
- Parallel after `#16`: [#17](https://github.com/nimeshjm/tplink-dashboard/issues/17) Sonos (`risk:low`), [#18](https://github.com/nimeshjm/tplink-dashboard/issues/18) Samsung TV (`risk:low`), [#19](https://github.com/nimeshjm/tplink-dashboard/issues/19) Liebherr (`risk:low`), [#20](https://github.com/nimeshjm/tplink-dashboard/issues/20) Eufy (`risk:high`)
- [#21](https://github.com/nimeshjm/tplink-dashboard/issues/21) Device APIs, ingest & scheduler wiring (`risk:high`, depends on `#12, #16–#20`)
- Parallel after `#21`: [#22](https://github.com/nimeshjm/tplink-dashboard/issues/22) Laptop push agent & Android webhook guide (`risk:low`), [#23](https://github.com/nimeshjm/tplink-dashboard/issues/23) Devices UI in offline SPA (`risk:low`, also depends on `#13`)

**Phase 3 (OpenTelemetry & Honeycomb observability — see [docs/otel-honeycomb-plan.md](docs/otel-honeycomb-plan.md) and [docs/backlog.md](docs/backlog.md)):**
- [#24](https://github.com/nimeshjm/tplink-dashboard/issues/24) Guardrails, `config.py`, and `.env.example` (`risk:high`, depends on `#3`)
- [#25](https://github.com/nimeshjm/tplink-dashboard/issues/25) Core OTel SDK & Honeycomb OTLP/HTTP exporter (`risk:high`, depends on `#24`)
- [#26](https://github.com/nimeshjm/tplink-dashboard/issues/26) Phase 1 traces & redacted `/api/health` status (`risk:high`, depends on `#10, #12, #25`)
- [#27](https://github.com/nimeshjm/tplink-dashboard/issues/27) Phase 1 domain metrics & `deco-dash otel-check` CLI (`risk:low`, depends on `#14, #26`)
- [#28](https://github.com/nimeshjm/tplink-dashboard/issues/28) Phase 2 device/ingest telemetry & Honeycomb guide (`risk:low`, depends on `#21, #27`)

## Verification table

| Check | Status | Notes |
|---|---|---|
| `python3 scripts/check_guardrails.py --mode repo` | pass | `OK: deterministic guardrails passed (repo)` |
| `python3 -m unittest scripts/test_guardrails.py -v` | pass | 23/23 guardrail & hook tests passed |
| `shellcheck -x .agents/hooks/*.sh .githooks/*` | pass | Zero warnings |
| `actionlint` | pass | Zero warnings (includes `pr-guardrails` job) |
| `yq -o=json '.' .github/dependabot.yml` | pass | Valid YAML (`uv` + `github-actions`, weekly) |
| `jq empty .agents/hooks.json` | pass | Valid JSON |
| GitHub Actions `CI` on `main` | pass | Run [50528838194](https://github.com/nimeshjm/tplink-dashboard/actions/runs/50528838194) passed (`repo-checks` 8s, `python-checks` 6s) with `actions/checkout@v7` |
| `uv run ruff check` & `format --check` | pass | Zero lint issues (incl. `S` rules); 5 files formatted |
| `uv run ty check src tests` | pass | All checks passed (Python 3.15) |
| `uv run pytest -v` | pass | 26/26 passed |
| `zizmor --offline --no-progress .` | pass | No findings (5 suppressed) |
| `gitleaks dir --redact --no-banner .` | pass | Zero leaks (465.99 KB scanned) |

## Open owner-only live checks

1. **Live XE75 Pro schema calibration** (after [#11](https://github.com/nimeshjm/tplink-dashboard/issues/11) lands): put `DECO_PASSWORD` in gitignored `.env` (`chmod 600`), run `uv run deco-dash discover` against `https://192.168.1.1`, confirm all 3 nodes (Office, Bedroom, Kitchen), client list, WAN IPv4, CPU/RAM parse cleanly, and confirm the Deco mobile app is not locked out after logout.
2. **Mac M4 Pro LaunchAgent install** (after [#14](https://github.com/nimeshjm/tplink-dashboard/issues/14) lands): configure `.env`, run `./deploy/install-macos.sh`, optionally install `brew install teamookla/speedtest/speedtest`, and verify `http://<mac-m4-pro>.local:8080` stays healthy across reboots.
3. **Phase 2 device credentials & push agents** (after [#21](https://github.com/nimeshjm/tplink-dashboard/issues/21) and [#22](https://github.com/nimeshjm/tplink-dashboard/issues/22) land): configure `SONOS_HOSTS`, `SAMSUNG_TV_HOST`, optional `SMARTTHINGS_PAT`/`SMARTTHINGS_TV_DEVICE_ID`, `LIEBHERR_API_KEY`, `EUFY_RTSP_HOSTS` (plus optional dedicated secondary `EUFY_EMAIL`/`EUFY_PASSWORD`), and `DEVICE_INGEST_TOKEN` in gitignored `.env` (`chmod 600`), then install `deco-dash agent` on Windows/macOS laptops.
4. **Phase 3 Honeycomb EU OTLP check** (after [#24](https://github.com/nimeshjm/tplink-dashboard/issues/24)–[#27](https://github.com/nimeshjm/tplink-dashboard/issues/27) land): set `OTEL_ENABLED=true` and `HONEYCOMB_API_KEY` (EU Ingest API Key) in gitignored `.env` (`chmod 600`), run `uv run deco-dash otel-check`, confirm the diagnostic span under `deco-dash` and metric under `Metrics` in Honeycomb EU, and verify `/api/health` reports `observability.active: true` with zero secret exposure.
