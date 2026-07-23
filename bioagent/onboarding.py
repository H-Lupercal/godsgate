from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from copy import deepcopy

from bioagent.agent.hermes_inference import HermesInferenceClient
from bioagent.config import Settings, apply_environment_overrides, settings_to_toml
from bioagent.databases.health import check_database_connectors
from bioagent.galaxy_capabilities.matrix import build_capability_matrix
from bioagent.integrations.model_service import ModelBlocker
from bioagent.research.execution import build_capability_status
from bioagent.validation import validate_environment, validate_workflow
from bioagent.environment import EnvironmentFileError, load_environment_file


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


def doctor_report(
    config_path: str | Path,
    workflow_path: str | Path | None = None,
    *,
    deep_blast: bool = False,
    live_models: bool = False,
    hosted: bool = False,
) -> dict[str, object]:
    config_file = Path(config_path)
    settings = Settings.load(config_file) if config_file.exists() else Settings()
    selected_workflow = Path(workflow_path) if workflow_path else Path(settings.pipeline.workflow_root) / f"{settings.pipeline.default_agent}_workflow.yaml"
    environment = validate_environment(settings, workflow_path=selected_workflow, deep_blast=deep_blast)
    workflow = validate_workflow(selected_workflow)
    connectors = check_database_connectors(settings)
    capability_matrix = build_capability_matrix(settings)
    ai_models = build_capability_status(settings)
    return {
        "config_path": str(config_file),
        "workflow_path": str(selected_workflow),
        "environment": environment,
        "connectors": connectors,
        "capability_matrix": capability_matrix,
        "ai_models": ai_models,
        "live_model_probes": _live_model_probe_report(ai_models) if live_models else {},
        "hosted_probes": _hosted_probe_report(settings) if hosted else {},
        "hosted_setup": hosted_provider_setup(settings),
        "workflow": workflow,
    }


def _hosted_probe_report(settings: Settings) -> dict[str, object]:
    """Run provider-documented, non-workload probes only."""

    from bioagent.integrations.bionemo_nim import BioNeMoClient
    from bioagent.integrations.galaxy import GalaxyService
    from bioagent.integrations.galaxy_tool_executor import CONTRACTS
    from bioagent.integrations.modal_gateway import ModalGatewayClient

    modal = ModalGatewayClient(settings.modal_gateway)
    modal_operations = (
        "alphamissense",
        "alphafold3",
        "boltz2",
        "chai1",
        "clean",
        "colabfold",
        "deeploc",
        "deepfri",
        "diffdock",
        "esmfold",
        "evo2_score",
        "eggnog_lookup",
        "openfold3",
        "noncode_lookup",
        "proteinmpnn",
        "rfdiffusion",
    )
    nvidia = BioNeMoClient(settings.bionemo)
    try:
        _server_name, galaxy_client = GalaxyService(settings).client_for()
        galaxy_auth = galaxy_client.authenticated_probe(timeout=10.0)
    except Exception as exc:
        galaxy_client = None
        galaxy_auth = {
            "service_reachable": False,
            "authenticated": False,
            "blocker": "probe_error",
            "detail": str(exc),
        }
    galaxy_operations: dict[str, dict[str, object]] = {}
    for operation, contract in sorted(CONTRACTS.items()):
        visible = False
        if galaxy_client is not None and contract.tool_id and galaxy_auth.get("authenticated"):
            try:
                visible = bool(galaxy_client.show_tool(contract.tool_id))
            except Exception:
                visible = False
        blocker = None
        if not contract.tool_id:
            blocker = ModelBlocker.MANAGED_ENDPOINT_MISSING.value
        elif not galaxy_auth.get("authenticated"):
            blocker = str(galaxy_auth.get("blocker") or "galaxy_authentication_required")
        elif not visible:
            blocker = "live_visible_missing"
        galaxy_operations[operation] = {
            "configured": bool(contract.tool_id),
            "reachable": bool(galaxy_auth.get("service_reachable")),
            "authenticated": bool(galaxy_auth.get("authenticated")),
            "contract_verified": visible,
            "workload_verified": False,
            "ready": blocker is None,
            "blocker": blocker,
            "provider": "galaxy",
            "backend": contract.tool_id,
            "model": contract.version,
        }
    return {
        "modal_gateway": modal.probe().to_dict(),
        "modal_operations": {
            operation: modal.probe_operation(operation).to_dict()
            for operation in modal_operations
        },
        "nvidia_operations": {
            operation: nvidia.operation_readiness(operation, live=True).to_dict()
            for operation in ("boltz2", "openfold3", "evo2", "rfdiffusion", "proteinmpnn", "diffdock")
        },
        "galaxy_auth": galaxy_auth,
        "galaxy_operations": galaxy_operations,
        "workload_submitted": False,
    }


def _live_model_probe_report(status: dict[str, object]) -> dict[str, dict[str, object]]:
    """Describe safe live-probe support without submitting biological inputs."""

    report: dict[str, dict[str, object]] = {}
    for operation, raw in status.items():
        row = dict(raw or {}) if isinstance(raw, dict) else {}
        if not row.get("remote_data"):
            continue
        if not row.get("configured") or not row.get("ready_local"):
            report[operation] = {
                "live_verified": False,
                "blocker": row.get("blocker") or "disabled",
                "detail": row.get("detail") or "Configure the backend before requesting a live probe.",
            }
            continue
        report[operation] = {
            "live_verified": False,
            "blocker": "live_probe_unsupported",
            "detail": "No provider-documented zero-workload probe is configured; no biological input was submitted.",
        }
    return report


def run_onboarding(
    config_path: str | Path,
    *,
    interactive: bool = True,
    answers: dict | None = None,
    workflow_path: str | Path | None = None,
) -> dict:
    """Return a first-run readiness report without exposing secret values."""

    config_file = Path(config_path)
    answers_payload = dict(answers or {})
    if not config_file.exists():
        initialize_workspace(config_file)
    settings = Settings.load(config_file)
    _apply_onboarding_answers(settings, answers_payload)
    _default_remote_blast_when_local_missing(settings)
    if interactive and sys.stdin.isatty():
        _prompt_for_onboarding_answers(settings, answers_payload)
    if bool(answers_payload.get("write_config")):
        _write_non_secret_settings(config_file, settings)

    hermes_probe = _probe_hermes(settings)
    if interactive and not bool(hermes_probe.get("ok")) and bool(answers_payload.get("start_hermes")):
        hermes_probe = _start_and_probe_hermes(config_file, settings)

    checks = doctor_report(config_file, workflow_path=workflow_path)
    capability_matrix = build_capability_matrix(settings)
    starter_flows = _starter_flows(config_file, settings, hermes_ready=bool(hermes_probe.get("ok")), capability_matrix=capability_matrix)
    blockers = _onboarding_blockers(checks, hermes_probe, starter_flows)
    next_commands = _next_commands(config_file, blockers, starter_flows)
    return {
        "config_path": str(config_file),
        "ready_for_first_run": _ready_for_first_run(checks, hermes_probe, starter_flows, blockers),
        "blockers": blockers,
        "next_commands": next_commands,
        "checks": checks,
        "capability_matrix": capability_matrix,
        "starter_flows": starter_flows,
        "secrets": _secret_status(),
        "hosted_setup": hosted_provider_setup(settings),
    }


def hosted_provider_setup(settings: Settings) -> dict[str, object]:
    """Return secret-free, conversational setup guidance for hosted providers."""

    credential_file = str(Path.home() / ".config" / "godsgate" / "hosted-services.env")
    biohub_configured = bool(
        str(settings.esm.token or "").strip()
        or str(settings.structure_prediction.forge_token or "").strip()
    )
    nvidia_configured = bool(str(settings.bionemo.api_key or "").strip())
    galaxy_configured = bool(
        any(str(server.api_key or "").strip() for server in settings.galaxy_servers.values())
        or str(settings.galaxy.api_key or "").strip()
    )
    modal_url = bool(str(settings.modal_gateway.base_url or "").strip())
    modal_auth = bool(
        str(settings.modal_gateway.proxy_token_id or "").strip()
        and str(settings.modal_gateway.proxy_token_secret or "").strip()
    )
    providers = [
        _provider_setup_row(
            "galaxy",
            "Hosted scientific tools and workflows",
            "configured" if galaxy_configured else "credential_missing",
            ["GODSGATE_GALAXY_BASE_API_KEY"],
            "https://usegalaxy.org/user/api_key",
            "Sign in, open User → Preferences → Manage API key, and create or copy the key.",
        ),
        _provider_setup_row(
            "hermes",
            "Hosted reasoning and manuscript inference",
            "probe_required" if settings.hermes.enabled else "disabled",
            ["GODSGATE_HERMES_BRIDGE_TOKEN"],
            "https://platform.openai.com/api-keys",
            "Keep the hosted model credential in Hermes; Godsgate only needs the bridge token when bridge authentication is enabled.",
        ),
        _provider_setup_row(
            "biohub",
            "ESMC embeddings and ESMFold2",
            "configured" if biohub_configured else "credential_missing",
            ["GODSGATE_BIOHUB_API_TOKEN"],
            "https://biohub.ai/console",
            "Create a Biohub developer token.",
        ),
        _provider_setup_row(
            "nvidia",
            "Hosted or remotely deployed NVIDIA NIMs",
            "configured" if nvidia_configured else "credential_missing",
            ["GODSGATE_NGC_API_KEY"],
            "https://org.ngc.nvidia.com/setup/api-keys",
            "Create an NGC personal key with NVIDIA Public API Endpoints and Catalog permissions.",
        ),
        _provider_setup_row(
            "modal",
            "Managed remote endpoints for models without a stable vendor API",
            "endpoint_missing" if not modal_url else "credential_missing" if not modal_auth else "configured",
            [
                "GODSGATE_MODAL_PROXY_TOKEN_ID",
                "GODSGATE_MODAL_PROXY_TOKEN_SECRET",
            ],
            "https://modal.com/signup",
            "Create a workspace, deploy the Godsgate gateway, then set its URL and the scoped proxy token ID/secret pair.",
            endpoint_env="GODSGATE_MODAL_GATEWAY_URL",
        ),
        _provider_setup_row(
            "ncbi",
            "Higher-rate NCBI E-utilities",
            "configured" if settings.retrieval.ncbi_api_key else "optional_credential_missing",
            ["GODSGATE_NCBI_API_KEY"],
            "https://www.ncbi.nlm.nih.gov/account/settings/",
            "Create the API key from My NCBI Account Settings.",
        ),
        _provider_setup_row(
            "openalex",
            "Sustained OpenAlex literature retrieval",
            "configured" if settings.retrieval.openalex_api_key else "optional_credential_missing",
            ["GODSGATE_OPENALEX_API_KEY"],
            "https://openalex.org/settings/api",
            "Create an OpenAlex API key if higher-volume literature retrieval is needed.",
        ),
    ]
    return {
        "credential_file": credential_file,
        "security_message": (
            "Never paste API keys or tokens into Hermes or another conversation. "
            f"Store them in {credential_file} with mode 600, then ask Godsgate to recheck setup."
        ),
        "providers": providers,
        "commands": [
            f'install -d -m 700 "{Path(credential_file).parent}"',
            f'install -m 600 /dev/null "{credential_file}"',
            (
                "python3 -m bioagent.cli doctor --config configs/system.toml "
                f'--env-file "{credential_file}" --hosted --json'
            ),
        ],
    }


def refresh_hosted_provider_setup(
    settings: Settings,
    credential_file: str | Path | None = None,
) -> dict[str, object]:
    """Reload the protected dotenv file and return secret-free provider state."""

    path = Path(credential_file or Path.home() / ".config" / "godsgate" / "hosted-services.env").expanduser()
    loaded: list[str] = []
    reload_error: str | None = None
    if path.exists():
        try:
            loaded = load_environment_file(path)
            apply_environment_overrides(settings)
        except EnvironmentFileError as exc:
            reload_error = str(exc)
    setup = hosted_provider_setup(settings)
    setup["credential_file"] = str(path)
    setup["loaded_environment_variables"] = loaded
    setup["credential_reload"] = "error" if reload_error else "loaded" if loaded else "not_found_or_empty"
    if reload_error:
        setup["credential_reload_error"] = reload_error
    return setup


def _provider_setup_row(
    provider: str,
    capability: str,
    state: str,
    credential_env: list[str],
    acquisition_url: str,
    action: str,
    *,
    endpoint_env: str | None = None,
) -> dict[str, object]:
    row: dict[str, object] = {
        "provider": provider,
        "capability": capability,
        "state": state,
        "credential_env": credential_env,
        "acquisition_url": acquisition_url,
        "action": action,
    }
    if endpoint_env:
        row["endpoint_env"] = endpoint_env
    return row


def _apply_onboarding_answers(settings: Settings, answers: dict[str, object]) -> None:
    hermes_url = _string_answer(answers, "hermes_base_url")
    if hermes_url:
        settings.hermes.base_url = hermes_url
    galaxy_url = _string_answer(answers, "galaxy_url")
    if galaxy_url:
        settings.galaxy.base_url = galaxy_url
        if "base" in settings.galaxy_servers:
            settings.galaxy_servers["base"].url = galaxy_url
    ncbi_email = _string_answer(answers, "ncbi_email")
    if ncbi_email:
        settings.retrieval.email = ncbi_email
    remote_mode = _string_answer(answers, "blast_remote_mode")
    if remote_mode in {"never", "fallback", "always"}:
        settings.blast.remote_mode = remote_mode


def _prompt_for_onboarding_answers(settings: Settings, answers: dict[str, object]) -> None:
    hermes_url = input(f"Hermes base URL [{settings.hermes.base_url}]: ").strip()
    if hermes_url:
        settings.hermes.base_url = hermes_url
    galaxy_url = input(f"Galaxy URL [{settings.galaxy.base_url}]: ").strip()
    if galaxy_url:
        settings.galaxy.base_url = galaxy_url
        if "base" in settings.galaxy_servers:
            settings.galaxy_servers["base"].url = galaxy_url
    ncbi_email = input(f"NCBI email [{settings.retrieval.email or 'not set'}]: ").strip()
    if ncbi_email:
        settings.retrieval.email = ncbi_email
    remote_mode = input(f"BLAST remote mode [{settings.blast.remote_mode}]: ").strip().lower()
    if remote_mode in {"never", "fallback", "always"}:
        settings.blast.remote_mode = remote_mode
    if "write_config" not in answers:
        answers["write_config"] = input("Write non-secret choices to config? [y/N] ").strip().lower() in {"y", "yes"}
    if "start_hermes" not in answers:
        answers["start_hermes"] = input("Start Hermes bridge if it is offline? [y/N] ").strip().lower() in {"y", "yes"}


def _default_remote_blast_when_local_missing(settings: Settings) -> None:
    try:
        status = dict(build_capability_status(settings) or {})
    except Exception:
        return
    nt_ready = bool(dict(status.get("blast_nt", {}) or {}).get("ready"))
    nr_ready = bool(dict(status.get("blast_nr", {}) or {}).get("ready"))
    if not nt_ready and not nr_ready and str(settings.blast.remote_mode or "").lower() != "always":
        settings.blast.remote_mode = "always"


def _probe_hermes(settings: Settings) -> dict[str, object]:
    try:
        return dict(HermesInferenceClient(settings.hermes).readiness_probe() or {})
    except Exception as exc:
        return {"ok": False, "provider": "hermes", "detail": f"{exc.__class__.__name__}: {exc}"}


def _start_and_probe_hermes(config_file: Path, settings: Settings) -> dict[str, object]:
    try:
        subprocess.Popen(
            [sys.executable, "-m", "bioagent.cli", "serve-hermes", "--config", str(config_file)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception as exc:
        return {"ok": False, "provider": "hermes", "detail": f"Hermes bridge could not start: {exc.__class__.__name__}: {exc}"}
    for _ in range(20):
        time.sleep(0.25)
        probe = _probe_hermes(settings)
        if bool(probe.get("ok")):
            return probe
    return {"ok": False, "provider": "hermes", "detail": "Hermes bridge did not become ready before timeout."}


def _starter_flows(
    config_file: Path,
    settings: Settings,
    *,
    hermes_ready: bool,
    capability_matrix: dict[str, object],
) -> list[dict[str, object]]:
    local_sequence_ready = _matrix_task_runnable(capability_matrix, {"remote_blast", "blast_nt", "blast_nr"})
    bulk_rnaseq_ready = _matrix_task_runnable(capability_matrix, {"bulk_rnaseq_count_matrix"})
    imaging_ready = _matrix_task_runnable(capability_matrix, {"imaging_segmentation"})
    remote_blast_ready = str(settings.blast.remote_mode or "").lower() == "always" or local_sequence_ready
    return [
        {
            "name": "literature-only brief",
            "runnable": bool(hermes_ready),
            "command": f'python3 -m bioagent.cli research-paper "What is the evidence linking TP53 to cancer?" --config {config_file} --non-interactive --yes',
            "requires": ["hermes"],
        },
        {
            "name": "sequence annotation demo",
            "runnable": bool(remote_blast_ready),
            "command": f'python3 -m bioagent.cli run "ATGGCCATTGTAATGGGCCGCTGAAAGGGTGCCCGATAG" --config {config_file} --non-interactive --yes',
            "requires": ["blast_remote_or_local"],
        },
        {
            "name": "small protein evidence workflow",
            "runnable": bool(hermes_ready and remote_blast_ready),
            "command": f'python3 -m bioagent.cli research-paper "small protein evidence workflow for TP53 [Homo sapiens]" --config {config_file} --non-interactive --yes',
            "requires": ["hermes", "blast_remote_or_local"],
        },
        {
            "name": "RNA-seq count-matrix dry run",
            "runnable": bool(bulk_rnaseq_ready),
            "command": f'python3 -m bioagent.cli research-paper "bulk RNA-seq count matrix differential expression dry run" --config {config_file} --pipeline-mode always --non-interactive --yes',
            "requires": ["galaxy_bulk_rnaseq_count_matrix"],
        },
        {
            "name": "imaging dry run",
            "runnable": bool(imaging_ready),
            "command": f'python3 -m bioagent.cli research-paper "imaging segmentation dry run" --config {config_file} --pipeline-mode always --non-interactive --yes',
            "requires": ["galaxy_imaging_segmentation"],
        },
    ]


def _matrix_task_runnable(matrix: dict[str, object], tasks: set[str]) -> bool:
    for row in list(matrix.get("rows", []) or []):
        payload = dict(row or {})
        if str(payload.get("task")) in tasks and str(payload.get("runnable", "")).lower() == "yes":
            return True
    return False


def _onboarding_blockers(checks: dict[str, object], hermes_probe: dict[str, object], starter_flows: list[dict[str, object]]) -> list[str]:
    blockers: list[str] = []
    if not bool(hermes_probe.get("ok")):
        blockers.append("hermes_offline")
    environment = dict(checks.get("environment", {}) or {})
    summary = dict(environment.get("summary", {}) or {})
    if int(summary.get("failed") or 0) > 0 and "doctor_checks_failed" not in blockers:
        blockers.append("doctor_checks_failed")
    workflow = dict(checks.get("workflow", {}) or {})
    if workflow and workflow.get("ok") is False:
        blockers.append("workflow_invalid")
    if not any(bool(flow.get("runnable")) for flow in starter_flows):
        blockers.append("no_runnable_starter_flow")
    return blockers


def _ready_for_first_run(
    checks: dict[str, object],
    hermes_probe: dict[str, object],
    starter_flows: list[dict[str, object]],
    blockers: list[str],
) -> bool:
    if blockers:
        return False
    environment = dict(checks.get("environment", {}) or {})
    summary = dict(environment.get("summary", {}) or {})
    workflow = dict(checks.get("workflow", {}) or {})
    return (
        bool(hermes_probe.get("ok"))
        and int(summary.get("failed") or 0) == 0
        and workflow.get("ok", True) is not False
        and any(bool(flow.get("runnable")) for flow in starter_flows)
    )


def _next_commands(config_file: Path, blockers: list[str], starter_flows: list[dict[str, object]]) -> list[str]:
    commands = [f"python3 -m bioagent.cli doctor --config {config_file} --onboarding"]
    if "hermes_offline" in blockers:
        commands.append(f"python3 -m bioagent.cli serve-hermes --config {config_file}")
    for flow in starter_flows:
        if bool(flow.get("runnable")):
            commands.append(str(flow.get("command")))
            break
    return commands


def _secret_status() -> dict[str, str]:
    return {
        name: "set" if os.environ.get(name, "").strip() else "not set"
        for name in (
            "GODSGATE_API_TOKEN",
            "GODSGATE_BIOHUB_API_TOKEN",
            "GODSGATE_GALAXY_BASE_API_KEY",
            "GODSGATE_HERMES_BRIDGE_TOKEN",
            "GODSGATE_MODAL_GATEWAY_URL",
            "GODSGATE_MODAL_PROXY_TOKEN_ID",
            "GODSGATE_MODAL_PROXY_TOKEN_SECRET",
            "GODSGATE_NCBI_API_KEY",
            "GODSGATE_NGC_API_KEY",
            "GODSGATE_OPENALEX_API_KEY",
        )
    }


def _write_non_secret_settings(config_file: Path, settings: Settings) -> None:
    serializable = deepcopy(settings)
    serializable.galaxy.api_key = ""
    for server in serializable.galaxy_servers.values():
        server.api_key = ""
    serializable.retrieval.ncbi_api_key = ""
    serializable.retrieval.openalex_api_key = ""
    serializable.hermes.auth_token = ""
    serializable.protein_features.biolib_token = ""
    serializable.bionemo.api_key = ""
    serializable.structure_prediction.forge_token = ""
    serializable.esm.token = ""
    config_file.parent.mkdir(parents=True, exist_ok=True)
    config_file.write_text(settings_to_toml(serializable), encoding="utf-8")


def _string_answer(answers: dict[str, object], key: str) -> str:
    value = answers.get(key)
    return str(value).strip() if value is not None else ""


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
