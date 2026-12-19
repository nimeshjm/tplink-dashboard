# TP-Link Deco XE75 Pro Local Metrics Dashboard

A self-contained, lightweight LAN monitoring application for a **TP-Link Deco XE75 Pro** mesh network (Main router connected to a **1 Gbps / 1 Gbps ONT**, plus **Office**, **Bedroom**, and **Kitchen** nodes), designed to run as an always-on macOS `launchd` service on a **Mac M4 Pro**.

- **Stack:** Python **3.15** (`uv`), SQLite (WAL mode via `aiosqlite`), FastAPI, and an offline dark-mode **ECharts** SPA.
- **Zero bloat:** No Docker, no Node.js runtime, and zero external CDN requests — the dashboard stays functional during an ISP or ONT outage.
- **Public repository:** Never commit `.env` values, `DECO_PASSWORD`, `sysauth` cookies, tokens, or real LAN device MACs/serials.

---

## Status & Roadmap

This repository is in **Day-0 bootstrap**: the architecture, shared contracts, engineering workflow, CI, Dependabot, and sliced issue backlog are in place. Application code is being built as 12 small vertical slices (each `<= 300` changed lines and `<= 8` files).

Full runtime, `discover`, and Mac M4 Pro `launchd` deployment instructions will be added to this README when [#14](https://github.com/nimeshjm/tplink-dashboard/issues/14) lands.

| Order | Issue | Slice | Risk | Depends on |
|---|---|---|---|---|
| 1 | [#3](https://github.com/nimeshjm/tplink-dashboard/issues/3) | Scaffold Python 3.15 `uv` project, `.env.example`, and typed `config.py` | `risk:low` | none |
| 2 | [#4](https://github.com/nimeshjm/tplink-dashboard/issues/4) | Implement SQLite WAL schema and snapshot write helpers (`db.py`) | `risk:high` | #3 |
| 3 | [#9](https://github.com/nimeshjm/tplink-dashboard/issues/9) | Add SQLite read queries, downsampling, alias updates, and retention pruning | `risk:low` | #4 |
| 4 | [#5](https://github.com/nimeshjm/tplink-dashboard/issues/5) | Implement Deco XE75 Pro RSA and AES-128-CBC crypto primitives | `risk:high` | #3 |
| 5 | [#6](https://github.com/nimeshjm/tplink-dashboard/issues/6) | Add Deco domain models and defensive field normalizers | `risk:low` | #3 |
| 6 | [#10](https://github.com/nimeshjm/tplink-dashboard/issues/10) | Implement serialized Deco LuCI async client with `logout`-in-`finally` and 403 backoff | `risk:high` | #5, #6 |
| 7 | [#11](https://github.com/nimeshjm/tplink-dashboard/issues/11) | Add mesh demo simulator and initial CLI (`discover`, `db-stats`) | `risk:low` | #9, #10 |
| 8 | [#7](https://github.com/nimeshjm/tplink-dashboard/issues/7) | Implement out-of-band WAN ICMP probe collector and macOS `ping` parser | `risk:low` | #3 |
| 9 | [#8](https://github.com/nimeshjm/tplink-dashboard/issues/8) | Implement mutex-guarded 1 Gbps speedtest collector (Ookla CLI + Cloudflare fallback) | `risk:low` | #3 |
| 10 | [#12](https://github.com/nimeshjm/tplink-dashboard/issues/12) | Implement async scheduler and FastAPI REST API (`/api/*`) | `risk:high` | #7, #8, #9, #11 |
| 11 | [#13](https://github.com/nimeshjm/tplink-dashboard/issues/13) | Build offline dark-mode NOC SPA with vendored ECharts and XSS tests | `risk:low` | #12 |
| 12 | [#14](https://github.com/nimeshjm/tplink-dashboard/issues/14) | Complete CLI (`serve`, `speedtest`), macOS `launchd` deployment kit, and `README` | `risk:high` | #12, #13 |

See [PLAN.md](PLAN.md), [docs/product-spec.md](docs/product-spec.md), and [docs/backlog.md](docs/backlog.md) for full details.

---

## Architecture & Safety Guarantees

- **Single-admin Deco session safety:** Deco LuCI firmware permits only one active admin session (including the mobile app). Every poll runs strictly serialized (`login -> read -> finally: logout()`), using verified HTTPS RSA + AES-128-CBC encryption.
- **Polling floor & backoff:** `DECO_POLL_INTERVAL_SEC` enforces a hard minimum of `15` seconds (default `60`s; heavier `device_list` and `wan_ipv4` run every 2nd cycle / `120`s). HTTP `403` / session-busy and auth errors trigger graceful backoff — never retry storms.
- **Out-of-band WAN probes:** ICMP `ping` probes (`gateway:192.168.1.1`, `cloudflare:1.1.1.1`, `google:8.8.8.8`) run every `30`s with zero load on the router admin interface.
- **1 Gbps speedtests:** Mutex-guarded runner auto-detects Ookla's `speedtest` CLI and falls back to a built-in multi-stream Cloudflare HTTP test (`speed.cloudflare.com/__down` and `/__up`).
- **Offline & XSS-safe UI:** `echarts.min.js` is vendored locally with zero external assets. Router-supplied node nicknames, client names, aliases, and error strings are treated as untrusted text and escaped before rendering.
- **Credential hygiene:** `DECO_PASSWORD` lives only in a gitignored `.env` file (`chmod 600`); `/api/health` exposes only redacted active config.

---

## Development Workflow

Changes follow a **Plan → Build → 3rd-Amigo Review → Verify** loop with contract-first vertical slices:

1. **Plan** ([`.agents/skills/plan-work/`](.agents/skills/plan-work/SKILL.md)) — read-only planning with criteria-to-tests mapping and exact file lists before editing.
2. **Contract & Build** ([`.agents/skills/build-orchestrate/`](.agents/skills/build-orchestrate/SKILL.md)) — update [`CONTRACTS.md`](CONTRACTS.md) first, then implement disjoint vertical slices (`<= 300` lines, `<= 8` files).
3. **3rd-Amigo Review** — fresh-context read-only review against [`CONTRACTS.md`](CONTRACTS.md), safety invariants, test coverage, and security/WCAG before final verification.
4. **Verify & Hand Off** ([`.agents/skills/verify-all/`](.agents/skills/verify-all/SKILL.md)) — run the local verification matrix matching [`.github/workflows/ci.yml`](.github/workflows/ci.yml) and update [`HANDOFF.md`](HANDOFF.md).

Key docs:
- [AGENTS.md](AGENTS.md) — repo rules, diff limits, and forbidden agent actions
- [GEMINI.md](GEMINI.md) — Antigravity workspace preferences and orchestration model
- [CONTRACTS.md](CONTRACTS.md) — shared interfaces across config, DB, Deco client, collectors, API, and CLI
- [HANDOFF.md](HANDOFF.md) — current state, verification table, and next slice
- [`.agents/architecture.md`](.agents/architecture.md), [`.agents/conventions.md`](.agents/conventions.md), [`.agents/design.md`](.agents/design.md) — domain context
- [`.agents/hooks.json`](.agents/hooks.json) — tool-time `.env` / owner-action guards and post-edit checks

---

## Local Verification

Current Day-0 checks (match CI `repo-checks`):

```sh
shellcheck -x .agents/hooks/*.sh
actionlint
yq -o=json '.' .github/dependabot.yml >/dev/null
jq empty .agents/hooks.json
```

Once [#3](https://github.com/nimeshjm/tplink-dashboard/issues/3) lands `pyproject.toml`, Python checks run automatically in CI and locally:

```sh
uv run ruff check src tests && uv run pytest -v
```

Dependency updates for `uv` and `github-actions` are automated weekly via [`.github/dependabot.yml`](.github/dependabot.yml).
