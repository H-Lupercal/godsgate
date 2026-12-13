from __future__ import annotations

from collections.abc import Callable
import json
from pathlib import Path
import re
import subprocess
from typing import Any

from bioagent.environment import update_environment_file


CommandRunner = Callable[..., subprocess.CompletedProcess[str]]

_MODAL_URL = re.compile(r"https://[A-Za-z0-9.-]+\.modal\.run(?:/[^\s]*)?")
_RUNTIME_KEYS = (
    "GODSGATE_MODAL_GATEWAY_URL",
    "GODSGATE_MODAL_PROXY_TOKEN_ID",
    "GODSGATE_MODAL_PROXY_TOKEN_SECRET",
)


class ModalSetupError(RuntimeError):
    """A safe, secret-free failure from the opt-in Modal setup flow."""


def setup_modal(
    *,
    credential_file: str | Path = Path.home()
    / ".config"
    / "godsgate"
    / "hosted-services.env",
    modal_bin: str = "modal",
    environment: str = "prod",
    rotate_proxy_token: bool = False,
    runner: CommandRunner | None = None,
) -> dict[str, object]:
    """Authenticate, deploy, create runtime auth, and configure Godsgate.

    Deployment credentials stay in Modal's CLI profile. Only the scoped Web
    Function proxy credentials are written to Godsgate's protected dotenv file.
    """

    run = runner or _run_command
    env_name = _safe_environment_name(environment)
    path = Path(credential_file).expanduser()

    authenticated = run([modal_bin, "token", "info"], interactive=False)
    if authenticated.returncode != 0:
        login = run(
            [modal_bin, "token", "new", "--verify"],
            interactive=True,
        )
        _require_success(login, "Modal browser authentication failed")
        authenticated = run([modal_bin, "token", "info"], interactive=False)
        _require_success(authenticated, "Modal authentication could not be verified")

    environments = run(
        [modal_bin, "environment", "list", "--json"],
        interactive=False,
    )
    _require_success(environments, "Modal environments could not be listed")
    if env_name not in _environment_names(environments.stdout or ""):
        created = run(
            [modal_bin, "environment", "create", env_name],
            interactive=False,
        )
        _require_success(created, f"Modal environment '{env_name}' could not be created")

    deployed = run(
        [
            modal_bin,
            "deploy",
            "-m",
            "services.model_gateway.modal_app",
            "--env",
            env_name,
            "--strategy",
            "rolling",
        ],
        interactive=False,
    )
    _require_success(deployed, "Godsgate's Modal gateway could not be deployed")
    gateway_url = _gateway_url(
        "\n".join(part for part in (deployed.stdout, deployed.stderr) if part)
    )

    existing = _read_runtime_credentials(path)
    if not rotate_proxy_token and existing:
        token_id = existing["GODSGATE_MODAL_PROXY_TOKEN_ID"]
        token_secret = existing["GODSGATE_MODAL_PROXY_TOKEN_SECRET"]
    else:
        proxy = run(
            [modal_bin, "workspace", "proxy-tokens", "create", "--json"],
            interactive=False,
        )
        _require_success(proxy, "Modal proxy token creation failed")
        token_id, token_secret = _proxy_credentials(proxy.stdout or "")

        scoped = run(
            [
                modal_bin,
                "workspace",
                "proxy-tokens",
                "allow",
                token_id,
                env_name,
            ],
            interactive=False,
        )
        scope_output = "\n".join(
            part for part in (scoped.stdout, scoped.stderr) if part
        ).lower()
        if scoped.returncode != 0 and "not environment-scoped" not in scope_output:
            _require_success(
                scoped,
                "Modal proxy token could not be scoped to the environment",
            )

    _write_runtime_credentials(
        path,
        {
            "GODSGATE_MODAL_GATEWAY_URL": gateway_url,
            "GODSGATE_MODAL_PROXY_TOKEN_ID": token_id,
            "GODSGATE_MODAL_PROXY_TOKEN_SECRET": token_secret,
        },
    )
    return {
        "status": "configured",
        "environment": env_name,
        "gateway_url": gateway_url,
        "credential_file": str(path),
        "workers_ready": False,
    }


def _run_command(
    command: list[str], *, interactive: bool = False
) -> subprocess.CompletedProcess[str]:
    try:
        if interactive:
            return subprocess.run(command, check=False, text=True)
        return subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError as exc:
        raise ModalSetupError(
            f"Could not start the Modal CLI executable: {command[0]}"
        ) from exc


def _require_success(
    completed: subprocess.CompletedProcess[str], message: str
) -> None:
    if completed.returncode != 0:
        raise ModalSetupError(f"{message} (exit {completed.returncode}).")


def _safe_environment_name(value: str) -> str:
    normalized = str(value or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", normalized):
        raise ModalSetupError("Modal environment name is invalid.")
    return normalized


def _environment_names(payload: str) -> set[str]:
    try:
        parsed = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ModalSetupError("Modal environment listing was not valid JSON.") from exc
    if isinstance(parsed, dict):
        parsed = parsed.get("environments", parsed.get("items", []))
    if not isinstance(parsed, list):
        raise ModalSetupError("Modal environment listing had an unexpected shape.")
    names: set[str] = set()
    for item in parsed:
        if isinstance(item, str):
            names.add(item)
        elif isinstance(item, dict) and item.get("name"):
            names.add(str(item["name"]))
    return names


def _gateway_url(output: str) -> str:
    matches = _MODAL_URL.findall(str(output or ""))
    if not matches:
        raise ModalSetupError("Modal deployment output did not contain a Web Function URL.")
    return matches[-1].rstrip("/.,;)")


def _proxy_credentials(payload: str) -> tuple[str, str]:
    try:
        parsed = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ModalSetupError("Modal proxy token output was not valid JSON.") from exc
    token_id = _find_json_value(
        parsed,
        {"token_id", "id", "key", "modal_key"},
        "wk-",
    )
    token_secret = _find_json_value(
        parsed,
        {"token_secret", "secret", "modal_secret"},
        "ws-",
    )
    if not token_id or not token_secret:
        raise ModalSetupError(
            "Modal proxy token output omitted the runtime token ID or secret."
        )
    return token_id, token_secret


def _find_json_value(value: Any, keys: set[str], prefix: str) -> str:
    if isinstance(value, dict):
        for key, candidate in value.items():
            normalized_key = str(key).strip().lower().replace("-", "_")
            if normalized_key in keys and str(candidate).startswith(prefix):
                return str(candidate)
        for candidate in value.values():
            found = _find_json_value(candidate, keys, prefix)
            if found:
                return found
    elif isinstance(value, list):
        for candidate in value:
            found = _find_json_value(candidate, keys, prefix)
            if found:
                return found
    return ""


def _write_runtime_credentials(path: Path, values: dict[str, str]) -> None:
    for name in _RUNTIME_KEYS:
        value = str(values.get(name) or "")
        if not value or any(character in value for character in "\r\n\x00"):
            raise ModalSetupError(f"Modal returned an invalid value for {name}.")

    try:
        update_environment_file(path, {name: values[name] for name in _RUNTIME_KEYS})
    except ValueError as exc:
        raise ModalSetupError("Modal returned invalid runtime credentials.") from exc


def _read_runtime_credentials(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    path.chmod(0o600)
    parsed: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        normalized = value.strip()
        if (
            len(normalized) >= 2
            and normalized[0] == normalized[-1]
            and normalized[0] in {"'", '"'}
        ):
            normalized = normalized[1:-1]
        parsed[name.strip()] = normalized
    token_id = parsed.get("GODSGATE_MODAL_PROXY_TOKEN_ID", "")
    token_secret = parsed.get("GODSGATE_MODAL_PROXY_TOKEN_SECRET", "")
    if not token_id.startswith("wk-") or not token_secret.startswith("ws-"):
        return {}
    return {
        "GODSGATE_MODAL_PROXY_TOKEN_ID": token_id,
        "GODSGATE_MODAL_PROXY_TOKEN_SECRET": token_secret,
    }
