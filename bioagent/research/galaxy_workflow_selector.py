from __future__ import annotations

from typing import Any

from bioagent.agent.hermes_inference import HermesInferenceClient


def select_bulk_rnaseq_workflow(
    *,
    topic: str,
    server_name: str,
    workflow_mapping: dict[str, Any],
    contract: dict[str, Any],
    discovered_candidates: list[dict[str, Any]],
    hermes: HermesInferenceClient,
) -> dict[str, Any]:
    fallback_workflow_id = str(workflow_mapping.get("workflow_id", "")).strip()
    minimum_confidence = _safe_float(workflow_mapping.get("minimum_selection_confidence"), default=0.7)
    keywords = [str(item).strip().lower() for item in list(workflow_mapping.get("selection_keywords", []) or []) if str(item).strip()]
    preferred_names = [str(item).strip().lower() for item in list(workflow_mapping.get("preferred_workflow_names", []) or []) if str(item).strip()]
    if not fallback_workflow_id:
        return {
            "selection_mode": "fallback_configured_mapping",
            "selected_workflow_id": "",
            "workflow_selection_confidence": 0.0,
            "workflow_selection_reason": "No configured fallback workflow_id exists.",
            "fallback_reason": "missing_configured_workflow_id",
            "workflow_candidates_considered": [],
            "selected_candidate": None,
        }

    normalized = [_normalize_candidate(item, keywords, preferred_names) for item in discovered_candidates]
    normalized = [item for item in normalized if item.get("candidate_id")]
    ranked = sorted(normalized, key=lambda item: (float(item["heuristic_score"]), int(bool(item["metadata_complete"]))), reverse=True)
    shortlist = [item for item in ranked if float(item["heuristic_score"]) > 0.0][:5]
    if not shortlist:
        return _fallback(
            fallback_workflow_id,
            reason="Workflow discovery returned no compatible bulk RNA-seq candidates.",
            fallback_reason="no_candidate_workflows",
            candidates=ranked[:5],
        )
    if any(not bool(item.get("metadata_complete")) for item in shortlist):
        return _fallback(
            fallback_workflow_id,
            reason="Candidate workflow metadata was incomplete for Hermes selection.",
            fallback_reason="incomplete_candidate_metadata",
            candidates=shortlist,
        )
    if not hermes.readiness_probe().get("ok"):
        return _fallback(
            fallback_workflow_id,
            reason="Hermes workflow selector was unavailable; using configured mapping.",
            fallback_reason="hermes_unavailable",
            candidates=shortlist,
        )
    hermes_selection = hermes.select_workflow(
        topic=topic,
        server_name=server_name,
        analysis_subtype="bulk_rnaseq_count_matrix",
        contract_summary=_contract_summary(contract),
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
            reason="Hermes selected a workflow outside the vetted shortlist.",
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
    return {
        "selection_mode": "hermes_selected",
        "selected_workflow_id": selected_id,
        "workflow_selection_confidence": confidence,
        "workflow_selection_reason": "; ".join(str(item) for item in list(hermes_selection.get("rationale", []) or [])) or "Hermes selected the top-ranked compatible workflow candidate.",
        "fallback_reason": None,
        "workflow_candidates_considered": shortlist,
        "selected_candidate": selected,
        "hermes_selection": hermes_selection,
    }


def _normalize_candidate(candidate: dict[str, Any], keywords: list[str], preferred_names: list[str]) -> dict[str, Any]:
    candidate_id = str(candidate.get("id", "")).strip()
    name = str(candidate.get("name", "")).strip()
    annotation = str(candidate.get("annotation", "")).strip()
    owner = str(candidate.get("owner", "")).strip()
    input_labels = [str(item).strip() for item in list(candidate.get("input_labels", []) or []) if str(item).strip()]
    step_count = candidate.get("step_count")
    haystack = " ".join([name.lower(), annotation.lower(), " ".join(item.lower() for item in input_labels)])

    score = 0.0
    score += sum(0.12 for keyword in keywords if keyword and keyword in haystack)
    if any(pref and pref in name.lower() for pref in preferred_names):
        score += 0.3
    if "rna" in haystack:
        score += 0.15
    if "count matrix" in haystack or "expression matrix" in haystack:
        score += 0.2
    if "sample" in haystack or "metadata" in haystack:
        score += 0.12
    if "deseq" in haystack or "differential expression" in haystack:
        score += 0.18
    if "enrichment" in haystack or "pathway" in haystack:
        score += 0.08
    if bool(candidate.get("published")):
        score += 0.04
    if bool(candidate.get("importable")):
        score += 0.03
    if isinstance(step_count, int) and step_count >= 3:
        score += 0.05

    metadata_complete = bool(candidate_id and name and input_labels and isinstance(step_count, int))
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
        "metadata_complete": metadata_complete,
    }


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
    }


def _contract_summary(contract: dict[str, Any]) -> dict[str, Any]:
    return {
        "analysis_subtype": contract.get("analysis_subtype"),
        "sample_count": contract.get("sample_count"),
        "gene_count": contract.get("gene_count"),
        "gene_identifier_type": contract.get("gene_identifier_type"),
        "conditions": dict(contract.get("conditions", {}) or {}),
        "contrasts": list(contract.get("contrasts", []) or []),
    }


def _safe_float(value: object, *, default: float) -> float:
    try:
        return float(value)
    except Exception:
        return default
