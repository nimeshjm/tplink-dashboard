# Handoff: `tplink-dashboard`

Updated 2026-12-19.

## Current state

- **Repository:** `nimeshjm/tplink-dashboard` (public, SHA-256 object format, branch `main`).
- **Python runtime:** `3.15` (pinned in `.python-version`, `cpython-3.15.3` installed locally).
- **Phase:** Day-0 workflow bootstrap complete — `README.md`, `AGENTS.md`, `GEMINI.md`, `CONTRACTS.md`, `.agents/` (context docs, skills, safety hooks), `scripts/` (deterministic guardrail engine + tests), `.githooks/` (`pre-commit`, `commit-msg`, enabled via `core.hooksPath`), `docs/` (`product-spec.md`, `backlog.md`), `.github/` (CI with `actions/checkout@v7` for SHA-256 support, `pr-guardrails`, Dependabot, templates) are in place.
- **Application code:** Not yet implemented (`pyproject.toml`, `src/`, `tests/`, `deploy/` are tracked as 12 small vertical-slice issues `#3`–`#14`).
- **Open Dependabot PRs:**
  - [#1](https://github.com/nimeshjm/tplink-dashboard/pull/1) (`actions/checkout` 4 -> 7): superseded by direct `v7` fix in `.github/workflows/ci.yml` so `main` CI stays green on SHA-256.
  - [#2](https://github.com/nimeshjm/tplink-dashboard/pull/2) (`astral-sh/setup-uv` 6 -> 7): open for owner review/merge.

## Do next

Start with **[#3](https://github.com/nimeshjm/tplink-dashboard/issues/3)** (`Scaffold Python 3.15 uv project, .env.example, and typed config.py`), following `plan-work` -> `build-orchestrate` (including fresh-context `deco-reviewer` pass) -> `verify-all`.

Full dependency order (see [docs/backlog.md](docs/backlog.md)):
1. [#3](https://github.com/nimeshjm/tplink-dashboard/issues/3) Scaffold & `config.py` (`risk:low`)
2. Parallel after `#3`: [#4](https://github.com/nimeshjm/tplink-dashboard/issues/4) SQLite schema/writes (`risk:high`), [#5](https://github.com/nimeshjm/tplink-dashboard/issues/5) Deco crypto (`risk:high`), [#6](https://github.com/nimeshjm/tplink-dashboard/issues/6) Deco models (`risk:low`), [#7](https://github.com/nimeshjm/tplink-dashboard/issues/7) WAN probe (`risk:low`), [#8](https://github.com/nimeshjm/tplink-dashboard/issues/8) Speedtest (`risk:low`)
3. [#9](https://github.com/nimeshjm/tplink-dashboard/issues/9) SQLite queries/retention (`risk:low`, depends on `#4`) and [#10](https://github.com/nimeshjm/tplink-dashboard/issues/10) Deco LuCI client (`risk:high`, depends on `#5, #6`)
4. [#11](https://github.com/nimeshjm/tplink-dashboard/issues/11) Demo simulator & initial CLI (`risk:low`, depends on `#9, #10`)
5. [#12](https://github.com/nimeshjm/tplink-dashboard/issues/12) Scheduler & FastAPI REST API (`risk:high`, depends on `#7, #8, #9, #11`)
6. [#13](https://github.com/nimeshjm/tplink-dashboard/issues/13) Offline dark-mode NOC SPA (`risk:low`, depends on `#12`)
7. [#14](https://github.com/nimeshjm/tplink-dashboard/issues/14) Final CLI, macOS `launchd` kit & `README` (`risk:high`, depends on `#12, #13`)

## Verification table

| Check | Status | Notes |
|---|---|---|
| `python3 scripts/check_guardrails.py --mode repo` | pass | `OK: deterministic guardrails passed (repo)` |
| `python3 -m unittest scripts/test_guardrails.py -v` | pass | 22/22 guardrail & hook tests passed |
| `shellcheck -x .agents/hooks/*.sh .githooks/*` | pass | Zero warnings |
| `actionlint` | pass | Zero warnings (includes `pr-guardrails` job) |
| `yq -o=json '.' .github/dependabot.yml` | pass | Valid YAML (`uv` + `github-actions`, weekly) |
| `jq empty .agents/hooks.json` | pass | Valid JSON |
| GitHub Actions `CI` on `main` | pass | Run [50528838194](https://github.com/nimeshjm/tplink-dashboard/actions/runs/50528838194) passed (`repo-checks` 8s, `python-checks` 6s) with `actions/checkout@v7` |

## Open owner-only live checks

1. **Live XE75 Pro schema calibration** (after [#11](https://github.com/nimeshjm/tplink-dashboard/issues/11) lands): put `DECO_PASSWORD` in gitignored `.env` (`chmod 600`), run `uv run deco-dash discover` against `https://192.168.1.1`, confirm all 3 nodes (Office, Bedroom, Kitchen), client list, WAN IPv4, CPU/RAM parse cleanly, and confirm the Deco mobile app is not locked out after logout.
2. **Mac M4 Pro LaunchAgent install** (after [#14](https://github.com/nimeshjm/tplink-dashboard/issues/14) lands): configure `.env`, run `./deploy/install-macos.sh`, optionally install `brew install teamookla/speedtest/speedtest`, and verify `http://<mac-m4-pro>.local:8080` stays healthy across reboots.
