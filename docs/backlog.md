# Sliced Backlog

Decomposition of [PLAN.md](../PLAN.md) into **12 small vertical-slice issues** (`<= 300` changed lines, `<= 8` files each) for `nimeshjm/tplink-dashboard`.

| Order | GitHub Issue | Slice Title | Risk | Depends on |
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

## Slice details

1. **Scaffold Python 3.15 `uv` project, `.env.example`, and typed `config.py`**
   - Files: `pyproject.toml`, `uv.lock`, `.gitignore`, `.env.example`, `.github/workflows/ci.yml`, `src/deco_dash/__init__.py`, `src/deco_dash/config.py`, `tests/test_config.py`.
   - Acceptance: `requires-python = ">=3.15"`, console script `deco-dash = "deco_dash.cli:main"`, runtime & dev deps per `PLAN.md`, Ruff `S` security rules (`S101` ignored in `tests/**/*.py`), static type checker (`mypy` or `ty`), `.gitignore` excludes `.env`/`data/*.db*`/`.venv/`, `.env.example` documents all 15 keys, `Settings` validates `DECO_POLL_INTERVAL_SEC >= 15` and parses `WAN_PROBE_TARGETS`, and CI runs `actionlint`, `zizmor`, SHA-pinned actions, static type checking, and dependency vulnerability gating (`pip-audit` and/or `actions/dependency-review-action`).
2. **Implement SQLite WAL schema and snapshot write helpers (`db.py`)**
   - Files: `src/deco_dash/db.py`, `tests/test_db.py`.
   - Acceptance: WAL/NORMAL/`busy_timeout=5000` pragmas, all 7 tables + composite indexes, parameterized inserts for poll runs, router/node/client snapshots, WAN probes, speedtests, and `clients_registry` upsert preserving `custom_alias`.
3. **Add SQLite read queries, downsampling, alias updates, and retention pruning**
   - Files: `src/deco_dash/db.py`, `tests/test_db.py`.
   - Acceptance: raw queries for `1h`/`6h`, ~240–360 SQL time buckets for `24h`/`7d`/`30d`, client join + history + alias patch/clear, retention pruning (30d/90d/365d), `db_stats()` table counts/size/timestamps.
4. **Implement Deco XE75 Pro RSA and AES-128-CBC crypto primitives**
   - Files: `src/deco_dash/deco/__init__.py`, `src/deco_dash/deco/crypto.py`, `tests/test_crypto.py`.
   - Acceptance: `generate_aes_key_iv()`, 1024-bit RSA password encryption, 512-bit 53-byte chunked RSA signature encryption (`< 53` and `> 53` bytes tested), AES-128-CBC PKCS7 round-trip, `MD5("admin" + password)`, login vs post-login `build_signature()` matching `tpEncrypt.js`.
5. **Add Deco domain models and defensive field normalizers**
   - Files: `src/deco_dash/deco/models.py`, `tests/test_deco_models.py`.
   - Acceptance: `RouterMetrics`, `MeshNode`, `ConnectedClient`, `DecoPollResult`; Base64-safe nickname/name decode (handles plain & invalid Base64), CPU/RAM normalization (`0..1` and `0..100`), 2.4/5/6 GHz signal dict parsing, backhaul extraction.
6. **Implement serialized Deco LuCI async client with `logout`-in-`finally` and 403 backoff**
   - Files: `src/deco_dash/deco/client.py`, `tests/test_deco_client.py`.
   - Acceptance: `keys -> auth -> login -> read -> finally: logout()`, all 6 read endpoints, `DecoSessionBusyError`/`DecoAuthError`/`DecoEndpointError`, `respx` tests prove logout runs on error and HTTP `403` never triggers a retry storm.
7. **Add mesh demo simulator and initial CLI (`discover`, `db-stats`)**
   - Files: `src/deco_dash/deco/demo.py`, `src/deco_dash/cli.py`, `tests/test_demo_and_cli.py`.
   - Acceptance: realistic 3-node (Office/Bedroom/Kitchen) ~22-client simulator, `deco-dash discover [--raw]` printing sanitized schemas (redacting secrets), `deco-dash db-stats`.
8. **Implement out-of-band WAN ICMP probe collector and macOS `ping` parser**
   - Files: `src/deco_dash/collectors/__init__.py`, `src/deco_dash/collectors/wan_probe.py`, `tests/test_wan_probe.py`.
   - Acceptance: pure macOS `ping` parser tested on healthy, high-jitter, and 100%-loss outputs; async runner invoking `ping -c 5 -i 0.2 -W 1000 <host>`.
9. **Implement mutex-guarded 1 Gbps speedtest collector (Ookla CLI + Cloudflare fallback)**
   - Files: `src/deco_dash/collectors/speedtest.py`, `tests/test_speedtest.py`.
   - Acceptance: `shutil.which("speedtest")` auto-detection + JSON parsing, multi-stream Cloudflare HTTP fallback (`__down`/`__up`), asyncio mutex preventing overlapping runs.
10. **Implement async scheduler and FastAPI REST API (`/api/*`)**
    - Files: `src/deco_dash/collectors/scheduler.py`, `src/deco_dash/web/__init__.py`, `src/deco_dash/web/app.py`, `tests/test_api.py`.
    - Acceptance: FastAPI lifespan scheduler (60s/120s/30s/6h/1h), rate-limited manual poll (15s cooldown) and speedtest (HTTP `202`), all 11 `/api/*` endpoints tested against temp SQLite DB, redacted `/api/health`.
11. **Build offline dark-mode NOC SPA with vendored ECharts and XSS tests**
    - Files: `src/deco_dash/web/static/index.html`, `styles.css`, `app.js`, `vendor/echarts.min.js`, `tests/test_static_ui.py`.
    - Acceptance: header controls, KPI strip, interactive SVG mesh topology + node cards, 5 ECharts graphs, searchable/filterable clients table with inline alias editor & history drawer, System Health tab, zero external CDN URLs, XSS-safe rendering verified against `<script>` payloads.
12. **Complete CLI (`serve`, `speedtest`), macOS `launchd` deployment kit, and `README`**
    - Files: `src/deco_dash/cli.py`, `deploy/com.tplink.deco-dashboard.plist.template`, `deploy/install-macos.sh`, `deploy/uninstall-macos.sh`, `README.md`, `tests/test_deploy_scripts.py`.
    - Acceptance: `serve [--demo] [--host] [--port]`, `speedtest` persisted to SQLite, `shellcheck -x deploy/*.sh` clean, LaunchAgent installer enforces `chmod 600 .env`, `README.md` documents Mac M4 Pro setup and optional Ookla CLI.

## Phase 2: Multi-Device Monitoring Backlog

Decomposition of [device-monitoring-plan.md](device-monitoring-plan.md) into **9 small vertical-slice issues** (`<= 300` changed lines, `<= 8` files each) layered on top of Phase 1 (`#3`–`#14`).

| Order | GitHub Issue | Slice Title | Risk | Depends on |
|---|---|---|---|---|
| 1 | [#15](https://github.com/nimeshjm/tplink-dashboard/issues/15) | Extend guardrails, `config.py`, and `.env.example` for Phase 2 device monitoring | `risk:high` | #3 |
| 2 | [#16](https://github.com/nimeshjm/tplink-dashboard/issues/16) | Add generic `devices_registry`, `device_metrics`, and `device_events` SQLite tables and queries | `risk:high` | #9, #15 |
| 3 | [#17](https://github.com/nimeshjm/tplink-dashboard/issues/17) | Implement local Sonos Play:1 UPnP/HTTP metrics collector | `risk:low` | #16 |
| 4 | [#18](https://github.com/nimeshjm/tplink-dashboard/issues/18) | Implement Samsung QN700B TV collector (local Tizen/UPnP + optional SmartThings Cloud) | `risk:low` | #16 |
| 5 | [#19](https://github.com/nimeshjm/tplink-dashboard/issues/19) | Implement Liebherr SmartDevice HomeAPI fridge metrics collector | `risk:low` | #16 |
| 6 | [#20](https://github.com/nimeshjm/tplink-dashboard/issues/20) | Implement Eufy Security collector (local RTSP probe + pure-Python API with backoff) | `risk:high` | #16 |
| 7 | [#21](https://github.com/nimeshjm/tplink-dashboard/issues/21) | Add `/api/ingest/device`, `/api/devices/*` REST APIs, and scheduler wiring | `risk:high` | #12, #16, #17, #18, #19, #20 |
| 8 | [#22](https://github.com/nimeshjm/tplink-dashboard/issues/22) | Build Windows/macOS laptop push agent and Samsung Android webhook guide | `risk:low` | #21 |
| 9 | [#23](https://github.com/nimeshjm/tplink-dashboard/issues/23) | Add Devices overview, ECharts metric timelines, and event feed to offline SPA | `risk:low` | #13, #21 |

### Phase 2 slice details

1. **Extend guardrails, `config.py`, and `.env.example` ([#15](https://github.com/nimeshjm/tplink-dashboard/issues/15))** — Protect `LIEBHERR_API_KEY`, `SMARTTHINGS_PAT`, `EUFY_PASSWORD`, and `DEVICE_INGEST_TOKEN` in `check_guardrails.py`, `test_guardrails.py`, and `guard-owner-actions.sh`; add all 13 typed `Settings` fields (`DEVICE_POLL_INTERVAL_SEC >= 30`, host-list parsers) and `.env.example` entries.
2. **Device protocol & SQLite schema ([#16](https://github.com/nimeshjm/tplink-dashboard/issues/16))** — Define `DeviceCollector` protocol/models under `src/deco_dash/collectors/devices/base.py` and add `devices_registry`, `device_metrics`, `device_events` tables, downsampling, retention pruning, and `db_stats()`.
3. **Sonos Play:1 collector ([#17](https://github.com/nimeshjm/tplink-dashboard/issues/17))** — Local zero-auth HTTP/UPnP SOAP (`:1400`) read-only collector with `respx` tests.
4. **Samsung QN700B TV collector ([#18](https://github.com/nimeshjm/tplink-dashboard/issues/18))** — Local Tizen `:8001` / UPnP `:9197` collector with optional SmartThings Cloud enrichment and offline fallback.
5. **Liebherr SmartDevice HomeAPI collector ([#19](https://github.com/nimeshjm/tplink-dashboard/issues/19))** — Read-only cloud HomeAPI client for per-zone temperatures, setpoints, modes, and door/temp alarms with graceful backoff.
6. **Eufy Security collector ([#20](https://github.com/nimeshjm/tplink-dashboard/issues/20))** — Offline TCP/RTSP `:554` probe plus optional pure-Python read-only API collector with strict 403/2FA/CAPTCHA backoff.
7. **Device APIs & scheduler wiring ([#21](https://github.com/nimeshjm/tplink-dashboard/issues/21))** — Per-collector serialized scheduling, Bearer-authenticated `POST /api/ingest/device` (`503`/`401`/rate limits), `/api/devices/*` routes, redacted `/api/health`, and Phase 2 `--demo` devices.
8. **Laptop push agent & Android webhook guide ([#22](https://github.com/nimeshjm/tplink-dashboard/issues/22))** — `deco-dash agent` (`psutil` + `httpx`) for Windows/macOS laptops plus `docs/device-agents.md` covering LaunchAgent, Task Scheduler, Tailscale, and Tasker/MacroDroid webhooks.
9. **Devices UI in offline SPA ([#23](https://github.com/nimeshjm/tplink-dashboard/issues/23))** — Category filters, device cards with linked Deco telemetry, detail drawer with vendored ECharts metric timeline, events feed, inline alias editor, and XSS tests.

## Phase 3: OpenTelemetry & Honeycomb Observability Backlog

Decomposition of [otel-honeycomb-plan.md](otel-honeycomb-plan.md) into **5 small vertical-slice issues** (`<= 300` changed lines, `<= 8` files each) layered on top of Phase 1 (`#3`–`#14`) and Phase 2 (`#15`–`#23`).

| Order | GitHub Issue | Slice Title | Risk | Depends on |
|---|---|---|---|---|
| 1 | [#24](https://github.com/nimeshjm/tplink-dashboard/issues/24) | Extend guardrails, `config.py`, and `.env.example` for OTel/Honeycomb observability | `risk:high` | #3 |
| 2 | [#25](https://github.com/nimeshjm/tplink-dashboard/issues/25) | Implement core OTel SDK and Honeycomb OTLP/HTTP exporter module (`telemetry.py`) | `risk:high` | #24 |
| 3 | [#26](https://github.com/nimeshjm/tplink-dashboard/issues/26) | Instrument FastAPI, SQLite, Deco LuCI client, and scheduler with OTel traces and `/api/health` status | `risk:high` | #10, #12, #25 |
| 4 | [#27](https://github.com/nimeshjm/tplink-dashboard/issues/27) | Emit Phase 1 domain OTel metrics, wide events, and add `deco-dash otel-check` CLI | `risk:low` | #14, #26 |
| 5 | [#28](https://github.com/nimeshjm/tplink-dashboard/issues/28) | Instrument Phase 2 device collectors and `/api/ingest/device` and add Honeycomb guide | `risk:low` | #21, #27 |

### Phase 3 slice details

1. **Extend guardrails, `config.py`, and `.env.example` ([#24](https://github.com/nimeshjm/tplink-dashboard/issues/24))** — Protect `HONEYCOMB_API_KEY` and `OTEL_EXPORTER_OTLP_HEADERS` in `check_guardrails.py`, `test_guardrails.py`, and `guard-owner-actions.sh`; add all 9 typed `Settings` fields (`HONEYCOMB_ENDPOINT` EU HTTPS default, `OTEL_EXPORT_INTERVAL_SEC >= 15`, `OTEL_EXPORT_TIMEOUT_SEC` `1..30`) and `.env.example` entries.
2. **Core OTel SDK & Honeycomb exporter ([#25](https://github.com/nimeshjm/tplink-dashboard/issues/25))** — Add OTel packages to `pyproject.toml`/`uv.lock` (verifying Python 3.15 wheels), implement `src/deco_dash/telemetry.py` (no-op default, bounded OTLP/HTTP export, `x-honeycomb-team` + optional Classic dataset header, secret scrubber, non-blocking failure counters), and unit tests.
3. **Phase 1 traces & `/api/health` status ([#26](https://github.com/nimeshjm/tplink-dashboard/issues/26))** — Wire `init_telemetry`/`shutdown_telemetry` into FastAPI `lifespan`, instrument FastAPI (excluding `/static/*`), SQLite (`db.operation`), Deco LuCI (`login`/`read`/`logout`), and scheduler spans, plus redacted `/api/health` `observability` status.
4. **Phase 1 domain metrics & `otel-check` CLI ([#27](https://github.com/nimeshjm/tplink-dashboard/issues/27))** — Emit router, mesh node, WAN probe, speedtest, and collector health OTel metrics/wide attributes and add `deco-dash otel-check` diagnostic command.
5. **Phase 2 device/ingest telemetry & Honeycomb guide ([#28](https://github.com/nimeshjm/tplink-dashboard/issues/28))** — Emit server-side `device.poll_cycle`/`device.ingest` spans and metrics (zero client Honeycomb keys) and add `docs/honeycomb-observability.md` covering Honeycomb EU setup, queries, boards, and alerts.
