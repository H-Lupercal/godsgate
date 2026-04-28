from __future__ import annotations

from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any
import json


class SequenceType(str, Enum):
    DNA = "DNA"
    RNA = "RNA"
    PROTEIN = "PROTEIN"
    UNKNOWN = "UNKNOWN"


class QueryKind(str, Enum):
    GENE_SYMBOL = "gene_symbol"
    ACCESSION = "accession"
    FASTA = "fasta"
    RAW_SEQUENCE = "raw_sequence"


@dataclass
class PipelineInput:
    query: str
    kind: QueryKind
    sequence: str | None = None
    header: str | None = None
    sequence_type: SequenceType = SequenceType.UNKNOWN


@dataclass
class SequenceRecord:
    identifier: str
    sequence: str
    sequence_type: SequenceType
    organism: str | None = None
    source: str = "input"
    annotations: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "SequenceRecord":
        sequence_type_raw = raw.get("sequence_type", SequenceType.UNKNOWN.value)
        sequence_type = (
            SequenceType[sequence_type_raw]
            if isinstance(sequence_type_raw, str) and sequence_type_raw in SequenceType.__members__
            else SequenceType(str(sequence_type_raw)) if str(sequence_type_raw) in {item.value for item in SequenceType} else SequenceType.UNKNOWN
        )
        return cls(
            identifier=str(raw.get("identifier", "")),
            sequence=str(raw.get("sequence", "")),
            sequence_type=sequence_type,
            organism=raw.get("organism"),
            source=str(raw.get("source", "input")),
            annotations=dict(raw.get("annotations", {}) or {}),
            metadata=dict(raw.get("metadata", {}) or {}),
        )


@dataclass
class BlastHit:
    accession: str
    description: str
    organism: str
    identity: float
    coverage: float
    evalue: float
    bitscore: float
    source_program: str
    taxonomy_id: str | None = None
    classification: str | None = None
    annotations: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "BlastHit":
        return cls(
            accession=str(raw.get("accession", "")),
            description=str(raw.get("description", "")),
            organism=str(raw.get("organism", "unknown")),
            identity=float(raw.get("identity", 0.0)),
            coverage=float(raw.get("coverage", 0.0)),
            evalue=float(raw.get("evalue", 1.0)),
            bitscore=float(raw.get("bitscore", 0.0)),
            source_program=str(raw.get("source_program", "")),
            taxonomy_id=raw.get("taxonomy_id"),
            classification=raw.get("classification"),
            annotations=dict(raw.get("annotations", {}) or {}),
        )


@dataclass
class DomainAnnotation:
    name: str
    accession: str | None
    description: str
    start: int | None = None
    end: int | None = None
    evidence: str = "heuristic"

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "DomainAnnotation":
        return cls(
            name=str(raw.get("name", "")),
            accession=raw.get("accession"),
            description=str(raw.get("description", "")),
            start=None if raw.get("start") is None else int(raw.get("start")),
            end=None if raw.get("end") is None else int(raw.get("end")),
            evidence=str(raw.get("evidence", "heuristic")),
        )


@dataclass
class AlignmentSummary:
    program: str
    query_identifier: str
    sequence_count: int
    aligned_length: int
    mean_identity_to_query: float
    compared_identifiers: list[str] = field(default_factory=list)
    source_programs: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "AlignmentSummary":
        return cls(
            program=str(raw.get("program", "")),
            query_identifier=str(raw.get("query_identifier", "")),
            sequence_count=int(raw.get("sequence_count", 0)),
            aligned_length=int(raw.get("aligned_length", 0)),
            mean_identity_to_query=float(raw.get("mean_identity_to_query", 0.0)),
            compared_identifiers=list(raw.get("compared_identifiers", []) or []),
            source_programs=list(raw.get("source_programs", []) or []),
            notes=list(raw.get("notes", []) or []),
        )


@dataclass
class FunctionHypothesis:
    summary: str
    confidence: float
    rationale: list[str]
    supporting_terms: list[str] = field(default_factory=list)
    recommended_next_steps: list[str] = field(default_factory=list)
    source: str = "heuristic"

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "FunctionHypothesis":
        return cls(
            summary=str(raw.get("summary", "")),
            confidence=float(raw.get("confidence", 0.0)),
            rationale=list(raw.get("rationale", []) or []),
            supporting_terms=list(raw.get("supporting_terms", []) or []),
            recommended_next_steps=list(raw.get("recommended_next_steps", []) or []),
            source=str(raw.get("source", "heuristic")),
        )


@dataclass
class StepRecord:
    name: str
    status: str
    started_at: str
    finished_at: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "StepRecord":
        return cls(
            name=str(raw.get("name", "")),
            status=str(raw.get("status", "")),
            started_at=str(raw.get("started_at", "")),
            finished_at=raw.get("finished_at"),
            details=dict(raw.get("details", {}) or {}),
        )


@dataclass
class PipelineState:
    run_id: str
    input_value: str
    started_at: str
    output_dir: str
    steps: list[StepRecord] = field(default_factory=list)
    context: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    report_path: str | None = None

    @staticmethod
    def now_iso() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "PipelineState":
        return cls(
            run_id=str(raw.get("run_id", "")),
            input_value=str(raw.get("input_value", "")),
            started_at=str(raw.get("started_at", "")),
            output_dir=str(raw.get("output_dir", "")),
            steps=[StepRecord.from_dict(item) for item in (raw.get("steps", []) or [])],
            context=dict(raw.get("context", {}) or {}),
            errors=list(raw.get("errors", []) or []),
            report_path=raw.get("report_path"),
        )

    @staticmethod
    def load_json(path: str) -> "PipelineState":
        with open(path, "r", encoding="utf-8") as handle:
            return PipelineState.from_dict(json.load(handle))


@dataclass
class EnvironmentCheck:
    name: str
    status: str
    required: bool
    detail: str


def to_jsonable(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value):
        return {key: to_jsonable(item) for key, item in asdict(value).items()}
    if isinstance(value, dict):
        return {key: to_jsonable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [to_jsonable(item) for item in value]
    return value
