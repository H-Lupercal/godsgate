from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from bioagent.models import ClaimRecord as ManuscriptClaimRecord
from bioagent.models import SequenceType, SourceRecord


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


@dataclass
class SequenceRecord:
    id: str
    accession: str
    database: str
    organism: str | None
    sequence_type: str
    sequence: str
    length: int
    aliases: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    source_url: str = ""


@dataclass
class ProteinAnnotation:
    protein_id: str
    function: str
    reviewed: bool
    domains: list[str] = field(default_factory=list)
    families: list[str] = field(default_factory=list)
    go_terms: list[str] = field(default_factory=list)
    pathways: list[str] = field(default_factory=list)
    evidence_level: str = "reference"
    sources: list[str] = field(default_factory=list)


@dataclass
class DomainHit:
    query_id: str
    database: str
    domain_id: str
    domain_name: str
    start: int = 0
    end: int = 0
    evalue: float = 1.0
    score: float = 0.0
    evidence: str = ""


@dataclass
class LiteratureSource:
    source_id: str
    title: str
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    doi: str | None = None
    abstract: str = ""
    full_text: str = ""
    source_type: str = "database"
    trust_score: float = 0.0
    used_for_claims: list[str] = field(default_factory=list)


@dataclass
class ClaimRecord:
    claim_id: str
    claim: str
    supporting_sources: list[str] = field(default_factory=list)
    contradicting_sources: list[str] = field(default_factory=list)
    evidence_type: str = "database"
    confidence: str = "medium"
    paper_section: str = "Methods"


@dataclass
class NormalizedResult:
    connector_name: str
    query: str
    source_records: list[SourceRecord] = field(default_factory=list)
    sequence_records: list[SequenceRecord] = field(default_factory=list)
    protein_annotations: list[ProteinAnnotation] = field(default_factory=list)
    domain_hits: list[DomainHit] = field(default_factory=list)
    claim_records: list[ManuscriptClaimRecord] = field(default_factory=list)
    raw_payloads: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class EvidenceBundle:
    task_context: Any
    planned_connectors: list[str] = field(default_factory=list)
    executed_connectors: list[str] = field(default_factory=list)
    source_records: list[SourceRecord] = field(default_factory=list)
    claim_records: list[ManuscriptClaimRecord] = field(default_factory=list)
    raw_results: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def add_result(self, result: NormalizedResult) -> None:
        self.executed_connectors.append(result.connector_name)
        self.source_records.extend(result.source_records)
        self.claim_records.extend(result.claim_records)
        self.raw_results.extend(result.raw_payloads)
        self.warnings.extend(result.warnings)


def build_source_record(
    *,
    source_id: str,
    provider: str,
    database_name: str,
    title: str,
    url: str,
    source_type: str = "database",
    source_tier: str = "Tier 1",
    trust_score: float = 0.9,
    citation: str = "",
    notes: str = "",
    normalized_query: str | None = None,
    evidence_level: str = "reference",
    accessions: list[str] | None = None,
    retrieval_parameters: dict[str, Any] | None = None,
    version: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> SourceRecord:
    return SourceRecord(
        source_id=source_id,
        url=url,
        title=title,
        authors=[provider],
        year=datetime.now(timezone.utc).year,
        source_type=source_type,
        trust_score=trust_score,
        citation=citation or f"{provider} {database_name} lookup.",
        notes=notes,
        source_tier=source_tier,
        provider=provider,
        database_name=database_name,
        evidence_level=evidence_level,
        normalized_query=normalized_query,
        accessions=list(accessions or []),
        retrieval_parameters=dict(retrieval_parameters or {}),
        retrieved_at=now_iso(),
        version=version,
        metadata=dict(metadata or {}),
    )


def from_pipeline_sequence(record) -> SequenceRecord:
    accession = record.metadata.get("accession") if isinstance(record.metadata, dict) else None
    return SequenceRecord(
        id=record.identifier,
        accession=str(accession or record.identifier),
        database=str(record.source),
        organism=record.organism,
        sequence_type=record.sequence_type.value if isinstance(record.sequence_type, SequenceType) else str(record.sequence_type),
        sequence=record.sequence,
        length=len(record.sequence),
        aliases=list(record.annotations.get("aliases", []) if isinstance(record.annotations, dict) else []),
        metadata=dict(record.metadata or {}),
        source_url=str((record.metadata or {}).get("source_url", "")),
    )
