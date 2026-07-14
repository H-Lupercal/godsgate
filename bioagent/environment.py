from __future__ import annotations

import os
from pathlib import Path
import re


ALLOWED_ENVIRONMENT_VARIABLES = frozenset(
    {
        "BIOLIB_TOKEN",
        "CHAI_DOWNLOADS_DIR",
        "GODSGATE_API_TOKEN",
        "GODSGATE_BIOHUB_API_TOKEN",
        "GODSGATE_BIOLIB_TOKEN",
        "GODSGATE_ESM_FORGE_TOKEN",
        "GODSGATE_GALAXY_BASE_API_KEY",
        "GODSGATE_HERMES_BRIDGE_TOKEN",
        "GODSGATE_NCBI_API_KEY",
        "GODSGATE_NGC_API_KEY",
        "GODSGATE_OPENALEX_API_KEY",
    }
)

_NAME = re.compile(r"^[A-Z][A-Z0-9_]*$")


class EnvironmentFileError(ValueError):
    """Raised when an explicit environment file is unsafe or malformed."""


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
