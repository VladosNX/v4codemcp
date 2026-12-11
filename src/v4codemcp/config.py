from __future__ import annotations

from pathlib import Path
import re
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator


CONFIG_DIR = Path.home() / ".config" / "v4codemcp"
CONFIG_PATH = CONFIG_DIR / "config.yaml"
TOKEN_PATH = CONFIG_DIR / "token"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ServerConfig(StrictModel):
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    allowed_hosts: list[str] = Field(default_factory=list)

    @field_validator("allowed_hosts")
    @classmethod
    def valid_allowed_hosts(cls, values: list[str]) -> list[str]:
        pattern = re.compile(
            r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)(?:\.(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?))*\.?$"
        )
        normalized = []
        for value in values:
            host = value.strip().lower()
            if not pattern.fullmatch(host):
                raise ValueError("allowed_hosts entries must be hostnames without a scheme, port, or path")
            normalized.append(host.rstrip("."))
        return normalized


class SecurityConfig(StrictModel):
    authentication: bool = True
    filesystem_isolation: bool = True
    command_execution: bool = True
    docker_sandbox: bool = False
    allowed_commands: list[str] = Field(default_factory=list)
    denied_commands: list[str] = Field(default_factory=lambda: [
        "sudo", "su", "pkexec", "doas", "reboot", "shutdown", "poweroff", "mount", "umount"
    ])

    @field_validator("authentication")
    @classmethod
    def authentication_must_stay_enabled(cls, enabled: bool) -> bool:
        if not enabled:
            raise ValueError("authentication cannot be disabled")
        return enabled

    @field_validator("filesystem_isolation")
    @classmethod
    def filesystem_isolation_must_stay_enabled(cls, enabled: bool) -> bool:
        if not enabled:
            raise ValueError("filesystem isolation cannot be disabled")
        return enabled

    @field_validator("allowed_commands", "denied_commands")
    @classmethod
    def command_names_only(cls, values: list[str]) -> list[str]:
        for value in values:
            if not value or "/" in value or "\\" in value:
                raise ValueError("command policies must contain executable names, not paths")
        return values


class ExecutionConfig(StrictModel):
    default_timeout: int = Field(default=60, ge=1, le=300)
    max_timeout: int = Field(default=300, ge=1, le=3600)
    max_output_size: int = Field(default=100_000, ge=1, le=10_000_000)
    max_concurrent_processes: int = Field(default=5, ge=1, le=100)


class LoggingConfig(StrictModel):
    enabled: bool = True
    level: str = "INFO"

    @field_validator("level")
    @classmethod
    def valid_level(cls, value: str) -> str:
        value = value.upper()
        if value not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("level must be DEBUG, INFO, WARNING, ERROR, or CRITICAL")
        return value


class AppConfig(StrictModel):
    server: ServerConfig = Field(default_factory=ServerConfig)
    security: SecurityConfig = Field(default_factory=SecurityConfig)
    execution: ExecutionConfig = Field(default_factory=ExecutionConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)


def default_config() -> AppConfig:
    return AppConfig()


def load_config(path: Path = CONFIG_PATH) -> AppConfig:
    if not path.exists():
        return default_config()
    try:
        if path.is_symlink():
            raise ValueError("configuration file must not be a symlink")
        raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
        if raw is None:
            raw = {}
        if not isinstance(raw, dict):
            raise ValueError("configuration root must be a YAML mapping")
        return AppConfig.model_validate(raw)
    except (OSError, yaml.YAMLError, ValidationError, ValueError) as exc:
        raise ValueError(f"Invalid configuration at {path}: {exc}") from exc


def save_config(config: AppConfig, path: Path = CONFIG_PATH) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent.is_symlink() or not path.parent.is_dir() or path.is_symlink():
        raise ValueError(f"Configuration path must not use symlinks: {path}")
    path.parent.chmod(0o700)
    payload = yaml.safe_dump(config.model_dump(mode="json"), sort_keys=False, allow_unicode=True)
    path.write_text(payload, encoding="utf-8")
    path.chmod(0o600)


def ensure_config(path: Path = CONFIG_PATH) -> AppConfig:
    if path.exists():
        return load_config(path)
    config = default_config()
    save_config(config, path)
    return config
