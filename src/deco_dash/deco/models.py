"""Typed Pydantic v2 domain models and defensive normalizers for Deco payloads."""

from __future__ import annotations

import base64
import math
import re
import time
from collections.abc import Mapping, Sequence
from typing import Any, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

_BAND_MAP = {
    **{k: "2.4g" for k in "band2_4 band24 band2 2g 2_4g 2_4ghz 24g signal_2g".split()},
    **{k: "5g" for k in "band5 band5_1 band5_2 5g 5ghz 5_1g 5_2g signal_5g".split()},
    **{k: "6g" for k in "band6 band6_1 band6_2 6g 6ghz 6_1g 6_2g signal_6g".split()},
    **{k: "wired" for k in ("wired", "ethernet", "eth")},
}
_BOOL_TRUE = frozenset({"online", "connected", "up", "true", "1", "yes", "ok"})
_BOOL_FALSE = frozenset({"offline", "disconnected", "down", "false", "0", "no", "none"})
_SPEED_RE = re.compile(r"^([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*(gbps|mbps|kbps|g|m|k)?$")
_DBM_KEYS = ("rssi", "strength", "signal", "value")


class SignalBackhaul(NamedTuple):
    """Parsed multi-band Wi-Fi signal levels and backhaul link properties."""

    signal_2g: float | None = None
    signal_5g: float | None = None
    signal_6g: float | None = None
    connection_type: str | None = None
    backhaul_speed_mbps: float | None = None


def _pick(mapping: Mapping[str, Any] | None, *keys: str) -> Any:
    if isinstance(mapping, Mapping):
        for key in keys:
            if key in mapping and mapping[key] not in (None, ""):
                return mapping[key]
    return None


def _opt_str(value: object) -> str | None:
    return None if value is None else (str(value).strip() or None)


def _pick_str(mappings: Sequence[Mapping[str, Any] | None], *keys: str) -> str | None:
    for mapping in mappings:
        if (val := _opt_str(_pick(mapping, *keys))) is not None:
            return val
    return None


def _to_float(value: object, suffix: str = "", unwrap: tuple[str, ...] = ()) -> float | None:
    if unwrap and isinstance(value, Mapping):
        value = _pick(value, *unwrap)
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, str):
        s = value.strip()
        s = s[: -len(suffix)].strip() if suffix and s.lower().endswith(suffix) else s
        try:
            num = float(s)
        except ValueError:
            return None
    elif isinstance(value, int | float):
        num = float(value)
    else:
        return None
    return num if math.isfinite(num) else None


def _nonneg_float(value: object) -> float:
    num = _to_float(value)
    return round(num, 2) if num is not None and num >= 0.0 else 0.0


def _nonneg_int(value: object) -> int:
    num = _to_float(value)
    return int(num) if num is not None and num >= 0.0 else 0


def _parse_bool(value: object) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float) and math.isfinite(value):
        return bool(value)
    if isinstance(value, str):
        low = value.strip().lower()
        if low in _BOOL_TRUE:
            return True
        if low in _BOOL_FALSE:
            return False
    return None


def _canon_key(key: str) -> str:
    return key.strip().lower().replace("-", "_").replace(".", "_").replace(" ", "")


def normalize_mac(value: object) -> str:
    """Normalize a MAC address to uppercase colon-separated form."""
    if not isinstance(value, str) or not (norm := value.strip().replace("-", ":").upper()):
        raise ValueError("MAC address must be a non-empty string")
    return norm


def decode_deco_text(value: object) -> str:
    """Decode Base64-encoded Deco names safely while preserving plain text."""
    if value is None or not (text := (value if isinstance(value, str) else str(value)).strip()):
        return ""
    if len(text) >= 4 and len(text) % 4 == 0:
        try:
            raw = base64.b64decode(text, validate=True)
            if base64.b64encode(raw).decode("ascii") == text:
                decoded = raw.decode("utf-8")
                if decoded.strip() and all(ch.isprintable() for ch in decoded):
                    return decoded.strip()
        except ValueError:
            pass
    return text


def normalize_percent(value: object) -> float | None:
    """Normalize a 0..1 ratio, 0..100 number, or '42%' string to a bounded percentage."""
    has_pct = isinstance(value, str) and value.strip().endswith("%")
    num = _to_float(value, "%" if has_pct else "")
    if num is None or num < 0.0 or num > 100.0:
        return None
    if not has_pct and 0.0 < num <= 1.0:
        num *= 100.0
    return round(num, 2)


def _normalize_conn_type(value: object) -> str | None:
    seq = [value] if isinstance(value, str) else value
    if not isinstance(seq, Sequence) or isinstance(seq, bytes | bytearray):
        return None
    tokens: list[str] = []
    for item in seq:
        if isinstance(item, str):
            for part in re.split(r"[,+]", item):
                if raw_tok := part.strip().lower():
                    tok = _BAND_MAP.get(_canon_key(raw_tok), raw_tok)
                    if tok not in tokens:
                        tokens.append(tok)
    return "+".join(tokens) if tokens else None


def _parse_speed_mbps(value: object) -> float | None:
    if isinstance(value, str) and (match := _SPEED_RE.match(value.strip().lower())):
        num, unit = float(match.group(1)), match.group(2)
        if unit in ("gbps", "g"):
            num *= 1000.0
        elif unit in ("kbps", "k"):
            num /= 1000.0
    else:
        num = _to_float(value)
    return round(num, 2) if num is not None and math.isfinite(num) and num >= 0.0 else None


def parse_signal_and_backhaul(raw: Mapping[str, Any] | None) -> SignalBackhaul:
    """Extract normalized 2.4/5/6 GHz signal levels and backhaul link details."""
    if not isinstance(raw, Mapping):
        return SignalBackhaul()
    sigs: dict[str, float | None] = {"2.4g": None, "5g": None, "6g": None}
    if isinstance(sig_map := _pick(raw, "signal_level", "signal", "rssi"), Mapping):
        for key, val in sig_map.items():
            if isinstance(key, str) and (band := _BAND_MAP.get(_canon_key(key))) in sigs:
                if sigs[band] is None:
                    sigs[band] = _to_float(val, "dbm", _DBM_KEYS)
    for band, flat_key in (("2.4g", "signal_2g"), ("5g", "signal_5g"), ("6g", "signal_6g")):
        if sigs[band] is None:
            sigs[band] = _to_float(raw.get(flat_key), "dbm", _DBM_KEYS)
    bh = raw.get("backhaul") if isinstance(raw.get("backhaul"), Mapping) else None
    conn = _normalize_conn_type(raw.get("connection_type")) or (
        _normalize_conn_type(_pick(bh, "connection_type", "type", "mode")) if bh else None
    )
    if conn is None and (raw.get("wired_backhaul") is True or raw.get("eth_backhaul") is True):
        conn = "wired"
    speed = _pick(raw, "backhaul_speed_mbps", "backhaul_speed", "link_speed", "speed")
    if speed is None and bh is not None:
        speed = _pick(bh, "speed_mbps", "speed", "link_speed", "rate", "tx_rate", "rx_rate")
    return SignalBackhaul(sigs["2.4g"], sigs["5g"], sigs["6g"], conn, _parse_speed_mbps(speed))


class _DecoModel(BaseModel):
    model_config = ConfigDict(extra="ignore")


class ConnectedClient(_DecoModel):
    """Normalized connected client snapshot matching `insert_client_snapshots`."""

    mac: str
    name: str = ""
    ip: str | None = None
    connection_type: str | None = None
    node_mac: str | None = None
    node_name: str | None = None
    online: bool = True
    down_kbps: float = Field(default=0.0, ge=0.0)
    up_kbps: float = Field(default=0.0, ge=0.0)
    signal_dbm: float | None = None
    client_type: str | None = None

    @field_validator("mac", "node_mac", mode="before")
    @classmethod
    def _val_macs(cls, value: object, info: ValidationInfo) -> str | None:
        if info.field_name == "node_mac" and (
            value is None or (isinstance(value, str) and not value.strip())
        ):
            return None
        return normalize_mac(value)

    @classmethod
    def from_raw(cls, raw: Mapping[str, Any]) -> ConnectedClient:
        """Build a normalized `ConnectedClient` from a raw LuCI client entry."""
        online = _parse_bool(_pick(raw, "online", "active", "status"))
        return cls(
            mac=_pick(raw, "mac", "client_mac"),
            name=decode_deco_text(_pick(raw, "name", "client_name", "hostname")),
            ip=_opt_str(_pick(raw, "ip", "client_ip")),
            connection_type=_normalize_conn_type(
                _pick(raw, "connection_type", "wire_type", "interface", "band")
            ),
            node_mac=_opt_str(
                _pick(
                    raw,
                    "node_mac",
                    "access_host",
                    "deco_mac",
                    "owner_mac",
                    "parent_mac",
                    "access_mac",
                )
            ),
            node_name=decode_deco_text(_pick(raw, "node_name", "deco_name", "owner_name")) or None,
            online=True if online is None else online,
            down_kbps=_nonneg_float(_pick(raw, "down_kbps", "down_speed", "rx_speed")),
            up_kbps=_nonneg_float(_pick(raw, "up_kbps", "up_speed", "tx_speed")),
            signal_dbm=_to_float(_pick(raw, "signal_dbm", "rssi", "signal"), "dbm", _DBM_KEYS),
            client_type=_opt_str(_pick(raw, "client_type", "device_type", "type")),
        )


class MeshNode(_DecoModel):
    """Normalized Deco mesh node snapshot matching `insert_node_snapshots`."""

    mac: str
    nickname: str = ""
    role: str | None = None
    model: str | None = None
    hw_ver: str | None = None
    fw_ver: str | None = None
    ip: str | None = None
    status: str | None = None
    connection_type: str | None = None
    signal_2g: float | None = None
    signal_5g: float | None = None
    signal_6g: float | None = None
    backhaul_speed_mbps: float | None = None
    clients_count: int = Field(default=0, ge=0)
    raw_json: dict[str, Any] | str | None = None

    @field_validator("mac", mode="before")
    @classmethod
    def _val_mac(cls, value: object) -> str:
        return normalize_mac(value)

    @classmethod
    def from_raw(cls, raw: Mapping[str, Any], *, keep_raw: bool = True) -> MeshNode:
        """Build a normalized `MeshNode` from a raw LuCI device_list entry."""
        sb = parse_signal_and_backhaul(raw)
        nickname = (
            decode_deco_text(raw.get("custom_nickname"))
            or decode_deco_text(raw.get("nickname"))
            or decode_deco_text(raw.get("name"))
        )
        return cls(
            mac=_pick(raw, "mac", "device_mac"),
            nickname=nickname,
            role=_opt_str(_pick(raw, "role", "device_role")),
            model=_opt_str(_pick(raw, "device_model", "model")),
            hw_ver=_opt_str(_pick(raw, "hardware_ver", "hw_ver")),
            fw_ver=_opt_str(_pick(raw, "software_ver", "firmware_ver", "fw_ver")),
            ip=_opt_str(_pick(raw, "device_ip", "ip")),
            status=_opt_str(_pick(raw, "inet_status", "group_status", "status")),
            connection_type=sb.connection_type,
            signal_2g=sb.signal_2g,
            signal_5g=sb.signal_5g,
            signal_6g=sb.signal_6g,
            backhaul_speed_mbps=sb.backhaul_speed_mbps,
            clients_count=_nonneg_int(
                _pick(raw, "clients_count", "client_num", "clients_num", "clients")
            ),
            raw_json=dict(raw) if keep_raw else None,
        )


class RouterMetrics(_DecoModel):
    """Normalized router snapshot matching `insert_router_snapshot`."""

    internet_online: bool = False
    cpu_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    mem_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    wan_ip: str | None = None
    wan_gateway: str | None = None
    wan_dns1: str | None = None
    wan_dns2: str | None = None
    wan_type: str | None = None
    sys_mode: str | None = None
    total_clients: int = Field(default=0, ge=0)
    total_down_kbps: float = Field(default=0.0, ge=0.0)
    total_up_kbps: float = Field(default=0.0, ge=0.0)

    @classmethod
    def from_raw(
        cls,
        *,
        performance: Mapping[str, Any] | None = None,
        wan_ipv4: Mapping[str, Any] | None = None,
        internet: Mapping[str, Any] | None = None,
        sysmode: Mapping[str, Any] | None = None,
        clients: Sequence[ConnectedClient] | None = None,
    ) -> RouterMetrics:
        """Build `RouterMetrics` from raw LuCI performance, WAN, internet, and client data."""
        wan_raw = wan_ipv4.get("wan") if isinstance(wan_ipv4, Mapping) else None
        wan = wan_raw if isinstance(wan_raw, Mapping) else None
        ip_info = wan.get("ip_info") if wan and isinstance(wan.get("ip_info"), Mapping) else None
        wan_srcs = (ip_info, wan, wan_ipv4)
        wan_ip = _pick_str(wan_srcs, "ip", "wan_ip")
        online = _parse_bool(_pick(internet, "link_status", "inet_status", "status", "online"))
        if online is None:
            online = bool(wan_ip and wan_ip != "0.0.0.0")  # noqa: S104
        return cls(
            internet_online=online,
            cpu_pct=normalize_percent(_pick(performance, "cpu_usage", "cpu", "cpu_pct")),
            mem_pct=normalize_percent(
                _pick(performance, "mem_usage", "memory_usage", "mem", "mem_pct")
            ),
            wan_ip=wan_ip,
            wan_gateway=_pick_str(wan_srcs, "gateway", "wan_gateway"),
            wan_dns1=_pick_str(wan_srcs, "dns1", "wan_dns1", "pri_dns"),
            wan_dns2=_pick_str(wan_srcs, "dns2", "wan_dns2", "snd_dns"),
            wan_type=_pick_str((wan, ip_info, wan_ipv4), "dial_type", "wan_type", "type"),
            sys_mode=_opt_str(_pick(sysmode, "mode", "sys_mode", "sysmode")),
            total_clients=sum(1 for c in clients if c.online) if clients is not None else 0,
            total_down_kbps=round(sum(c.down_kbps for c in clients), 2) if clients else 0.0,
            total_up_kbps=round(sum(c.up_kbps for c in clients), 2) if clients else 0.0,
        )


class DecoPollResult(_DecoModel):
    """Aggregate result of a single Deco poll cycle."""

    ts: int = Field(default_factory=lambda: int(time.time()))
    router: RouterMetrics = Field(default_factory=RouterMetrics)
    nodes: list[MeshNode] = Field(default_factory=list)
    clients: list[ConnectedClient] = Field(default_factory=list)
    errors: dict[str, str] = Field(default_factory=dict)
