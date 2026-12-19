"""Typed application configuration loaded from environment and .env."""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class WanProbeTarget(NamedTuple):
    """Structured ICMP probe destination parsed from WAN_PROBE_TARGETS."""

    name: str
    host: str


def parse_wan_probe_targets(raw: str) -> tuple[WanProbeTarget, ...]:
    """Parse comma-separated `name:host` entries into WanProbeTarget tuples."""
    if not raw or not raw.strip():
        raise ValueError("WAN_PROBE_TARGETS must contain at least one name:host entry")
    targets: list[WanProbeTarget] = []
    for item in raw.split(","):
        segment = item.strip()
        if not segment:
            raise ValueError("WAN_PROBE_TARGETS contains an empty entry")
        name, sep, host = segment.partition(":")
        name, host = name.strip(), host.strip()
        if not sep or not name or not host:
            raise ValueError(f"Invalid WAN_PROBE_TARGETS entry {segment!r}; expected name:host")
        if any(ch.isspace() for ch in host):
            raise ValueError(f"WAN_PROBE_TARGETS host must not contain whitespace: {host!r}")
        targets.append(WanProbeTarget(name=name, host=host))
    return tuple(targets)


class Settings(BaseSettings):
    """Validated runtime settings for deco-dash (single source of env reads)."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    deco_host: str = "https://192.168.1.1"
    deco_username: str = "admin"
    deco_password: SecretStr = SecretStr("")  # gitleaks:allow
    deco_verify_ssl: bool = False
    deco_poll_interval_sec: int = Field(default=60, ge=15)
    deco_node_poll_every_n: int = Field(default=2, ge=1)
    wan_probe_interval_sec: int = Field(default=30, ge=5)
    wan_probe_targets: str = "gateway:192.168.1.1,cloudflare:1.1.1.1,google:8.8.8.8"
    speedtest_interval_hours: int = Field(default=6, ge=0)
    db_path: Path = Path("data/metrics.db")
    retention_clients_days: int = Field(default=30, ge=1)
    retention_metrics_days: int = Field(default=90, ge=1)
    retention_speedtests_days: int = Field(default=365, ge=1)
    dashboard_host: str = "0.0.0.0"  # noqa: S104
    dashboard_port: int = Field(default=8080, ge=1, le=65535)

    @field_validator("deco_host")
    @classmethod
    def _validate_deco_host(cls, value: str) -> str:
        normalized = value.strip().rstrip("/")
        if not normalized.startswith("https://") or len(normalized) <= len("https://"):
            raise ValueError("DECO_HOST must be an https:// URL with a non-empty host")
        return normalized

    @field_validator("wan_probe_targets")
    @classmethod
    def _validate_wan_probe_targets(cls, value: str) -> str:
        parse_wan_probe_targets(value)
        return value

    @property
    def parsed_wan_probe_targets(self) -> tuple[WanProbeTarget, ...]:
        """Return validated (name, host) probe targets."""
        return parse_wan_probe_targets(self.wan_probe_targets)

    def redacted_config(self) -> dict[str, object]:
        """Return JSON-safe active settings with secrets redacted for /api/health."""
        data = self.model_dump()
        data["deco_password"] = "***" if self.deco_password.get_secret_value() else ""
        data["db_path"] = str(self.db_path)
        data["wan_probe_targets"] = [t._asdict() for t in self.parsed_wan_probe_targets]
        return data
