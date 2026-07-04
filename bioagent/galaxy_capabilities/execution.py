from __future__ import annotations

from pathlib import Path
from typing import Any
import json
import re
import shutil

from bioagent.galaxy_capabilities.models import GalaxyExecutionPlan
from bioagent.galaxy_tools import is_placeholder_tool_id
from bioagent.integrations.galaxy import GalaxyIntegrationError
from bioagent.pipeline.galaxy_outputs import normalize_dynamic_galaxy_outputs


GALAXY_OK_STATES = {"ok"}


def execute_trusted_galaxy_route(
    plan: GalaxyExecutionPlan | dict[str, Any],
    service: Any,
    *,
    inputs: dict[str, Any],
    download_dir: str | Path,
) -> dict[str, Any]:
    """Run one trusted Galaxy DESeq2 tool route, or return an honest blocked payload."""

    plan_payload = _plan_payload(plan)
    server_name, client = _resolve_client(service)
    probe = _authenticated_probe(client)
    if not bool(probe.get("authenticated")):
        return _blocked(
            probe.get("blocker") or "auth_required_401",
            probe=probe,
            reason=str(probe.get("detail") or "Galaxy authentication is required."),
        )

    route_check = _trusted_deseq2_route_issue(plan_payload)
    if route_check:
        return _blocked(route_check, probe=probe, reason="No trusted DESeq2 Galaxy tool route is available.")

    output_root = Path(download_dir)
    raw_output_dir = output_root / "galaxy_outputs"
    tool_id = str(plan_payload.get("capability_id") or "").strip()
    try:
        handle = client.submit_tool_run(
            tool_id=tool_id,
            input_paths=_input_paths(inputs),
            input_bindings={str(key): str(value) for key, value in dict(plan_payload.get("input_bindings", {}) or {}).items()},
            parameter_bindings=dict(plan_payload.get("parameter_bindings", {}) or {}),
            output_dir=raw_output_dir,
        )
        handle = _wait_for_completion(client, handle)
    except GalaxyIntegrationError as exc:
        _cleanup_partial_outputs(raw_output_dir)
        return _blocked(
            _failure_state_from_exception(exc) or "galaxy_execution_failed",
            probe=probe,
            reason=str(exc),
            galaxy_jobs=[],
        )

    state = str(getattr(handle, "state", "") or "").strip().lower()
    job_record = _job_record(handle, server_name=server_name, plan_payload=plan_payload, downloaded_outputs={})
    if state not in GALAXY_OK_STATES:
        _cleanup_partial_outputs(raw_output_dir)
        return _blocked(state or "galaxy_execution_failed", probe=probe, reason=f"Galaxy job ended in state '{state}'.", galaxy_jobs=[job_record])

    try:
        downloaded_outputs = dict(
            client.collect_tool_outputs(
                handle,
                destination_dir=raw_output_dir,
                output_expectations=dict(plan_payload.get("output_expectations", {}) or {}),
            )
        )
    except GalaxyIntegrationError as exc:
        _cleanup_partial_outputs(raw_output_dir)
        return _blocked(
            _failure_state_from_exception(exc) or "galaxy_output_download_failed",
            probe=probe,
            reason=str(exc),
            galaxy_jobs=[job_record],
        )

    job_record = _job_record(handle, server_name=server_name, plan_payload=plan_payload, downloaded_outputs=downloaded_outputs)
    output_root.mkdir(parents=True, exist_ok=True)
    galaxy_jobs_path = output_root / "galaxy_jobs.json"
    galaxy_jobs = [_json_safe(job_record)]
    galaxy_jobs_path.write_text(json.dumps(galaxy_jobs, indent=2), encoding="utf-8")

    contract = _normalization_contract(inputs, plan_payload)
    summary = normalize_dynamic_galaxy_outputs(
        contract,
        output_dir=output_root,
        provenance={
            "server_name": server_name,
            "history_id": getattr(handle, "history_id", None),
            "job_id": getattr(handle, "job_id", None),
            "tool_id": getattr(handle, "tool_id", tool_id),
            "state": getattr(handle, "state", None),
            "capability_plan": plan_payload,
            "capability_execution_kind": plan_payload.get("execution_kind"),
            "capability_id": tool_id,
            "galaxy_jobs_path": str(galaxy_jobs_path),
        },
        downloaded_outputs=downloaded_outputs,
    )

    return {
        "status": "completed",
        "blocker": None,
        "outputs": downloaded_outputs,
        "galaxy_jobs": galaxy_jobs,
        "galaxy_jobs_path": str(galaxy_jobs_path),
        "normalized": _normalized_artifacts(summary, plan_payload),
        "analysis_summary": summary,
        "probe": probe,
    }


def _plan_payload(plan: GalaxyExecutionPlan | dict[str, Any]) -> dict[str, Any]:
    if isinstance(plan, GalaxyExecutionPlan):
        return plan.to_dict()
    return dict(plan or {})


def _resolve_client(service: Any) -> tuple[str, Any]:
    if hasattr(service, "client_for"):
        server_name, client = service.client_for()
        return str(server_name or getattr(client, "server_name", "") or "base"), client
    return str(getattr(service, "server_name", "") or "base"), service


def _authenticated_probe(client: Any) -> dict[str, Any]:
    probe_fn = getattr(client, "authenticated_probe", None)
    if probe_fn is None:
        return {
            "server_name": str(getattr(client, "server_name", "") or "base"),
            "service_reachable": False,
            "authenticated": False,
            "status_code": None,
            "blocker": "galaxy_probe_unavailable",
            "detail": "Galaxy client does not expose authenticated_probe.",
        }
    try:
        return dict(probe_fn(timeout=10.0) or {})
    except TypeError:
        return dict(probe_fn() or {})


def _trusted_deseq2_route_issue(plan: dict[str, Any]) -> str | None:
    if str(plan.get("execution_kind") or "").strip() != "tool":
        return "no_trusted_route"
    tool_id = str(plan.get("capability_id") or "").strip()
    if not tool_id or is_placeholder_tool_id(tool_id):
        return "no_trusted_route"
    metadata = dict(plan.get("metadata", {}) or {})
    trust_tier = str(plan.get("trust_tier") or metadata.get("trust_tier") or "").strip()
    if trust_tier not in {"trusted_validated", "trusted_provenance", "validated", "provenance"}:
        return "no_trusted_route"
    template = str(metadata.get("tool_template") or plan.get("tool_template") or "").strip().lower()
    if template != "deseq2" and "deseq2" not in tool_id.lower():
        return "no_trusted_route"
    if not bool(plan.get("auto_run_eligible", True)):
        return "no_trusted_route"
    return None


def _input_paths(inputs: dict[str, Any]) -> dict[str, str | Path]:
    return {
        role: value
        for role, value in dict(inputs or {}).items()
        if role in {"count_matrix", "sample_sheet"} and value is not None
    }


def _wait_for_completion(client: Any, handle: Any) -> Any:
    if hasattr(client, "wait_for_completion"):
        return client.wait_for_completion(handle)
    if hasattr(client, "poll_job"):
        return client.poll_job(handle)
    return handle


def _job_record(
    handle: Any,
    *,
    server_name: str,
    plan_payload: dict[str, Any],
    downloaded_outputs: dict[str, str],
) -> dict[str, Any]:
    metadata = dict(getattr(handle, "metadata", {}) or {})
    return {
        "server_name": server_name,
        "history_id": getattr(handle, "history_id", None),
        "job_id": getattr(handle, "job_id", None),
        "tool_id": getattr(handle, "tool_id", plan_payload.get("capability_id")),
        "state": getattr(handle, "state", None),
        "host": getattr(handle, "host", None),
        "output_path": getattr(handle, "output_path", None),
        "downloaded_outputs": dict(downloaded_outputs),
        "metadata": _json_safe(metadata),
        "capability_plan": _json_safe(plan_payload),
    }


def _normalization_contract(inputs: dict[str, Any], plan_payload: dict[str, Any]) -> dict[str, Any]:
    contract = dict(inputs.get("contract", {}) or {}) if isinstance(inputs.get("contract"), dict) else {}
    input_files = dict(contract.get("input_files", {}) or {})
    if inputs.get("count_matrix") is not None:
        input_files.setdefault("count_matrix", str(inputs["count_matrix"]))
    if inputs.get("sample_sheet") is not None:
        input_files.setdefault("sample_sheet", str(inputs["sample_sheet"]))
    contract["input_files"] = input_files
    contract.setdefault("analysis_subtype", "bulk_rnaseq_count_matrix")
    contract.setdefault("count_matrix_path", input_files.get("count_matrix"))
    contract.setdefault("sample_sheet_path", input_files.get("sample_sheet"))
    contract.setdefault("expected_output_roles", list(dict(plan_payload.get("output_expectations", {}) or {}).keys()) or ["differential_expression"])
    return contract


def _normalized_artifacts(summary: dict[str, Any], plan_payload: dict[str, Any]) -> dict[str, str]:
    artifacts = dict(summary.get("artifacts", {}) or {})
    expected_roles = list(dict(plan_payload.get("output_expectations", {}) or {}).keys()) or ["differential_expression"]
    return {role: str(artifacts[role]) for role in expected_roles if artifacts.get(role)}


def _blocked(
    blocker: object,
    *,
    probe: dict[str, Any] | None = None,
    reason: str = "",
    galaxy_jobs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "status": "blocked",
        "blocker": str(blocker or "blocked"),
        "reason": reason,
        "outputs": {},
        "galaxy_jobs": list(galaxy_jobs or []),
        "normalized": {},
        "probe": dict(probe or {}),
    }


def _failure_state_from_exception(exc: Exception) -> str | None:
    text = str(exc)
    match = re.search(r"(?:terminal state|last state) (?:was )?'([^']+)'", text)
    if match:
        return match.group(1).strip().lower() or None
    return None


def _cleanup_partial_outputs(path: Path) -> None:
    try:
        if path.is_dir():
            shutil.rmtree(path)
        elif path.exists():
            path.unlink()
    except OSError:
        pass


def _json_safe(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))
