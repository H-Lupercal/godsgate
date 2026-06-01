from __future__ import annotations

from typing import Any

from bioagent.galaxy_capabilities.models import GalaxyCapabilityCandidate, GalaxyExecutionPlan


SUPPORTED_TOOL_TEMPLATES = {"bulk_rnaseq_count_matrix": {"deseq2"}}


def plan_galaxy_execution(
    *,
    analysis_subtype: str,
    contract: dict[str, Any],
    candidates: list[GalaxyCapabilityCandidate],
    policy: dict[str, Any] | None = None,
    workflow_resolution: dict[str, Any] | None = None,
) -> GalaxyExecutionPlan:
    policy = dict(policy or {})
    if analysis_subtype not in SUPPORTED_TOOL_TEMPLATES:
        workflow_plan = _plan_workflow(contract, candidates, workflow_resolution)
        if workflow_plan.auto_run_eligible or workflow_plan.review_required:
            return workflow_plan
        return GalaxyExecutionPlan(
            execution_kind="blocked",
            reason=f"Galaxy capability execution does not support analysis subtype '{analysis_subtype}' in v1.",
            blocking_issues=["unsupported_analysis_subtype"],
        )

    workflow_plan = _plan_workflow(contract, candidates, workflow_resolution)
    if workflow_plan.auto_run_eligible:
        return workflow_plan

    if bool(policy.get("allow_high_confidence_tools", True)):
        tool_plan = _plan_supported_tool(analysis_subtype, contract, candidates)
        if tool_plan.auto_run_eligible:
            return tool_plan
        if tool_plan.review_required:
            return tool_plan

    if workflow_plan.review_required:
        return workflow_plan

    return GalaxyExecutionPlan(
        execution_kind="blocked",
        reason="No trusted workflow or supported single-tool Galaxy capability could be bound safely.",
        blocking_issues=["no_viable_capability"],
        metadata={"workflow_plan": workflow_plan.to_dict()},
    )


def validate_galaxy_capability_plan(plan: GalaxyExecutionPlan | dict[str, Any]) -> dict[str, Any]:
    payload = plan.to_dict() if isinstance(plan, GalaxyExecutionPlan) else dict(plan or {})
    return {
        "ok": bool(payload.get("auto_run_eligible")) and not payload.get("blocking_issues"),
        "execution_kind": payload.get("execution_kind"),
        "capability_id": payload.get("capability_id"),
        "review_required": bool(payload.get("review_required")),
        "blocking_issues": list(payload.get("blocking_issues", []) or []),
    }


def _plan_workflow(
    contract: dict[str, Any],
    candidates: list[GalaxyCapabilityCandidate],
    workflow_resolution: dict[str, Any] | None,
) -> GalaxyExecutionPlan:
    resolution = dict(workflow_resolution or {})
    if resolution:
        candidate = _candidate_from_workflow_resolution(resolution)
        if candidate is not None:
            candidates = [candidate, *candidates]

    for candidate in candidates:
        if candidate.capability_type != "workflow" or not candidate.runnable:
            continue
        metadata = dict(candidate.metadata or {})
        selection_mode = str(metadata.get("selection_mode") or "").strip()
        input_mapping = dict(metadata.get("input_role_mapping", {}) or {})
        if not input_mapping:
            input_mapping = _infer_workflow_input_mapping(contract, candidate)
        if not _has_required_bindings(contract, input_mapping):
            continue
        if selection_mode == "registry_trusted" or candidate.source == "registry":
            return GalaxyExecutionPlan(
                execution_kind="workflow",
                capability_id=candidate.capability_id,
                confidence=float(metadata.get("workflow_selection_confidence", metadata.get("confidence", 1.0)) or 1.0),
                reason=str(metadata.get("workflow_selection_reason") or "Trusted Galaxy workflow matched the input contract."),
                input_bindings=input_mapping,
                parameter_bindings=dict(metadata.get("parameters", {}) or {}),
                output_expectations=dict(metadata.get("output_role_mapping", {}) or {}),
                auto_run_eligible=True,
                metadata={"workflow_resolution": metadata, "candidate": candidate.to_dict()},
            )
        if selection_mode in {"hermes_selected", "metadata_selected", "fallback_configured_mapping"}:
            selected_id = str(metadata.get("selected_workflow_id") or candidate.capability_id).strip()
            if selected_id and selected_id == candidate.capability_id:
                return GalaxyExecutionPlan(
                    execution_kind="workflow",
                    capability_id=candidate.capability_id,
                    confidence=float(metadata.get("workflow_selection_confidence", metadata.get("confidence", 0.75)) or 0.75),
                    reason=str(metadata.get("workflow_selection_reason") or "Galaxy workflow candidate matched the input contract."),
                    input_bindings=input_mapping,
                    parameter_bindings=dict(metadata.get("parameters", {}) or {}),
                    output_expectations=dict(metadata.get("output_role_mapping", {}) or {}),
                    auto_run_eligible=True,
                    metadata={"workflow_resolution": metadata, "candidate": candidate.to_dict()},
                )
        if selection_mode == "workflow_review_required":
            return GalaxyExecutionPlan(
                execution_kind="workflow_review_required",
                capability_id=candidate.capability_id,
                confidence=float(metadata.get("workflow_selection_confidence", metadata.get("confidence", 0.0)) or 0.0),
                reason=str(metadata.get("workflow_selection_reason") or "Galaxy workflow requires review before auto-run."),
                input_bindings=input_mapping,
                output_expectations=dict(metadata.get("output_role_mapping", {}) or {}),
                review_required=True,
                blocking_issues=["workflow_review_required"],
                metadata={"workflow_resolution": metadata, "candidate": candidate.to_dict()},
            )
    return GalaxyExecutionPlan(execution_kind="blocked", reason="No workflow candidate had complete safe bindings.", blocking_issues=["no_viable_workflow"])


def _plan_supported_tool(
    analysis_subtype: str,
    contract: dict[str, Any],
    candidates: list[GalaxyCapabilityCandidate],
) -> GalaxyExecutionPlan:
    for candidate in candidates:
        if candidate.capability_type != "tool" or not candidate.runnable:
            continue
        tool_key = _supported_tool_key(candidate)
        if tool_key not in SUPPORTED_TOOL_TEMPLATES.get(analysis_subtype, set()):
            continue
        if tool_key == "deseq2":
            return _plan_deseq2_tool(contract, candidate)
    return GalaxyExecutionPlan(execution_kind="blocked", reason="No supported Galaxy tool template matched.", blocking_issues=["no_supported_tool_template"])


def _plan_deseq2_tool(contract: dict[str, Any], candidate: GalaxyCapabilityCandidate) -> GalaxyExecutionPlan:
    input_files = dict(contract.get("input_files", {}) or {})
    if "count_matrix" not in input_files or "sample_sheet" not in input_files:
        return GalaxyExecutionPlan(
            execution_kind="blocked",
            capability_id=candidate.capability_id,
            reason="DESeq2 execution requires count_matrix and sample_sheet inputs.",
            blocking_issues=["incomplete_input_binding"],
        )
    tool_inputs = dict(candidate.tool_inputs or {})
    count_input = _find_tool_input(tool_inputs, ("count_matrix", "counts", "count table", "count_table"))
    sample_input = _find_tool_input(tool_inputs, ("sample_sheet", "samples", "sample table", "sample_table", "factor"))
    if not count_input or not sample_input:
        return GalaxyExecutionPlan(
            execution_kind="tool_review_required",
            capability_id=candidate.capability_id,
            reason="DESeq2 was plausible, but tool input metadata did not expose count matrix and sample sheet bindings.",
            review_required=True,
            blocking_issues=["tool_review_required"],
            metadata={"candidate": candidate.to_dict()},
        )
    return GalaxyExecutionPlan(
        execution_kind="tool",
        capability_id=candidate.capability_id,
        confidence=0.9,
        reason="Supported DESeq2 count-matrix template matched complete runtime inputs.",
        input_bindings={"count_matrix": count_input, "sample_sheet": sample_input},
        parameter_bindings=_deseq2_parameters(contract),
        output_expectations={"differential_expression": "differential_expression"},
        auto_run_eligible=True,
        metadata={"candidate": candidate.to_dict(), "tool_template": "deseq2"},
    )


def _candidate_from_workflow_resolution(resolution: dict[str, Any]) -> GalaxyCapabilityCandidate | None:
    workflow_id = str(resolution.get("selected_workflow_id") or "").strip()
    selected = dict(resolution.get("selected_candidate", {}) or {})
    if not workflow_id and selected:
        workflow_id = str(selected.get("candidate_id") or selected.get("id") or selected.get("workflow_id") or "").strip()
    if not workflow_id:
        return None
    return GalaxyCapabilityCandidate.from_workflow(
        workflow_id=workflow_id,
        name=str(selected.get("name") or workflow_id),
        source="registry" if resolution.get("selection_mode") == "registry_trusted" else str(selected.get("source") or ""),
        owner=str(selected.get("owner") or ""),
        input_steps=[dict(item) for item in list(selected.get("input_steps", []) or []) if isinstance(item, dict)],
        missing_tools=list(selected.get("missing_tools", []) or []),
        published=bool(selected.get("published", False)),
        importable=bool(selected.get("importable", False)),
        requires_import=bool(selected.get("requires_import", False)),
        description=str(selected.get("annotation") or selected.get("description") or ""),
        metadata=resolution,
    )


def _infer_workflow_input_mapping(contract: dict[str, Any], candidate: GalaxyCapabilityCandidate) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for local_role in dict(contract.get("input_files", {}) or {}).keys():
        role_terms = str(local_role).replace("_", " ").lower().split()
        for step in candidate.input_steps:
            label = str(step.get("label") or step.get("name") or "").lower()
            step_id = str(step.get("id") or step.get("_step_key") or "").strip()
            if step_id and all(term in label for term in role_terms):
                mapping[str(local_role)] = step_id
                break
    return mapping


def _has_required_bindings(contract: dict[str, Any], bindings: dict[str, Any]) -> bool:
    return all(role in bindings for role in dict(contract.get("input_files", {}) or {}).keys())


def _supported_tool_key(candidate: GalaxyCapabilityCandidate) -> str:
    haystack = " ".join([candidate.capability_id, candidate.name, candidate.description]).lower()
    if "deseq2" in haystack:
        return "deseq2"
    return ""


def _find_tool_input(inputs: dict[str, Any], names: tuple[str, ...]) -> str:
    normalized = {str(key).lower().replace("-", "_").replace(" ", "_"): str(key) for key in inputs.keys()}
    for name in names:
        key = name.lower().replace("-", "_").replace(" ", "_")
        if key in normalized:
            return normalized[key]
    for raw_key, original in normalized.items():
        if any(name.lower().replace(" ", "_") in raw_key for name in names):
            return original
    return ""


def _deseq2_parameters(contract: dict[str, Any]) -> dict[str, Any]:
    contrasts = list(contract.get("contrasts", []) or [])
    first = dict(contrasts[0] if contrasts and isinstance(contrasts[0], dict) else {})
    contrast_name = str(first.get("name") or "").strip()
    if not contrast_name:
        a = str(first.get("condition_a") or "").strip()
        b = str(first.get("condition_b") or "").strip()
        contrast_name = f"{b}_vs_{a}" if a and b else "primary_contrast"
    return {
        "contrast": contrast_name,
        "contrasts": contrasts,
        "gene_identifier_type": str(contract.get("gene_identifier_type", "unknown")),
    }
