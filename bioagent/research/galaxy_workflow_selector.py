from __future__ import annotations

from typing import Any

from bioagent.agent.hermes_inference import HermesInferenceClient
from bioagent.pipeline.galaxy_contracts import contract_summary


DOMAIN_KEYWORDS = {
    "general_genomics": ["genomics", "sequence", "alignment", "rna-seq", "variant"],
    "singlecell": ["single cell", "scrna", "cell clustering", "marker gene", "scanpy", "seurat"],
    "microbiology": ["microbiome", "metagenomics", "taxonomy", "pathogen", "kraken", "bracken"],
    "biodiversity_genomics": ["assembly", "annotation", "biodiversity", "non-model", "maker", "braker", "funannotate"],
    "imaging": ["image", "microscopy", "segmentation", "bioimage", "cellpose", "phenotyping"],
}


def select_galaxy_workflow(
    *,
    topic: str,
    server_name: str,
    scientific_goal: str,
    workflow_mapping: dict[str, Any],
    contract: dict[str, Any],
    discovered_candidates: list[dict[str, Any]],
    hermes: HermesInferenceClient,
    server_metadata_minimum: float = 0.6,
    server_confidence_minimum: float = 0.7,
) -> dict[str, Any]:
    fallback_workflow_id = str(workflow_mapping.get("workflow_id", "")).strip()
    minimum_confidence = max(
        _safe_float(workflow_mapping.get("minimum_selection_confidence"), default=server_confidence_minimum),
        server_confidence_minimum,
    )
    keywords = [str(item).strip().lower() for item in list(workflow_mapping.get("selection_keywords", []) or []) if str(item).strip()]
    preferred_names = [str(item).strip().lower() for item in list(workflow_mapping.get("preferred_workflow_names", []) or []) if str(item).strip()]
    normalized = [_normalize_candidate(item, scientific_goal, contract, keywords, preferred_names) for item in discovered_candidates]
    normalized = [
        item
        for item in normalized
        if item.get("candidate_id") and bool(item.get("published") or item.get("importable")) and float(item.get("heuristic_score", 0.0)) > 0.0
    ]
    ranked = sorted(
        normalized,
        key=lambda item: (float(item["heuristic_score"]), float(item["metadata_score"]), int(bool(item["input_mapping_complete"]))),
        reverse=True,
    )
    shortlist = ranked[:5]
    if not shortlist:
        return _fallback(
            fallback_workflow_id,
            reason="Workflow discovery returned no compatible published/importable candidates.",
            fallback_reason="no_candidate_workflows",
            candidates=[],
        )
    if any(float(item.get("metadata_score", 0.0)) < server_metadata_minimum for item in shortlist[:2]):
        return _fallback(
            fallback_workflow_id,
            reason="Candidate workflow metadata was not complete enough for safe auto-run.",
            fallback_reason="insufficient_candidate_metadata",
            candidates=shortlist,
        )
    if any(not bool(item.get("input_mapping_complete")) for item in shortlist[:2]):
        hermes_mapping = hermes.match_workflow_inputs(
            topic=topic,
            server_name=server_name,
            analysis_subtype=str(contract.get("analysis_subtype", "")),
            contract_summary=contract_summary(contract),
            workflow_candidates=shortlist[:2],
        )
        if hermes_mapping:
            shortlist = _apply_hermes_input_mapping(shortlist, hermes_mapping)
    if any(not bool(item.get("input_mapping_complete")) for item in shortlist[:2]):
        return _fallback(
            fallback_workflow_id,
            reason="Workflow inputs could not be matched safely to the current contract.",
            fallback_reason="incomplete_input_mapping",
            candidates=shortlist,
        )
    if not hermes.readiness_probe().get("ok"):
        return _fallback(
            fallback_workflow_id,
            reason="Hermes workflow selector was unavailable; using configured fallback when present.",
            fallback_reason="hermes_unavailable",
            candidates=shortlist,
        )
    hermes_selection = hermes.select_workflow(
        topic=topic,
        server_name=server_name,
        analysis_subtype=str(contract.get("analysis_subtype", "")),
        contract_summary=contract_summary(contract),
        candidates=shortlist,
    )
    if not hermes_selection:
        return _fallback(
            fallback_workflow_id,
            reason="Hermes did not return a valid workflow selection.",
            fallback_reason="invalid_hermes_selection",
            candidates=shortlist,
        )
    selected_id = str(hermes_selection.get("selected_workflow_id", "")).strip()
    selected = next((item for item in shortlist if str(item.get("candidate_id", "")).strip() == selected_id), None)
    if selected is None:
        return _fallback(
            fallback_workflow_id,
            reason="Hermes selected a workflow outside the shortlisted candidates.",
            fallback_reason="selected_workflow_not_shortlisted",
            candidates=shortlist,
        )
    confidence = _safe_float(hermes_selection.get("confidence"), default=0.0)
    if confidence < minimum_confidence:
        return _fallback(
            fallback_workflow_id,
            reason=f"Hermes confidence {confidence:.2f} was below the minimum threshold {minimum_confidence:.2f}.",
            fallback_reason="low_hermes_confidence",
            candidates=shortlist,
        )
    expected_output_roles = list(contract.get("expected_output_roles", []) or [])
    selected_output_mapping = dict(selected.get("output_role_mapping", {}) or {})
    if len(selected_output_mapping) < len(expected_output_roles):
        interpreted = hermes.interpret_workflow_outputs(
            topic=topic,
            server_name=server_name,
            analysis_subtype=str(contract.get("analysis_subtype", "")),
            expected_output_roles=expected_output_roles,
            workflow_candidate=selected,
        )
        if interpreted:
            interpreted_mapping = dict(interpreted.get("output_role_mapping", {}) or {})
            if interpreted_mapping:
                selected_output_mapping.update(interpreted_mapping)
    if expected_output_roles and len(selected_output_mapping) < len(expected_output_roles):
        return _fallback(
            fallback_workflow_id,
            reason="Workflow outputs could not be interpreted well enough for safe normalization.",
            fallback_reason="incomplete_output_mapping",
            candidates=shortlist,
        )
    return {
        "selection_mode": "hermes_selected",
        "selected_workflow_id": selected_id,
        "workflow_selection_confidence": confidence,
        "workflow_selection_reason": "; ".join(str(item) for item in list(hermes_selection.get("rationale", []) or [])) or "Hermes selected the top-ranked compatible workflow candidate.",
        "fallback_reason": None,
        "workflow_candidates_considered": shortlist,
        "selected_candidate": selected,
        "input_role_mapping": dict(selected.get("input_role_mapping", {}) or {}),
        "output_role_mapping": selected_output_mapping,
        "hermes_selection": hermes_selection,
    }


def _normalize_candidate(
    candidate: dict[str, Any],
    scientific_goal: str,
    contract: dict[str, Any],
    keywords: list[str],
    preferred_names: list[str],
) -> dict[str, Any]:
    candidate_id = str(candidate.get("id", "")).strip()
    name = str(candidate.get("name", "")).strip()
    annotation = str(candidate.get("annotation", "")).strip()
    owner = str(candidate.get("owner", "")).strip()
    input_labels = [str(item).strip() for item in list(candidate.get("input_labels", []) or []) if str(item).strip()]
    step_count = candidate.get("step_count")
    haystack = " ".join([name.lower(), annotation.lower(), " ".join(item.lower() for item in input_labels)])
    contract_inputs = dict(contract.get("input_files", {}) or {})
    expected_outputs = list(contract.get("expected_output_roles", []) or [])

    score = 0.0
    score += sum(0.12 for keyword in keywords if keyword and keyword in haystack)
    score += sum(0.08 for keyword in DOMAIN_KEYWORDS.get(scientific_goal, []) if keyword in haystack)
    if any(pref and pref in name.lower() for pref in preferred_names):
        score += 0.3
    if bool(candidate.get("published")):
        score += 0.06
    if bool(candidate.get("importable")):
        score += 0.04
    if isinstance(step_count, int) and step_count >= max(len(input_labels), 2):
        score += 0.05

    input_role_mapping = _infer_input_role_mapping(contract_inputs, input_labels)
    output_role_mapping = _infer_output_role_mapping(expected_outputs, annotation, name)
    metadata_score = 0.0
    if candidate_id:
        metadata_score += 0.2
    if name:
        metadata_score += 0.2
    if annotation:
        metadata_score += 0.15
    if owner:
        metadata_score += 0.1
    if input_labels:
        metadata_score += 0.2
    if isinstance(step_count, int) and step_count > 0:
        metadata_score += 0.15

    return {
        "candidate_id": candidate_id,
        "name": name,
        "owner": owner,
        "annotation": annotation,
        "input_labels": input_labels,
        "step_count": step_count,
        "published": bool(candidate.get("published")),
        "importable": bool(candidate.get("importable")),
        "heuristic_score": round(score, 4),
        "metadata_score": round(metadata_score, 4),
        "input_role_mapping": input_role_mapping,
        "input_mapping_complete": len(input_role_mapping) == len(contract_inputs),
        "output_role_mapping": output_role_mapping,
    }


def _infer_input_role_mapping(contract_inputs: dict[str, str], input_labels: list[str]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    lowered_labels = {label: label.lower() for label in input_labels}
    for local_role in contract_inputs:
        role_terms = set(local_role.lower().replace("_", " ").split())
        matched = next(
            (
                label
                for label, lowered in lowered_labels.items()
                if role_terms and any(term in lowered for term in role_terms)
            ),
            None,
        )
        if matched is None and len(input_labels) == 1:
            matched = input_labels[0]
        if matched is not None:
            mapping[local_role] = matched
    return mapping


def _infer_output_role_mapping(expected_outputs: list[str], annotation: str, name: str) -> dict[str, str]:
    if not expected_outputs:
        return {}
    haystack = " ".join([annotation.lower(), name.lower()])
    mapping: dict[str, str] = {}
    for role in expected_outputs:
        role_terms = role.lower().replace("_", " ")
        if role_terms in haystack or any(term in haystack for term in role_terms.split()):
            mapping[role] = role
    return mapping


def _apply_hermes_input_mapping(shortlist: list[dict[str, Any]], hermes_mapping: dict[str, Any]) -> list[dict[str, Any]]:
    selected_id = str(hermes_mapping.get("selected_workflow_id", "")).strip()
    mapping = dict(hermes_mapping.get("input_role_mapping", {}) or {})
    if not selected_id or not mapping:
        return shortlist
    updated: list[dict[str, Any]] = []
    for candidate in shortlist:
        if str(candidate.get("candidate_id", "")).strip() == selected_id:
            candidate = {
                **candidate,
                "input_role_mapping": mapping,
                "input_mapping_complete": True,
            }
        updated.append(candidate)
    return updated


def _fallback(
    fallback_workflow_id: str,
    *,
    reason: str,
    fallback_reason: str,
    candidates: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "selection_mode": "fallback_configured_mapping",
        "selected_workflow_id": fallback_workflow_id,
        "workflow_selection_confidence": 0.0,
        "workflow_selection_reason": reason,
        "fallback_reason": fallback_reason,
        "workflow_candidates_considered": candidates,
        "selected_candidate": None,
        "input_role_mapping": {},
        "output_role_mapping": {},
    }


def _safe_float(value: object, *, default: float) -> float:
    try:
        return float(value)
    except Exception:
        return default
