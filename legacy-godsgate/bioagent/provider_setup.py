from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Callable
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
from typing import Any

from bioagent.environment import read_environment_file_values, update_environment_file


DEFAULT_CREDENTIAL_FILE = Path("~/.config/godsgate/hosted-services.env")
DEFAULT_PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_HERMES_SERVICE_FILE = Path("~/.config/systemd/user/godsgate-hermes.service")

CommandRunner = Callable[..., subprocess.CompletedProcess[str]]


class ProviderSetupError(ValueError):
    """Raised when a provider setup request is invalid or unsafe."""


@dataclass(frozen=True)
class ProviderSpec:
    id: str
    name: str
    description: str
    capabilities: tuple[str, ...]
    setup_mode: str
    acquisition_url: str
    credential_env: str | None = None
    required_env: tuple[str, ...] = ()
    optional: bool = False
    post_credential_setup: bool = False


PROVIDERS = (
    ProviderSpec(
        "galaxy",
        "Galaxy",
        "Remote bioinformatics workflows and tools.",
        ("workflow execution", "sequence analysis", "data processing"),
        "manual",
        "https://usegalaxy.org/user/api_key",
        "GODSGATE_GALAXY_BASE_API_KEY",
    ),
    ProviderSpec(
        "biohub",
        "Biohub",
        "Hosted biological foundation-model services.",
        ("biological models", "sequence analysis"),
        "manual",
        "https://biohub.ai/console",
        "GODSGATE_BIOHUB_API_TOKEN",
    ),
    ProviderSpec(
        "nvidia",
        "NVIDIA NGC",
        "Hosted BioNeMo and NIM model endpoints.",
        ("BioNeMo", "protein models", "structure inference"),
        "manual",
        "https://org.ngc.nvidia.com/setup/api-keys",
        "GODSGATE_NGC_API_KEY",
    ),
    ProviderSpec(
        "modal",
        "Modal",
        "Godsgate's hosted model gateway and remote GPU workers.",
        ("hosted model gateway", "remote GPU inference"),
        "automatic",
        "https://modal.com/signup",
        required_env=(
            "GODSGATE_MODAL_GATEWAY_URL",
            "GODSGATE_MODAL_PROXY_TOKEN_ID",
            "GODSGATE_MODAL_PROXY_TOKEN_SECRET",
        ),
    ),
    ProviderSpec(
        "ncbi",
        "NCBI",
        "Higher Entrez request limits and identified API traffic.",
        ("literature", "sequence databases"),
        "manual",
        "https://www.ncbi.nlm.nih.gov/account/settings/",
        "GODSGATE_NCBI_API_KEY",
        optional=True,
    ),
    ProviderSpec(
        "openalex",
        "OpenAlex",
        "Higher-rate scholarly literature discovery.",
        ("literature", "citation discovery"),
        "manual",
        "https://openalex.org/settings/api",
        "GODSGATE_OPENALEX_API_KEY",
        optional=True,
    ),
    ProviderSpec(
        "hermes",
        "Hermes bridge",
        "Authenticated local bridge between Hermes Agent and Godsgate.",
        ("agent orchestration", "tool invocation"),
        "automatic",
        "https://hermes-agent.nousresearch.com/docs/integrations/providers",
        required_env=("GODSGATE_HERMES_BRIDGE_TOKEN",),
    ),
)

_PROVIDERS_BY_ID = {provider.id: provider for provider in PROVIDERS}


def _configured(provider: ProviderSpec, values: dict[str, str]) -> bool:
    if provider.credential_env:
        return bool(values.get(provider.credential_env))
    return bool(provider.required_env) and all(values.get(name) for name in provider.required_env)


def provider_setup_catalog(
    *, credential_file: str | Path = DEFAULT_CREDENTIAL_FILE
) -> dict[str, Any]:
    path = Path(credential_file).expanduser()
    stored = read_environment_file_values(path)
    values = {**stored, **{name: value for name, value in os.environ.items() if value}}
    rows: list[dict[str, Any]] = []
    for provider in PROVIDERS:
        row: dict[str, Any] = {
            "id": provider.id,
            "name": provider.name,
            "description": provider.description,
            "capabilities": list(provider.capabilities),
            "setup_mode": provider.setup_mode,
            "acquisition_url": provider.acquisition_url,
            "optional": provider.optional,
            "configured": _configured(provider, values),
            "post_credential_setup": provider.post_credential_setup,
        }
        if provider.credential_env:
            row["credential_env"] = provider.credential_env
        rows.append(row)
    return {
        "credential_file": str(path),
        "providers": rows,
        "needs_onboarding": not any(row["configured"] for row in rows),
    }


def save_provider_credential(
    provider_id: str,
    credential: str,
    *,
    credential_file: str | Path = DEFAULT_CREDENTIAL_FILE,
) -> dict[str, str]:
    provider = _PROVIDERS_BY_ID.get(provider_id)
    if provider is None:
        raise ProviderSetupError(f"Unknown provider: {provider_id}")
    if provider.setup_mode != "manual" or not provider.credential_env:
        raise ProviderSetupError(f"Provider {provider_id} does not accept a credential here")
    if (
        not isinstance(credential, str)
        or not credential.strip()
        or len(credential) > 16_384
        or any(character in credential for character in ("\r", "\n", "\x00"))
    ):
        raise ProviderSetupError("Provider supplied an invalid credential")

    value = credential.strip()
    path = update_environment_file(
        credential_file, {provider.credential_env: value}
    )
    os.environ[provider.credential_env] = value
    return {
        "provider": provider.id,
        "state": "configured",
        "credential_file": str(path),
    }


def complete_provider_credential(
    provider_id: str,
    credential: str,
    *,
    approved: bool,
    credential_file: str | Path = DEFAULT_CREDENTIAL_FILE,
    project_root: str | Path = DEFAULT_PROJECT_ROOT,
    runner: CommandRunner | None = None,
) -> dict[str, str]:
    """Save a manual key and perform a fixed client setup only when one is required."""

    provider = _PROVIDERS_BY_ID.get(provider_id)
    if provider is None:
        raise ProviderSetupError(f"Unknown provider: {provider_id}")
    if provider.post_credential_setup and not approved:
        raise ProviderSetupError(
            f"Explicit approval is required to install {provider.name}'s pinned hosted client"
        )
    result = save_provider_credential(
        provider_id, credential, credential_file=credential_file
    )
    if not provider.post_credential_setup:
        return result

    root = Path(project_root).expanduser().resolve()
    run = runner or _run_setup_command
    completed = run(["make", "setup-hosted"], cwd=root)
    if completed.returncode != 0:
        raise ProviderSetupError(
            "The Biohub key was saved, but its pinned hosted client installation failed. "
            "Retry Biohub setup or run make setup-hosted in the Godsgate checkout."
        )
    return {
        **result,
        "next": "Biohub's hosted client is installed. Restart with make serve to use it.",
    }


def begin_provider_setup(
    provider_id: str,
    *,
    approved: bool,
    credential_file: str | Path = DEFAULT_CREDENTIAL_FILE,
    project_root: str | Path = DEFAULT_PROJECT_ROOT,
    runner: CommandRunner | None = None,
) -> dict[str, str]:
    """Run one fixed, repository-owned automatic provider setup action."""

    provider = _PROVIDERS_BY_ID.get(provider_id)
    if provider is None:
        raise ProviderSetupError(f"Unknown provider: {provider_id}")
    if provider.setup_mode != "automatic":
        raise ProviderSetupError(
            f"Provider {provider_id} requires manual credential entry"
        )
    if not approved:
        raise ProviderSetupError("Explicit user approval is required")

    root = Path(project_root).expanduser().resolve()
    run = runner or _run_setup_command
    if provider_id == "modal":
        completed = run(["make", "setup-modal"], cwd=root)
        if completed.returncode != 0:
            raise ProviderSetupError(
                "Modal setup failed. Reopen Provider Setup for retry or run make setup-modal in the Godsgate checkout."
            )
        return {
            "provider": "modal",
            "state": "configured",
            "next": "Refresh provider status to verify the deployed workers.",
        }
    if provider_id == "hermes":
        return setup_hermes_bridge(
            credential_file=credential_file,
            project_root=root,
            runner=run,
        )
    raise ProviderSetupError(f"No automatic setup action exists for: {provider_id}")


def repair_hosted_setup(
    provider_id: str,
    action: str,
    *,
    credential_file: str | Path = DEFAULT_CREDENTIAL_FILE,
    project_root: str | Path = DEFAULT_PROJECT_ROOT,
    setup_action: Any = begin_provider_setup,
) -> dict[str, Any]:
    """Give Hermes a fixed diagnose/repair surface that never accepts secrets."""

    if action not in {"diagnose", "repair"}:
        raise ProviderSetupError(f"Unknown repair action: {action}")
    provider = _PROVIDERS_BY_ID.get(provider_id)
    if provider is None:
        raise ProviderSetupError(f"Unknown provider: {provider_id}")
    catalog = provider_setup_catalog(credential_file=credential_file)
    row = next(item for item in catalog["providers"] if item["id"] == provider_id)
    onboarding_url = "http://127.0.0.1:8080/app"
    if action == "diagnose":
        return {
            "action": "diagnose",
            "provider": row,
            "onboarding_url": onboarding_url,
            "guidance": "Use the local Provider Setup dialog for any required authorization.",
        }
    if provider.setup_mode == "manual":
        return {
            "provider": provider.id,
            "state": "user_action_required",
            "onboarding_url": onboarding_url,
            "acquisition_url": provider.acquisition_url,
            "guidance": "Open Provider Setup locally; never paste the API key into chat.",
        }
    return setup_action(
        provider.id,
        approved=True,
        credential_file=credential_file,
        project_root=project_root,
    )


def setup_hermes_bridge(
    *,
    credential_file: str | Path = DEFAULT_CREDENTIAL_FILE,
    service_file: str | Path = DEFAULT_HERMES_SERVICE_FILE,
    project_root: str | Path = DEFAULT_PROJECT_ROOT,
    python_executable: str | Path | None = None,
    runner: CommandRunner | None = None,
) -> dict[str, str]:
    """Create bridge auth, install a portable user unit, and start it."""

    path = Path(credential_file).expanduser().resolve()
    service_path = Path(service_file).expanduser().resolve()
    root = Path(project_root).expanduser().resolve()
    run = runner or _run_setup_command
    values = read_environment_file_values(path)
    token = os.environ.get("GODSGATE_HERMES_BRIDGE_TOKEN", "").strip()
    token = token or values.get("GODSGATE_HERMES_BRIDGE_TOKEN", "")
    if not token:
        token = secrets.token_urlsafe(48)
    update_environment_file(path, {"GODSGATE_HERMES_BRIDGE_TOKEN": token})
    os.environ["GODSGATE_HERMES_BRIDGE_TOKEN"] = token

    executable = Path(python_executable).expanduser().resolve() if python_executable else _service_python(root)
    config = root / "configs" / "system.toml"
    unit = _hermes_service_unit(
        project_root=root,
        python_executable=executable,
        credential_file=path,
        config_file=config,
    )
    _write_service_unit(service_path, unit)

    commands = (
        ["systemctl", "--user", "daemon-reload"],
        ["systemctl", "--user", "enable", "--now", "godsgate-hermes.service"],
    )
    for command in commands:
        completed = run(command, cwd=root)
        if completed.returncode != 0:
            raise ProviderSetupError(
                "Hermes bridge service setup failed. The credential and user unit were saved; "
                "run systemctl --user status godsgate-hermes.service for diagnostics."
            )
    return {
        "provider": "hermes",
        "state": "configured",
        "service": "godsgate-hermes.service",
        "next": "Configure Hermes's hosted model provider in Hermes if it is not already authenticated.",
    }


def _run_setup_command(
    command: list[str], *, cwd: Path
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(command, cwd=cwd, check=False, text=True)
    except OSError as exc:
        raise ProviderSetupError(f"Could not start required setup program: {command[0]}") from exc


def _service_python(project_root: Path) -> Path:
    hosted = project_root / ".venv-hosted" / "bin" / "python"
    if hosted.is_file():
        return hosted.resolve()
    return Path(sys.executable).resolve()


def _systemd_quote(value: str | Path) -> str:
    return json.dumps(str(value))


def _hermes_service_unit(
    *,
    project_root: Path,
    python_executable: Path,
    credential_file: Path,
    config_file: Path,
) -> str:
    command = " ".join(
        _systemd_quote(part)
        for part in (
            python_executable,
            "-m",
            "bioagent.cli",
            "serve-hermes",
            "--config",
            config_file,
        )
    )
    return f"""[Unit]
Description=Godsgate Hermes hosted-inference bridge
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory={_systemd_quote(project_root)}
EnvironmentFile={_systemd_quote('-' + str(credential_file))}
ExecStart={command}
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=default.target
"""


def _write_service_unit(path: Path, payload: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", dir=path.parent
    )
    try:
        os.fchmod(descriptor, 0o644)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
        os.chmod(path, 0o644)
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
