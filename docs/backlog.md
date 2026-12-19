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
   - Files: `pyproject.toml`, `uv.lock`, `.gitignore`, `.env.example`, `src/deco_dash/__init__.py`, `src/deco_dash/config.py`, `tests/test_config.py`.
   - Acceptance: `requires-python = ">=3.15"`, console script `deco-dash = "deco_dash.cli:main"`, runtime & dev deps per `PLAN.md`, `.gitignore` excludes `.env`/`data/*.db*`/`.venv/`, `.env.example` documents all 15 keys, `Settings` validates `DECO_POLL_INTERVAL_SEC >= 15` and parses `WAN_PROBE_TARGETS`.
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
