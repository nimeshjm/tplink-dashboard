# TP-Link Deco XE75 Pro Local Metrics Dashboard — Implementation Plan

## Goal & Environment

Build a self-contained, lightweight monitoring application in `/Users/admin/repos/tplink-dashboard` to collect, store, and visualize metrics from your **TP-Link Deco XE75 Pro** mesh network:

- **Topology:** Main Deco XE75 Pro router connected to a **1 Gbps / 1 Gbps ONT**, plus 3 mesh nodes: **Office**, **Bedroom**, and **Kitchen**.
- **Development machine:** This machine (same LAN as the Deco XE75 Pro, allowing read-only discovery and live verification).
- **Target deployment host:** A separate **Mac M4 Pro**, running locally as an always-on macOS `launchd` service serving a dark-mode LAN web dashboard.

---

## Verified Live Router Findings (`https://192.168.1.1`)

Probing the local gateway directly (read-only, unauthenticated) confirmed several firmware-specific details on your XE75 Pro:

- **Address & Transport:** `https://192.168.1.1` (**HTTPS-only** with a self-signed certificate; HTTP port 80 does not respond).
- **Cryptographic Handshake** (verified against `/webpages/js/libs/tpEncrypt.js` and `/webpages/js/libs/encrypt.js`):
  - `POST /cgi-bin/luci/;stok=/login?form=keys` → returns a **1024-bit RSA** public key (`result.password: [n, e]`) used to encrypt the login password.
  - `POST /cgi-bin/luci/;stok=/login?form=auth` → returns a **512-bit RSA** public key (`result.key: [n, e]`) and integer `result.seq`.
  - Payloads are encrypted with **AES-128-CBC (PKCS7)** using a per-session random **16-digit ASCII key** and **16-digit ASCII IV** (`k=<key>&i=<iv>`).
  - Authentication hash: `MD5("admin" + password)`.
  - Request signatures are encrypted with **512-bit RSA PKCS#1 v1.5** in **53-byte chunks**:
    - On login: `k=<key>&i=<iv>&h=<hash>&s=<seq + len(data)>`
    - On subsequent requests: `h=<hash>&s=<seq + len(data)>`
- **Single-Admin Session Constraint & HTTP 403/500 Mitigation:**
  - Deco LuCI firmware enforces **only one active administrator session** at a time (including the official Deco mobile app) and returns HTTP `403` / `500` on concurrent requests or aggressive polling.
  - Every poll will execute a short-lived, strictly **serialized** `login → read → logout` cycle, always calling `/admin/system?form=logout` inside a `finally` block to release the session lock immediately.
  - Heavier endpoints (`device_list`, `wan_ipv4`) are decoupled to run every Nth cycle (default every 2nd cycle / 120s) while `performance` and `client_list` run every 60s.
  - If HTTP `403` or an active-session error is returned, the collector backs off gracefully instead of triggering a retry storm or brute-force lockout.

> [!IMPORTANT]
> **Live Schema Calibration (`deco-dash discover`)**
> Deco XE75 Pro firmware revisions occasionally vary exact JSON key names (e.g., 6 GHz signal fields, per-node vs. `"default"` `client_list` arguments, or `down_speed`/`up_speed` units). Once the Deco client is implemented, running `uv run deco-dash discover` once against `https://192.168.1.1` (with `DECO_PASSWORD` in gitignored `.env`) will print the exact sanitized field schemas so we can calibrate any firmware-specific mappings before finalizing.

---

## Architecture Overview

```mermaid
flowchart LR
    subgraph LAN["Home Network (192.168.1.0/24)"]
        ONT["ONT\n(1Gbps / 1Gbps)"]
        Main["Deco XE75 Pro\nMain Router\nhttps://192.168.1.1"]
        Nodes["Mesh Nodes\nOffice / Bedroom / Kitchen"]
        ONT <--> Main
        Main <--> Nodes
    end

    subgraph Mac["Mac M4 Pro (launchd service)"]
        Sched["Async Scheduler\n(FastAPI Lifespan)"]
        DecoCol["Deco LuCI Collector\n(60s / 120s serialized)"]
        WanProbe["WAN Ping / RTT Probes\n(30s: GW, 1.1.1.1, 8.8.8.8)"]
        Speed["Speedtest Runner\n(6h / on-demand)"]
        DB[("SQLite (WAL)\ndata/metrics.db")]
        API["FastAPI HTTP + REST API\n:8080"]
        UI["Dark-Mode SPA\n(Offline ECharts)"]

        Sched --> DecoCol
        Sched --> WanProbe
        Sched --> Speed
        DecoCol --> DB
        WanProbe --> DB
        Speed --> DB
        API <--> DB
        API --> UI
    end

    DecoCol -- "HTTPS RSA+AES\nlogin → read → logout" --> Main
    WanProbe -- "ICMP RTT" --> Main
    WanProbe -. "ICMP RTT" .-> Internet(("1.1.1.1 / 8.8.8.8"))
    Speed -. "Optional 1Gbps test" .-> Internet
    Browser["Any LAN Browser\n(Mac / Phone / iPad)"] <--> API
```

---

## Key Design Decisions

- **Stack:** Native Python 3.15 (`uv`) + **SQLite (WAL mode)** + **FastAPI** + static dark-mode SPA + macOS **`launchd`** LaunchAgent. Zero Docker and zero Node.js runtime required on the Mac M4 Pro.
- **Offline-first UI:** `echarts.min.js` is vendored locally in `src/deco_dash/web/static/vendor/` with zero CDN calls so the dashboard stays 100% functional during an ONT/ISP outage.
- **1 Gbps / 1 Gbps Speedtest Backend:**
  - Auto-detects Ookla's official `speedtest` CLI (`brew install teamookla/speedtest/speedtest`) when installed on the Mac M4 Pro for accurate ~940/940 Mbps measurements.
  - Falls back to a built-in multi-stream Cloudflare HTTP test (`speed.cloudflare.com/__down` and `/__up`) when the CLI is absent.
  - Scheduled every **6 hours** by default (`SPEEDTEST_INTERVAL_HOURS=6`); set to `0` to disable scheduled runs and use on-demand only.
- **Credential Hygiene:** `nimeshjm/tplink-dashboard` is a **public** repository — never commit `.env`, `DECO_PASSWORD`, session cookies, or real LAN device MACs/serials. `DECO_PASSWORD` lives strictly in gitignored `.env` (`chmod 600`), never committed or logged; `/api/health` exposes only redacted active config.

---

## Proposed Repository Layout & Component Specifications

```text
tplink-dashboard/
├── .python-version
├── PLAN.md
├── AGENTS.md
├── GEMINI.md
├── CONTRACTS.md
├── HANDOFF.md
├── README.md
├── pyproject.toml
├── .env.example
├── .gitignore
├── .agents/
│   ├── architecture.md
│   ├── conventions.md
│   ├── design.md
│   ├── hooks.json
│   ├── hooks/
│   │   ├── guard-owner-actions.sh
│   │   └── post-edit-check.sh
│   └── skills/
│       ├── plan-work/
│       ├── build-orchestrate/
│       └── verify-all/
├── docs/
│   ├── product-spec.md
│   └── backlog.md
├── .github/
│   ├── dependabot.yml
│   ├── pull_request_template.md
│   ├── ISSUE_TEMPLATE/
│   │   ├── bug.yml
│   │   └── feature.yml
│   └── workflows/
│       └── ci.yml
├── src/
│   └── deco_dash/
│       ├── __init__.py
│       ├── config.py
│       ├── db.py
│       ├── cli.py
│       ├── deco/
│       │   ├── __init__.py
│       │   ├── crypto.py
│       │   ├── client.py
│       │   ├── models.py
│       │   └── demo.py
│       ├── collectors/
│       │   ├── __init__.py
│       │   ├── wan_probe.py
│       │   ├── speedtest.py
│       │   └── scheduler.py
│       └── web/
│           ├── __init__.py
│           ├── app.py
│           └── static/
│               ├── index.html
│               ├── styles.css
│               ├── app.js
│               └── vendor/
│                   └── echarts.min.js
├── deploy/
│   ├── com.tplink.deco-dashboard.plist.template
│   ├── install-macos.sh
│   └── uninstall-macos.sh
└── tests/
    ├── test_crypto.py
    ├── test_deco_client.py
    ├── test_db.py
    ├── test_wan_probe.py
    └── test_api.py
```

---

### 1. Project Tooling & Configuration

#### [NEW] `pyproject.toml`
- `uv`-managed Python `>=3.15` package (`deco-dash`), console script `deco-dash = "deco_dash.cli:main"`.
- **Runtime dependencies:** `fastapi`, `uvicorn[standard]`, `httpx`, `cryptography`, `aiosqlite`, `pydantic-settings`, `typer`, `rich`.
- **Dev dependencies:** `pytest`, `pytest-asyncio`, `ruff`, `respx`.

#### [NEW] `.env.example` & `.gitignore`
- `.gitignore` excludes `.env`, `data/*.db*`, `.venv/`, `__pycache__/`, `.pytest_cache/`, `*.log`.
- `.env.example` documents all configurable keys:
  - `DECO_HOST=https://192.168.1.1`
  - `DECO_USERNAME=admin`
  - `DECO_PASSWORD=`
  - `DECO_VERIFY_SSL=false`
  - `DECO_POLL_INTERVAL_SEC=60`
  - `DECO_NODE_POLL_EVERY_N=2`
  - `WAN_PROBE_INTERVAL_SEC=30`
  - `WAN_PROBE_TARGETS=gateway:192.168.1.1,cloudflare:1.1.1.1,google:8.8.8.8`
  - `SPEEDTEST_INTERVAL_HOURS=6`
  - `DB_PATH=data/metrics.db`
  - `RETENTION_CLIENTS_DAYS=30`
  - `RETENTION_METRICS_DAYS=90`
  - `RETENTION_SPEEDTESTS_DAYS=365`
  - `DASHBOARD_HOST=0.0.0.0`
  - `DASHBOARD_PORT=8080`

#### [NEW] `src/deco_dash/config.py`
- Typed `Settings(BaseSettings)` loading from `.env` and environment variables.
- Validation safeguards (e.g., enforcing `DECO_POLL_INTERVAL_SEC >= 15` to avoid overwhelming the Deco LuCI backend).
- Structured parser for `WAN_PROBE_TARGETS` (`name:host` comma-separated pairs).

---

### 2. SQLite Storage Layer (`src/deco_dash/db.py`)

- Async SQLite via `aiosqlite` configured on open with:
  - `PRAGMA journal_mode=WAL;`
  - `PRAGMA synchronous=NORMAL;`
  - `PRAGMA busy_timeout=5000;`
- **Schema (7 tables with composite timestamp + entity indexes):**
  1. `poll_runs(id, ts, source, status, duration_ms, error_msg)`
  2. `router_snapshots(id, ts, cpu_pct, mem_pct, internet_online, wan_ip, wan_gateway, wan_dns1, wan_dns2, wan_type, sys_mode, total_clients, total_down_kbps, total_up_kbps)`
  3. `node_snapshots(id, ts, mac, nickname, role, model, hw_ver, fw_ver, ip, status, connection_type, signal_2g, signal_5g, signal_6g, backhaul_speed_mbps, clients_count, raw_json)`
  4. `client_snapshots(id, ts, mac, name, ip, connection_type, node_mac, node_name, online, down_kbps, up_kbps, signal_dbm, client_type)`
  5. `clients_registry(mac PRIMARY KEY, first_seen_ts, last_seen_ts, last_name, custom_alias, last_ip, client_type)`
  6. `wan_probes(id, ts, target_name, target_host, rtt_avg_ms, rtt_min_ms, rtt_max_ms, jitter_ms, packet_loss_pct, ok)`
  7. `speedtests(id, ts, backend, server_name, download_mbps, upload_mbps, ping_ms, jitter_ms, packet_loss_pct, status, error_msg)`
- **Downsampling & Retention:**
  - SQL-level time-bucket aggregation: raw points for `1h` / `6h`, aggregated into ~240–360 buckets for `24h` / `7d` / `30d`.
  - Hourly retention pruning job honoring defaults: **30 days** (`client_snapshots`), **90 days** (`router_snapshots`, `node_snapshots`, `wan_probes`, `poll_runs`), **365 days** (`speedtests`).

---

### 3. Deco XE75 Pro Local LuCI Client (`src/deco_dash/deco/`)

#### [NEW] `src/deco_dash/deco/crypto.py`
- Pure-Python implementation using `cryptography.hazmat` matching the router's `tpEncrypt.js` / `encrypt.js`:
  - `generate_aes_key_iv()` — random 16-digit ASCII key and IV.
  - `rsa_encrypt_pkcs1v15_hex(plaintext, n_hex, e_hex, chunk_size)` — 1024-bit RSA for password encryption and 53-byte chunked 512-bit RSA for signatures.
  - `aes_cbc_encrypt_b64()` / `aes_cbc_decrypt_b64()` — AES-128-CBC with PKCS7 padding.
  - `build_signature(hash_hex, seq, data_len, aes_key_string=None)`.

#### [NEW] `src/deco_dash/deco/client.py`
- Async context manager `DecoClient`:
  - `login()` → `POST /login?form=keys` → `POST /login?form=auth` → `POST /login?form=login` (captures `stok` and `sysauth` cookie).
  - `logout()` → always called in `finally` via `/admin/system?form=logout`.
  - Serialized read methods:
    - `get_device_list()` → `/admin/device?form=device_list`
    - `get_client_list(device_mac="default")` → `/admin/client?form=client_list`
    - `get_performance()` → `/admin/network?form=performance`
    - `get_wan_ipv4()` → `/admin/network?form=wan_ipv4`
    - `get_internet_status()` → `/admin/network?form=internet`
    - `get_sysmode()` → `/admin/system?form=sysmode`
- Structured exception hierarchy:
  - `DecoSessionBusyError` — HTTP 403 / another admin active (triggers gentle backoff, no retry storm).
  - `DecoAuthError` — invalid credentials (halts aggressive retries to avoid lockout).
  - `DecoEndpointError` — per-endpoint failure (graceful degradation so one unsupported endpoint never aborts the whole poll).

#### [NEW] `src/deco_dash/deco/models.py`
- Typed Pydantic/dataclass models (`RouterMetrics`, `MeshNode`, `ConnectedClient`, `DecoPollResult`).
- Defensive field normalization: Base64-safe decoding for node `nickname` and client `name`, CPU/RAM normalization (handles both `0..1` float and `0..100` percentage), flexible 2.4/5/6 GHz signal dict parsing, and backhaul metadata extraction.

#### [NEW] `src/deco_dash/deco/demo.py`
- Realistic simulator representing your **Office** (main), **Bedroom**, and **Kitchen** nodes, ~22 wired/Wi-Fi 6E clients, diurnal traffic waves, and occasional latency spikes for `--demo` mode and automated testing.

---

### 4. Collectors & Scheduler (`src/deco_dash/collectors/`)

#### [NEW] `src/deco_dash/collectors/wan_probe.py`
- Async macOS `ping -c 5 -i 0.2 -W 1000 <host>` runner parsing `min`, `avg`, `max`, `stddev` (jitter), and packet loss `%`.
- Default targets: `gateway:192.168.1.1` (local hop), `cloudflare:1.1.1.1` (ISP/ONT path), `google:8.8.8.8` (secondary reference).
- Runs out-of-band with zero load on the Deco LuCI API.

#### [NEW] `src/deco_dash/collectors/speedtest.py`
- Mutex-guarded runner preventing overlapping runs:
  1. **Ookla CLI backend** (auto-detected via `shutil.which("speedtest")`): runs `speedtest --accept-license --accept-gdpr --format=json`.
  2. **Cloudflare HTTP fallback** (built-in): parallel multi-stream `httpx` download (`speed.cloudflare.com/__down?bytes=25000000`) and upload (`__up`) with latency measurement.

#### [NEW] `src/deco_dash/collectors/scheduler.py`
- Background asyncio supervisor wired into FastAPI's `lifespan`:
  - Deco poll loop (`DECO_POLL_INTERVAL_SEC`, default 60s; `device_list` & `wan_ipv4` every `DECO_NODE_POLL_EVERY_N`, default 2).
  - WAN probe loop (`WAN_PROBE_INTERVAL_SEC`, default 30s).
  - Speedtest loop (`SPEEDTEST_INTERVAL_HOURS`, default 6h; disabled when `0`).
  - Retention cleanup loop (hourly).
  - Rate-limited manual hooks: `trigger_deco_poll()` (min 15s cooldown) and `trigger_speedtest()`.

---

### 5. FastAPI Backend & Offline Dark-Mode Web Dashboard (`src/deco_dash/web/`)

#### [NEW] `src/deco_dash/web/app.py`
REST API endpoints + static asset serving:
- `GET /api/overview` — latest router snapshot, WAN status, 3 mesh nodes, client counts by band/node, latest speedtest, latest WAN RTT, collector health.
- `GET /api/timeseries/router?range=24h` — downsampled CPU %, memory %, aggregate down/up Mbps, total client count.
- `GET /api/timeseries/nodes?range=24h` — per-node signal levels (2.4/5/6 GHz), backhaul speed, client counts, online status.
- `GET /api/timeseries/wan?range=24h` — per-target RTT avg/max, jitter, packet loss %.
- `GET /api/speedtests?range=30d` — speedtest history list and chart series.
- `GET /api/clients?online_only=false` — client registry joined with latest snapshot, custom alias, node, and band.
- `GET /api/clients/{mac}/history?range=24h` — single client throughput & presence timeline.
- `PATCH /api/clients/{mac}` — set/clear friendly `custom_alias`.
- `GET /api/health` — collector status, recent `poll_runs`, DB size & row counts, redacted active config.
- `POST /api/actions/poll` — trigger immediate Deco poll (rate-limited to 1 per 15s).
- `POST /api/actions/speedtest` — trigger on-demand speedtest (returns HTTP 202 / running status).

#### [NEW] `src/deco_dash/web/static/` (`index.html`, `styles.css`, `app.js`, `vendor/echarts.min.js`)
Responsive dark-mode NOC-style SPA (desktop & mobile browsers over LAN, zero external CDN requests):
- **Header Bar:** Live status pill, global range selector (`1h`, `6h`, `24h`, `7d`, `30d`), auto-refresh toggle/countdown, **Poll Now** & **Run Speedtest** action buttons.
- **KPI Strip:** WAN Status & IP, WAN Latency / Packet Loss (`1.1.1.1` vs `Gateway`), Latest 1 Gbps Speedtest (Down/Up vs 1000 Mbps bar), Connected Clients (Wired / 6 GHz / 5 GHz / 2.4 GHz), Router CPU & RAM.
- **Mesh Topology Panel:** Interactive SVG diagram (`ONT 1G/1G → Main Router → Office / Bedroom / Kitchen`) + clickable per-node cards (role badge, firmware, IP, backhaul link, 2.4/5/6 GHz signals, client count; click to filter clients).
- **Time-Series Charts (vendored ECharts):**
  1. Aggregate Throughput (Down / Up Mbps)
  2. WAN Latency, Jitter & Packet Loss (Gateway vs Cloudflare vs Google)
  3. 1 Gbps Speedtest History (with 1000 Mbps reference line)
  4. Router CPU & Memory (%)
  5. Mesh Node Signal & Client Distribution over time
- **Clients View:** Searchable, sortable, filterable table (by node, band/wired, online/offline) with inline `custom_alias` editing and a click-to-inspect **Client History Drawer**.
- **System Health Tab:** Recent `poll_runs` audit log, session-busy notices, DB file size & retention summary.

---

### 6. CLI & Mac M4 Pro Deployment Kit

#### [NEW] `src/deco_dash/cli.py`
- `uv run deco-dash serve [--demo] [--host 0.0.0.0] [--port 8080]`
- `uv run deco-dash discover [--raw]` — runs a single clean `login → read all endpoints → logout` against `DECO_HOST` and prints sanitized field schemas plus decoded node/client counts to verify XE75 Pro firmware compatibility.
- `uv run deco-dash speedtest` — executes one speedtest and persists it to SQLite.
- `uv run deco-dash db-stats` — prints DB file size, row counts, and oldest/newest timestamps per table.

#### [NEW] `deploy/com.tplink.deco-dashboard.plist.template`, `deploy/install-macos.sh`, `deploy/uninstall-macos.sh`, `README.md`
- One-command LaunchAgent installer for the Mac M4 Pro:
  - Auto-detects `uv` (`/opt/homebrew/bin/uv` or `~/.local/bin/uv`), runs `uv sync`, verifies `.env` exists and enforces `chmod 600 .env`.
  - Renders `~/Library/LaunchAgents/com.tplink.deco-dashboard.plist` with `RunAtLoad=true`, `KeepAlive=true`, and logs under `~/Library/Logs/deco-dashboard/`.
  - Loads via `launchctl bootstrap gui/$(id -u)` and checks `/api/health`.
- `uninstall-macos.sh` cleanly unloads and removes the LaunchAgent.
- `README.md` covers Mac M4 Pro setup, optional Ookla `speedtest` CLI install (`brew install teamookla/speedtest/speedtest`), and LAN access via `http://<mac-m4-pro>.local:8080`.

---

## Verification Plan

### Automated Tests
```bash
uv run ruff check src tests
uv run pytest -v
```
- `tests/test_crypto.py` — RSA PKCS#1 v1.5 chunking (both `< 53` and `> 53` byte signatures), AES-128-CBC round-trips, signature `seq + len(data)` matching `tpEncrypt.js`.
- `tests/test_deco_client.py` — `respx`-mocked full `keys → auth → login → read → logout` lifecycle, Base64 decoding of node/client names, and safe HTTP 403 session-busy backoff (no retry storm).
- `tests/test_db.py` — WAL mode setup, snapshot inserts, persistent `clients_registry` aliases, downsampling bucket queries, and retention pruning.
- `tests/test_wan_probe.py` — macOS `ping` output parser (healthy, high jitter, 100% packet loss).
- `tests/test_api.py` — All FastAPI routes (`/api/overview`, `/api/timeseries/*`, `/api/speedtests`, `/api/clients`, `PATCH /api/clients/{mac}`, `/api/health`, action endpoints) against an isolated temp SQLite DB.

### Live & Manual Verification
1. **Live XE75 Pro Discovery (on this LAN):** Add `DECO_PASSWORD` to `.env`, run `uv run deco-dash discover` against `https://192.168.1.1`, confirm all 3 nodes (**Office**, **Bedroom**, **Kitchen**), client list, WAN IPv4, and CPU/RAM parse cleanly, and confirm clean logout does not lock out the Deco mobile app.
2. **Demo & Live UI Verification:** Run `uv run deco-dash serve --demo` (and live mode), inspect API responses and UI views (charts, SVG topology, client search/alias editing, Poll Now & Run Speedtest actions, zero console errors, zero external CDN requests).
3. **Mac M4 Pro Deployment Check:** Clone/pull onto the Mac M4 Pro, configure `.env`, run `./deploy/install-macos.sh`, and verify `http://<mac-m4-pro>.local:8080` stays healthy across reboots.
