# Architecture

Self-contained Python 3.15 monitoring service (`deco-dash`): one FastAPI process with an async background scheduler, one SQLite WAL database (`data/metrics.db`), and a static dark-mode SPA served over the LAN. Run as a macOS `launchd` LaunchAgent on a Mac M4 Pro.

## Module map (`src/deco_dash/`)

- `config.py` — typed `Settings(BaseSettings)` (`pydantic-settings`), validation (`DECO_POLL_INTERVAL_SEC >= 15`), `WAN_PROBE_TARGETS` parser.
- `db.py` — async SQLite (`aiosqlite`) WAL setup, 7-table schema, snapshot writes, downsampled read queries, `clients_registry` alias updates, hourly retention pruning.
- `cli.py` — `typer` + `rich` console script (`serve`, `discover`, `speedtest`, `db-stats`).
- `deco/crypto.py` — pure-Python `cryptography.hazmat` implementation matching XE75 Pro `tpEncrypt.js` / `encrypt.js` (1024-bit password RSA, 512-bit 53-byte chunked signature RSA, AES-128-CBC PKCS7).
- `deco/models.py` — typed Pydantic/dataclass models (`RouterMetrics`, `MeshNode`, `ConnectedClient`, `DecoPollResult`) and defensive field/Base64 normalizers.
- `deco/client.py` — async context manager `DecoClient`: serialized `login -> read -> finally: logout()`, 6 LuCI read endpoints, `DecoSessionBusyError`, `DecoAuthError`, `DecoEndpointError`.
- `deco/demo.py` — realistic simulator (Office main, Bedroom, Kitchen nodes, ~22 clients, diurnal traffic, spikes) for `--demo` mode and tests.
- `collectors/wan_probe.py` — async macOS `ping -c 5 -i 0.2 -W 1000` runner and pure parser (`min`, `avg`, `max`, `stddev`, packet loss).
- `collectors/speedtest.py` — mutex-guarded 1 Gbps runner: auto-detected Ookla `speedtest` CLI, built-in multi-stream Cloudflare HTTP fallback.
- `collectors/scheduler.py` — asyncio supervisor wired into FastAPI `lifespan`, rate-limited manual trigger hooks.
- `web/app.py` — FastAPI REST API (`/api/*`) + static file serving + redacted `/api/health`.
- `web/static/` — `index.html`, `styles.css`, `app.js`, and vendored `vendor/echarts.min.js`.

Deployment kit lives in `deploy/` (`com.tplink.deco-dashboard.plist.template`, `install-macos.sh`, `uninstall-macos.sh`). Tests live in `tests/`.

## Data flow

FastAPI `lifespan` starts `scheduler.py`:
- **Deco poll loop** (60s default): strictly serialized `login -> read -> finally: logout()` against `https://192.168.1.1`. `performance` and `client_list` run every cycle; heavier `device_list` and `wan_ipv4` run every `DECO_NODE_POLL_EVERY_N` cycles (default 2 / 120s).
- **WAN probe loop** (30s default): out-of-band ICMP `ping` to `gateway:192.168.1.1`, `cloudflare:1.1.1.1`, `google:8.8.8.8`. Zero load on Deco LuCI API.
- **Speedtest loop** (6h default; `0` disables): mutex-guarded Ookla CLI or Cloudflare HTTP fallback.
- **Retention loop** (hourly): prunes expired rows per retention windows.

All collectors persist to SQLite WAL (`data/metrics.db`); FastAPI reads SQLite and serves the offline SPA.

## SQLite tables (`db.py`)

`poll_runs`, `router_snapshots`, `node_snapshots`, `client_snapshots`, `clients_registry` (preserves user `custom_alias` across snapshots), `wan_probes`, `speedtests`. Composite timestamp + entity indexes keep time-series queries fast; `24h`/`7d`/`30d` aggregate into ~240–360 SQL buckets.

## Scheduler invariants

- Never run concurrent Deco admin sessions (always serialize behind a lock).
- Always release the session lock via `logout()` in a `finally` block.
- Back off gracefully on HTTP `403` / session-busy or auth failures; never retry-storm.
- Rate-limit manual Deco polls to at most 1 per 15 seconds.
- Guard speedtests with a mutex so scheduled and manual runs never overlap.
