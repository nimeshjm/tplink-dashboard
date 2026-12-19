# Phase 2: Multi-Device Monitoring Plan

Extends `tplink-dashboard` beyond the core TP-Link Deco XE75 Pro mesh (`#3`–`#14`) to monitor household appliances, media devices, security devices, laptops, and mobile devices using a **hybrid local-first** architecture built strictly in pure Python 3.15 (`uv`) with zero Node.js and zero Docker.

Phase 1 (`#3`–`#14`) remains unchanged and delivers the core Deco MVP first.

## 1. Goal & Device Coverage

| Device Group | Collection Mode | Protocol / Endpoints | Key Metrics & Events | Offline Behavior |
|---|---|---|---|---|
| **Sonos Play:1** | 100% local LAN (zero auth) | HTTP/UPnP SOAP on `:1400` (`/xml/device_description.xml`, `/status/zp`, `AVTransport`, `RenderingControl`) | Online state, playback state (`PLAYING`/`PAUSED`/`STOPPED`), current track/station, volume %, mute, room, firmware | Full telemetry offline |
| **Samsung QN700B TV (Tizen)** | Hybrid (local + optional cloud) | Local `:8001/api/v2/` + optional UPnP DMR `:9197`; optional SmartThings Cloud REST (`SMARTTHINGS_PAT`, `SMARTTHINGS_TV_DEVICE_ID`) | Local: `PowerState`, model, OS, `networkType`, resolution, volume/mute. Cloud: active HDMI input (`mediaInputSource`), active app | Falls back to local-only |
| **Liebherr Fridge** | Optional vendor cloud API | Official Liebherr SmartDevice HomeAPI REST (`LIEBHERR_API_KEY` from app Beta HomeAPI) | Per-zone current temp & setpoint (fridge, freezer, BioFresh/IceMaker), active modes (`SuperCool`, `SuperFrost`, `NightMode`, `PartyMode`), door-open & temp alarms | Gracefully degraded; disabled when key unset |
| **Eufy Doorbell, Chime & 2 Cameras** | Hybrid (local RTSP probe + optional cloud/P2P API) | Local TCP/RTSP `:554` `OPTIONS` probe (`EUFY_RTSP_HOSTS`, zero auth); optional pure-Python Eufy Security API (`EUFY_EMAIL`, `EUFY_PASSWORD`, `EUFY_COUNTRY`) | RTSP reachability; battery %, charging, Wi-Fi/P2P signal, temp, firmware, HomeBase/chime online state, storage %, guard mode, chime volume, motion/ring events | RTSP probe stays online offline; cloud API backs off cleanly |
| **Windows & macOS Laptops** | Lightweight push agent | `deco-dash agent` (`psutil` + `httpx`) posting to `POST /api/ingest/device` with Bearer `DEVICE_INGEST_TOKEN` | CPU %, RAM %, root disk %, battery %/charging/plugged-in, uptime, load average (works over LAN or Tailscale) | Local LAN continues; Tailscale queues/backs off when unreachable |
| **Samsung Mobiles & Tablets** | Agentless + optional webhook | Phase 1 Deco router telemetry (joined via `mac`), plus optional Tasker / MacroDroid / Termux POST to `POST /api/ingest/device` | Presence, roaming mesh node, Wi-Fi band, signal dBm, down/up kbps; optional battery %, charging, storage % | Router telemetry stays online offline |

> [!NOTE]
> **Eufy account isolation:** Use a dedicated secondary Eufy account with shared read access for `EUFY_EMAIL` / `EUFY_PASSWORD` so automated polling never logs out your primary mobile app.

## 2. Architecture

```mermaid
flowchart LR
    subgraph Local["Local LAN Sources (offline-capable)"]
        Sonos["Sonos Play:1\nUPnP/HTTP :1400"]
        TVLocal["Samsung QN700B\nTizen :8001 / UPnP :9197"]
        RTSP["Eufy RTSP\nTCP :554 OPTIONS"]
    end

    subgraph Cloud["Optional Vendor Cloud APIs"]
        Liebherr["Liebherr SmartDevice\nHomeAPI"]
        ST["SmartThings REST\nHDMI / Active App"]
        EufyAPI["Eufy Security API\n(read-only, backoff)"]
    end

    subgraph Push["Push Telemetry (LAN / Tailscale)"]
        Laptops["Windows & macOS\ndeco-dash agent"]
        Android["Samsung Mobiles/Tablets\nOptional Webhook"]
    end

    subgraph Host["Mac M4 Pro (deco-dash)"]
        Sched["Async Scheduler\n(FastAPI Lifespan)"]
        Ingest["POST /api/ingest/device\n(Bearer + Rate Limit)"]
        DB[("SQLite WAL\ndevices_registry\ndevice_metrics\ndevice_events")]
        API["FastAPI REST API\n/api/devices/*"]
        UI["Offline Dark-Mode SPA\n(Vendored ECharts)"]

        Sched --> DB
        Ingest --> DB
        DB <--> API
        API --> UI
    end

    Sonos --> Sched
    TVLocal --> Sched
    RTSP --> Sched
    Liebherr -.-> Sched
    ST -.-> Sched
    EufyAPI -.-> Sched
    Laptops --> Ingest
    Android -.-> Ingest
```

## 3. Security & Guardrail Invariants

- **Deterministic secret guards:** Extend `scripts/check_guardrails.py` (`SECRET_IDENT_RE`, `.env.example` empty-secret checks), `.agents/hooks/guard-owner-actions.sh` (`re_secret_var`), and `scripts/test_guardrails.py` to protect `LIEBHERR_API_KEY`, `SMARTTHINGS_PAT`, `EUFY_PASSWORD`, and `DEVICE_INGEST_TOKEN`.
- **Authenticated ingest:** `POST /api/ingest/device` validates Bearer `DEVICE_INGEST_TOKEN` with `hmac.compare_digest`, returns HTTP `503` when the token is unset, returns HTTP `401` on invalid credentials, and enforces payload size and per-device rate limits.
- **Read-only collectors & graceful backoff:** Every collector is strictly read-only, passes an explicit `timeout=` to `httpx`, backs off on HTTP `401`/`403`/`429`/2FA/CAPTCHA or network failure (zero retry storms), and never impacts the Phase 1 Deco polling loop.
- **Redaction & public-repo hygiene:** `/api/health` redacts all new secrets. Documentation, tests, logs, commits, and issues never contain real MAC addresses, serials, device UUIDs, credentials, or personal LAN IPs.
- **Untrusted text safety:** Device names, room names, track titles, app names, and event messages are escaped before DOM insertion (`textContent` / `escapeHtml()`).

## 4. Sequencing & Vertical-Slice Map

Each Phase 2 slice targets `<= 300` changed lines and `<= 8` files (excluding `uv.lock`, vendored assets, and deleted files) and layers cleanly on top of Phase 1 (`#3`–`#14`).

| Order | Issue | Title | Risk | Depends on |
|---|---|---|---|---|
| 1 | `#15` | Extend guardrails, `config.py`, and `.env.example` for Phase 2 device monitoring | `risk:high` | `#3` |
| 2 | `#16` | Add generic `devices_registry`, `device_metrics`, and `device_events` SQLite tables and queries | `risk:high` | `#9`, `#15` |
| 3 | `#17` | Implement local Sonos Play:1 UPnP/HTTP metrics collector | `risk:low` | `#16` |
| 4 | `#18` | Implement Samsung QN700B TV collector (local Tizen/UPnP + optional SmartThings Cloud) | `risk:low` | `#16` |
| 5 | `#19` | Implement Liebherr SmartDevice HomeAPI fridge metrics collector | `risk:low` | `#16` |
| 6 | `#20` | Implement Eufy Security collector (local RTSP probe + pure-Python API with backoff) | `risk:high` | `#16` |
| 7 | `#21` | Add `/api/ingest/device`, `/api/devices/*` REST APIs, and scheduler wiring | `risk:high` | `#12`, `#16`, `#17`, `#18`, `#19`, `#20` |
| 8 | `#22` | Build Windows/macOS laptop push agent and Samsung Android webhook guide | `risk:low` | `#21` |
| 9 | `#23` | Add Devices overview, ECharts metric timelines, and event feed to offline SPA | `risk:low` | `#13`, `#21` |

See `docs/backlog.md` for full slice summaries and `CONTRACTS.md` (`## Phase 2: Multi-Device Monitoring Contract`) for shared schemas and APIs.

## 5. Owner-Only Live Setup Notes

After the corresponding slices land, configure secrets strictly inside gitignored `.env` (`chmod 600`):

1. **Liebherr fridge:** Open the Liebherr SmartDevice app -> Settings -> Beta features -> HomeAPI -> generate an API key and set `LIEBHERR_API_KEY`.
2. **Samsung QN700B TV (optional cloud fields):** Set `SAMSUNG_TV_HOST=<tv-ip>`. To also pull active HDMI input and app name, create a Samsung SmartThings Personal Access Token (`SMARTTHINGS_PAT`) and copy the TV's device ID (`SMARTTHINGS_TV_DEVICE_ID`).
3. **Sonos Play:1:** Set `SONOS_HOSTS=<sonos-ip>` (comma-separated if adding more rooms).
4. **Eufy Security:** Set `EUFY_RTSP_HOSTS=<camera-ip>` for offline RTSP checks. Optionally create a dedicated secondary Eufy account shared with your main account and set `EUFY_EMAIL`, `EUFY_PASSWORD`, and `EUFY_COUNTRY`.
5. **Laptop push agents & Android webhooks:** Generate a random `DEVICE_INGEST_TOKEN` (e.g. `openssl rand -hex 32`), put it in `.env`, then install `deco-dash agent` as a macOS LaunchAgent or Windows Task Scheduler task (or configure Tasker/MacroDroid webhook POSTs) targeting `http://<mac-m4-pro>.local:8080/api/ingest/device` (or Tailscale IP).
