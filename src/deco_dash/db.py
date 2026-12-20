"""Async SQLite WAL storage schema and parameterized snapshot write helpers."""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import aiosqlite

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS poll_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    source TEXT NOT NULL,
    status TEXT NOT NULL,
    duration_ms REAL NOT NULL,
    error_msg TEXT
);

CREATE TABLE IF NOT EXISTS router_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    cpu_pct REAL,
    mem_pct REAL,
    internet_online INTEGER NOT NULL,
    wan_ip TEXT,
    wan_gateway TEXT,
    wan_dns1 TEXT,
    wan_dns2 TEXT,
    wan_type TEXT,
    sys_mode TEXT,
    total_clients INTEGER NOT NULL,
    total_down_kbps REAL NOT NULL,
    total_up_kbps REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS node_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    mac TEXT NOT NULL,
    nickname TEXT NOT NULL,
    role TEXT,
    model TEXT,
    hw_ver TEXT,
    fw_ver TEXT,
    ip TEXT,
    status TEXT,
    connection_type TEXT,
    signal_2g REAL,
    signal_5g REAL,
    signal_6g REAL,
    backhaul_speed_mbps REAL,
    clients_count INTEGER NOT NULL DEFAULT 0,
    raw_json TEXT
);

CREATE TABLE IF NOT EXISTS client_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    mac TEXT NOT NULL,
    name TEXT NOT NULL,
    ip TEXT,
    connection_type TEXT,
    node_mac TEXT,
    node_name TEXT,
    online INTEGER NOT NULL,
    down_kbps REAL NOT NULL,
    up_kbps REAL NOT NULL,
    signal_dbm REAL,
    client_type TEXT
);

CREATE TABLE IF NOT EXISTS clients_registry (
    mac TEXT PRIMARY KEY,
    first_seen_ts INTEGER NOT NULL,
    last_seen_ts INTEGER NOT NULL,
    last_name TEXT NOT NULL,
    custom_alias TEXT,
    last_ip TEXT,
    client_type TEXT
);

CREATE TABLE IF NOT EXISTS wan_probes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    target_name TEXT NOT NULL,
    target_host TEXT NOT NULL,
    rtt_avg_ms REAL,
    rtt_min_ms REAL,
    rtt_max_ms REAL,
    jitter_ms REAL,
    packet_loss_pct REAL NOT NULL,
    ok INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS speedtests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    backend TEXT NOT NULL,
    server_name TEXT,
    download_mbps REAL,
    upload_mbps REAL,
    ping_ms REAL,
    jitter_ms REAL,
    packet_loss_pct REAL,
    status TEXT NOT NULL,
    error_msg TEXT
);

CREATE INDEX IF NOT EXISTS idx_poll_runs_source_ts ON poll_runs (source, ts);
CREATE INDEX IF NOT EXISTS idx_poll_runs_ts ON poll_runs (ts);
CREATE INDEX IF NOT EXISTS idx_router_snapshots_ts ON router_snapshots (ts);
CREATE INDEX IF NOT EXISTS idx_node_snapshots_mac_ts ON node_snapshots (mac, ts);
CREATE INDEX IF NOT EXISTS idx_node_snapshots_ts ON node_snapshots (ts);
CREATE INDEX IF NOT EXISTS idx_client_snapshots_mac_ts ON client_snapshots (mac, ts);
CREATE INDEX IF NOT EXISTS idx_client_snapshots_ts ON client_snapshots (ts);
CREATE INDEX IF NOT EXISTS idx_clients_registry_last_seen ON clients_registry (last_seen_ts);
CREATE INDEX IF NOT EXISTS idx_wan_probes_target_ts ON wan_probes (target_name, ts);
CREATE INDEX IF NOT EXISTS idx_wan_probes_ts ON wan_probes (ts);
CREATE INDEX IF NOT EXISTS idx_speedtests_ts ON speedtests (ts);
"""

_SQL_POLL = """
INSERT INTO poll_runs (ts, source, status, duration_ms, error_msg)
VALUES (?, ?, ?, ?, ?)
"""

_SQL_ROUTER = """
INSERT INTO router_snapshots (
    ts, cpu_pct, mem_pct, internet_online, wan_ip, wan_gateway,
    wan_dns1, wan_dns2, wan_type, sys_mode, total_clients,
    total_down_kbps, total_up_kbps
)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

_SQL_NODE = """
INSERT INTO node_snapshots (
    ts, mac, nickname, role, model, hw_ver, fw_ver, ip, status,
    connection_type, signal_2g, signal_5g, signal_6g,
    backhaul_speed_mbps, clients_count, raw_json
)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

_SQL_CLIENT = """
INSERT INTO client_snapshots (
    ts, mac, name, ip, connection_type, node_mac, node_name,
    online, down_kbps, up_kbps, signal_dbm, client_type
)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

_SQL_REG = """
INSERT INTO clients_registry AS r (
    mac, first_seen_ts, last_seen_ts, last_name, custom_alias, last_ip, client_type
)
VALUES (?, ?, ?, ?, NULL, NULLIF(?, ''), NULLIF(?, ''))
ON CONFLICT(mac) DO UPDATE SET
    first_seen_ts = MIN(r.first_seen_ts, excluded.first_seen_ts),
    last_seen_ts = MAX(r.last_seen_ts, excluded.last_seen_ts),
    last_name = CASE
        WHEN excluded.last_name != ''
            AND (excluded.last_seen_ts >= r.last_seen_ts OR r.last_name = '')
        THEN excluded.last_name
        ELSE r.last_name
    END,
    last_ip = CASE
        WHEN excluded.last_ip IS NOT NULL
            AND (
                excluded.last_seen_ts >= r.last_seen_ts
                OR r.last_ip IS NULL
                OR r.last_ip = ''
            )
        THEN excluded.last_ip
        ELSE r.last_ip
    END,
    client_type = CASE
        WHEN excluded.client_type IS NOT NULL
            AND (
                excluded.last_seen_ts >= r.last_seen_ts
                OR r.client_type IS NULL
                OR r.client_type = ''
            )
        THEN excluded.client_type
        ELSE r.client_type
    END
"""

_SQL_WAN = """
INSERT INTO wan_probes (
    ts, target_name, target_host, rtt_avg_ms, rtt_min_ms,
    rtt_max_ms, jitter_ms, packet_loss_pct, ok
)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

_SQL_SPEED = """
INSERT INTO speedtests (
    ts, backend, server_name, download_mbps, upload_mbps,
    ping_ms, jitter_ms, packet_loss_pct, status, error_msg
)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


def _epoch_ts(ts: int | None) -> int:
    return int(time.time()) if ts is None else ts


def _normalize_mac(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("MAC address must be a non-empty string")
    normalized = value.strip().upper()
    if not normalized:
        raise ValueError("MAC address must be a non-empty string")
    return normalized


def _optional_mac(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("MAC address must be a string or None")
    normalized = value.strip().upper()
    return normalized or None


def _strip_or_none(value: object) -> str | None:
    if value is None:
        return None
    return str(value).strip() or None


def _coalesce_str(value: object) -> str:
    return "" if value is None else str(value)


def _coalesce_int(value: int | float | str | None, default: int = 0) -> int:
    return default if value is None else int(value)


def _coalesce_float(value: int | float | str | None, default: float = 0.0) -> float:
    return default if value is None else float(value)


class MetricsDB:
    """SQLite WAL database handle with serialized parameterized write helpers."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self._conn: aiosqlite.Connection | None = None
        self._write_lock = asyncio.Lock()

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("MetricsDB is not connected")
        return self._conn

    async def connect(self) -> None:
        if self._conn is not None:
            return
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = await aiosqlite.connect(self.db_path)
        try:
            conn.row_factory = aiosqlite.Row
            await conn.execute("PRAGMA journal_mode=WAL;")
            await conn.execute("PRAGMA synchronous=NORMAL;")
            await conn.execute("PRAGMA busy_timeout=5000;")
            await conn.executescript(SCHEMA_SQL)
            await conn.commit()
        except BaseException:
            with contextlib.suppress(Exception):
                await asyncio.shield(conn.close())
            raise
        self._conn = conn

    async def close(self) -> None:
        if self._conn is not None:
            conn, self._conn = self._conn, None
            await conn.close()

    async def __aenter__(self) -> MetricsDB:
        await self.connect()
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    async def _exec(self, ops: Sequence[tuple[str, Sequence[tuple[Any, ...]]]]) -> int:
        async with self._write_lock:
            conn = self.conn
            try:
                row_id = 0
                for sql, rows in ops:
                    if len(rows) == 1:
                        async with conn.execute(sql, rows[0]) as cursor:
                            row_id = int(cursor.lastrowid or 0)
                    else:
                        await conn.executemany(sql, rows)
                await conn.commit()
            except BaseException:
                # Shield rollback so task cancellation cannot leave an open transaction.
                with contextlib.suppress(Exception):
                    await asyncio.shield(conn.rollback())
                raise
            return row_id

    async def _insert_one(self, sql: str, ts: int | None, *values: Any) -> int:
        return await self._exec([(sql, [(_epoch_ts(ts), *values)])])

    async def insert_poll_run(
        self,
        *,
        source: str,
        status: str,
        duration_ms: float,
        error_msg: str | None = None,
        ts: int | None = None,
    ) -> int:
        return await self._insert_one(_SQL_POLL, ts, source, status, duration_ms, error_msg)

    async def insert_router_snapshot(
        self,
        *,
        internet_online: bool,
        cpu_pct: float | None = None,
        mem_pct: float | None = None,
        wan_ip: str | None = None,
        wan_gateway: str | None = None,
        wan_dns1: str | None = None,
        wan_dns2: str | None = None,
        wan_type: str | None = None,
        sys_mode: str | None = None,
        total_clients: int = 0,
        total_down_kbps: float = 0.0,
        total_up_kbps: float = 0.0,
        ts: int | None = None,
    ) -> int:
        return await self._insert_one(
            _SQL_ROUTER,
            ts,
            cpu_pct,
            mem_pct,
            int(internet_online),
            wan_ip,
            wan_gateway,
            wan_dns1,
            wan_dns2,
            wan_type,
            sys_mode,
            total_clients,
            total_down_kbps,
            total_up_kbps,
        )

    async def insert_node_snapshots(
        self,
        nodes: Sequence[Mapping[str, Any]],
        *,
        ts: int | None = None,
    ) -> int:
        if not nodes:
            return 0
        row_ts = _epoch_ts(ts)
        rows: list[tuple[Any, ...]] = []
        for node in nodes:
            raw = node.get("raw_json")
            raw_json = json.dumps(raw) if isinstance(raw, dict | list) else raw
            rows.append(
                (
                    row_ts,
                    _normalize_mac(node.get("mac")),
                    _coalesce_str(node.get("nickname")),
                    node.get("role"),
                    node.get("model"),
                    node.get("hw_ver"),
                    node.get("fw_ver"),
                    node.get("ip"),
                    node.get("status"),
                    node.get("connection_type"),
                    node.get("signal_2g"),
                    node.get("signal_5g"),
                    node.get("signal_6g"),
                    node.get("backhaul_speed_mbps"),
                    _coalesce_int(node.get("clients_count"), 0),
                    raw_json,
                )
            )
        await self._exec([(_SQL_NODE, rows)])
        return len(rows)

    async def insert_client_snapshots(
        self,
        clients: Sequence[Mapping[str, Any]],
        *,
        ts: int | None = None,
    ) -> int:
        if not clients:
            return 0
        row_ts = _epoch_ts(ts)
        snapshot_rows: list[tuple[Any, ...]] = []
        registry_rows: list[tuple[Any, ...]] = []
        for client in clients:
            mac = _normalize_mac(client.get("mac"))
            name = _coalesce_str(client.get("name"))
            ip = client.get("ip")
            client_type = client.get("client_type")
            online_raw = client.get("online")
            online = 1 if online_raw is None else int(bool(online_raw))
            snapshot_rows.append(
                (
                    row_ts,
                    mac,
                    name,
                    ip,
                    client.get("connection_type"),
                    _optional_mac(client.get("node_mac")),
                    client.get("node_name"),
                    online,
                    _coalesce_float(client.get("down_kbps"), 0.0),
                    _coalesce_float(client.get("up_kbps"), 0.0),
                    client.get("signal_dbm"),
                    client_type,
                )
            )
            registry_rows.append(
                (
                    mac,
                    row_ts,
                    row_ts,
                    name.strip(),
                    _strip_or_none(ip),
                    _strip_or_none(client_type),
                )
            )
        await self._exec([(_SQL_CLIENT, snapshot_rows), (_SQL_REG, registry_rows)])
        return len(snapshot_rows)

    async def insert_wan_probe(
        self,
        *,
        target_name: str,
        target_host: str,
        packet_loss_pct: float,
        ok: bool,
        rtt_avg_ms: float | None = None,
        rtt_min_ms: float | None = None,
        rtt_max_ms: float | None = None,
        jitter_ms: float | None = None,
        ts: int | None = None,
    ) -> int:
        return await self._insert_one(
            _SQL_WAN,
            ts,
            target_name,
            target_host,
            rtt_avg_ms,
            rtt_min_ms,
            rtt_max_ms,
            jitter_ms,
            packet_loss_pct,
            int(ok),
        )

    async def insert_speedtest(
        self,
        *,
        backend: str,
        status: str,
        server_name: str | None = None,
        download_mbps: float | None = None,
        upload_mbps: float | None = None,
        ping_ms: float | None = None,
        jitter_ms: float | None = None,
        packet_loss_pct: float | None = None,
        error_msg: str | None = None,
        ts: int | None = None,
    ) -> int:
        return await self._insert_one(
            _SQL_SPEED,
            ts,
            backend,
            server_name,
            download_mbps,
            upload_mbps,
            ping_ms,
            jitter_ms,
            packet_loss_pct,
            status,
            error_msg,
        )
