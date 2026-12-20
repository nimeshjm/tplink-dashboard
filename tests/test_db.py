"""Unit tests for SQLite WAL schema initialization and snapshot write helpers."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

import aiosqlite
import pytest

from deco_dash.db import MetricsDB

EXPECTED_COLUMNS: dict[str, set[str]] = {
    "poll_runs": {"id", "ts", "source", "status", "duration_ms", "error_msg"},
    "router_snapshots": {
        "id",
        "ts",
        "cpu_pct",
        "mem_pct",
        "internet_online",
        "wan_ip",
        "wan_gateway",
        "wan_dns1",
        "wan_dns2",
        "wan_type",
        "sys_mode",
        "total_clients",
        "total_down_kbps",
        "total_up_kbps",
    },
    "node_snapshots": {
        "id",
        "ts",
        "mac",
        "nickname",
        "role",
        "model",
        "hw_ver",
        "fw_ver",
        "ip",
        "status",
        "connection_type",
        "signal_2g",
        "signal_5g",
        "signal_6g",
        "backhaul_speed_mbps",
        "clients_count",
        "raw_json",
    },
    "client_snapshots": {
        "id",
        "ts",
        "mac",
        "name",
        "ip",
        "connection_type",
        "node_mac",
        "node_name",
        "online",
        "down_kbps",
        "up_kbps",
        "signal_dbm",
        "client_type",
    },
    "clients_registry": {
        "mac",
        "first_seen_ts",
        "last_seen_ts",
        "last_name",
        "custom_alias",
        "last_ip",
        "client_type",
    },
    "wan_probes": {
        "id",
        "ts",
        "target_name",
        "target_host",
        "rtt_avg_ms",
        "rtt_min_ms",
        "rtt_max_ms",
        "jitter_ms",
        "packet_loss_pct",
        "ok",
    },
    "speedtests": {
        "id",
        "ts",
        "backend",
        "server_name",
        "download_mbps",
        "upload_mbps",
        "ping_ms",
        "jitter_ms",
        "packet_loss_pct",
        "status",
        "error_msg",
    },
}

EXPECTED_INDEXES: dict[str, tuple[str, ...]] = {
    "idx_poll_runs_source_ts": ("source", "ts"),
    "idx_poll_runs_ts": ("ts",),
    "idx_router_snapshots_ts": ("ts",),
    "idx_node_snapshots_mac_ts": ("mac", "ts"),
    "idx_node_snapshots_ts": ("ts",),
    "idx_client_snapshots_mac_ts": ("mac", "ts"),
    "idx_client_snapshots_ts": ("ts",),
    "idx_clients_registry_last_seen": ("last_seen_ts",),
    "idx_wan_probes_target_ts": ("target_name", "ts"),
    "idx_wan_probes_ts": ("ts",),
    "idx_speedtests_ts": ("ts",),
}


async def _fetch_one(
    db: MetricsDB,
    sql: str,
    params: tuple[object, ...] = (),
) -> dict[str, Any]:
    async with db.conn.execute(sql, params) as cursor:
        row = await cursor.fetchone()
    assert row is not None
    return dict(row)


async def _fetch_scalar(db: MetricsDB, sql: str, params: tuple[object, ...] = ()) -> Any:
    async with db.conn.execute(sql, params) as cursor:
        row = await cursor.fetchone()
    assert row is not None
    return row[0]


async def _fetch_all(
    db: MetricsDB,
    sql: str,
    params: tuple[object, ...] = (),
) -> list[dict[str, Any]]:
    async with db.conn.execute(sql, params) as cursor:
        rows = await cursor.fetchall()
    return [dict(row) for row in rows]


class _FailOnRegistryConn:
    """Proxy connection raising an exception on the clients_registry upsert."""

    def __init__(self, real: aiosqlite.Connection, error: BaseException) -> None:
        self._real = real
        self._error = error

    def execute(self, sql: str, parameters: Sequence[Any] = ()) -> Any:
        if "clients_registry" in sql:
            raise self._error
        return self._real.execute(sql, parameters)

    async def executemany(self, sql: str, parameters: Sequence[Sequence[Any]]) -> Any:
        if "clients_registry" in sql:
            raise self._error
        return await self._real.executemany(sql, parameters)

    async def commit(self) -> None:
        await self._real.commit()

    async def rollback(self) -> None:
        await self._real.rollback()

    async def close(self) -> None:
        await self._real.close()


async def test_open_configures_wal_pragmas_and_idempotent_connect(tmp_path: Path) -> None:
    db_file = tmp_path / "sub" / "metrics.db"
    db = MetricsDB(db_file)
    with pytest.raises(RuntimeError, match="not connected"):
        _ = db.conn

    async with db:
        assert db_file.exists()
        first_conn = db.conn
        await db.connect()
        assert db.conn is first_conn
        assert str(await _fetch_scalar(db, "PRAGMA journal_mode;")).lower() == "wal"
        assert await _fetch_scalar(db, "PRAGMA synchronous;") == 1
        assert await _fetch_scalar(db, "PRAGMA busy_timeout;") == 5000

    async with MetricsDB(db_file) as reopened:
        assert str(await _fetch_scalar(reopened, "PRAGMA journal_mode;")).lower() == "wal"
        assert await _fetch_scalar(reopened, "PRAGMA synchronous;") == 1
        assert await _fetch_scalar(reopened, "PRAGMA busy_timeout;") == 5000


async def test_schema_creates_all_tables_columns_and_composite_indexes(tmp_path: Path) -> None:
    async with MetricsDB(tmp_path / "schema.db") as db:
        table_rows = await _fetch_all(db, "SELECT name FROM sqlite_master WHERE type='table'")
        tables = {row["name"] for row in table_rows} - {"sqlite_sequence"}
        assert tables == set(EXPECTED_COLUMNS)

        for table, expected_cols in EXPECTED_COLUMNS.items():
            info = await _fetch_all(db, f"PRAGMA table_info({table})")
            assert {row["name"] for row in info} == expected_cols

        index_rows = await _fetch_all(db, "SELECT name FROM sqlite_master WHERE type='index'")
        index_names = {row["name"] for row in index_rows}
        assert set(EXPECTED_INDEXES) <= index_names

        for index_name, expected_order in EXPECTED_INDEXES.items():
            info = await _fetch_all(db, f"PRAGMA index_info({index_name})")
            actual_order = tuple(row["name"] for row in sorted(info, key=lambda r: r["seqno"]))
            assert actual_order == expected_order


async def test_insert_helpers_full_round_trips(tmp_path: Path) -> None:
    async with MetricsDB(tmp_path / "writes.db") as db:
        assert await db.insert_node_snapshots([]) == 0
        assert await db.insert_client_snapshots([]) == 0

        before = int(time.time())
        poll_default_ts_id = await db.insert_poll_run(
            source="wan",
            status="ok",
            duration_ms=42.5,
        )
        after = int(time.time())
        poll_explicit_id = await db.insert_poll_run(
            source="deco",
            status="error",
            duration_ms=123.4,
            error_msg="session busy",
            ts=100,
        )
        assert poll_default_ts_id >= 1
        assert poll_explicit_id > poll_default_ts_id
        poll_auto = await _fetch_one(
            db, "SELECT * FROM poll_runs WHERE id = ?", (poll_default_ts_id,)
        )
        assert before <= poll_auto["ts"] <= after
        assert poll_auto["source"] == "wan"
        assert poll_auto["error_msg"] is None
        poll_exp = await _fetch_one(db, "SELECT * FROM poll_runs WHERE id = ?", (poll_explicit_id,))
        assert poll_exp == {
            "id": poll_explicit_id,
            "ts": 100,
            "source": "deco",
            "status": "error",
            "duration_ms": 123.4,
            "error_msg": "session busy",
        }

        partial_router_id = await db.insert_router_snapshot(internet_online=False, ts=100)
        full_router_id = await db.insert_router_snapshot(
            internet_online=True,
            cpu_pct=18.5,
            mem_pct=41.2,
            wan_ip="198.51.100.10",
            wan_gateway="198.51.100.1",
            wan_dns1="1.1.1.1",
            wan_dns2="8.8.8.8",
            wan_type="dynamic_ip",
            sys_mode="Router",
            total_clients=12,
            total_down_kbps=4500.5,
            total_up_kbps=980.25,
            ts=160,
        )
        assert await _fetch_one(
            db, "SELECT * FROM router_snapshots WHERE id = ?", (partial_router_id,)
        ) == {
            "id": partial_router_id,
            "ts": 100,
            "cpu_pct": None,
            "mem_pct": None,
            "internet_online": 0,
            "wan_ip": None,
            "wan_gateway": None,
            "wan_dns1": None,
            "wan_dns2": None,
            "wan_type": None,
            "sys_mode": None,
            "total_clients": 0,
            "total_down_kbps": 0.0,
            "total_up_kbps": 0.0,
        }
        assert await _fetch_one(
            db, "SELECT * FROM router_snapshots WHERE id = ?", (full_router_id,)
        ) == {
            "id": full_router_id,
            "ts": 160,
            "cpu_pct": 18.5,
            "mem_pct": 41.2,
            "internet_online": 1,
            "wan_ip": "198.51.100.10",
            "wan_gateway": "198.51.100.1",
            "wan_dns1": "1.1.1.1",
            "wan_dns2": "8.8.8.8",
            "wan_type": "dynamic_ip",
            "sys_mode": "Router",
            "total_clients": 12,
            "total_down_kbps": 4500.5,
            "total_up_kbps": 980.25,
        }

        nodes = [
            {
                "mac": " 02:00:00:00:00:01 ",
                "nickname": "Office",
                "role": "master",
                "model": "XE75 Pro",
                "hw_ver": "1.0",
                "fw_ver": "1.2.3",
                "ip": "192.168.1.1",
                "status": "online",
                "connection_type": "wired",
                "signal_2g": -45.0,
                "signal_5g": -48.5,
                "signal_6g": -52.0,
                "backhaul_speed_mbps": 2500.0,
                "clients_count": 6,
                "raw_json": {"mode": "main"},
            },
            {
                "mac": "02:00:00:00:00:02",
                "nickname": "Kitchen",
                "raw_json": '{"mode":"satellite"}',
            },
        ]
        assert await db.insert_node_snapshots(nodes, ts=200) == 2
        stored_nodes = await _fetch_all(db, "SELECT * FROM node_snapshots ORDER BY mac")
        assert {k: v for k, v in stored_nodes[0].items() if k != "id"} == {
            "ts": 200,
            "mac": "02:00:00:00:00:01",
            "nickname": "Office",
            "role": "master",
            "model": "XE75 Pro",
            "hw_ver": "1.0",
            "fw_ver": "1.2.3",
            "ip": "192.168.1.1",
            "status": "online",
            "connection_type": "wired",
            "signal_2g": -45.0,
            "signal_5g": -48.5,
            "signal_6g": -52.0,
            "backhaul_speed_mbps": 2500.0,
            "clients_count": 6,
            "raw_json": json.dumps({"mode": "main"}),
        }
        assert stored_nodes[1]["mac"] == "02:00:00:00:00:02"
        assert stored_nodes[1]["raw_json"] == '{"mode":"satellite"}'
        assert stored_nodes[1]["clients_count"] == 0

        assert (
            await db.insert_client_snapshots(
                [
                    {
                        "mac": " 02:00:00:00:00:11 ",
                        "name": "Media Box",
                        "ip": "192.168.1.50",
                        "connection_type": "band5",
                        "node_mac": " 02:00:00:00:00:02 ",
                        "node_name": "Kitchen",
                        "online": False,
                        "down_kbps": 120.5,
                        "up_kbps": 12.25,
                        "signal_dbm": -61.0,
                        "client_type": "tv",
                    }
                ],
                ts=200,
            )
            == 1
        )
        client_row = await _fetch_one(db, "SELECT * FROM client_snapshots")
        assert {k: v for k, v in client_row.items() if k != "id"} == {
            "ts": 200,
            "mac": "02:00:00:00:00:11",
            "name": "Media Box",
            "ip": "192.168.1.50",
            "connection_type": "band5",
            "node_mac": "02:00:00:00:00:02",
            "node_name": "Kitchen",
            "online": 0,
            "down_kbps": 120.5,
            "up_kbps": 12.25,
            "signal_dbm": -61.0,
            "client_type": "tv",
        }

        wan_ok_id = await db.insert_wan_probe(
            target_name="cloudflare",
            target_host="1.1.1.1",
            rtt_avg_ms=11.4,
            rtt_min_ms=9.8,
            rtt_max_ms=14.2,
            jitter_ms=1.6,
            packet_loss_pct=0.0,
            ok=True,
            ts=200,
        )
        wan_loss_id = await db.insert_wan_probe(
            target_name="google",
            target_host="8.8.8.8",
            packet_loss_pct=100.0,
            ok=False,
            ts=230,
        )
        assert await _fetch_one(db, "SELECT * FROM wan_probes WHERE id = ?", (wan_ok_id,)) == {
            "id": wan_ok_id,
            "ts": 200,
            "target_name": "cloudflare",
            "target_host": "1.1.1.1",
            "rtt_avg_ms": 11.4,
            "rtt_min_ms": 9.8,
            "rtt_max_ms": 14.2,
            "jitter_ms": 1.6,
            "packet_loss_pct": 0.0,
            "ok": 1,
        }
        assert await _fetch_one(db, "SELECT * FROM wan_probes WHERE id = ?", (wan_loss_id,)) == {
            "id": wan_loss_id,
            "ts": 230,
            "target_name": "google",
            "target_host": "8.8.8.8",
            "rtt_avg_ms": None,
            "rtt_min_ms": None,
            "rtt_max_ms": None,
            "jitter_ms": None,
            "packet_loss_pct": 100.0,
            "ok": 0,
        }

        speed_ok_id = await db.insert_speedtest(
            backend="ookla",
            server_name="London Fiber",
            download_mbps=920.5,
            upload_mbps=890.1,
            ping_ms=4.2,
            jitter_ms=0.8,
            packet_loss_pct=0.0,
            status="ok",
            ts=300,
        )
        speed_err_id = await db.insert_speedtest(
            backend="cloudflare",
            status="error",
            error_msg="timeout",
            ts=360,
        )
        assert await _fetch_one(db, "SELECT * FROM speedtests WHERE id = ?", (speed_ok_id,)) == {
            "id": speed_ok_id,
            "ts": 300,
            "backend": "ookla",
            "server_name": "London Fiber",
            "download_mbps": 920.5,
            "upload_mbps": 890.1,
            "ping_ms": 4.2,
            "jitter_ms": 0.8,
            "packet_loss_pct": 0.0,
            "status": "ok",
            "error_msg": None,
        }
        assert await _fetch_one(db, "SELECT * FROM speedtests WHERE id = ?", (speed_err_id,)) == {
            "id": speed_err_id,
            "ts": 360,
            "backend": "cloudflare",
            "server_name": None,
            "download_mbps": None,
            "upload_mbps": None,
            "ping_ms": None,
            "jitter_ms": None,
            "packet_loss_pct": None,
            "status": "error",
            "error_msg": "timeout",
        }


async def test_clients_registry_upsert_ordering_and_alias_preservation(tmp_path: Path) -> None:
    mac_up = "02:00:00:00:00:11"
    mac_empty = "02:00:00:00:00:12"
    async with MetricsDB(tmp_path / "clients.db") as db:
        await db.insert_client_snapshots(
            [{"mac": mac_up, "name": "Dev", "ip": "192.168.1.10", "client_type": "laptop"}],
            ts=200,
        )
        await db.conn.execute(
            "UPDATE clients_registry SET custom_alias = ? WHERE mac = ?",
            ("Work Laptop", mac_up),
        )
        await db.conn.commit()

        # Newer row updates metadata while preserving custom_alias.
        await db.insert_client_snapshots(
            [
                {
                    "mac": " 02:00:00:00:00:11 ",
                    "name": "Dev-2",
                    "ip": " 192.168.1.20 ",
                    "client_type": " pc ",
                }
            ],
            ts=300,
        )
        # Out-of-order older row with non-empty values must NOT regress metadata.
        await db.insert_client_snapshots(
            [{"mac": mac_up.lower(), "name": "Stale", "ip": "192.168.1.99", "client_type": "iot"}],
            ts=100,
        )
        # Newer row with blank/whitespace/None metadata must preserve stored values.
        await db.insert_client_snapshots(
            [{"mac": mac_up, "name": "   ", "ip": "  ", "client_type": None}],
            ts=400,
        )
        # Non-space and Unicode whitespace at newer ts must also preserve stored values.
        await db.insert_client_snapshots(
            [{"mac": mac_up, "name": "\t\n\u00a0", "ip": "\t", "client_type": "\r"}],
            ts=450,
        )

        reg = await _fetch_one(db, "SELECT * FROM clients_registry WHERE mac = ?", (mac_up,))
        assert reg == {
            "mac": mac_up,
            "first_seen_ts": 100,
            "last_seen_ts": 450,
            "last_name": "Dev-2",
            "custom_alias": "Work Laptop",
            "last_ip": "192.168.1.20",
            "client_type": "pc",
        }
        # Equal-timestamp tie (>= boundary) updates metadata while preserving alias.
        await db.insert_client_snapshots(
            [
                {
                    "mac": mac_up,
                    "name": "Dev-Tie",
                    "ip": "192.168.1.25",
                    "client_type": "workstation",
                }
            ],
            ts=450,
        )
        reg_tie = await _fetch_one(db, "SELECT * FROM clients_registry WHERE mac = ?", (mac_up,))
        assert reg_tie == {
            "mac": mac_up,
            "first_seen_ts": 100,
            "last_seen_ts": 450,
            "last_name": "Dev-Tie",
            "custom_alias": "Work Laptop",
            "last_ip": "192.168.1.25",
            "client_type": "workstation",
        }
        assert (
            await _fetch_scalar(
                db,
                "SELECT COUNT(*) FROM client_snapshots WHERE mac = ?",
                (mac_up,),
            )
            == 6
        )

        # Older non-empty row fills blank/whitespace/NULL stored metadata.
        await db.insert_client_snapshots(
            [{"mac": mac_empty, "name": "   ", "ip": None, "client_type": "   "}],
            ts=200,
        )
        await db.insert_client_snapshots(
            [{"mac": mac_empty, "name": "Filled", "ip": "192.168.1.30", "client_type": "phone"}],
            ts=100,
        )
        filled = await _fetch_one(db, "SELECT * FROM clients_registry WHERE mac = ?", (mac_empty,))
        assert filled == {
            "mac": mac_empty,
            "first_seen_ts": 100,
            "last_seen_ts": 200,
            "last_name": "Filled",
            "custom_alias": None,
            "last_ip": "192.168.1.30",
            "client_type": "phone",
        }


async def test_none_coalescing_and_invalid_mac_rejected(tmp_path: Path) -> None:
    async with MetricsDB(tmp_path / "coalesce.db") as db:
        await db.insert_node_snapshots(
            [{"mac": "02:00:00:00:00:03", "nickname": None, "clients_count": None}],
            ts=100,
        )
        node = await _fetch_one(db, "SELECT nickname, clients_count FROM node_snapshots")
        assert node == {"nickname": "", "clients_count": 0}

        await db.insert_client_snapshots(
            [
                {
                    "mac": "02:00:00:00:00:13",
                    "name": None,
                    "down_kbps": None,
                    "up_kbps": None,
                    "node_mac": "   ",
                }
            ],
            ts=100,
        )
        client = await _fetch_one(
            db,
            "SELECT name, online, down_kbps, up_kbps, node_mac FROM client_snapshots",
        )
        assert client == {
            "name": "",
            "online": 1,
            "down_kbps": 0.0,
            "up_kbps": 0.0,
            "node_mac": None,
        }

        await db.insert_client_snapshots(
            [{"mac": "02:00:00:00:00:17", "name": "Zero Ts", "online": None}],
            ts=0,
        )
        zero_ts_client = await _fetch_one(
            db,
            "SELECT ts, online FROM client_snapshots WHERE mac = ?",
            ("02:00:00:00:00:17",),
        )
        assert zero_ts_client == {"ts": 0, "online": 1}

        for bad_mac in ("", "   ", None, 123):
            with pytest.raises(ValueError, match="MAC address"):
                await db.insert_node_snapshots(
                    [{"mac": "02:00:00:00:00:04", "nickname": "Valid"}, {"mac": bad_mac}],
                    ts=101,
                )
            with pytest.raises(ValueError, match="MAC address"):
                await db.insert_client_snapshots(
                    [{"mac": "02:00:00:00:00:14", "name": "Valid"}, {"mac": bad_mac}],
                    ts=101,
                )

        with pytest.raises(ValueError, match="MAC address"):
            await db.insert_node_snapshots([{"nickname": "Missing MAC"}], ts=101)
        with pytest.raises(ValueError, match="MAC address"):
            await db.insert_client_snapshots([{"name": "Missing MAC"}], ts=101)

        assert await _fetch_scalar(db, "SELECT COUNT(*) FROM node_snapshots") == 1
        assert await _fetch_scalar(db, "SELECT COUNT(*) FROM client_snapshots") == 2
        assert await _fetch_scalar(db, "SELECT COUNT(*) FROM clients_registry") == 2


@pytest.mark.parametrize(
    "error",
    [RuntimeError("registry failure"), asyncio.CancelledError("cancelled mid-write")],
)
async def test_transaction_rollback_on_error_and_cancellation(
    tmp_path: Path,
    error: BaseException,
) -> None:
    async with MetricsDB(tmp_path / "rollback.db") as db:
        real_conn = db.conn
        db._conn = cast(aiosqlite.Connection, _FailOnRegistryConn(real_conn, error))
        try:
            with pytest.raises(type(error)):
                await db.insert_client_snapshots(
                    [
                        {"mac": "02:00:00:00:00:21", "name": "Client A"},
                        {"mac": "02:00:00:00:00:22", "name": "Client B"},
                    ],
                    ts=100,
                )
        finally:
            db._conn = real_conn

        assert await _fetch_scalar(db, "SELECT COUNT(*) FROM client_snapshots") == 0
        assert await _fetch_scalar(db, "SELECT COUNT(*) FROM clients_registry") == 0

        assert (
            await db.insert_client_snapshots(
                [{"mac": "02:00:00:00:00:23", "name": "Recovered"}],
                ts=200,
            )
            == 1
        )
        assert await _fetch_scalar(db, "SELECT COUNT(*) FROM client_snapshots") == 1
        assert await _fetch_scalar(db, "SELECT COUNT(*) FROM clients_registry") == 1


async def test_sql_parameterization_and_concurrent_writes(tmp_path: Path) -> None:
    payload = "O'Brien'); DROP TABLE poll_runs; --"
    async with MetricsDB(tmp_path / "concurrent.db") as db:
        await db.insert_poll_run(source="deco", status="error", duration_ms=1.0, error_msg=payload)
        await db.insert_node_snapshots([{"mac": "02:00:00:00:00:05", "nickname": payload}])
        await db.insert_client_snapshots([{"mac": "02:00:00:00:00:15", "name": payload}])

        assert await _fetch_scalar(db, "SELECT error_msg FROM poll_runs") == payload
        assert await _fetch_scalar(db, "SELECT nickname FROM node_snapshots") == payload
        assert await _fetch_scalar(db, "SELECT name FROM client_snapshots") == payload
        assert await _fetch_scalar(db, "SELECT last_name FROM clients_registry") == payload

        await asyncio.gather(
            *(
                db.insert_poll_run(source="deco", status="ok", duration_ms=float(i), ts=500 + i)
                for i in range(5)
            ),
            *(db.insert_router_snapshot(internet_online=True, ts=500 + i) for i in range(5)),
            *(
                db.insert_wan_probe(
                    target_name="cf",
                    target_host="1.1.1.1",
                    packet_loss_pct=0.0,
                    ok=True,
                    ts=500 + i,
                )
                for i in range(5)
            ),
            *(db.insert_speedtest(backend="ookla", status="ok", ts=500 + i) for i in range(5)),
            db.insert_node_snapshots([{"mac": "02:00:00:00:00:06", "nickname": "Bedroom"}], ts=500),
            db.insert_client_snapshots([{"mac": "02:00:00:00:00:16", "name": "Phone"}], ts=500),
        )
        assert await _fetch_scalar(db, "SELECT COUNT(*) FROM poll_runs") == 6
        assert await _fetch_scalar(db, "SELECT COUNT(*) FROM router_snapshots") == 5
        assert await _fetch_scalar(db, "SELECT COUNT(*) FROM node_snapshots") == 2
        assert await _fetch_scalar(db, "SELECT COUNT(*) FROM client_snapshots") == 2
        assert await _fetch_scalar(db, "SELECT COUNT(*) FROM clients_registry") == 2
        assert await _fetch_scalar(db, "SELECT COUNT(*) FROM wan_probes") == 5
        assert await _fetch_scalar(db, "SELECT COUNT(*) FROM speedtests") == 5
