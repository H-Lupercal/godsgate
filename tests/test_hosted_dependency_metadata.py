from __future__ import annotations

from pathlib import Path
import tomllib


ROOT = Path(__file__).resolve().parents[1]
def test_hosted_provider_client_needs_no_model_sdk_extra() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    extras = project["project"]["optional-dependencies"]
    hosted = extras["hosted-models"]

    assert hosted == []
    assert all("biolib" not in dependency.lower() for dependency in hosted)


def test_hosted_requirements_and_make_target_match_project_metadata() -> None:
    requirements = [
        line.strip()
        for line in (ROOT / "requirements-hosted-models.txt").read_text(
            encoding="utf-8"
        ).splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    lockfile = ROOT / "requirements-hosted-models.lock"

    assert requirements == []
    assert "setup-hosted:" in makefile
    assert "uv venv --python 3.12 .venv-hosted" in makefile
    assert "--python .venv-hosted/bin/python" in makefile
    assert "uv pip sync" in makefile
    assert "--no-deps -e ." in makefile
    assert "requirements-hosted-models.lock" in makefile
    assert "--python-version 3.12 --extra hosted-models" in makefile
    assert lockfile.is_file()
    locked = lockfile.read_text(encoding="utf-8").lower()
    for forbidden in ("esm @", "torch", "triton", "nvidia-", "cuda", "jax"):
        assert forbidden not in locked
    assert "pybiolib" not in locked


def test_hermes_service_uses_supported_hosted_python_environment() -> None:
    service = (ROOT / "deploy/systemd/godsgate-hermes.service").read_text(
        encoding="utf-8"
    )
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")

    assert ".venv-hosted/bin/python" in service
    assert ".venv-hosted/" in gitignore


def test_hosted_setup_docs_install_project_and_use_hosted_interpreter() -> None:
    for relative_path in ("README.md", "docs/hosted-provider-runbook.md"):
        document = (ROOT / relative_path).read_text(encoding="utf-8")
        assert "--no-deps -e ." in document
        assert ".venv-hosted/bin/python -m bioagent.cli doctor" in document


def test_modal_setup_is_opt_in_locked_and_automatic() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    gateway = project["project"]["optional-dependencies"]["gateway"]
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")

    assert any(dependency.startswith("modal>=") for dependency in gateway)
    assert any(dependency.startswith("fastapi>=") for dependency in gateway)
    assert "setup-modal:" in makefile
    assert "uv venv --python 3.12 .venv-modal" in makefile
    assert "requirements-modal.lock" in makefile
    assert ".venv-modal/bin/python -m bioagent.cli setup-modal" in makefile
    assert "--extra gateway -o requirements-modal.lock" in makefile
    assert ".venv-modal/" in gitignore
    assert (ROOT / "requirements-modal.lock").is_file()


def test_modal_setup_command_is_documented_as_the_only_user_command() -> None:
    for relative_path in ("README.md", "docs/hosted-provider-runbook.md"):
        document = (ROOT / relative_path).read_text(encoding="utf-8")
        assert "make setup-modal" in document


def test_modal_gateway_cloud_image_installs_its_web_runtime() -> None:
    source = (ROOT / "services/model_gateway/modal_app.py").read_text(
        encoding="utf-8"
    )

    assert 'modal.Image.debian_slim().pip_install("fastapi>=0.115")' in source
    assert "@app.function(" in source
    assert "image=image" in source


def test_core_dependency_metadata_excludes_cloud_model_runtimes() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    core = "\n".join(project["project"]["dependencies"]).lower()
    core_lock = (ROOT / "requirements.lock").read_text(encoding="utf-8").lower()

    for forbidden in ("torch", "jax", "cuda", "chai_lab", "onnxruntime"):
        assert forbidden not in core
        assert forbidden not in core_lock


def test_every_client_lock_excludes_cloud_model_runtimes() -> None:
    forbidden = ("torch", "triton", "nvidia-", "cuda", "jax", "tensorflow", "onnxruntime")
    for relative_path in ("requirements.lock", "requirements-hosted-models.lock"):
        locked = (ROOT / relative_path).read_text(encoding="utf-8").lower()
        for package in forbidden:
            assert package not in locked, f"{package} must not be installed from {relative_path}"
