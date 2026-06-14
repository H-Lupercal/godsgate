from __future__ import annotations

from datetime import datetime, timezone
import os
import shlex
from typing import Any


SENSITIVE_MARKERS = ("api_key", "apikey", "token", "password", "secret", "credential")


def build_cli_launch_context(
    *,
    argv: list[str],
    cwd: str | None = None,
    command_name: str | None = None,
    config_path: str | None = None,
    workflow_path: str | None = None,
    agent: str | None = None,
    timestamp: str | None = None,
) -> dict[str, object]:
    sanitized_argv = sanitize_argv(argv)
    return {
        "source": "cli",
        "argv": sanitized_argv,
        "command": shlex.join(sanitized_argv),
        "cwd": cwd or os.getcwd(),
        "command_name": command_name,
        "config_path": config_path,
        "workflow_path": workflow_path,
        "agent": agent,
        "timestamp": timestamp or _now_iso(),
    }


def build_api_launch_context(
    *,
    endpoint: str,
    runtime_options: dict[str, object] | None,
    config_path: str | None = None,
    workflow_path: str | None = None,
    agent: str | None = None,
    timestamp: str | None = None,
) -> dict[str, object]:
    return {
        "source": "api",
        "endpoint": endpoint,
        "runtime_options": sanitize_mapping(runtime_options or {}),
        "config_path": config_path,
        "workflow_path": workflow_path,
        "agent": agent,
        "timestamp": timestamp or _now_iso(),
    }


def sanitize_argv(argv: list[str]) -> list[str]:
    sanitized: list[str] = []
    mask_next = False
    for raw_item in argv:
        item = str(raw_item)
        if mask_next:
            sanitized.append("***")
            mask_next = False
            continue
        if item.startswith("--") and "=" in item:
            key, _value = item.split("=", 1)
            sanitized.append(f"{key}=***" if _is_sensitive_name(key) else item)
            continue
        if "=" in item:
            key, _value = item.split("=", 1)
            sanitized.append(f"{key}=***" if _is_sensitive_name(key) else item)
            continue
        sanitized.append(item)
        if item.startswith("-") and _is_sensitive_name(item):
            mask_next = True
    return sanitized


def sanitize_mapping(value: dict[str, object]) -> dict[str, object]:
    return {str(key): ("***" if _is_sensitive_name(str(key)) else _sanitize_value(item)) for key, item in value.items()}


def _sanitize_value(value: Any) -> object:
    if isinstance(value, dict):
        return sanitize_mapping(value)
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _is_sensitive_name(value: str) -> bool:
    lowered = value.replace("-", "_").lower()
    return any(marker in lowered for marker in SENSITIVE_MARKERS)


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
