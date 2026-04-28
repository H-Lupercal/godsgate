from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import json
import urllib.request

from bioagent.config import OllamaSettings
from bioagent.models import AlignmentSummary, BlastHit, DomainAnnotation, FunctionHypothesis, SequenceRecord
from bioagent.utils import extract_first_json_object


@dataclass
class OllamaReasoner:
    settings: OllamaSettings

    def infer(
        self,
        record: SequenceRecord,
        hits: list[BlastHit],
        domains: list[DomainAnnotation],
        consensus_terms: list[str],
        alignment_summary: AlignmentSummary | None = None,
    ) -> FunctionHypothesis | None:
        if not self.settings.enabled:
            return None
        prompt = self._build_prompt(record, hits, domains, consensus_terms, alignment_summary)
        body = json.dumps(
            {
                "model": self.settings.model,
                "prompt": prompt,
                "stream": False,
                "format": "json",
                "options": {"temperature": self.settings.temperature},
            }
        ).encode("utf-8")
        request = urllib.request.Request(
            f"{self.settings.base_url}/api/generate",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.settings.timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except Exception:
            return None
        parsed = extract_first_json_object(payload.get("response", ""))
        if not parsed or "hypothesis" not in parsed:
            return None
        rationale = parsed.get("rationale", [])
        if isinstance(rationale, str):
            rationale = [rationale]
        next_steps = parsed.get("recommended_next_steps", [])
        if isinstance(next_steps, str):
            next_steps = [next_steps]
        return FunctionHypothesis(
            summary=parsed["hypothesis"],
            confidence=float(parsed.get("confidence", 0.5)),
            rationale=list(rationale),
            supporting_terms=list(parsed.get("supporting_terms", consensus_terms)),
            recommended_next_steps=list(next_steps),
            source="ollama",
        )

    def _build_prompt(
        self,
        record: SequenceRecord,
        hits: list[BlastHit],
        domains: list[DomainAnnotation],
        consensus_terms: list[str],
        alignment_summary: AlignmentSummary | None,
    ) -> str:
        hit_lines = [
            f"- {hit.accession}: {hit.description} | {hit.organism} | {hit.identity:.1f}% identity | {hit.coverage:.1f}% coverage | e={hit.evalue}"
            for hit in hits[:8]
        ]
        domain_lines = [
            f"- {domain.name}: {domain.description}"
            for domain in domains[:8]
        ]
        alignment_line = "- none"
        if alignment_summary:
            alignment_line = (
                f"- {alignment_summary.program} across {alignment_summary.sequence_count} sequences; "
                f"aligned length={alignment_summary.aligned_length}; "
                f"mean identity to query={alignment_summary.mean_identity_to_query:.2f}%"
            )
        return (
            "You are inferring biological function for an unknown sequence.\n"
            "Respond only as JSON with keys: hypothesis, confidence, rationale, supporting_terms, recommended_next_steps.\n\n"
            f"Sequence type: {record.sequence_type.value}\n"
            f"Organism: {record.organism or 'unknown'}\n"
            f"Consensus terms: {', '.join(consensus_terms) or 'none'}\n"
            f"Top hits:\n{chr(10).join(hit_lines) or '- none'}\n"
            f"Domain evidence:\n{chr(10).join(domain_lines) or '- none'}\n"
            f"Alignment evidence:\n{alignment_line}\n"
        )


@dataclass
class FunctionInferenceEngine:
    settings: OllamaSettings

    def __post_init__(self) -> None:
        self.reasoner = OllamaReasoner(self.settings)

    def infer(
        self,
        record: SequenceRecord,
        hits: list[BlastHit],
        domains: list[DomainAnnotation],
        consensus_terms: list[str],
        alignment_summary: AlignmentSummary | None = None,
    ) -> FunctionHypothesis:
        heuristic = self._heuristic_inference(record, hits, domains, consensus_terms, alignment_summary)
        llm_result = self.reasoner.infer(record, hits, domains, consensus_terms, alignment_summary)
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
