from __future__ import annotations

from collections import Counter
import re
from typing import Any

from bioagent.models import AlignmentSummary, BlastHit, DomainAnnotation, EntityEvidence, FunctionHypothesis, PipelineInput, SequenceRecord
from bioagent.pipeline.hit_analysis import is_placeholder_blast_hit


_STOPWORDS = {
    "protein",
    "putative",
    "cellular",
    "isoform",
    "antigen",
    "tumor",
    "likely",
    "associated",
    "factor",
    "receptor",
    "domain",
    "sequence",
}


def build_evidence_state(
    *,
    record: SequenceRecord | None,
    parsed_input: PipelineInput | None,
    entity_evidence: EntityEvidence | None,
    ranked_hits: list[BlastHit],
    domains: list[DomainAnnotation],
    alignment: AlignmentSummary | None,
    evidence_quality: dict[str, object] | None,
    environment_warnings: list[dict[str, str]] | None,
    inference: FunctionHypothesis | None,
    pass_index: int,
) -> dict[str, Any]:
    quality = dict(evidence_quality or {})
    warnings = list(environment_warnings or [])
    accepted_evidence: list[dict[str, Any]] = []
    rejected_evidence: list[dict[str, Any]] = []
    contradictions: list[dict[str, Any]] = []
    validation_findings: list[dict[str, Any]] = []

    current_target = {
        "identifier": record.identifier if record else None,
        "organism": record.organism if record else None,
        "sequence_type": record.sequence_type.value if record else None,
        "canonical_name": entity_evidence.canonical_name if entity_evidence else None,
    }
    normalization = (record.metadata or {}).get("normalization", {}) if record and isinstance(record.metadata, dict) else {}
    candidate_targets = [item for item in [current_target["identifier"], *(normalization.get("fallback_path", []) or [])] if item]

    if entity_evidence is not None:
        accepted_evidence.append(
            {
                "source": entity_evidence.source,
                "provider": entity_evidence.source,
                "channel": "entity_metadata",
                "organism": entity_evidence.organism,
                "target": entity_evidence.entity_id,
                "trust_tier": _entity_trust_tier(entity_evidence, parsed_input),
                "support_strength": round(float(entity_evidence.confidence), 2),
                "summary": entity_evidence.description or entity_evidence.canonical_name or entity_evidence.entity_id,
            }
        )

    for hit in ranked_hits[:5]:
        if is_placeholder_blast_hit(hit):
            rejected_evidence.append(
                {
                    "source": hit.source_program,
                    "provider": hit.source_program,
                    "channel": "homolog",
                    "organism": hit.organism,
                    "target": hit.accession,
                    "trust_tier": "lowest",
                    "support_strength": 0.0,
                    "rejection_reason": "placeholder_or_smoke_test_hit",
                }
            )
            continue
        accepted_evidence.append(
            {
                "source": hit.source_program,
                "provider": hit.source_program,
                "channel": "homolog",
                "organism": hit.organism,
                "target": hit.accession,
                "trust_tier": _homolog_trust_tier(hit),
                "support_strength": round(min((hit.identity / 100.0) * 0.6 + (hit.coverage / 100.0) * 0.4, 1.0), 2),
                "summary": hit.description,
            }
        )

    for domain in domains[:5]:
        accepted_evidence.append(
            {
                "source": domain.evidence,
                "provider": domain.evidence,
                "channel": "domain",
                "organism": record.organism if record else None,
                "target": record.identifier if record else None,
                "trust_tier": "domain",
                "support_strength": 0.45,
                "summary": domain.name,
            }
        )

    if alignment is not None:
        accepted_evidence.append(
            {
                "source": alignment.program,
                "provider": alignment.program,
                "channel": "alignment",
                "organism": record.organism if record else None,
                "target": alignment.query_identifier,
                "trust_tier": "alignment",
                "support_strength": round(min(alignment.mean_identity_to_query / 100.0, 1.0), 2),
                "summary": f"{alignment.sequence_count} aligned sequences",
            }
        )

    for warning in warnings:
        accepted_evidence.append(
            {
                "source": "environment",
                "provider": "environment",
                "channel": "environment_constraint",
                "organism": None,
                "target": current_target["identifier"],
                "trust_tier": "constraint",
                "support_strength": 1.0,
                "summary": warning.get("message", ""),
            }
        )

    if parsed_input and parsed_input.organism_hint and record and record.organism:
        expected = _normalize_name(parsed_input.organism_hint)
        observed = _normalize_name(record.organism)
        if expected and observed and expected != observed:
            contradictions.append(
                {
                    "code": "organism_mismatch",
                    "severity": "high",
                    "message": f"User requested organism '{parsed_input.organism_hint}', but the resolved target organism is '{record.organism}'.",
                }
            )

    entity_name = (entity_evidence.canonical_name or entity_evidence.description) if entity_evidence else ""
    top_hit = next((hit for hit in ranked_hits if not is_placeholder_blast_hit(hit)), None)
    if entity_name and top_hit and _semantic_conflict(entity_name, top_hit.description):
        contradictions.append(
            {
                "code": "entity_homolog_disagreement",
                "severity": "medium",
                "message": "Entity metadata and top homolog description point to different biological interpretations.",
            }
        )

    support_channels = sorted({item["channel"] for item in accepted_evidence if item["channel"] not in {"environment_constraint"}})
    if not support_channels:
        validation_findings.append({"code": "no_biological_support", "status": "warn", "message": "No biological evidence channels were accepted."})
    elif len(support_channels) >= 2:
        validation_findings.append({"code": "multi_channel_support", "status": "pass", "message": "Multiple evidence channels support the current interpretation."})
    else:
        validation_findings.append({"code": "single_channel_support", "status": "warn", "message": "The current interpretation is supported by only one biological evidence channel."})

    if quality.get("smoke_test_environment") or quality.get("only_placeholder_hits"):
        validation_findings.append(
            {
                "code": "environment_limited",
                "status": "warn",
                "message": "The environment is limiting scientific completeness for this run.",
            }
        )
    inference_quality = dict((inference.quality or {}) if inference is not None else {})
    if inference_quality.get("summary_downgraded"):
        validation_findings.append(
            {
                "code": "summary_downgraded",
                "status": "warn",
                "message": "Summary specificity was intentionally reduced because the available evidence was too weak or low-information.",
            }
        )
    if inference_quality.get("low_complexity"):
        validation_findings.append(
            {
                "code": "low_complexity_sequence",
                "status": "warn",
                "message": "The query sequence is low complexity, which reduces confidence in specific functional interpretation.",
            }
        )
    if inference and inference.confidence >= 0.75 and len(support_channels) < 2:
        validation_findings.append(
            {
                "code": "confidence_outpaces_support",
                "status": "warn",
                "message": "The current confidence appears higher than the available independent evidence support.",
            }
        )

    best_target_trust = _best_trust_score(accepted_evidence)
    evidence_score = round(
        best_target_trust
        + min(len(support_channels) * 0.12, 0.36)
        + (0.1 if alignment is not None else 0.0)
        + min(sum(1 for item in accepted_evidence if item["channel"] == "homolog" and item["trust_tier"] in {"strong", "moderate"}) * 0.08, 0.24)
        - min(len(contradictions) * 0.2, 0.4)
        - (0.15 if quality.get("smoke_test_environment") else 0.0),
        2,
    )
    if inference_quality.get("summary_downgraded"):
        evidence_score = round(max(0.0, evidence_score - 0.08), 2)

    return {
        "pass_index": pass_index,
        "current_canonical_target": current_target,
        "candidate_targets_considered": candidate_targets,
        "accepted_evidence": accepted_evidence,
        "rejected_evidence": rejected_evidence,
        "contradictions": contradictions,
        "validation_findings": validation_findings,
        "final_support_channels": support_channels,
        "best_target_trust_score": best_target_trust,
        "support_channel_count": len(support_channels),
        "evidence_score": evidence_score,
        "environment_limited": bool(quality.get("smoke_test_environment") or quality.get("only_placeholder_hits") or quality.get("no_filtered_hits")),
    }


def summarize_pass_delta(previous_state: dict[str, Any] | None, current_state: dict[str, Any], minimum_improvement_delta: float) -> dict[str, Any]:
    if not previous_state:
        return {"improved": True, "delta": current_state.get("evidence_score", 0.0), "reasons": ["initial_pass"]}
    previous_score = float(previous_state.get("evidence_score", 0.0) or 0.0)
    current_score = float(current_state.get("evidence_score", 0.0) or 0.0)
    delta = round(current_score - previous_score, 2)
    reasons: list[str] = []
    if current_state.get("current_canonical_target", {}).get("identifier") != previous_state.get("current_canonical_target", {}).get("identifier"):
        reasons.append("better_canonical_target")
    if len(current_state.get("final_support_channels", [])) > len(previous_state.get("final_support_channels", [])):
        reasons.append("new_support_channel")
    if len(current_state.get("contradictions", [])) < len(previous_state.get("contradictions", [])):
        reasons.append("contradiction_resolved")
    if current_state.get("best_target_trust_score", 0.0) > previous_state.get("best_target_trust_score", 0.0):
        reasons.append("higher_trust_evidence")
    return {"improved": bool(delta >= minimum_improvement_delta or reasons), "delta": delta, "reasons": reasons}


def _entity_trust_tier(entity_evidence: EntityEvidence, parsed_input: PipelineInput | None) -> str:
    organism_match = bool(parsed_input and parsed_input.organism_hint and entity_evidence.organism and _normalize_name(parsed_input.organism_hint) == _normalize_name(entity_evidence.organism))
    if entity_evidence.reviewed and organism_match:
        return "highest"
    if organism_match or entity_evidence.confidence >= 0.75:
        return "high"
    return "moderate"


def _homolog_trust_tier(hit: BlastHit) -> str:
    if hit.identity >= 50.0 and hit.coverage >= 60.0 and hit.evalue <= 1e-20:
        return "strong"
    if hit.identity >= 30.0 and hit.coverage >= 40.0:
        return "moderate"
    return "weak"


def _best_trust_score(evidence_items: list[dict[str, Any]]) -> float:
    trust_values = {
        "highest": 0.5,
        "high": 0.4,
        "strong": 0.35,
        "moderate": 0.25,
        "alignment": 0.2,
        "domain": 0.15,
        "weak": 0.08,
        "constraint": 0.0,
        "lowest": 0.0,
    }
    return max((trust_values.get(str(item.get("trust_tier")), 0.0) for item in evidence_items), default=0.0)


def _semantic_conflict(left: str, right: str) -> bool:
    left_terms = _meaningful_terms(left)
    right_terms = _meaningful_terms(right)
    if not left_terms or not right_terms:
        return False
    overlap = left_terms.intersection(right_terms)
    return len(overlap) == 0


def _meaningful_terms(text: str) -> set[str]:
    words = {token for token in re.findall(r"[A-Za-z0-9]+", text.lower()) if len(token) >= 3}
    return {word for word in words if word not in _STOPWORDS}


def _normalize_name(value: str) -> str:
    return " ".join(value.lower().replace("_", " ").split())
