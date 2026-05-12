from __future__ import annotations

from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4


InputMode = Literal["identifier", "sequence"]
SequenceType = Literal["dna", "rna", "protein", "unknown"]
ResolvedType = Literal["gene", "transcript", "protein", "sequence_fragment", "unknown"]
CodingStatus = Literal["coding", "noncoding", "uncertain"]
RunStatus = Literal["queued", "running", "confident_result", "abstained", "failed"]
BatchStatus = Literal["queued", "running", "completed", "completed_with_failures", "failed"]
HypothesisKind = Literal["family", "mechanistic_function", "organism_role"]
ConfidenceBand = Literal["low", "medium", "high"]
HypothesisStatus = Literal["candidate", "accepted", "abstained"]
FailureCategory = Literal[
    "input_validation",
    "search_timeout",
    "insufficient_homology",
    "insufficient_mechanistic_evidence",
    "contradictory_evidence",
    "infrastructure_failure",
]
SourceType = Literal["database", "tool", "literature", "analysis"]
EntityType = Literal[
    "sequence_hit",
    "domain",
    "pathway",
    "annotation",
    "paper_context",
    "taxonomy",
    "classification",
    "resolution",
    "other",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def new_uuid() -> str:
    return str(uuid4())


def to_jsonable(value: Any) -> Any:
    if is_dataclass(value):
        return {k: to_jsonable(v) for k, v in asdict(value).items()}
    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(v) for v in value]
    return value


@dataclass(slots=True)
class RunOptions:
    max_iterations: int = 5
    confidence_threshold: float = 0.8
    online: bool = True
    family_threshold: float | None = None
    mechanistic_threshold: float | None = None
    organism_role_threshold: float | None = None

    @classmethod
    def from_mapping(cls, data: dict[str, Any] | None) -> "RunOptions":
        data = data or {}
        max_iterations = int(data.get("max_iterations", 5))
        confidence_threshold = float(data.get("confidence_threshold", 0.8))
        online = bool(data.get("online", True))
        family_threshold = _optional_float(data.get("family_threshold"))
        mechanistic_threshold = _optional_float(data.get("mechanistic_threshold"))
        organism_role_threshold = _optional_float(data.get("organism_role_threshold"))
        if max_iterations < 1:
            raise ValueError("max_iterations must be >= 1")
        if not 0.0 <= confidence_threshold <= 1.0:
            raise ValueError("confidence_threshold must be between 0 and 1")
        for label, value in (
            ("family_threshold", family_threshold),
            ("mechanistic_threshold", mechanistic_threshold),
            ("organism_role_threshold", organism_role_threshold),
        ):
            if value is not None and not 0.0 <= value <= 1.0:
                raise ValueError(f"{label} must be between 0 and 1")
        return cls(
            max_iterations=max_iterations,
            confidence_threshold=confidence_threshold,
            online=online,
            family_threshold=family_threshold,
            mechanistic_threshold=mechanistic_threshold,
            organism_role_threshold=organism_role_threshold,
        )

    def threshold_for(self, kind: HypothesisKind) -> float:
        if kind == "family":
            return self.family_threshold if self.family_threshold is not None else self.confidence_threshold
        if kind == "mechanistic_function":
            return (
                self.mechanistic_threshold
                if self.mechanistic_threshold is not None
                else self.confidence_threshold
            )
        return (
            self.organism_role_threshold
            if self.organism_role_threshold is not None
            else min(0.6, self.confidence_threshold)
        )

    def kind_thresholds(self) -> dict[str, float]:
        return {
            "family": self.threshold_for("family"),
            "mechanistic_function": self.threshold_for("mechanistic_function"),
            "organism_role": self.threshold_for("organism_role"),
        }


@dataclass(slots=True)
class NormalizedInput:
    input_id: str
    raw_input: str
    normalized_value: str
    input_mode: InputMode
    candidate_sequence_type: SequenceType
    organism_hint: str | None = None
    user_metadata: dict[str, Any] = field(default_factory=dict)
    validation_warnings: list[str] = field(default_factory=list)
    validation_errors: list[str] = field(default_factory=list)


@dataclass(slots=True)
class TranslationCandidate:
    frame: int
    strand: Literal["+", "-"]
    protein_sequence: str
    starts: int
    stops: int
    internal_stops: int
    length_nt: int
    coding_score: float
    is_partial: bool


@dataclass(slots=True)
class SequenceClassification:
    probable_type: SequenceType
    is_valid: bool
    normalized_sequence: str
    coding_plausibility: float = 0.0
    warnings: list[str] = field(default_factory=list)
    translation_candidates: list[TranslationCandidate] = field(default_factory=list)


@dataclass(slots=True)
class ResolvedEntity:
    type: ResolvedType
    primary_id: str
    organism: str | None
    symbol: str | None
    sequence_type: SequenceType
    coding_status: CodingStatus
    protein_sequence: str | None
    nucleotide_sequence: str | None
    is_partial: bool
    resolution_confidence: float
    name: str | None = None
    source: str | None = None


@dataclass(slots=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]


@dataclass(slots=True)
class ToolCall:
    name: str
    arguments: dict[str, Any]
    reason: str


@dataclass(slots=True)
class ToolResult:
    name: str
    ok: bool
    content: dict[str, Any]
    error: str | None = None
    retrieved_at: str = field(default_factory=now_utc)


@dataclass(slots=True)
class Evidence:
    evidence_id: str
    source_type: SourceType
    source_name: str
    retrieved_at: str
    entity_type: EntityType
    content: dict[str, Any]
    relevance_score: float
    provenance: dict[str, Any]


@dataclass(slots=True)
class ClosestKnownMatch:
    name: str | None
    id: str | None
    summary: str
    reason: str | None = None


@dataclass(slots=True)
class Hypothesis:
    hypothesis_id: str
    label: str
    kind: HypothesisKind
    description: str
    supporting_evidence_ids: list[str]
    contradicting_evidence_ids: list[str] = field(default_factory=list)
    confidence: float = 0.0
    confidence_band: ConfidenceBand = "low"
    status: HypothesisStatus = "candidate"
    closest_known_match: ClosestKnownMatch | None = None


@dataclass(slots=True)
class TraceEvent:
    timestamp: str
    state: str
    event: str
    summary: str
    tool_name: str | None = None
    parameters: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


@dataclass(slots=True)
class SampleSummary:
    input_mode: InputMode
    resolved_type: ResolvedType
    organism: str | None
    coding_status: CodingStatus
    is_partial: bool
    sequence_type: SequenceType
    primary_id: str | None = None
    name: str | None = None


@dataclass(slots=True)
class FinalReport:
    run_id: str
    status: RunStatus
    sample_summary: SampleSummary
    closest_known_match: ClosestKnownMatch
    hypotheses: list[Hypothesis]
    best_hypothesis_id: str | None
    best_hypothesis_by_kind: dict[str, str | None]
    confidence_by_kind: dict[str, float]
    acceptance_reason: str | None
    abstention_reason: str | None
    failure_category: FailureCategory | None
    outcome_explanation: str | None
    limitations: list[str]
    next_recommended_evidence: list[str]
    trace: list[TraceEvent]
    search_summary: dict[str, Any] = field(default_factory=dict)
    fallback_used: bool = False
    search_provider_sequence: list[str] = field(default_factory=list)
    search_evidence_state: Literal["none", "partial", "complete"] = "none"

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(self)


@dataclass(slots=True)
class RunRecord:
    run_id: str
    status: RunStatus
    created_at: str
    updated_at: str
    report: FinalReport | None = None
    error: str | None = None


@dataclass(slots=True)
class BatchInput:
    raw_input: str
    organism_hint: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class BatchRunSummary:
    run_id: str
    input: str
    status: str
    mechanistic_confidence: float
    family_confidence: float
    failure_category: str | None
    acceptance_reason: str | None
    abstention_reason: str | None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class BatchReport:
    batch_id: str
    status: BatchStatus
    created_at: str
    updated_at: str
    total_runs: int
    accepted_count: int
    abstained_count: int
    failed_count: int
    timeout_count: int
    runs: list[BatchRunSummary]

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(self)


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    return float(value)
