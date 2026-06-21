from __future__ import annotations

from pathlib import Path
import shutil

from bioagent.config import Settings, settings_to_toml
from bioagent.databases.health import check_database_connectors
from bioagent.validation import validate_environment, validate_workflow


def initialize_workspace(
    config_path: str | Path,
    agent_name: str = "hermes",
    force: bool = False,
) -> dict[str, object]:
    target_path = Path(config_path)
    settings = Settings()
    detected = _detect_binaries()
    _apply_detected_binaries(settings, detected)

    root_directories = [
        Path(settings.pipeline.output_root),
        Path(settings.retrieval.local_mirror_root),
        Path(settings.blast.database_root),
        Path(settings.domains.pfam_database).parent,
    ]
    created_directories: list[str] = []
    for directory in root_directories:
        if not directory.exists():
            directory.mkdir(parents=True, exist_ok=True)
            created_directories.append(str(directory))

    target_path.parent.mkdir(parents=True, exist_ok=True)
    if target_path.exists() and not force:
        return {
            "config_path": str(target_path),
            "created": False,
            "message": "Configuration already exists. Re-run with force to overwrite.",
            "detected_binaries": detected,
            "created_directories": created_directories,
            "default_agent": agent_name,
        }

    settings.pipeline.default_agent = agent_name
    target_path.write_text(settings_to_toml(settings), encoding="utf-8")
    return {
        "config_path": str(target_path),
        "created": True,
        "message": "Configuration written with discovered local tool paths and starter directories.",
        "detected_binaries": detected,
        "created_directories": created_directories,
        "default_agent": agent_name,
    }


def quickstart_guide(config_path: str | Path, agent_name: str = "hermes") -> dict[str, object]:
    config_file = Path(config_path)
    settings = Settings.load(config_file) if config_file.exists() else Settings()
    workflow_path = Path(settings.pipeline.workflow_root) / f"{agent_name}_workflow.yaml"
    validation = validate_environment(settings, workflow_path=workflow_path)
    sample_query = "ATGGCCATTGTAATGGGCCGCTGAAAGGGTGCCCGATAG"
    return {
        "config_path": str(config_file),
        "agent": agent_name,
        "workflow_path": str(workflow_path),
        "sample_query": sample_query,
        "suggested_commands": [
            f"python3 -m bioagent.cli doctor --config {config_file}",
            f'python3 -m bioagent.cli run "{sample_query}" --agent {agent_name} --config {config_file}',
        ],
        "validation_summary": validation["summary"],
    }


def doctor_report(config_path: str | Path, workflow_path: str | Path | None = None, *, deep_blast: bool = False) -> dict[str, object]:
    config_file = Path(config_path)
    settings = Settings.load(config_file) if config_file.exists() else Settings()
    selected_workflow = Path(workflow_path) if workflow_path else Path(settings.pipeline.workflow_root) / f"{settings.pipeline.default_agent}_workflow.yaml"
    environment = validate_environment(settings, workflow_path=selected_workflow, deep_blast=deep_blast)
    workflow = validate_workflow(selected_workflow)
    connectors = check_database_connectors(settings)
    return {
        "config_path": str(config_file),
        "workflow_path": str(selected_workflow),
        "environment": environment,
        "connectors": connectors,
        "workflow": workflow,
    }


def _detect_binaries() -> dict[str, str]:
    binaries = {
        "blastn_bin": "blastn",
        "blastp_bin": "blastp",
        "blastx_bin": "blastx",
        "tblastn_bin": "tblastn",
        "hmmscan_bin": "hmmscan",
        "mafft_bin": "mafft",
        "clustalo_bin": "clustalo",
    }
    detected: dict[str, str] = {}
    for setting_name, binary_name in binaries.items():
        resolved = shutil.which(binary_name)
        if resolved:
            detected[setting_name] = resolved
    return detected


def _apply_detected_binaries(settings: Settings, detected: dict[str, str]) -> None:
    for setting_name, resolved_path in detected.items():
        if hasattr(settings.blast, setting_name):
            setattr(settings.blast, setting_name, resolved_path)
        elif hasattr(settings.domains, setting_name):
            setattr(settings.domains, setting_name, resolved_path)
        elif hasattr(settings.alignment, setting_name):
            setattr(settings.alignment, setting_name, resolved_path)
