"""Unit tests for Deco domain models and defensive field normalizers."""

from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from deco_dash.deco import (
    ConnectedClient,
    DecoPollResult,
    MeshNode,
    RouterMetrics,
    SignalBackhaul,
    decode_deco_text,
    normalize_mac,
    normalize_percent,
    parse_signal_and_backhaul,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("T2ZmaWNl", "Office"),
        ("QmVkcm9vbQ==", "Bedroom"),
        ("Q2Fmw6k=", "Café"),
        ("Office", "Office"),
        ("Living Room", "Living Room"),
        ("Main", "Main"),
        ("iPad", "iPad"),
        ("AAAA", "AAAA"),
        ("", ""),
        ("   ", ""),
        (None, ""),
        ("not!base64===", "not!base64==="),
        ("T2ZmaWN", "T2ZmaWN"),
    ],
)
def test_decode_deco_text(raw: object, expected: str) -> None:
    assert decode_deco_text(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (0, 0.0),
        (0.0, 0.0),
        (0.29, 29.0),
        (1.0, 100.0),
        ("0.42", 42.0),
        ("1%", 1.0),
        ("42.5%", 42.5),
        (68, 68.0),
        (100, 100.0),
        (True, None),
        (False, None),
        (None, None),
        ("", None),
        ("bad", None),
        (-1, None),
        (101, None),
        (float("nan"), None),
        (float("inf"), None),
    ],
)
def test_normalize_percent(raw: object, expected: float | None) -> None:
    assert normalize_percent(raw) == expected


def test_normalize_mac() -> None:
    assert normalize_mac(" 02-aa-bb-cc-dd-ee ") == "02:AA:BB:CC:DD:EE"
    assert normalize_mac("00:00:5e:00:53:01") == "00:00:5E:00:53:01"
    for bad in ("", "   ", None, 123):
        with pytest.raises(ValueError):
            normalize_mac(bad)


def test_parse_signal_and_backhaul() -> None:
    assert parse_signal_and_backhaul(
        {
            "signal_level": {"band2_4": "-45 dBm", "band5": "-52dBm", "band6": {"rssi": -58}},
            "connection_type": ["band5", "band6"],
            "backhaul": {"speed": "2.5 Gbps"},
        }
    ) == SignalBackhaul(-45.0, -52.0, -58.0, "5g+6g", 2500.0)
    assert parse_signal_and_backhaul(
        {
            "signal_level": {"band5_1": None, "band5_2": -61},
            "signal_2g": -49,
            "signal_6g": "-65",
            "connection_type": ["wired"],
            "backhaul_speed": "1000 Mbps",
        }
    ) == SignalBackhaul(-49.0, -61.0, -65.0, "wired", 1000.0)
    assert parse_signal_and_backhaul(
        {"backhaul": {"connection_type": "band5,band6", "rate": "866000 kbps"}}
    ) == SignalBackhaul(None, None, None, "5g+6g", 866.0)
    assert parse_signal_and_backhaul({"wired_backhaul": True}) == SignalBackhaul(
        None, None, None, "wired", None
    )
    assert parse_signal_and_backhaul(None) == SignalBackhaul()
    assert (
        parse_signal_and_backhaul({"signal_level": "bad", "backhaul_speed": "-5 Mbps"})
        == SignalBackhaul()
    )


def test_mesh_node_from_raw() -> None:
    raw_kept = {
        "mac": "02-11-22-33-44-55",
        "custom_nickname": "T2ZmaWNl",
        "nickname": "QmVkcm9vbQ==",
        "device_type": "DECO",
        "group_status": "connected",
        "device_model": "XE75 Pro",
        "clients": [{"mac": "00:00:5E:00:53:01"}],
        "connection_type": ["wired"],
    }
    node = MeshNode.from_raw(raw_kept)
    assert node.mac == "02:11:22:33:44:55"
    assert node.nickname == "Office"
    assert node.role is None
    assert node.status == "connected"
    assert node.clients_count == 0
    assert node.raw_json == raw_kept

    trimmed = MeshNode.from_raw(
        {"mac": "02:11:22:33:44:56", "role": "master", "clients_num": 5}, keep_raw=False
    )
    assert trimmed.role == "master"
    assert trimmed.clients_count == 5
    assert trimmed.raw_json is None

    with pytest.raises(ValidationError):
        MeshNode.from_raw({"mac": "   ", "nickname": "Office"})


def test_connected_client_from_raw() -> None:
    c1 = ConnectedClient.from_raw(
        {
            "mac": "00-00-5e-00-53-10",
            "name": "Q2Fmw6k=",
            "access_host": "02-11-22-33-44-55",
            "deco_name": "T2ZmaWNl",
            "interface": "band6",
            "active": True,
            "down_speed": 1200.5,
            "up_speed": -10,
            "rssi": -55,
        }
    )
    assert c1.name == "Café"
    assert c1.node_mac == "02:11:22:33:44:55"
    assert c1.node_name == "Office"
    assert c1.connection_type == "6g"
    assert c1.online is True
    assert c1.down_kbps == 1200.5
    assert c1.up_kbps == 0.0
    assert c1.signal_dbm == -55.0

    c2 = ConnectedClient.from_raw(
        {"mac": "00:00:5E:00:53:11", "node_mac": "   ", "online": 0, "down_kbps": 10}
    )
    assert c2.node_mac is None
    assert c2.online is False


def test_router_metrics_from_raw() -> None:
    c1 = ConnectedClient.from_raw({"mac": "00:00:5E:00:53:10", "online": True, "down_kbps": 100.0})
    c2 = ConnectedClient.from_raw({"mac": "00:00:5E:00:53:11", "online": False, "down_kbps": 25.5})
    nested = RouterMetrics.from_raw(
        performance={"cpu_usage": 0.0, "mem_usage": 0.5},
        wan_ipv4={
            "wan": {"dial_type": "dhcp", "ip_info": {"ip": "203.0.113.10", "dns1": "1.1.1.1"}}
        },
        internet={"link_status": "offline"},
        sysmode={"mode": "Router"},
        clients=[c1, c2],
    )
    assert nested.cpu_pct == 0.0
    assert nested.mem_pct == 50.0
    assert nested.internet_online is False
    assert nested.wan_type == "dhcp"
    assert nested.total_clients == 1
    assert math.isclose(nested.total_down_kbps, 125.5)

    flat_online = RouterMetrics.from_raw(
        wan_ipv4={
            "ip": "203.0.113.20",
            "gateway": "203.0.113.1",
            "dns1": "1.1.1.1",
            "dns2": "8.8.8.8",
            "wan_type": "pppoe",
        },
    )
    assert flat_online.internet_online is True
    assert flat_online.wan_ip == "203.0.113.20"
    assert flat_online.wan_type == "pppoe"
    assert RouterMetrics.from_raw(wan_ipv4={"ip": "0.0.0.0"}).internet_online is False  # noqa: S104
    assert RouterMetrics.from_raw().internet_online is False


def test_deco_poll_result_roundtrip() -> None:
    node = MeshNode.from_raw({"mac": "02:11:22:33:44:55", "nickname": "Office"})
    client = ConnectedClient.from_raw({"mac": "00:00:5E:00:53:10"})
    poll = DecoPollResult(
        ts=1700000000,
        router=RouterMetrics(cpu_pct=0.5, mem_pct=1.0, internet_online=True),
        nodes=[node],
        clients=[client],
        errors={"wan": "timeout"},
    )
    restored = DecoPollResult.model_validate(poll.model_dump())
    assert restored.router.cpu_pct == 0.5
    assert restored.router.mem_pct == 1.0
    assert restored == poll
