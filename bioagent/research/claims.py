from __future__ import annotations

from pathlib import Path
import csv
import json
import re

from bioagent.models import ClaimRecord, ResearchPlan, SourceRecord, to_jsonable
from bioagent.research.evidence_contract import EvidenceContract
from bioagent.research.source_quality import source_is_resolved


def build_claims_matrix(
    plan: ResearchPlan,
    sources: list[SourceRecord],
    *,
    pipeline_used: bool,
    analysis_summary: dict[str, object] | None = None,
) -> list[ClaimRecord]:
    resolved_sources = [source for source in sources if source_is_resolved(source) and _source_has_topic_role(source)]
    literature_sources = [source for source in resolved_sources if source.source_type in {"paper", "preprint", "website"}][:4]
    database_sources = [source for source in resolved_sources if source.source_type == "database"][:6]
    curated_db_sources = [source for source in database_sources if source.evidence_level in {"curated", "peer_reviewed", "reference"}][:4]
    predicted_sources = [source for source in database_sources if source.evidence_level in {"predicted", "preprint"} or source.trust_score < 0.8][:3]
    introduction_ids = [source.source_id for source in literature_sources[:3] or database_sources[:2]]
    method_ids = [source.source_id for source in curated_db_sources or database_sources[:3] or literature_sources[:2]]
    result_ids = [source.source_id for source in (curated_db_sources[:2] + literature_sources[:2]) if source]
    contradiction_ids = [source.source_id for source in predicted_sources if source.source_id not in result_ids]

    claims = [
        ClaimRecord(
            claim_id="C-001",
            claim=f"The available literature and reference resources provide enough context to frame {plan.central_question} as a focused manuscript question.",
            supporting_sources=introduction_ids,
            contradicting_sources=[],
            evidence_type="literature",
            confidence="high" if len(introduction_ids) >= 2 else "medium",
            paper_section="Introduction",
            notes="Introduction claim is grounded in literature-index and database-context sources.",
        ),
        ClaimRecord(
            claim_id="C-002",
            claim="The evidence collection workflow used ranked databases and literature sources with explicit provenance capture for methods reporting.",
            supporting_sources=method_ids,
            contradicting_sources=[],
            evidence_type="database",
            confidence="high" if method_ids else "low",
            paper_section="Methods",
            notes="Methods claim should stay aligned with routed connectors and captured retrieval parameters.",
        ),
    ]
    if pipeline_used:
        result_claim = "Sequence-level or accession-level pipeline outputs were incorporated only after the workflow determined they were necessary and evidence-sufficient."
        result_notes = "Pipeline usage should be cross-checked against analysis/pipeline_state.json."
        confidence = "medium"
        if isinstance(analysis_summary, dict) and analysis_summary.get("analysis_subtype") == "bulk_rnaseq_count_matrix":
            contrasts = list(((analysis_summary.get("differential_expression") or {}).get("contrasts", []) or []))
            contrast = contrasts[0] if contrasts else None
            if contrast:
                top_genes = [str(item.get("gene_id", "")) for item in list(contrast.get("top_genes", []) or [])[:3] if item.get("gene_id")]
                contrast_name = str(contrast.get("contrast_name", "the primary contrast"))
                result_claim = (
                    f"Bulk RNA-seq analysis of {contrast_name} produced ranked differential expression results"
                    + (f", led by {', '.join(top_genes)}." if top_genes else ".")
                )
                result_notes = "Bulk RNA-seq results claim is grounded in normalized differential_expression.json and enrichment.json artifacts."
                confidence = "high"
        claims.append(
            ClaimRecord(
                claim_id="C-003",
                claim=result_claim,
                supporting_sources=[] if isinstance(analysis_summary, dict) and analysis_summary.get("analysis_subtype") == "bulk_rnaseq_count_matrix" else result_ids[:2],
                contradicting_sources=contradiction_ids[:1],
                evidence_type="pipeline_result",
                confidence=confidence,
                paper_section="Results",
                notes=result_notes,
            )
        )
    else:
        claims.append(
            ClaimRecord(
                claim_id="C-003",
                claim="The workflow remained online-first because the current question was sufficiently supported without sequence-level execution.",
                supporting_sources=result_ids[:1] or introduction_ids[:1],
                contradicting_sources=contradiction_ids[:1],
                evidence_type="literature",
                confidence="medium",
                paper_section="Methods",
                notes="This claim should stay conservative when predicted or preprint-only evidence dominates.",
            )
        )
    claims.append(
        ClaimRecord(
            claim_id="C-004",
            claim="Limitations, disagreement handling, and citation grounding are explicitly preserved to avoid overstating the evidence base.",
            supporting_sources=introduction_ids[:1] + method_ids[:1],
            contradicting_sources=contradiction_ids[:2],
            evidence_type="literature",
            confidence="high",
            paper_section="Discussion",
            notes="Contradictory and lower-trust sources should remain visible rather than collapsed.",
        )
    )
    return claims


def claim_source_alignment_missing(claim: ClaimRecord, source: SourceRecord, evidence_contract: EvidenceContract) -> bool:
    claim_terms = _claim_topic_terms(claim.claim, evidence_contract)
    if not claim_terms:
        return False
    source_terms = set(str(term) for term in list((source.metadata or {}).get("matched_topic_facets", []) or []))
    if not source_terms:
        source_terms = _source_text_terms(source)
    return not bool(claim_terms & source_terms)


def _source_has_topic_role(source: SourceRecord) -> bool:
    metadata = dict(source.metadata or {})
    if metadata.get("covered_evidence_roles"):
        return True
    if "covered_evidence_roles" not in metadata:
        return True
    return False


def _claim_topic_terms(claim: str, evidence_contract: EvidenceContract) -> set[str]:
    contract_terms = set(evidence_contract.required_terms)
    return {term for term in _terms(claim) if term in contract_terms}


def _source_text_terms(source: SourceRecord) -> set[str]:
    metadata = dict(source.metadata or {})
    text = " ".join([source.title, source.notes, str(metadata.get("abstract", "")), str(metadata.get("evidence_snippet", ""))])
    return set(_terms(text))


def _terms(value: str) -> list[str]:
    terms: list[str] = []
    for token in re.findall(r"[A-Za-z0-9]+", value):
        lowered = token.lower()
        if len(lowered) < 3:
            continue
        if len(lowered) > 4 and lowered.endswith("s") and not lowered.endswith(("ss", "sis", "ous", "us")):
            lowered = lowered[:-1]
        terms.append(lowered)
    return terms


def write_claim_outputs(output_dir: str | Path, claims: list[ClaimRecord]) -> dict[str, str]:
    evidence_dir = Path(output_dir) / "evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    json_path = evidence_dir / "claims_matrix.json"
    csv_path = evidence_dir / "claims_matrix.csv"
    json_path.write_text(json.dumps(to_jsonable(claims), indent=2), encoding="utf-8")
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["claim_id", "claim", "supporting_sources", "contradicting_sources", "evidence_type", "confidence", "paper_section", "notes"],
        )
        writer.writeheader()
        for claim in claims:
            writer.writerow(
                {
                    "claim_id": claim.claim_id,
                    "claim": claim.claim,
                    "supporting_sources": ";".join(claim.supporting_sources),
                    "contradicting_sources": ";".join(claim.contradicting_sources),
                    "evidence_type": claim.evidence_type,
                    "confidence": claim.confidence,
                    "paper_section": claim.paper_section,
                    "notes": claim.notes,
                }
            )
    return {"claims_json": str(json_path), "claims_csv": str(csv_path)}
