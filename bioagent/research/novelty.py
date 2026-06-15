from __future__ import annotations

from pathlib import Path
import json
import re

from bioagent.models import BlastHit, ClaimRecord, SourceRecord, to_jsonable
from bioagent.pipeline.hit_analysis import is_placeholder_blast_hit
from bioagent.research.source_quality import source_is_resolved


def normalize_novelty_mode(value: object | None) -> str:
    mode = str(value or "synthesis").strip().lower()
    if mode in {"hypothesis", "synthesis", "synthesis_novelty", "preprint", "preprint_synthesis"}:
        return "synthesis"
    if mode in {"sequence", "sequence_novelty", "de_novo_sequence"}:
        return "sequence"
    if mode in {"off", "none", "false", "disabled"}:
        return "off"
    return "synthesis"


def build_novelty_claims(
    topic: str,
    sources: list[SourceRecord],
    *,
    novelty_mode: object | None = "synthesis",
    execution_decision: dict[str, object] | None = None,
    analysis_summary: dict[str, object] | None = None,
) -> list[dict[str, object]]:
    mode = normalize_novelty_mode(novelty_mode)
    if mode == "off":
        return []
    if mode == "sequence":
        return _sequence_novelty_claims(topic, sources, execution_decision=execution_decision, analysis_summary=analysis_summary)
    return _synthesis_novelty_claims(topic, sources)


def novelty_claim_records(novelty_claims: list[dict[str, object]]) -> list[ClaimRecord]:
    records: list[ClaimRecord] = []
    for index, claim in enumerate(novelty_claims, start=1):
        if str(claim.get("novelty_type", "")) not in {"synthesis_novelty", "sequence_novelty"}:
            continue
        records.append(
            ClaimRecord(
                claim_id=str(claim.get("claim_id") or f"N-{index:03d}"),
                claim=str(claim.get("claim", "")),
                supporting_sources=[str(item) for item in list(claim.get("supporting_sources", []) or [])],
                contradicting_sources=[],
                evidence_type="pipeline_result" if str(claim.get("novelty_type")) == "sequence_novelty" else "synthesis_novelty",
                confidence=str(claim.get("confidence", "medium")),
                paper_section="Discussion",
                notes=str(claim.get("evidence_gap", "")),
            )
        )
    return records


def publication_grade_search_completed(analysis_summary: dict[str, object] | None) -> bool:
    if not isinstance(analysis_summary, dict):
        return False
    for entry in list(analysis_summary.get("search_provenance", []) or []):
        if not isinstance(entry, dict) or not bool(entry.get("completed")):
            continue
        backend = str(entry.get("backend", ""))
        if _is_remote_similarity_backend(backend):
            return True
        if _is_local_similarity_backend(backend) and bool(entry.get("database_publication_ready")):
            return True
    return False


def _is_publication_grade_hit(hit: object) -> bool:
    if isinstance(hit, BlastHit):
        if is_placeholder_blast_hit(hit):
            return False
        annotations = hit.annotations
    else:
        if _placeholder_hit_payload(hit):
            return False
        annotations = hit.get("annotations", {}) if isinstance(hit, dict) else getattr(hit, "annotations", {})
    if not isinstance(annotations, dict):
        return False
    return bool(annotations.get("remote")) or annotations.get("execution_backend") == "ncbi_remote_blast"


_LOCAL_SIMILARITY_BACKENDS = {"local_blast", "diamond_local", "mmseqs_local"}
_REMOTE_SIMILARITY_BACKENDS = {"ncbi_remote_blast", "ncbi_blast_api"}


def _is_local_similarity_backend(value: object) -> bool:
    backend = str(value or "").strip()
    return backend in _LOCAL_SIMILARITY_BACKENDS or backend.endswith("_local")


def _is_remote_similarity_backend(value: object) -> bool:
    backend = str(value or "").strip()
    return backend in _REMOTE_SIMILARITY_BACKENDS or backend.startswith("ncbi_")


def sequence_similarity_evidence_available(analysis_summary: dict[str, object] | None) -> bool:
    if not isinstance(analysis_summary, dict):
        return False
    if publication_grade_search_completed(analysis_summary):
        return True
    for key in ("top_hits", "ranked_hits"):
        for hit in list(analysis_summary.get(key, []) or []):
            if _is_publication_grade_hit(hit):
                return True
    return False


def novelty_requirements_to_establish_publication_grade(mode: object | None, blockers: list[str]) -> list[str]:
    normalized_mode = normalize_novelty_mode(mode)
    blocker_set = {str(item) for item in blockers if str(item)}
    requirements: list[str] = []

    def add(requirement: str) -> None:
        if requirement not in requirements:
            requirements.append(requirement)

    if normalized_mode == "sequence":
        if not blocker_set or "sequence_similarity_evidence_missing" in blocker_set:
            add(
                "Complete a publication-grade sequence similarity search against remote NCBI BLAST, an institutional full database, or a user-provided publication-ready reference database."
            )
            add("Record search provenance with backend, database scope, completion status, and publication-ready database status.")
        if not blocker_set or "sequence_novelty_claim_missing" in blocker_set:
            add("Attach a sequence_novelty claim supported by completed publication-grade similarity evidence.")
        return requirements

    if not blocker_set or "minimum_relevant_resolved_sources" in blocker_set:
        add("Provide at least three topic-relevant resolved sources.")
    if not blocker_set or "independent_source_support_missing" in blocker_set:
        add("Provide resolved evidence from at least two independent source providers.")
    if not blocker_set or "literature_database_bridge_missing" in blocker_set:
        add("Include both resolved literature evidence and resolved database evidence.")
    if not blocker_set or "synthesis_novelty_claim_missing" in blocker_set:
        add("Attach a synthesis_novelty claim whose supporting_sources are all resolved evidence records.")
    return requirements


NOVELTY_ASSESSED_VALUES = (
    "not_requested",
    "candidate_within_scope",
    "not_established_publication_grade",
    "supported",
    "blocked",
)


def assess_novelty(
    *,
    novelty_required: bool,
    answer_ready: bool,
    pipeline_execution_blocked: bool,
    novelty_blockers: list[str],
    novelty_mode: object | None,
    search_space_limited: bool,
) -> dict[str, object]:
    """Single source of truth for novelty assessment labels and remediation."""
    if not novelty_required:
        return {
            "novelty_assessed": "candidate_within_scope" if search_space_limited else "not_requested",
            "requirements_to_establish": [],
        }
    if not answer_ready or pipeline_execution_blocked:
        return {"novelty_assessed": "blocked", "requirements_to_establish": []}
    if novelty_blockers:
        requirements = novelty_requirements_to_establish_publication_grade(novelty_mode, list(novelty_blockers))
        if not requirements:
            requirements = novelty_requirements_to_establish_publication_grade(novelty_mode, [])
        return {
            "novelty_assessed": "not_established_publication_grade",
            "requirements_to_establish": requirements,
        }
    return {"novelty_assessed": "supported", "requirements_to_establish": []}


def _placeholder_hit_payload(hit: object) -> bool:
    accession = _hit_field(hit, "accession")
    description = _hit_field(hit, "description")
    organism = _hit_field(hit, "organism")
    normalized = " ".join(part.lower() for part in (accession, description, organism) if part)
    return (
        accession.upper().startswith("TEST_")
        or "smoke_test" in normalized
        or "smoke test" in normalized
        or "seed" in normalized
    )


def _hit_field(hit: object, name: str) -> str:
    if isinstance(hit, dict):
        return str(hit.get(name, "") or "")
    return str(getattr(hit, name, "") or "")


def write_novelty_outputs(output_dir: str | Path, novelty_claims: list[dict[str, object]]) -> dict[str, str]:
    evidence_dir = Path(output_dir) / "evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    path = evidence_dir / "novelty_claims.json"
    path.write_text(json.dumps(to_jsonable(novelty_claims), indent=2), encoding="utf-8")
    return {"novelty_claims": str(path)}


def _synthesis_novelty_claims(topic: str, sources: list[SourceRecord]) -> list[dict[str, object]]:
    resolved = [source for source in sources if source_is_resolved(source)]
    if len(resolved) < 3:
        return []
    provider_names = _provider_names(resolved)
    if len(provider_names) < 2:
        return []
    paper_count = len([source for source in resolved if source.source_type in {"paper", "preprint", "website"}])
    database_count = len([source for source in resolved if source.source_type == "database"])
    if paper_count == 0 or database_count == 0:
        return []
    support = resolved[:5]
    title_terms = _title_terms(support)
    topic_label = " ".join(topic.split())
    bridge = ", ".join(title_terms[:3]) if title_terms else "the resolved evidence set"
    return [
        {
            "claim_id": "N-001",
            "novelty_type": "synthesis_novelty",
            "claim_strength": "preprint_synthesis",
            "claim": (
                f"The resolved evidence supports a testable preprint-level synthesis for {topic_label}: "
                f"the underconnected relationship among {bridge} should be evaluated as a focused biological model."
            ),
            "supporting_sources": [source.source_id for source in support],
            "source_providers": provider_names[:6],
            "evidence_gap": (
                "Independent literature and database records are present, but the connection is framed as an "
                "underexplored synthesis rather than as a newly discovered fact."
            ),
            "proposed_validation_experiment": (
                "Test the synthesized relationship with a targeted perturbation, comparative annotation, or "
                "orthogonal dataset chosen for the entities named in the evidence graph."
            ),
            "confidence": "high" if len(provider_names) >= 3 and len(resolved) >= 4 else "medium",
        }
    ]


def _sequence_novelty_claims(
    topic: str,
    sources: list[SourceRecord],
    *,
    execution_decision: dict[str, object] | None,
    analysis_summary: dict[str, object] | None,
) -> list[dict[str, object]]:
    if not sequence_similarity_evidence_available(analysis_summary):
        return []
    resolved = [source for source in sources if source_is_resolved(source)]
    support = resolved[:5]
    return [
        {
            "claim_id": "N-001",
            "novelty_type": "sequence_novelty",
            "claim_strength": "bounded_sequence_assessment",
            "claim": (
                f"Completed similarity evidence supports only a bounded sequence-novelty assessment for {' '.join(topic.split())}; "
                "claims about absence from public sequence space remain limited to the configured search backend."
            ),
            "supporting_sources": [source.source_id for source in support],
            "source_providers": _provider_names(support),
            "evidence_gap": (
                "Sequence novelty depends on completed similarity search provenance and cannot be inferred from literature "
                "or annotation sources alone."
            ),
            "proposed_validation_experiment": "Rerun the similarity search against an independent backend or user-provided reference database.",
            "confidence": "medium",
            "sequence_backend": str((execution_decision or {}).get("execution_mode", "unknown")),
        }
    ]


def _provider_names(sources: list[SourceRecord]) -> list[str]:
    seen: set[str] = set()
    names: list[str] = []
    for source in sources:
        provider = str(source.database_name or source.provider or source.source_type or "").strip()
        if provider and provider not in seen:
            seen.add(provider)
            names.append(provider)
    return names


def _title_terms(sources: list[SourceRecord]) -> list[str]:
    stopwords = {
        "and",
        "for",
        "from",
        "into",
        "the",
        "with",
        "source",
        "evidence",
        "analysis",
        "protein",
        "gene",
    }
    terms: list[str] = []
    seen: set[str] = set()
    for source in sources:
        text = f"{source.title} {source.notes} {source.metadata.get('abstract', '')}"
        for token in re.findall(r"[A-Za-z][A-Za-z0-9-]{3,}", text):
            lowered = token.lower()
            if lowered in stopwords or lowered in seen:
                continue
            seen.add(lowered)
            terms.append(token)
            if len(terms) >= 6:
                return terms
    return terms
