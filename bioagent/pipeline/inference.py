from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import math

from bioagent.agent.hermes_inference import HermesInferenceClient
from bioagent.models import AlignmentSummary, BlastHit, DomainAnnotation, EntityEvidence, FunctionHypothesis, SequenceRecord
from bioagent.pipeline.hit_analysis import is_placeholder_blast_hit


@dataclass
class FunctionInferenceEngine:
    hermes: HermesInferenceClient

    def infer(
        self,
        record: SequenceRecord,
        hits: list[BlastHit],
        domains: list[DomainAnnotation],
        consensus_terms: list[str],
        entity_evidence: EntityEvidence | None = None,
        alignment_summary: AlignmentSummary | None = None,
        evidence_state: dict | None = None,
    ) -> FunctionHypothesis:
        heuristic = self._heuristic_inference(record, hits, domains, consensus_terms, entity_evidence, alignment_summary, evidence_state=evidence_state)
        llm_result = self.hermes.infer(record, hits, domains, consensus_terms, entity_evidence, alignment_summary)
        if not llm_result:
            return heuristic
        llm_result.confidence = round(max(0.0, min(1.0, (heuristic.confidence + llm_result.confidence) / 2)), 2)
        llm_result.rationale = list(dict.fromkeys(heuristic.rationale + llm_result.rationale))
        llm_result.supporting_terms = list(dict.fromkeys(heuristic.supporting_terms + llm_result.supporting_terms))
        llm_result.quality = dict(heuristic.quality or {})
        return llm_result

    def _heuristic_inference(
        self,
        record: SequenceRecord,
        hits: list[BlastHit],
        domains: list[DomainAnnotation],
        consensus_terms: list[str],
        entity_evidence: EntityEvidence | None = None,
        alignment_summary: AlignmentSummary | None = None,
        evidence_state: dict | None = None,
    ) -> FunctionHypothesis:
        term_counter = Counter(consensus_terms)
        leading_terms = [term for term, _ in term_counter.most_common(4)]
        top_hit = hits[0] if hits else None
        domain_terms = [domain.name for domain in domains]
        placeholder_hit = is_placeholder_blast_hit(top_hit)
        contradictions = list((evidence_state or {}).get("contradictions", []))
        support_channels = list((evidence_state or {}).get("final_support_channels", []))
        inference_quality = _inference_quality(
            record=record,
            hits=hits,
            domains=domains,
            entity_evidence=entity_evidence,
            evidence_state=evidence_state,
        )
        summary_downgraded = bool(inference_quality.get("summary_downgraded"))

        if contradictions:
            summary = f"Partial hypothesis with unresolved contradictions for {record.identifier}."
        elif entity_evidence and entity_evidence.description and entity_evidence.confidence >= 0.65:
            summary = _entity_summary(entity_evidence)
        elif entity_evidence and entity_evidence.canonical_name and entity_evidence.confidence >= 0.6:
            summary = f"Likely {entity_evidence.canonical_name}."
        elif summary_downgraded:
            summary = _unresolved_summary(record)
        elif placeholder_hit:
            summary = "Matched smoke-test BLAST seed data; biological function remains unresolved."
        elif top_hit:
            summary = f"Likely {top_hit.description}."
        elif domain_terms and not inference_quality.get("low_information"):
            summary = f"Putative {' / '.join(domain_terms[:2])}-associated protein."
        elif leading_terms and not inference_quality.get("low_information"):
            summary = f"Putative {' / '.join(leading_terms[:2])}-related sequence."
        else:
            summary = _unresolved_summary(record)

        confidence = self._estimate_confidence(top_hit, domains, consensus_terms, entity_evidence, inference_quality)
        if contradictions:
            confidence = max(0.15, round(confidence * 0.6, 2))
        rationale = []
        if entity_evidence and entity_evidence.description:
            rationale.append(
                f"Entity metadata from {entity_evidence.source} describes {entity_evidence.entity_id} as: {_first_sentence(entity_evidence.description)}"
            )
        elif entity_evidence and entity_evidence.canonical_name:
            rationale.append(f"Entity metadata from {entity_evidence.source} resolved the target as {entity_evidence.canonical_name}.")
        if placeholder_hit:
            rationale.append(
                "Top homolog appears to come from smoke-test or seed BLAST content, so the match is only useful as an environment check, not biological evidence."
            )
        if top_hit:
            rationale.append(
                f"Top homolog {top_hit.accession} matches at {top_hit.identity:.1f}% identity and {top_hit.coverage:.1f}% coverage."
            )
        if domain_terms:
            rationale.append(f"Domain evidence suggests {', '.join(domain_terms[:3])}.")
        if leading_terms:
            rationale.append(f"Annotation consensus is driven by terms: {', '.join(leading_terms[:4])}.")
        if alignment_summary:
            rationale.append(
                "Alignment follow-up across "
                f"{alignment_summary.sequence_count} sequences showed "
                f"{alignment_summary.mean_identity_to_query:.2f}% mean identity to the query."
            )
        if support_channels:
            rationale.append(f"Accepted support channels: {', '.join(support_channels)}.")
        downgrade_reasons = list(inference_quality.get("downgrade_reasons", []) or [])
        if downgrade_reasons:
            rationale.append(
                "Summary specificity was intentionally reduced because: "
                + ", ".join(str(item).replace("_", " ") for item in downgrade_reasons)
                + "."
            )
        for contradiction in contradictions:
            message = contradiction.get("message")
            if message:
                rationale.append(str(message))
        if not rationale:
            rationale.append("No strong homolog or domain evidence was available.")

        next_steps = [
            "Inspect conserved motifs and active-site residues.",
            "Validate expression context and pathway annotations.",
        ]
        if summary_downgraded:
            next_steps = [
                "Use completed remote similarity search, an institutional backend, or a user-provided curated database for stronger homology evidence.",
                "Retry with a curated identifier if the biological entity is already known.",
                "Treat current motifs or weak domain cues as provisional only.",
            ]
        if alignment_summary is None:
            if not summary_downgraded:
                next_steps.insert(0, "Run multiple sequence alignment on top homologs.")
        return FunctionHypothesis(
            summary=summary,
            confidence=self._adjust_confidence_with_alignment(confidence, alignment_summary),
            rationale=rationale,
            supporting_terms=list(dict.fromkeys(leading_terms + domain_terms)),
            recommended_next_steps=next_steps,
            source="heuristic",
            quality=inference_quality,
        )

    def _estimate_confidence(
        self,
        top_hit: BlastHit | None,
        domains: list[DomainAnnotation],
        consensus_terms: list[str],
        entity_evidence: EntityEvidence | None,
        inference_quality: dict[str, object] | None = None,
    ) -> float:
        confidence = 0.2
        if entity_evidence:
            confidence += min(entity_evidence.confidence * 0.3, 0.25)
        if top_hit:
            confidence += min(top_hit.identity / 200, 0.35)
            confidence += min(top_hit.coverage / 250, 0.25)
            if top_hit.evalue <= 1e-20:
                confidence += 0.1
        if domains:
            confidence += min(len(domains) * 0.05, 0.15)
        if consensus_terms:
            confidence += min(len(consensus_terms) * 0.02, 0.1)
        if is_placeholder_blast_hit(top_hit):
            confidence = min(confidence, 0.3)
        quality = dict(inference_quality or {})
        if quality.get("low_information"):
            confidence -= 0.15
        if quality.get("low_complexity"):
            confidence -= 0.1
        if quality.get("short_sequence"):
            confidence -= 0.08
        if quality.get("summary_downgraded"):
            confidence = min(confidence, 0.35)
        return round(max(0.0, min(1.0, confidence)), 2)

    def _adjust_confidence_with_alignment(
        self,
        confidence: float,
        alignment_summary: AlignmentSummary | None,
    ) -> float:
        if not alignment_summary:
            return confidence
        adjustment = min(alignment_summary.mean_identity_to_query / 500, 0.12)
        return round(max(0.0, min(1.0, confidence + adjustment)), 2)


def _first_sentence(text: str) -> str:
    normalized = " ".join(text.split())
    if ". " in normalized:
        return normalized.split(". ", 1)[0].rstrip(".") + "."
    return normalized


def _entity_summary(entity_evidence: EntityEvidence) -> str:
    description = _first_sentence(entity_evidence.description or "")
    if entity_evidence.canonical_name and entity_evidence.canonical_name.lower() not in description.lower():
        return f"Likely {entity_evidence.canonical_name}: {description}"
    if description.startswith("Likely "):
        return description
    return description or f"Likely {entity_evidence.canonical_name or entity_evidence.entity_id}."


def _unresolved_summary(record: SequenceRecord) -> str:
    return f"Function unresolved for this {record.sequence_type.value.lower()} sequence."


def _inference_quality(
    *,
    record: SequenceRecord,
    hits: list[BlastHit],
    domains: list[DomainAnnotation],
    entity_evidence: EntityEvidence | None,
    evidence_state: dict | None,
) -> dict[str, object]:
    evidence_state = dict(evidence_state or {})
    top_hit = hits[0] if hits else None
    placeholder_hit = is_placeholder_blast_hit(top_hit)
    no_hits = len(hits) == 0
    raw_like = record.source == "user_input"
    length = len((record.sequence or "").rstrip("*"))
    short_sequence = (
        (record.sequence_type.value == "PROTEIN" and length < 80)
        or (record.sequence_type.value in {"DNA", "RNA"} and length < 90)
    )
    low_complexity = _is_low_complexity(record)
    weak_entity = entity_evidence is None or entity_evidence.confidence < 0.65
    environment_limited = bool(evidence_state.get("environment_limited"))
    search_space_limited = bool(evidence_state.get("search_space_limited"))
    only_domain_support = bool(domains) and not hits and weak_entity

    low_information_score = 0
    if no_hits:
        low_information_score += 2
    if placeholder_hit or environment_limited:
        low_information_score += 2
    if raw_like:
        low_information_score += 1
    if short_sequence:
        low_information_score += 1
    if low_complexity:
        low_information_score += 1
    if weak_entity:
        low_information_score += 1
    if only_domain_support:
        low_information_score += 1

    downgrade_reasons: list[str] = []
    if placeholder_hit:
        downgrade_reasons.append("smoke_test_only_evidence")
    if environment_limited:
        downgrade_reasons.append("environment_limited")
    if raw_like:
        downgrade_reasons.append("raw_input_without_curated_entity_context")
    if short_sequence:
        downgrade_reasons.append("sequence_too_short")
    if low_complexity:
        downgrade_reasons.append("low_complexity_sequence")
    if no_hits:
        downgrade_reasons.append("no_biologically_useful_homolog_support")
    if only_domain_support:
        downgrade_reasons.append("domain_only_support")
    if search_space_limited:
        downgrade_reasons.append("limited_search_space")

    low_information = low_information_score >= 4
    return {
        "low_information": low_information,
        "low_information_score": low_information_score,
        "low_complexity": low_complexity,
        "short_sequence": short_sequence,
        "raw_input": raw_like,
        "environment_limited": environment_limited,
        "search_space_limited": search_space_limited,
        "summary_downgraded": (low_information and raw_like and weak_entity) or search_space_limited,
        "downgrade_reasons": list(dict.fromkeys(downgrade_reasons)),
    }


def _is_low_complexity(record: SequenceRecord) -> bool:
    sequence = "".join((record.sequence or "").rstrip("*").upper().split())
    if not sequence:
        return False
    counts = Counter(sequence)
    total = len(sequence)
    top_fraction = counts.most_common(1)[0][1] / total
    top_two_fraction = sum(count for _, count in counts.most_common(2)) / total
    entropy = 0.0
    for count in counts.values():
        p = count / total
        entropy -= p * math.log2(p)
    if record.sequence_type.value == "PROTEIN":
        return top_fraction >= 0.3 or top_two_fraction >= 0.58 or entropy <= 2.7
    ambiguous_letters = sum(1 for char in sequence if char not in {"A", "C", "G", "T", "U"})
    ambiguous_fraction = ambiguous_letters / total
    return top_fraction >= 0.45 or ambiguous_fraction >= 0.15 or entropy <= 1.8
