# Handoff: `tplink-dashboard`

Updated 2026-12-19.

## Current state

- **Repository:** `nimeshjm/tplink-dashboard` (public, branch `main`).
- **Python runtime:** `3.15` (pinned in `.python-version`, `cpython-3.15.3` installed locally).
- **Phase:** Day-0 workflow bootstrap complete — `AGENTS.md`, `GEMINI.md`, `CONTRACTS.md`, `.agents/` (context docs, skills, safety hooks), `docs/` (`product-spec.md`, `backlog.md`), `.github/` (CI, Dependabot, templates) are in place.
- **Application code:** Not yet implemented (`pyproject.toml`, `src/`, `tests/`, `deploy/` are tracked as 12 small vertical-slice issues).

## Do next

Start with **Issue #1** (scaffolding Python 3.15 `uv` project, `.env.example`, `.gitignore`, typed `config.py`), following `plan-work` -> `build-orchestrate` (including fresh-context `deco-reviewer` pass) -> `verify-all`.

Exact GitHub issue links will be populated here immediately after issue creation.

## Verification table

| Check | Status | Notes |
|---|---|---|
| `shellcheck -x .agents/hooks/*.sh` | pending | Run before first push |
| `actionlint` | pending | Run before first push |
| `yq` on `.github/dependabot.yml` | pending | Run before first push |
| `jq empty .agents/hooks.json` | pending | Run before first push |
| Antigravity `.agents/` + rule size checks | pending | Run before first push |
| `guard-owner-actions.sh` synthetic smoke tests | pending | Run before first push |
| GitHub Actions `CI` workflow | pending | Verify after pushing `main` |

## Open owner-only live checks

1. **Live XE75 Pro schema calibration** (after Issue #7 lands): put `DECO_PASSWORD` in gitignored `.env` (`chmod 600`), run `uv run deco-dash discover` against `https://192.168.1.1`, confirm all 3 nodes (Office, Bedroom, Kitchen), client list, WAN IPv4, CPU/RAM parse cleanly, and confirm the Deco mobile app is not locked out after logout.
2. **Mac M4 Pro LaunchAgent install** (after Issue #12 lands): configure `.env`, run `./deploy/install-macos.sh`, optionally install `brew install teamookla/speedtest/speedtest`, and verify `http://<mac-m4-pro>.local:8080` stays healthy across reboots.
