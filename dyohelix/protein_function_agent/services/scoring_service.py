from __future__ import annotations

import math

from protein_function_agent.models.schemas import Evidence, Hypothesis, ResolvedEntity


class ScoringService:
    def score(
        self,
        hypotheses: list[Hypothesis],
        *,
        evidence: list[Evidence],
        resolved_entity: ResolvedEntity,
        threshold: float,
        kind_thresholds: dict[str, float] | None = None,
    ) -> list[Hypothesis]:
        thresholds = kind_thresholds or {
            "family": threshold,
            "mechanistic_function": threshold,
            "organism_role": min(0.6, threshold),
        }
        evidence_by_id = {item.evidence_id: item for item in evidence}
        for hypothesis in hypotheses:
            supporting = [evidence_by_id[item] for item in hypothesis.supporting_evidence_ids if item in evidence_by_id]
            contradicting = [
                evidence_by_id[item]
                for item in hypothesis.contradicting_evidence_ids
                if item in evidence_by_id
            ]
            hypothesis.confidence = round(
                _score_hypothesis(hypothesis, supporting, contradicting, resolved_entity),
                4,
            )
            hypothesis.confidence_band = _band(hypothesis.confidence)
            kind_threshold = thresholds.get(hypothesis.kind, threshold)
            hypothesis.status = "accepted" if hypothesis.confidence >= kind_threshold else "candidate"
        return sorted(hypotheses, key=lambda item: item.confidence, reverse=True)


def _score_hypothesis(
    hypothesis: Hypothesis,
    supporting: list[Evidence],
    contradicting: list[Evidence],
    resolved_entity: ResolvedEntity,
) -> float:
    similarity = max(
        (_similarity_score(item, resolved_entity=resolved_entity) for item in supporting if item.entity_type == "sequence_hit"),
        default=0.0,
    )
    has_domain = any(item.entity_type == "domain" for item in supporting)
    has_core_domain = any(
        item.entity_type == "domain" and item.content.get("evidence_class") == "core_functional_domain"
        for item in supporting
    )
    has_supporting_domain = any(
        item.entity_type == "domain" and item.content.get("evidence_class") != "preprocessing_or_localization_feature"
        for item in supporting
    )
    has_annotation = any(item.entity_type == "annotation" for item in supporting)
    has_literature = any(item.entity_type == "paper_context" for item in supporting)
    has_pathway_signal = any(_has_pathway_signal(item) for item in supporting)
    resolution = resolved_entity.resolution_confidence if resolved_entity.primary_id else 0.0

    if hypothesis.kind == "family":
        score = 0.08 + similarity * 0.78 + resolution * 0.08
        if has_core_domain:
            score += 0.08
        elif has_supporting_domain:
            score += 0.03
        if has_annotation:
            score += 0.05
    elif hypothesis.kind == "mechanistic_function":
        score = 0.04 + similarity * 0.42 + resolution * 0.05
        if has_core_domain:
            score += 0.18
        elif has_supporting_domain:
            score += 0.05
        if has_annotation:
            score += 0.34
        if has_pathway_signal:
            score += 0.04
    else:
        score = 0.02 + similarity * 0.24 + resolution * 0.04
        if has_annotation:
            score += 0.18
        if has_pathway_signal:
            score += 0.18
        if resolved_entity.organism:
            score += 0.06
        if has_literature:
            score += 0.03

    if resolved_entity.is_partial:
        score -= _partial_penalty(hypothesis, supporting)
    if resolved_entity.coding_status == "uncertain":
        score -= 0.05
    if resolved_entity.coding_status == "noncoding":
        score -= 0.18
    if contradicting:
        score -= _contradiction_penalty(contradicting)
    if not supporting and hypothesis.closest_known_match and hypothesis.closest_known_match.id:
        score = max(score, min(0.35, resolution))
    ceiling = _confidence_ceiling(hypothesis, supporting, contradicting, resolved_entity=resolved_entity)
    return max(0.0, min(ceiling, score))


def _similarity_score(evidence: Evidence, *, resolved_entity: ResolvedEntity) -> float:
    content = evidence.content
    identity = _fraction(content.get("identity", content.get("identity_percent")), percent=True)
    coverage_value = content.get("coverage")
    coverage = _fraction(coverage_value, percent=True) if coverage_value is not None else _fraction(
        content.get("query_coverage"),
        percent=False,
    )
    evalue = _evalue_score(content.get("e_value", content.get("evalue")))
    bits = min(1.0, float(content.get("bit_score", content.get("bitscore")) or 0.0) / 500.0)
    base = identity * 0.46 + coverage * 0.30 + evalue * 0.18 + bits * 0.06
    if not resolved_entity.is_partial:
        return max(0.0, min(1.0, base))
    alignment_length = min(1.0, float(content.get("alignment_length") or 0.0) / 180.0)
    fragment_score = identity * 0.48 + alignment_length * 0.24 + evalue * 0.20 + bits * 0.08
    return max(0.0, min(1.0, max(base, fragment_score)))


def _contradiction_penalty(contradicting: list[Evidence]) -> float:
    strong_conflicts = 0
    for evidence in contradicting:
        if evidence.entity_type != "sequence_hit":
            continue
        identity = _fraction(evidence.content.get("identity", evidence.content.get("identity_percent")), percent=True)
        coverage_value = evidence.content.get("coverage")
        coverage = _fraction(coverage_value, percent=True) if coverage_value is not None else _fraction(
            evidence.content.get("query_coverage"),
            percent=False,
        )
        if identity >= 0.45 and coverage >= 0.5:
            strong_conflicts += 1
    return min(0.28, 0.10 * len(contradicting) + 0.05 * strong_conflicts)


def _confidence_ceiling(
    hypothesis: Hypothesis,
    supporting: list[Evidence],
    contradicting: list[Evidence],
    *,
    resolved_entity: ResolvedEntity,
) -> float:
    ceiling = 0.97
    exact_similarity = any(
        item.entity_type == "sequence_hit"
        and _fraction(item.content.get("identity", item.content.get("identity_percent")), percent=True) >= 0.995
        and (
            _fraction(item.content.get("coverage"), percent=True)
            if item.content.get("coverage") is not None
            else _fraction(item.content.get("query_coverage"), percent=False)
        )
        >= 0.98
        for item in supporting
    )
    has_annotation = any(item.entity_type == "annotation" for item in supporting)
    has_core_domain = any(
        item.entity_type == "domain" and item.content.get("evidence_class") == "core_functional_domain"
        for item in supporting
    )
    evidence_classes = {item.entity_type for item in supporting}
    if exact_similarity:
        if hypothesis.kind == "family":
            ceiling = min(ceiling, 0.94)
        elif has_annotation and has_core_domain:
            ceiling = min(ceiling, 0.95)
        elif has_annotation:
            ceiling = min(ceiling, 0.93)
        else:
            ceiling = min(ceiling, 0.86)
    if hypothesis.kind == "mechanistic_function" and evidence_classes <= {"sequence_hit", "domain"}:
        ceiling = min(ceiling, 0.74)
    if resolved_entity.is_partial:
        if hypothesis.kind == "family":
            ceiling = min(ceiling, 0.88)
        elif hypothesis.kind == "mechanistic_function":
            ceiling = min(ceiling, 0.82)
        else:
            ceiling = min(ceiling, 0.78)
    if contradicting:
        ceiling = min(ceiling, 0.84)
    return ceiling


def _partial_penalty(hypothesis: Hypothesis, supporting: list[Evidence]) -> float:
    strongest_fragment_hit = max(
        (_fragment_signal(item) for item in supporting if item.entity_type == "sequence_hit"),
        default=0.0,
    )
    if strongest_fragment_hit >= 0.72 and hypothesis.kind == "mechanistic_function":
        return 0.03
    if strongest_fragment_hit >= 0.62:
        return 0.05
    return 0.10


def _fragment_signal(evidence: Evidence) -> float:
    content = evidence.content
    identity = _fraction(content.get("identity", content.get("identity_percent")), percent=True)
    alignment_length = min(1.0, float(content.get("alignment_length") or 0.0) / 180.0)
    coverage_value = content.get("coverage")
    coverage = _fraction(coverage_value, percent=True) if coverage_value is not None else _fraction(
        content.get("query_coverage"),
        percent=False,
    )
    return max(identity * 0.55 + alignment_length * 0.30 + coverage * 0.15, 0.0)


def _fraction(value: object, *, percent: bool) -> float:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0
    if percent:
        number = number / 100.0
    return max(0.0, min(1.0, number))


def _evalue_score(value: object) -> float:
    try:
        evalue = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0
    if evalue <= 0:
        return 1.0
    if evalue >= 10:
        return 0.0
    transformed = -math.log10(evalue)
    return max(0.0, min(1.0, transformed / 50.0))


def _has_pathway_signal(evidence: Evidence) -> bool:
    content = evidence.content
    if content.get("pathways"):
        return True
    for keyword in content.get("keywords", []) or []:
        lower = str(keyword).lower()
        if any(marker in lower for marker in ("pathway", "transport", "metabolism", "replication", "immune")):
            return True
    for term in content.get("go_terms", []) or []:
        value = term.get("term")
        if isinstance(value, str) and value.startswith("P:"):
            return True
    return False


def _band(confidence: float) -> str:
    if confidence >= 0.8:
        return "high"
    if confidence >= 0.5:
        return "medium"
    return "low"
