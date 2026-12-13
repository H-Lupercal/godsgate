from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import subprocess
from unittest.mock import patch

import pytest

from bioagent.environment import update_environment_file
from bioagent.provider_setup import (
    ProviderSetupError,
    begin_provider_setup,
    complete_provider_credential,
    provider_setup_catalog,
    repair_hosted_setup,
    save_provider_credential,
    setup_hermes_bridge,
)


EXPECTED_PROVIDERS = {
    "galaxy",
    "biohub",
    "nvidia",
    "modal",
    "ncbi",
    "openalex",
    "hermes",
}


def test_provider_catalog_is_exhaustive_secret_free_and_actionable(
    tmp_path: Path,
) -> None:
    credential_file = tmp_path / "hosted-services.env"
    credential_file.write_text(
        "GODSGATE_BIOHUB_API_TOKEN=biohub-sensitive-value\n",
        encoding="utf-8",
    )
    credential_file.chmod(0o600)
    with patch.dict(os.environ, {}, clear=True):
        catalog = provider_setup_catalog(credential_file=credential_file)

    providers = {row["id"]: row for row in catalog["providers"]}
    assert set(providers) == EXPECTED_PROVIDERS
    assert providers["biohub"]["configured"] is True
    assert providers["biohub"]["setup_mode"] == "manual"
    assert providers["modal"]["setup_mode"] == "automatic"
    assert providers["hermes"]["setup_mode"] == "automatic"
    assert providers["ncbi"]["optional"] is True
    assert providers["openalex"]["optional"] is True
    assert providers["galaxy"]["acquisition_url"].startswith("https://")
    assert providers["nvidia"]["capabilities"]
    assert "credential_env" in providers["galaxy"]
    rendered = json.dumps(catalog)
    assert "biohub-sensitive-value" not in rendered
    assert "credential" not in catalog


def test_save_provider_credential_preserves_other_values_and_returns_no_secret(
    tmp_path: Path,
) -> None:
    credential_file = tmp_path / "godsgate" / "hosted-services.env"
    credential_file.parent.mkdir()
    credential_file.write_text(
        "# user managed\nGODSGATE_NGC_API_KEY=keep-nvidia\n",
        encoding="utf-8",
    )
    credential_file.chmod(0o600)
    secret = "new-galaxy-sensitive-value"

    result = save_provider_credential(
        "galaxy",
        secret,
        credential_file=credential_file,
    )

    payload = credential_file.read_text(encoding="utf-8")
    assert "# user managed" in payload
    assert "GODSGATE_NGC_API_KEY=keep-nvidia" in payload
    assert f"GODSGATE_GALAXY_BASE_API_KEY={secret}" in payload
    assert stat.S_IMODE(credential_file.stat().st_mode) == 0o600
    assert stat.S_IMODE(credential_file.parent.stat().st_mode) == 0o700
    assert result == {
        "provider": "galaxy",
        "state": "configured",
        "credential_file": str(credential_file),
    }
    assert secret not in repr(result)


def test_save_provider_credential_rejects_unknown_automatic_and_unsafe_values(
    tmp_path: Path,
) -> None:
    credential_file = tmp_path / "hosted-services.env"

    with pytest.raises(ProviderSetupError, match="Unknown provider"):
        save_provider_credential("unknown", "secret", credential_file=credential_file)
    with pytest.raises(ProviderSetupError, match="does not accept"):
        save_provider_credential("modal", "secret", credential_file=credential_file)
    with pytest.raises(ProviderSetupError, match="invalid credential"):
        save_provider_credential(
            "ncbi",
            "bad\ncredential",
            credential_file=credential_file,
        )


def test_update_environment_file_is_allowlisted_atomic_and_idempotent(
    tmp_path: Path,
) -> None:
    path = tmp_path / "credentials" / "hosted.env"
    update_environment_file(path, {"GODSGATE_OPENALEX_API_KEY": "first"})
    update_environment_file(path, {"GODSGATE_OPENALEX_API_KEY": "second"})

    assert path.read_text(encoding="utf-8").count(
        "GODSGATE_OPENALEX_API_KEY="
    ) == 1
    assert "GODSGATE_OPENALEX_API_KEY=second" in path.read_text(encoding="utf-8")
    assert not list(path.parent.glob(f".{path.name}.*"))
    assert stat.S_IMODE(path.stat().st_mode) == 0o600

    with pytest.raises(ValueError, match="not allowlisted"):
        update_environment_file(path, {"UNRELATED_SECRET": "value"})
    with pytest.raises(ValueError, match="control characters"):
        update_environment_file(path, {"GODSGATE_OPENALEX_API_KEY": "bad\rvalue"})


def test_modal_automatic_setup_runs_only_repository_owned_make_target(
    tmp_path: Path,
) -> None:
    calls: list[tuple[list[str], Path]] = []

    def runner(command: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
        calls.append((command, cwd))
        return subprocess.CompletedProcess(command, 0, "", "")

    result = begin_provider_setup(
        "modal",
        approved=True,
        credential_file=tmp_path / "hosted.env",
        project_root=tmp_path,
        runner=runner,
    )

    assert calls == [(["make", "setup-modal"], tmp_path)]
    assert result == {
        "provider": "modal",
        "state": "configured",
        "next": "Refresh provider status to verify the deployed workers.",
    }


def test_hermes_automatic_setup_installs_portable_user_service_without_leak(
    tmp_path: Path,
) -> None:
    credential_file = tmp_path / "credentials" / "hosted.env"
    service_file = tmp_path / "systemd" / "godsgate-hermes.service"
    project_root = tmp_path / "checkout"
    project_root.mkdir()
    python_executable = project_root / ".venv-hosted" / "bin" / "python"
    calls: list[list[str]] = []

    def runner(command: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
        assert cwd == project_root
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    result = setup_hermes_bridge(
        credential_file=credential_file,
        service_file=service_file,
        project_root=project_root,
        python_executable=python_executable,
        runner=runner,
    )

    assert calls == [
        ["systemctl", "--user", "daemon-reload"],
        ["systemctl", "--user", "enable", "--now", "godsgate-hermes.service"],
    ]
    credentials = credential_file.read_text(encoding="utf-8")
    assert "GODSGATE_HERMES_BRIDGE_TOKEN=" in credentials
    token = credentials.split("GODSGATE_HERMES_BRIDGE_TOKEN=", 1)[1].splitlines()[0]
    assert len(token) >= 32
    assert token not in repr(result)
    unit = service_file.read_text(encoding="utf-8")
    assert str(project_root) in unit
    assert str(python_executable) in unit
    assert str(credential_file) in unit
    assert token not in unit
    assert result["state"] == "configured"


def test_automatic_setup_requires_consent_and_rejects_manual_provider(
    tmp_path: Path,
) -> None:
    with pytest.raises(ProviderSetupError, match="approval"):
        begin_provider_setup("modal", approved=False, project_root=tmp_path)
    with pytest.raises(ProviderSetupError, match="manual credential"):
        begin_provider_setup("galaxy", approved=True, project_root=tmp_path)


def test_hermes_repair_is_bounded_and_manual_providers_use_local_ui(
    tmp_path: Path,
) -> None:
    calls: list[tuple[str, bool]] = []

    def setup_action(provider: str, *, approved: bool, **_kwargs: object) -> dict[str, str]:
        calls.append((provider, approved))
        return {"provider": provider, "state": "configured"}

    manual = repair_hosted_setup(
        "galaxy",
        "repair",
        credential_file=tmp_path / "hosted.env",
        setup_action=setup_action,
    )
    automatic = repair_hosted_setup(
        "hermes",
        "repair",
        credential_file=tmp_path / "hosted.env",
        setup_action=setup_action,
    )
    diagnosis = repair_hosted_setup(
        "openalex",
        "diagnose",
        credential_file=tmp_path / "hosted.env",
    )

    assert manual["state"] == "user_action_required"
    assert manual["onboarding_url"] == "http://127.0.0.1:8080/app"
    assert calls == [("hermes", True)]
    assert automatic["state"] == "configured"
    assert diagnosis["provider"]["id"] == "openalex"
    assert "credential_value" not in json.dumps(diagnosis).lower()

    with pytest.raises(ProviderSetupError, match="Unknown repair action"):
        repair_hosted_setup("galaxy", "shell", credential_file=tmp_path / "hosted.env")


def test_biohub_key_completion_needs_no_local_model_sdk(
    tmp_path: Path,
) -> None:
    calls: list[tuple[list[str], Path]] = []

    def runner(command: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
        calls.append((command, cwd))
        return subprocess.CompletedProcess(command, 0, "", "")

    result = complete_provider_credential(
        "biohub",
        "biohub-secret",
        approved=True,
        credential_file=tmp_path / "hosted.env",
        project_root=tmp_path,
        runner=runner,
    )

    assert calls == []
    assert result["state"] == "configured"
    assert "biohub-secret" not in repr(result)
