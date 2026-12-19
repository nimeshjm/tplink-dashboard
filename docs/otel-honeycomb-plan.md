# Phase 3: OpenTelemetry & Honeycomb Observability Plan

Extends `tplink-dashboard` with opt-in, offline-resilient **OpenTelemetry (OTel)** observability exporting **application traces, wide collector events, and domain/operational metrics** directly to **Honeycomb (EU default: `https://api.eu1.honeycomb.io`)** via **OTLP/HTTP (`http/protobuf`)**.

Built strictly in pure Python 3.15 (`uv`) with zero Docker, zero Node.js, and zero extra daemons. Phase 1 (`#3`–`#14`) and Phase 2 (`#15`–`#23`) stay self-contained and fully functional with `OTEL_ENABLED=false`.

## 1. Signals & Telemetry Coverage

| Source | Spans / Wide Attributes | OTel Metrics | Offline Behavior |
|---|---|---|---|
| **FastAPI HTTP** | `http.server` request spans (excludes `/static/*`; redacts `Authorization`, `Cookie`, `Set-Cookie`, `x-honeycomb-team`) | Request duration & status via OTel HTTP semantics | Local LAN responses never wait on export |
| **Deco LuCI & Router** | `deco.poll_cycle` wide span (`cpu_pct`, `mem_pct`, `clients_total`, `down_kbps`, `up_kbps`, `wan.online`, `backoff_sec`) + child spans `deco.luci.login`, `deco.luci.read.<form>`, `deco.luci.logout` (`http_status`, `error_type`) | `deco.router.cpu_pct`, `mem_pct`, `clients_total`, `down_kbps`, `up_kbps`; `deco.collector.runs_total`, `duration_ms` | `finally: logout()` unaffected; export fails quietly |
| **Mesh Nodes** | Node counts and status on `deco.poll_cycle` | `deco.node.signal_dbm` (`wifi.band`), `backhaul_mbps`, `clients_count`, `online` (`node.nickname`, `node.role`, `node.connection_type`) | Buffered in memory up to queue cap, then dropped safely |
| **WAN ICMP Probes** | `wan.probe_cycle` / `wan.probe.target` (`target.name`, `target.host`, `rtt_avg_ms`, `rtt_max_ms`, `jitter_ms`, `packet_loss_pct`, `ok`) | `deco.wan.rtt_avg_ms`, `jitter_ms`, `packet_loss_pct`, `ok` | Probes continue locally during ONT outage |
| **Speedtests** | `speedtest.run` (`backend`, `server`, `download_mbps`, `upload_mbps`, `ping_ms`, `status`) | `deco.speedtest.download_mbps`, `upload_mbps`, `ping_ms` | Recorded locally in SQLite regardless of OTLP |
| **SQLite WAL** | `db.operation` (`db.system=sqlite`, `db.operation.name`, `db.rows_affected` — never raw parameter values) | Latency via span durations | Zero blocking impact on SQLite writes |
| **Phase 2 Devices & Ingest** | `device.poll_cycle` per collector (`sonos`, `samsung_tv`, `liebherr`, `eufy`) & `device.ingest` (`device.id`, `category`, `source`, `metrics_count`, `events_count`) | `deco.device.metric_value`, `deco.device.events_total`, `deco.ingest.requests_total` | Server-only export; push clients hold no Honeycomb key |

> [!NOTE]
> **Honeycomb EU Modern Environments & Volume:** Send `x-honeycomb-team` only; modern environments route traces by `service.name` (`deco-dash`) and metrics to the managed `Metrics` dataset. Leave `HONEYCOMB_DATASET` empty unless using Honeycomb Classic. At default intervals, estimated volume is **~350k–650k events/month**, well inside Honeycomb's 20M/month free tier.

## 2. Architecture

```mermaid
flowchart LR
    subgraph Local["Home LAN Sources"]
        Deco["Deco XE75 Pro\n(60s/120s serialized)"]
        WAN["WAN ICMP Probes\n(30s)"]
        Speed["Speedtest\n(6h / on-demand)"]
        Devices["Phase 2 Devices +\nLaptop/Android Push"]
    end

    subgraph Mac["Mac M4 Pro — deco-dash (Python 3.15, launchd)"]
        API["FastAPI + Lifespan\n(OTel Request Spans)"]
        Sched["Async Scheduler\n(Collector Spans + Wide Events)"]
        DB[("SQLite WAL\ndata/metrics.db")]
        Tel["telemetry.py\nTracerProvider + MeterProvider\nSecret Scrubber + Bounded Queues"]

        API <--> DB
        Sched --> DB
        API --> Tel
        Sched --> Tel
    end

    subgraph HC["Honeycomb Cloud (Opt-In, Offline-Safe)"]
        Traces["POST /v1/traces\n(OTLP/HTTP protobuf)"]
        Metrics["POST /v1/metrics\n(OTLP/HTTP protobuf)"]
    end

    Deco --> Sched
    WAN --> Sched
    Speed --> Sched
    Devices --> Sched
    Devices --> API
    Tel -. "x-honeycomb-team\n5s timeout, non-blocking" .-> Traces
    Tel -. "x-honeycomb-team\n60s periodic, non-blocking" .-> Metrics
```

## 3. Security, Privacy & Offline Invariants

- **Deterministic secret guards:** Extend `scripts/check_guardrails.py` (`SECRET_IDENT_RE`, `.env.example` empty-secret check), `.agents/hooks/guard-owner-actions.sh` (`re_secret_var`), and `scripts/test_guardrails.py` to protect `HONEYCOMB_API_KEY` and `OTEL_EXPORTER_OTLP_HEADERS`.
- **Centralized config:** All 9 `OTEL_*` / `HONEYCOMB_*` keys live in `src/deco_dash/config.py` (`Settings`) and are passed programmatically to the OTel SDK (zero `os.environ` / `os.getenv` elsewhere).
- **Mac-only credentials:** `HONEYCOMB_API_KEY` lives strictly in gitignored `.env` (`chmod 600`) on the Mac M4 Pro. Phase 2 laptop agents and Android webhooks authenticate only with `DEVICE_INGEST_TOKEN`.
- **Attribute privacy:** `sanitize_attributes()` strips credentials, cookies, `stok`, `Authorization`, and `x-honeycomb-team`. LAN device names, node nicknames, and LAN IPs are allowed in private Honeycomb telemetry, never in repo code, tests, logs, or issues.
- **No-op defaults & bounded offline export:** `OTEL_ENABLED=false` and `OTEL_EXPORT_IN_DEMO=false` by default. When active, `BatchSpanProcessor` (`max_queue_size=2048`, `schedule_delay_millis=5000`, `max_export_batch_size=512`, `export_timeout_millis=timeout*1000`) and `PeriodicExportingMetricReader` catch export failures, update in-memory counters for redacted `/api/health`, and never raise into collectors or HTTP handlers.
- **Python 3.15 wheel check:** `opentelemetry-exporter-otlp-proto-http` avoids `grpcio`. During Slice 3.2 (`#25`), `uv sync` verifies prebuilt `protobuf` wheels on Python 3.15; fall back to `opentelemetry-exporter-otlp-json-http` only if `protobuf` lacks compatible wheels.

## 4. Sequencing & Vertical-Slice Map

Each Phase 3 slice stays within `<= 300` changed lines and `<= 8` files (excluding `uv.lock`, vendored assets, and deleted files):

| Order | Issue | Title | Risk | Depends on |
|---|---|---|---|---|
| 1 | `#24` | Extend guardrails, `config.py`, and `.env.example` for OTel/Honeycomb observability | `risk:high` | `#3` |
| 2 | `#25` | Implement core OTel SDK and Honeycomb OTLP/HTTP exporter module (`telemetry.py`) | `risk:high` | `#24` |
| 3 | `#26` | Instrument FastAPI, SQLite, Deco LuCI client, and scheduler with OTel traces and `/api/health` status | `risk:high` | `#10`, `#12`, `#25` |
| 4 | `#27` | Emit Phase 1 domain OTel metrics, wide events, and add `deco-dash otel-check` CLI | `risk:low` | `#14`, `#26` |
| 5 | `#28` | Instrument Phase 2 device collectors and `/api/ingest/device` and add Honeycomb guide | `risk:low` | `#21`, `#27` |

See `docs/backlog.md` for full slice summaries and `CONTRACTS.md` (`## Phase 3: OpenTelemetry & Honeycomb Observability Contract`) for shared interfaces.

## 5. Owner-Only Live Setup Notes

After Slices 3.1–3.4 (`#24`–`#27`) land:

1. Create a Honeycomb **EU** Ingest API Key (with `Send Events` and `Create Datasets` permissions).
2. Add `OTEL_ENABLED=true` and `HONEYCOMB_API_KEY=<key>` to gitignored `.env` (`chmod 600 .env`) on the Mac M4 Pro. (Set `HONEYCOMB_ENDPOINT=https://api.honeycomb.io` only if using US.)
3. Run `uv run deco-dash otel-check` to send one diagnostic span and metric point; confirm trace arrival under service `deco-dash` and metric arrival under `Metrics`.
4. Confirm `GET /api/health` reports `observability.active: true` with `api_key_configured: true` and zero secret exposure, and verify that disconnecting WAN does not stall local LAN UI rendering or Deco polling.
