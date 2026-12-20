# Contracts

Shared interfaces and invariants across config, storage, Deco client, collectors, API, UI, CLI, and deployment. Update this file **before** implementing cross-module changes.

## Index

- `## Principles & Safety Invariants`
- `## Config & Environment Contract`
- `## SQLite Schema & Retention Contract`
- `## Deco LuCI Crypto & Client Contract`
- `## Collectors & Scheduler Contract`
- `## REST API & Offline Web UI Contract`
- `## CLI & macOS LaunchAgent Contract`
- `## Phase 2: Multi-Device Monitoring Contract`
- `## Phase 3: OpenTelemetry & Honeycomb Observability Contract`

## Principles & Safety Invariants

- **Runtime:** Python `3.15` (pinned in `.python-version`, `requires-python = ">=3.15"`), managed with `uv`.
- **Single-admin session lock:** TP-Link Deco XE75 Pro firmware allows only one active admin session. Every poll runs strictly serialized: `login -> read -> logout` with `logout()` always inside a `finally` block.
- **No retry storms:** HTTP `403` / session-busy triggers graceful backoff (`DecoSessionBusyError`); invalid credentials halt aggressive retries (`DecoAuthError`); single-endpoint failures degrade gracefully (`DecoEndpointError`).
- **Public-repo hygiene:** `nimeshjm/tplink-dashboard` is public. `DECO_PASSWORD` lives only in gitignored `.env` (`chmod 600`). Logs, tests, issues, and `/api/health` never expose credentials, cookies, or real LAN device identifiers.
- **Offline-first & untrusted text:** UI serves vendored `echarts.min.js` with zero external CDN calls. Router-supplied node nicknames, client names, aliases, and error strings are untrusted free text and must be escaped before DOM insertion.

## Config & Environment Contract

Defined in `src/deco_dash/config.py` via `Settings(BaseSettings)` (`pydantic-settings`), documented in `.env.example`:

| Env Key | Default | Notes / Validation |
|---|---|---|
| `DECO_HOST` | `https://192.168.1.1` | HTTPS-only local gateway |
| `DECO_USERNAME` | `admin` | Router admin username |
| `DECO_PASSWORD` | `""` | Secret; only in gitignored `.env`, redacted in `/api/health` |
| `DECO_VERIFY_SSL` | `false` | Router uses a self-signed certificate |
| `DECO_POLL_INTERVAL_SEC` | `60` | Must validate `>= 15` |
| `DECO_NODE_POLL_EVERY_N` | `2` | Decouples `device_list` & `wan_ipv4` (default 120s) |
| `WAN_PROBE_INTERVAL_SEC` | `30` | Out-of-band ICMP probe loop |
| `WAN_PROBE_TARGETS` | `gateway:192.168.1.1,cloudflare:1.1.1.1,google:8.8.8.8` | Parsed into structured `(name, host)` pairs |
| `SPEEDTEST_INTERVAL_HOURS` | `6` | `0` disables scheduled runs (on-demand only) |
| `DB_PATH` | `data/metrics.db` | SQLite WAL database path |
| `RETENTION_CLIENTS_DAYS` | `30` | Pruning window for `client_snapshots` |
| `RETENTION_METRICS_DAYS` | `90` | Pruning window for router/node/wan/poll_runs |
| `RETENTION_SPEEDTESTS_DAYS` | `365` | Pruning window for `speedtests` |
| `DASHBOARD_HOST` | `0.0.0.0` | LAN bind address |
| `DASHBOARD_PORT` | `8080` | LAN HTTP port |

## SQLite Schema & Retention Contract

Managed in `src/deco_dash/db.py` via `aiosqlite` with pragmas on every open:
- `PRAGMA journal_mode=WAL;`
- `PRAGMA synchronous=NORMAL;`
- `PRAGMA busy_timeout=5000;`

Parameterized SQL queries only (never string interpolation). Composite timestamp + entity indexes on time-series tables.

**Tables (7):**
1. `poll_runs(id, ts, source, status, duration_ms, error_msg)`
2. `router_snapshots(id, ts, cpu_pct, mem_pct, internet_online, wan_ip, wan_gateway, wan_dns1, wan_dns2, wan_type, sys_mode, total_clients, total_down_kbps, total_up_kbps)`
3. `node_snapshots(id, ts, mac, nickname, role, model, hw_ver, fw_ver, ip, status, connection_type, signal_2g, signal_5g, signal_6g, backhaul_speed_mbps, clients_count, raw_json)`
4. `client_snapshots(id, ts, mac, name, ip, connection_type, node_mac, node_name, online, down_kbps, up_kbps, signal_dbm, client_type)`
5. `clients_registry(mac PRIMARY KEY, first_seen_ts, last_seen_ts, last_name, custom_alias, last_ip, client_type)`
6. `wan_probes(id, ts, target_name, target_host, rtt_avg_ms, rtt_min_ms, rtt_max_ms, jitter_ms, packet_loss_pct, ok)`
7. `speedtests(id, ts, backend, server_name, download_mbps, upload_mbps, ping_ms, jitter_ms, packet_loss_pct, status, error_msg)`

**Timestamps, MACs & `MetricsDB` Write API:**
- `ts`, `first_seen_ts`, and `last_seen_ts` store `INTEGER` Unix epoch seconds (default `int(time.time())` when `ts=None`).
- `mac` values written to `node_snapshots`, `client_snapshots`, and `clients_registry` are normalized via `.strip().upper()`; empty, whitespace-only, or `None` `mac` raises `ValueError`.
- `MetricsDB(db_path: Path | str)` supports `connect()`, `close()`, and `async with MetricsDB(...) as db:` (creates parent dirs, sets WAL/NORMAL/`busy_timeout=5000` on every open, initializes schema, serializes writes with `asyncio.Lock`).
- Parameterized write helpers (optional `ts: int | None = None`; returns row `id` for single-row inserts, row count for batch inserts):
  - `insert_poll_run(*, source, status, duration_ms, error_msg=None, ts=None) -> int`
  - `insert_router_snapshot(*, internet_online, cpu_pct=None, mem_pct=None, wan_ip=None, wan_gateway=None, wan_dns1=None, wan_dns2=None, wan_type=None, sys_mode=None, total_clients=0, total_down_kbps=0.0, total_up_kbps=0.0, ts=None) -> int`
  - `insert_node_snapshots(nodes: Sequence[Mapping[str, Any]], *, ts=None) -> int`
  - `insert_client_snapshots(clients: Sequence[Mapping[str, Any]], *, ts=None) -> int` (atomically writes `client_snapshots` and upserts `clients_registry`, preserving `custom_alias`, earliest `first_seen_ts`, latest `last_seen_ts`, and only updating `last_name`/`last_ip`/`client_type` from non-empty/non-whitespace values when `excluded.last_seen_ts >= r.last_seen_ts` or the stored column is empty/`NULL`)
  - `insert_wan_probe(*, target_name, target_host, packet_loss_pct, ok, rtt_avg_ms=None, rtt_min_ms=None, rtt_max_ms=None, jitter_ms=None, ts=None) -> int`
  - `insert_speedtest(*, backend, status, server_name=None, download_mbps=None, upload_mbps=None, ping_ms=None, jitter_ms=None, packet_loss_pct=None, error_msg=None, ts=None) -> int`

**Downsampling & Retention:**
- `1h` / `6h` ranges return raw rows; `24h` / `7d` / `30d` aggregate in SQL into ~240–360 time buckets.
- Hourly pruning enforces `RETENTION_CLIENTS_DAYS` (30d), `RETENTION_METRICS_DAYS` (90d), and `RETENTION_SPEEDTESTS_DAYS` (365d).

## Deco LuCI Crypto & Client Contract

Implemented under `src/deco_dash/deco/`:

- **`crypto.py`:** Pure-Python `cryptography.hazmat` matching verified `tpEncrypt.js` / `encrypt.js` behavior:
  - `generate_aes_key_iv() -> tuple[str, str]` -> random 16-digit ASCII `(key, iv)` using `secrets`.
  - `format_aes_key_string(key: str, iv: str) -> str` -> validates 16-byte ASCII `key`/`iv` and returns `k=<key>&i=<iv>`.
  - `rsa_encrypt_pkcs1v15_hex(plaintext: str | bytes, n_hex: str, e_hex: str, chunk_size: int | None = None) -> str` -> PKCS#1 v1.5 RSA encryption returning concatenated lowercase hex blocks (`key_bytes * 2` hex chars per chunk); defaults `chunk_size` to `key_bytes - 11` (117B for 1024-bit password key, 53B for 512-bit signature key); validates `1 <= chunk_size <= key_bytes - 11` and raises `ValueError` on invalid modulus/exponent/chunk size.
  - `aes_cbc_encrypt_b64(plaintext: str | bytes, key: str | bytes, iv: str | bytes) -> str` / `aes_cbc_decrypt_b64(ciphertext_b64: str, key: str | bytes, iv: str | bytes) -> str` -> AES-128-CBC with PKCS7 padding (16-byte ASCII/raw `key` and `iv`; strict Base64/block-length/padding validation raising `ValueError`).
  - `compute_auth_hash(password: str, username: str = "admin") -> str` -> lowercase 32-char `MD5(username + password)` hex digest (firmware protocol requirement).
  - `build_signature(hash_hex: str, seq: int, data_len: int, aes_key_string: str | None = None) -> str` -> `k=<key>&i=<iv>&h=<hash>&s=<seq + data_len>` when `aes_key_string` is provided (login), or `h=<hash>&s=<seq + data_len>` when `None` (subsequent requests), where `data_len` is `len(data)` of the Base64-encoded ciphertext payload.
- **`models.py`:** Typed Pydantic v2 models (`extra="ignore"`, `model_dump()` keys align 1:1 with `db.py` `insert_*` helpers) and pure defensive normalizers:
  - `SignalBackhaul(NamedTuple)` -> `(signal_2g, signal_5g, signal_6g, connection_type, backhaul_speed_mbps)`.
  - `normalize_mac(value: object) -> str` -> strips, replaces `"-"` with `":"`, uppercases; raises `ValueError` on empty/non-str.
  - `decode_deco_text(value: object) -> str` -> Base64-safe UTF-8 printable decoder (canonical round-trip check; preserves plain text, empty/`None` -> `""`, invalid Base64 never raises).
  - `normalize_percent(value: object) -> float | None` -> handles `0..1` ratios (`* 100`), `0..100` percentages, numeric strings with optional `"%"` suffix; rejects `bool`, non-finite, `< 0`, or `> 100`; rounds to 2 decimals.
  - `parse_signal_and_backhaul(raw: Mapping[str, Any] | None) -> SignalBackhaul` -> parses flexible 2.4/5/6 GHz nested (`signal_level`/`signal`/`rssi`) or flat signal keys, normalizes backhaul `connection_type` (`wired`/`2.4g`/`5g`/`6g`, `+`-joined), and parses `backhaul_speed_mbps` (`Gbps`/`Mbps`/`kbps` unit scaling).
  - `RouterMetrics` (+ `.from_raw(performance=, wan_ipv4=, internet=, sysmode=, clients=)`), `MeshNode` (+ `.from_raw(raw, *, keep_raw=True)`), `ConnectedClient` (+ `.from_raw(raw)`), and `DecoPollResult` (`ts`, `router`, `nodes`, `clients`, `errors`). Normalizers run in `from_raw(...)`, never in `field_validator`s (only idempotent `normalize_mac` runs on `mac`/`node_mac`), preserving lossless `model_dump()` -> `model_validate()` round-trips.
- **`client.py`:** Async context manager `DecoClient`:
  - `login()`: `POST /cgi-bin/luci/;stok=/login?form=keys` -> `form=auth` -> `form=login` (captures `stok` and `sysauth` cookie).
  - `logout()`: always invoked inside `finally` via `/admin/system?form=logout`.
  - Serialized read methods:
    - `get_device_list()` -> `/admin/device?form=device_list`
    - `get_client_list(device_mac="default")` -> `/admin/client?form=client_list`
    - `get_performance()` -> `/admin/network?form=performance`
    - `get_wan_ipv4()` -> `/admin/network?form=wan_ipv4`
    - `get_internet_status()` -> `/admin/network?form=internet`
    - `get_sysmode()` -> `/admin/system?form=sysmode`
  - Exceptions: `DecoSessionBusyError`, `DecoAuthError`, `DecoEndpointError`.
- **`demo.py`:** Realistic simulator (Office main, Bedroom, Kitchen nodes, ~22 wired/Wi-Fi 6E clients, diurnal traffic, occasional spikes) for `--demo` mode and tests.

## Collectors & Scheduler Contract

Implemented under `src/deco_dash/collectors/`:

- **`wan_probe.py`:** Async macOS `ping -c 5 -i 0.2 -W 1000 <host>` runner and pure parser extracting `min`, `avg`, `max`, `stddev` (jitter), and packet loss `%`. Handles healthy, high-jitter, and 100%-loss outputs.
- **`speedtest.py`:** Mutex-guarded runner preventing concurrent tests:
  1. Ookla CLI backend (auto-detected via `shutil.which("speedtest")`): `speedtest --accept-license --accept-gdpr --format=json`.
  2. Built-in Cloudflare HTTP fallback: parallel multi-stream `httpx` download (`speed.cloudflare.com/__down?bytes=25000000`) and upload (`__up`) with latency measurement.
- **`scheduler.py`:** Asyncio supervisor wired into FastAPI `lifespan`:
  - Deco poll loop (`DECO_POLL_INTERVAL_SEC`, default 60s; `device_list` & `wan_ipv4` every `DECO_NODE_POLL_EVERY_N`, default 2).
  - WAN probe loop (`WAN_PROBE_INTERVAL_SEC`, default 30s).
  - Speedtest loop (`SPEEDTEST_INTERVAL_HOURS`, default 6h; disabled when `0`).
  - Hourly retention pruning loop.
  - Rate-limited manual hooks: `trigger_deco_poll()` (min 15s cooldown) and `trigger_speedtest()`.

## REST API & Offline Web UI Contract

Implemented under `src/deco_dash/web/`:

| Method & Path | Purpose |
|---|---|
| `GET /api/overview` | Latest router snapshot, WAN status, 3 mesh nodes, client counts by band/node, latest speedtest, latest WAN RTT, collector health |
| `GET /api/timeseries/router?range=24h` | Downsampled CPU %, memory %, aggregate down/up Mbps, total client count |
| `GET /api/timeseries/nodes?range=24h` | Per-node 2.4/5/6 GHz signal, backhaul speed, client count, online status |
| `GET /api/timeseries/wan?range=24h` | Per-target RTT avg/max, jitter, packet loss % |
| `GET /api/speedtests?range=30d` | Speedtest history list and chart series |
| `GET /api/clients?online_only=false` | Client registry joined with latest snapshot, `custom_alias`, node, band |
| `GET /api/clients/{mac}/history?range=24h` | Single client throughput & presence timeline |
| `PATCH /api/clients/{mac}` | Set or clear friendly `custom_alias` |
| `GET /api/health` | Collector status, recent `poll_runs`, DB size & row counts, **redacted** active config |
| `POST /api/actions/poll` | Immediate Deco poll (rate-limited to 1 per 15s) |
| `POST /api/actions/speedtest` | On-demand speedtest (returns HTTP `202` / running status) |

Static SPA under `src/deco_dash/web/static/` (`index.html`, `styles.css`, `app.js`, `vendor/echarts.min.js`) has **zero** external network calls and escapes all untrusted text.

## CLI & macOS LaunchAgent Contract

Console entry point `deco-dash = "deco_dash.cli:main"` (`typer` + `rich`):
- `deco-dash serve [--demo] [--host 0.0.0.0] [--port 8080]`
- `deco-dash discover [--raw]` — single clean `login -> read all endpoints -> finally: logout()` printing sanitized field schemas (never logs secrets).
- `deco-dash speedtest` — runs one speedtest and persists it to SQLite.
- `deco-dash db-stats` — prints DB file size, row counts, and oldest/newest timestamps per table.

Deployment kit under `deploy/`:
- `com.tplink.deco-dashboard.plist.template` (`RunAtLoad=true`, `KeepAlive=true`, logs under `~/Library/Logs/deco-dashboard/`)
- `install-macos.sh` (detects `uv`, runs `uv sync`, verifies `.env` and enforces `chmod 600 .env`, installs LaunchAgent via `launchctl bootstrap gui/$(id -u)`, checks `/api/health`)
- `uninstall-macos.sh` (cleanly unloads and removes LaunchAgent)

## Phase 2: Multi-Device Monitoring Contract

Planned extension (see `docs/device-monitoring-plan.md`) keeping all Phase 1 Deco contracts unchanged. All device collectors are strictly read-only, use explicit `httpx` `timeout=`, back off gracefully on errors/auth challenges, and never log secrets or real device identifiers.

### Config Keys (`src/deco_dash/config.py`, `.env.example`)

| Env Key | Default | Notes / Validation |
|---|---|---|
| `DEVICE_POLL_INTERVAL_SEC` | `60` | Must validate `>= 30` |
| `RETENTION_DEVICE_METRICS_DAYS` | `90` | Pruning window for `device_metrics` |
| `RETENTION_DEVICE_EVENTS_DAYS` | `90` | Pruning window for `device_events` |
| `DEVICE_INGEST_TOKEN` | `""` | Secret; Bearer token for `POST /api/ingest/device`, redacted in `/api/health` |
| `SONOS_HOSTS` | `""` | Comma-separated LAN hostnames/IPs for local Sonos `:1400` polling |
| `SAMSUNG_TV_HOST` | `""` | LAN hostname/IP for local Tizen `:8001` / UPnP `:9197` polling |
| `SMARTTHINGS_PAT` | `""` | Secret; optional SmartThings Personal Access Token, redacted in `/api/health` |
| `SMARTTHINGS_TV_DEVICE_ID` | `""` | Optional SmartThings device ID for active HDMI input / app |
| `LIEBHERR_API_KEY` | `""` | Secret; optional Liebherr SmartDevice HomeAPI key, redacted in `/api/health` |
| `EUFY_RTSP_HOSTS` | `""` | Comma-separated LAN hostnames/IPs for offline RTSP `:554` probes |
| `EUFY_EMAIL` | `""` | Optional dedicated secondary Eufy account email |
| `EUFY_PASSWORD` | `""` | Secret; optional Eufy account password, redacted in `/api/health` |
| `EUFY_COUNTRY` | `GB` | Eufy API region code |

### SQLite Tables (3 additions in `src/deco_dash/db.py`)

Same WAL pragmas and parameterized-SQL rules as Phase 1:

1. `devices_registry(device_id PRIMARY KEY, category, vendor, model, name, custom_alias, host, mac, source, enabled, first_seen_ts, last_seen_ts, meta_json)` — upserts preserve `custom_alias` and linked `mac`.
2. `device_metrics(id, ts, device_id, metric_key, value_num, value_text, unit)` — composite index `(device_id, metric_key, ts)`.
3. `device_events(id, ts, device_id, event_type, severity, message, raw_json)` — composite index `(device_id, ts)`.

`1h`/`6h` ranges return raw rows; `24h`/`7d`/`30d` aggregate numeric metrics in SQL into ~240–360 time buckets. Hourly pruning enforces `RETENTION_DEVICE_METRICS_DAYS` and `RETENTION_DEVICE_EVENTS_DAYS`.

### Device Collector Protocol (`src/deco_dash/collectors/devices/`)

- **`base.py`:** Typed models `DeviceInfo`, `DeviceMetricPoint`, `DeviceEvent`, `DevicePollResult`, and `DeviceCollector` protocol (`name`, `enabled`, `async collect() -> DevicePollResult`).
- **`sonos.py`:** Local HTTP/UPnP SOAP collector (`:1400/xml/device_description.xml`, `/status/zp`, `AVTransport`, `RenderingControl`).
- **`samsung_tv.py`:** Local `:8001/api/v2/` + optional UPnP `:9197` + optional SmartThings Cloud REST fallback.
- **`liebherr.py`:** Optional Liebherr SmartDevice HomeAPI REST client with graceful auth/rate-limit backoff.
- **`eufy.py`:** Local async TCP/RTSP `:554` `OPTIONS` probe + optional pure-Python read-only Eufy Security client with strict 403/2FA/CAPTCHA backoff.

### REST API Additions (`src/deco_dash/web/app.py`)

| Method & Path | Purpose |
|---|---|
| `POST /api/ingest/device` | Authenticated push ingest (`Authorization: Bearer <DEVICE_INGEST_TOKEN>` via `hmac.compare_digest`; HTTP `503` if unset, `401` if invalid; bounded payload size & per-device rate limit) |
| `GET /api/devices?category=&online_only=` | Registry joined with latest metric values and linked Deco client telemetry (via `mac`) |
| `GET /api/devices/{device_id}/metrics?metric_key=&range=24h` | Raw (`1h`/`6h`) or downsampled (`24h`/`7d`/`30d`) time-series metrics |
| `GET /api/devices/{device_id}/events?limit=50` | Recent discrete device events |
| `PATCH /api/devices/{device_id}` | Set/clear `custom_alias` and optional linked Deco client `mac` |

### Laptop Push Agent (`src/deco_dash/agent.py`)

Console subcommand `deco-dash agent --server <url> --interval <sec> [--once]` using `psutil` + `httpx` (explicit `timeout=`) to push CPU %, RAM %, root disk %, battery %/charging/plugged-in, uptime, and load average to `POST /api/ingest/device` with Bearer `DEVICE_INGEST_TOKEN` (works over LAN or Tailscale).

## Phase 3: OpenTelemetry & Honeycomb Observability Contract

Planned opt-in extension (see `docs/otel-honeycomb-plan.md`) keeping all Phase 1 and Phase 2 contracts self-contained when disabled. Zero Docker, zero Node.js, zero extra daemons, and zero `os.environ` reads outside `src/deco_dash/config.py`.

### Config Keys (`src/deco_dash/config.py`, `.env.example`)

| Env Key | Default | Notes / Validation |
|---|---|---|
| `OTEL_ENABLED` | `false` | Master toggle; SDK stays strictly no-op unless `true` and `HONEYCOMB_API_KEY` is non-empty |
| `HONEYCOMB_API_KEY` | `""` | Secret; sent via `x-honeycomb-team`; empty in `.env.example`, redacted in `/api/health`, guarded deterministically |
| `HONEYCOMB_ENDPOINT` | `https://api.eu1.honeycomb.io` | Must start with `https://` (`https://api.honeycomb.io` for US); SDK appends `/v1/traces` and `/v1/metrics` |
| `HONEYCOMB_DATASET` | `""` | Optional; leave empty for modern Honeycomb Environments; set only for Honeycomb Classic (`x-honeycomb-dataset`) |
| `OTEL_SERVICE_NAME` | `deco-dash` | OTel `service.name` resource attribute |
| `OTEL_ENVIRONMENT` | `home-lan` | OTel `deployment.environment.name` resource attribute |
| `OTEL_EXPORT_INTERVAL_SEC` | `60` | Periodic metric export interval; must validate `>= 15` |
| `OTEL_EXPORT_TIMEOUT_SEC` | `5` | Bounded OTLP HTTP export timeout; must validate `1..30` |
| `OTEL_EXPORT_IN_DEMO` | `false` | Export stays disabled in `--demo` mode unless explicitly `true` |

### Telemetry Module (`src/deco_dash/telemetry.py`)

- `init_telemetry(settings: Settings, *, demo_mode: bool = False) -> bool` — configures `TracerProvider` and `MeterProvider` programmatically from `Settings` (strict no-op when disabled, key unset, or `demo_mode=True` without `OTEL_EXPORT_IN_DEMO`).
- `shutdown_telemetry(timeout_sec: float = 5.0) -> None` — bounded flush/shutdown invoked in FastAPI `lifespan`.
- `get_tracer(name: str)` / `get_meter(name: str)` — return OTel tracer/meter (no-op when inactive).
- `sanitize_attributes(attrs: Mapping[str, Any]) -> dict[str, Any]` — strips secret keys/headers (`authorization`, `cookie`, `set-cookie`, `x-honeycomb-team`, `deco_password`, `sysauth`, `stok`, API keys/tokens).
- `telemetry_health_status() -> dict[str, Any]` — returns redacted runtime status for `/api/health`.
- **Transport:** Direct OTLP/HTTP (`http/protobuf`) to `<HONEYCOMB_ENDPOINT>/v1/traces` and `/v1/metrics` with `x-honeycomb-team` (plus `x-honeycomb-dataset` only if non-empty). `BatchSpanProcessor` uses `max_queue_size=2048`, `schedule_delay_millis=5000`, `max_export_batch_size=512`, `export_timeout_millis=timeout*1000`. Export failures are caught, counted in memory, and never raised to callers.

### Span, Metric & Health Contract

- **Spans:** `http.server` (FastAPI, excluding `/static/*`), `db.operation` (`db.system=sqlite`, `db.operation.name`, `db.rows_affected` — never raw parameter values), `deco.poll_cycle` with child spans `deco.luci.login`, `deco.luci.read.<form>`, `deco.luci.logout`, `wan.probe_cycle` / `wan.probe.target`, `speedtest.run`, `device.poll_cycle`, and `device.ingest`.
- **Metrics:**
  - Router: `deco.router.cpu_pct`, `deco.router.mem_pct`, `deco.router.clients_total`, `deco.router.down_kbps`, `deco.router.up_kbps`.
  - Nodes (`node.nickname`, `node.role`, `node.connection_type`): `deco.node.signal_dbm` (`wifi.band`), `deco.node.backhaul_mbps`, `deco.node.clients_count`, `deco.node.online`.
  - WAN (`wan.target.name`, `wan.target.host`): `deco.wan.rtt_avg_ms`, `deco.wan.jitter_ms`, `deco.wan.packet_loss_pct`, `deco.wan.ok`.
  - Speedtest (`speedtest.backend`): `deco.speedtest.download_mbps`, `deco.speedtest.upload_mbps`, `deco.speedtest.ping_ms`.
  - Devices (`device.id`, `device.category`, `device.vendor`, `metric.key`): `deco.device.metric_value`, `deco.device.events_total`.
  - Operational: `deco.collector.runs_total` (`source`, `status`), `deco.collector.duration_ms` (histogram), `deco.ingest.requests_total` (`status`, `category`).
- **`GET /api/health` (`observability` object):** `{enabled, active, endpoint_host, service_name, api_key_configured, export_errors, last_export_ok_ts}` (never includes `HONEYCOMB_API_KEY`).
- **CLI:** `deco-dash otel-check` sends one diagnostic span and metric point when active and prints redacted export status (exits cleanly with a clear message when disabled).
