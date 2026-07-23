from __future__ import annotations

import os
from pathlib import Path
import re
import tempfile
from collections.abc import Mapping


ALLOWED_ENVIRONMENT_VARIABLES = frozenset(
    {
        "CHAI_DOWNLOADS_DIR",
        "GODSGATE_API_TOKEN",
        "GODSGATE_BIOHUB_API_TOKEN",
        "GODSGATE_ESM_FORGE_TOKEN",
        "GODSGATE_GALAXY_BASE_API_KEY",
        "GODSGATE_HERMES_BRIDGE_TOKEN",
        "GODSGATE_MODAL_GATEWAY_URL",
        "GODSGATE_MODAL_PROXY_TOKEN_ID",
        "GODSGATE_MODAL_PROXY_TOKEN_SECRET",
        "GODSGATE_NCBI_API_KEY",
        "GODSGATE_NGC_API_KEY",
        "GODSGATE_OPENALEX_API_KEY",
    }
)

_NAME = re.compile(r"^[A-Z][A-Z0-9_]*$")


class EnvironmentFileError(ValueError):
    """Raised when an explicit environment file is unsafe or malformed."""


def read_environment_file_values(path: str | Path) -> dict[str, str]:
    """Read allowlisted values from a protected dotenv file without exporting them."""

    env_path = Path(path).expanduser()
    if not env_path.exists():
        return {}
    try:
        mode = env_path.stat().st_mode & 0o777
    except OSError as exc:
        raise EnvironmentFileError(f"Cannot read environment file: {env_path}") from exc
    if not env_path.is_file():
        raise EnvironmentFileError(f"Environment path is not a file: {env_path}")
    if mode & 0o077:
        raise EnvironmentFileError(
            f"Refusing environment file with group/world permissions ({mode:o}): {env_path}. "
            "Use chmod 600."
        )

    values: dict[str, str] = {}
    for line_number, raw_line in enumerate(
        env_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        if name not in ALLOWED_ENVIRONMENT_VARIABLES:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if value:
            values[name] = value
    return values


def update_environment_file(
    path: str | Path,
    updates: Mapping[str, str],
) -> Path:
    """Atomically update allowlisted secrets in a mode-0600 dotenv file."""

    env_path = Path(path).expanduser()
    normalized: dict[str, str] = {}
    for name, value in updates.items():
        if name not in ALLOWED_ENVIRONMENT_VARIABLES:
            raise ValueError(f"Environment variable is not allowlisted: {name}")
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Environment value must be a non-empty string: {name}")
        if any(character in value for character in ("\r", "\n", "\x00")):
            raise ValueError(f"Environment value contains control characters: {name}")
        normalized[name] = value.strip()

    if not normalized:
        return env_path

    env_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(env_path.parent, 0o700)
    existing_lines: list[str] = []
    if env_path.exists():
        existing_lines = env_path.read_text(encoding="utf-8").splitlines()

    retained: list[str] = []
    for line in existing_lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            existing_name = stripped.split("=", 1)[0].strip()
            if existing_name in normalized:
                continue
        retained.append(line)
    retained.extend(f"{name}={value}" for name, value in normalized.items())
    payload = "\n".join(retained).rstrip("\n") + "\n"

    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{env_path.name}.", dir=env_path.parent
    )
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, env_path)
        os.chmod(env_path, 0o600)
    except BaseException:
        try:
            os.close(descriptor)
        except OSError:
            pass
        try:
            os.unlink(temporary_name)
        except OSError:
            pass
        raise
    return env_path


def load_environment_file(path: str | Path, *, allow_insecure: bool = False) -> list[str]:
    """Load an allowlisted dotenv file without invoking a shell.

    The return value contains variable names only so callers can report what was
    loaded without risking credential disclosure. Blank values are ignored.
    """

    env_path = Path(path).expanduser()
    try:
        mode = env_path.stat().st_mode & 0o777
    except OSError as exc:
        raise EnvironmentFileError(f"Cannot read environment file: {env_path}") from exc
    if not env_path.is_file():
        raise EnvironmentFileError(f"Environment path is not a file: {env_path}")
    if mode & 0o077 and not allow_insecure:
        raise EnvironmentFileError(
            f"Refusing environment file with group/world permissions ({mode:o}): {env_path}. "
            "Use chmod 600 or pass --allow-insecure-env-file explicitly."
        )

    parsed: list[tuple[str, str]] = []
    for line_number, raw_line in enumerate(env_path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            raise EnvironmentFileError(f"Shell export syntax is not allowed at line {line_number}")
        if "=" not in line:
            raise EnvironmentFileError(f"Expected NAME=VALUE at line {line_number}")
        name, value = line.split("=", 1)
        name = name.strip()
        value = value.strip()
        if not _NAME.fullmatch(name):
            raise EnvironmentFileError(f"Invalid environment variable name at line {line_number}")
        if name not in ALLOWED_ENVIRONMENT_VARIABLES:
            raise EnvironmentFileError(f"Environment variable is not allowlisted: {name}")
        if "$(" in value or "`" in value:
            raise EnvironmentFileError(f"Shell substitution is not allowed at line {line_number}")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        elif value.startswith(("'", '"')) or value.endswith(("'", '"')):
            raise EnvironmentFileError(f"Unbalanced quotes at line {line_number}")
        if value:
            parsed.append((name, value))

    for name, value in parsed:
        os.environ[name] = value
    return [name for name, _ in parsed]
