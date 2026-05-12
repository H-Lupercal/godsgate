from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from bioagent.agent.hermes_inference import HermesInferenceClient
from bioagent.models import AlignmentSummary, BlastHit, DomainAnnotation, FunctionHypothesis, SequenceRecord


@dataclass
class FunctionInferenceEngine:
    hermes: HermesInferenceClient

    def infer(
        self,
        record: SequenceRecord,
        hits: list[BlastHit],
        domains: list[DomainAnnotation],
        consensus_terms: list[str],
        alignment_summary: AlignmentSummary | None = None,
    ) -> FunctionHypothesis:
        heuristic = self._heuristic_inference(record, hits, domains, consensus_terms, alignment_summary)
        llm_result = self.hermes.infer(record, hits, domains, consensus_terms, alignment_summary)
        if not llm_result:
            return heuristic
        llm_result.confidence = round(max(0.0, min(1.0, (heuristic.confidence + llm_result.confidence) / 2)), 2)
        llm_result.rationale = list(dict.fromkeys(heuristic.rationale + llm_result.rationale))
        llm_result.supporting_terms = list(dict.fromkeys(heuristic.supporting_terms + llm_result.supporting_terms))
        return llm_result

    def _heuristic_inference(
        self,
        record: SequenceRecord,
        hits: list[BlastHit],
        domains: list[DomainAnnotation],
        consensus_terms: list[str],
        alignment_summary: AlignmentSummary | None = None,
    ) -> FunctionHypothesis:
        term_counter = Counter(consensus_terms)
        leading_terms = [term for term, _ in term_counter.most_common(4)]
        top_hit = hits[0] if hits else None
        domain_terms = [domain.name for domain in domains]

        if top_hit:
            summary = f"Likely {top_hit.description}."
        elif domain_terms:
            summary = f"Putative {' / '.join(domain_terms[:2])}-associated protein."
        elif leading_terms:
            summary = f"Putative {' / '.join(leading_terms[:2])}-related sequence."
        else:
            summary = f"Function unresolved for this {record.sequence_type.value.lower()} sequence."

        confidence = self._estimate_confidence(top_hit, domains, consensus_terms)
        rationale = []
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
        if not rationale:
            rationale.append("No strong homolog or domain evidence was available.")

        next_steps = [
            "Inspect conserved motifs and active-site residues.",
            "Validate expression context and pathway annotations.",
        ]
        if alignment_summary is None:
            next_steps.insert(0, "Run multiple sequence alignment on top homologs.")
        return FunctionHypothesis(
            summary=summary,
            confidence=self._adjust_confidence_with_alignment(confidence, alignment_summary),
            rationale=rationale,
            supporting_terms=list(dict.fromkeys(leading_terms + domain_terms)),
            recommended_next_steps=next_steps,
            source="heuristic",
        )

    def _estimate_confidence(
        self,
        top_hit: BlastHit | None,
        domains: list[DomainAnnotation],
        consensus_terms: list[str],
    ) -> float:
        confidence = 0.2
        if top_hit:
            confidence += min(top_hit.identity / 200, 0.35)
            confidence += min(top_hit.coverage / 250, 0.25)
            if top_hit.evalue <= 1e-20:
                confidence += 0.1
        if domains:
            confidence += min(len(domains) * 0.05, 0.15)
        if consensus_terms:
            confidence += min(len(consensus_terms) * 0.02, 0.1)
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
