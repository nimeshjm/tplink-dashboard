"""Unit tests for typed configuration loading and validation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from deco_dash.config import Settings, WanProbeTarget, parse_wan_probe_targets


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in Settings.model_fields:
        monkeypatch.delenv(key.upper(), raising=False)


def test_defaults_match_contract() -> None:
    s = Settings(_env_file=None)
    assert s.deco_host == "https://192.168.1.1" and s.deco_username == "admin"
    assert s.deco_verify_ssl is False and s.deco_password.get_secret_value() == ""
    assert s.redacted_config()["deco_password"] == ""
    assert (s.deco_poll_interval_sec, s.deco_node_poll_every_n) == (60, 2)
    assert (s.wan_probe_interval_sec, s.speedtest_interval_hours) == (30, 6)
    assert s.db_path == Path("data/metrics.db") and s.retention_speedtests_days == 365
    assert (s.retention_clients_days, s.retention_metrics_days) == (30, 90)
    assert (s.dashboard_host, s.dashboard_port) == ("0.0.0.0", 8080)  # noqa: S104
    expected = (("gateway", "192.168.1.1"), ("cloudflare", "1.1.1.1"), ("google", "8.8.8.8"))
    assert s.parsed_wan_probe_targets == tuple(WanProbeTarget(*t) for t in expected)


def test_env_overrides_and_dotenv_loading(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text("DECO_VERIFY_SSL=true\nDECO_POLL_INTERVAL_SEC=99\nDB_PATH=x/t.db\n", "utf-8")
    monkeypatch.setenv("DECO_HOST", "https://192.168.1.2/")
    monkeypatch.setenv("DECO_POLL_INTERVAL_SEC", "15")
    monkeypatch.setenv("SPEEDTEST_INTERVAL_HOURS", "0")
    monkeypatch.setenv("WAN_PROBE_TARGETS", " gw : 192.168.1.1 , dns : 9.9.9.9 ")
    s = Settings(_env_file=dotenv)
    assert s.deco_host == "https://192.168.1.2" and s.deco_verify_ssl is True
    assert (s.deco_poll_interval_sec, s.speedtest_interval_hours) == (15, 0)
    assert s.db_path == Path("x/t.db")
    assert s.parsed_wan_probe_targets == (("gw", "192.168.1.1"), ("dns", "9.9.9.9"))


@pytest.mark.parametrize(
    ("key", "val"),
    [
        ("DECO_POLL_INTERVAL_SEC", "14"), ("DECO_POLL_INTERVAL_SEC", "0"),
        ("DECO_POLL_INTERVAL_SEC", "-5"), ("DECO_HOST", "http://192.168.1.1"),
        ("DECO_HOST", "https://"), ("DECO_HOST", ""), ("SPEEDTEST_INTERVAL_HOURS", "-1"),
        ("DASHBOARD_PORT", "0"), ("DASHBOARD_PORT", "65536"),
    ],
)  # fmt: skip
def test_invalid_settings_rejected(monkeypatch: pytest.MonkeyPatch, key: str, val: str) -> None:
    monkeypatch.setenv(key, val)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize("raw", ["", "missingcolon", ":1.1.1.1", "gw:", "gw:1.1.1.1,", "a:1 2"])
def test_invalid_wan_probe_targets_rejected(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_wan_probe_targets(raw)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, wan_probe_targets=raw)


def test_secret_redacted_in_repr_str_and_health_dict(monkeypatch: pytest.MonkeyPatch) -> None:
    sentinel = "synthetic-local-test-value"
    monkeypatch.setenv("DECO_PASSWORD", sentinel)
    s = Settings(_env_file=None)
    redacted = s.redacted_config()
    assert redacted["deco_password"] == "*" * 3 and redacted["db_path"] == "data/metrics.db"
    encoded = json.dumps(redacted)
    assert sentinel not in repr(s) and sentinel not in str(s) and sentinel not in encoded
