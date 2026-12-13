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
    FREE_TEXT = "free_text"


class IdentifierKind(str, Enum):
    GENE_SYMBOL = "gene_symbol"
    ENSEMBL_GENE = "ensembl_gene"
    ENSEMBL_TRANSCRIPT = "ensembl_transcript"
    ENSEMBL_PROTEIN = "ensembl_protein"
    REFSEQ_NUCLEOTIDE = "refseq_nucleotide"
    REFSEQ_PROTEIN = "refseq_protein"
    UNIPROT_PROTEIN = "uniprot_protein"
    GENERIC_ACCESSION = "generic_accession"
    RAW_SEQUENCE = "raw_sequence"
    FASTA = "fasta"
    FREE_TEXT = "free_text"
    UNKNOWN = "unknown"


@dataclass
class PipelineInput:
    query: str
    kind: QueryKind
    original_input: str | None = None
    sequence: str | None = None
    header: str | None = None
    sequence_type: SequenceType = SequenceType.UNKNOWN
    identifier_kind: IdentifierKind = IdentifierKind.UNKNOWN
    identifier_issue: str | None = None
    provider_hint: str | None = None
    target_hint: str | None = None
    organism_hint: str | None = None
    is_natural_language: bool = False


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
class PhylogenyResult:
    program: str
    newick: str
    best_model: str
    n_taxa: int
    ufboot_replicates: int
    support_values_present: bool


@dataclass
class ProfileHmmHit:
    target_name: str
    accession: str | None
    evalue: float
    score: float
    description: str


@dataclass
class ProfileHmmResult:
    profile_name: str
    n_sequences_in_alignment: int
    hmm_path: str | None
    searched: bool
    hits: list[ProfileHmmHit] = field(default_factory=list)


@dataclass
class ReconciliationResult:
    program: str
    rec_model: str
    family_name: str
    reconciled_gene_tree_newick: str
    species_tree_newick: str
    duplications: int | None
    transfers: int | None
    losses: int | None


@dataclass
class AlphaFoldStructure:
    uniprot_accession: str
    entry_id: str
    model_version: str
    structure_format: str
    structure_text: str
    mean_plddt: float | None
    source_url: str
    model_created_date: str = ""


@dataclass
class StructureHit:
    target: str
    target_description: str
    tm_score: float | None
    evalue: float | None
    probability: float | None
    seq_identity: float | None
    query_coverage: float | None
    target_coverage: float | None
    source: str


@dataclass
class StructureSearchResult:
    query_id: str
    source_program: str
    backend: str
    database: str
    hits: list[StructureHit] = field(default_factory=list)


@dataclass
class MissensePrediction:
    uniprot_accession: str
    protein_variant: str
    am_pathogenicity: float
    am_class: str
    dataset_version: str = ""
    source_url: str = ""

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(self)


@dataclass
class TopologyPrediction:
    sequence_id: str
    predicted_type: str
    topology: str
    n_transmembrane_regions: int
    probability: float | None
    model: str = "DeepTMHMM"
    model_version: str = ""
    source_url: str = ""

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(self)


@dataclass
class SignalPeptidePrediction:
    sequence_id: str
    predicted_type: str
    has_signal_peptide: bool
    cleavage_site: int | None
    probability: float | None
    model: str = "SignalP-6.0"
    model_version: str = ""
    source_url: str = ""

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(self)


@dataclass
class LocalizationPrediction:
    sequence_id: str
    top_localization: str
    likelihoods: dict[str, float]
    signals: list[str] = field(default_factory=list)
    probability: float | None = None
    model: str = "DeepLoc-2.1"
    model_version: str = ""
    source_url: str = ""

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(self)


@dataclass
class EnzymeFunctionPrediction:
    sequence_id: str
    ec_numbers: list[str]
    go_terms: list[str]
    scores: dict[str, float]
    top_score: float | None
    model: str = "CLEAN"
    model_version: str = ""
    source_url: str = ""

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(self)


@dataclass
class ComplexPrediction:
    query_id: str
    structure_format: str
    structure_text: str
    mean_confidence: float | None
    affinity_pred_value: float | None
    affinity_probability_binary: float | None
    components: list[dict[str, Any]] = field(default_factory=list)
    model: str = "Boltz-2"
    model_version: str = ""
    source_url: str = ""

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(self)


@dataclass
class PredictedStructure:
    query_id: str
    structure_format: str
    structure_text: str
    mean_plddt: float | None
    model: str = "OpenFold3"
    model_version: str = ""
    source_url: str = ""

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(self)


@dataclass
class GenomicScore:
    query_id: str
    score_name: str
    score_value: float | None
    detail: dict[str, Any] = field(default_factory=dict)
    model: str = "Evo 2"
    model_version: str = ""
    source_url: str = ""

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(self)


@dataclass
class SequenceEmbedding:
    sequence_id: str
    model: str
    dimensions: int
    vector_path: str
    pooled: list[float]
    model_version: str = ""
    source_url: str = ""

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(self)


@dataclass
class DesignCandidate:
    candidate_id: str
    method: str
    parameters: dict[str, Any] = field(default_factory=dict)
    sequence: str = ""
    backbone_pdb: str = ""
    model: str = ""
    source_url: str = ""

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(self)


@dataclass
class DockingPose:
    ligand: str
    receptor: str
    pose_pdb: str
    confidence: float | None
    model: str = "DiffDock"
    source_url: str = ""

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(self)


@dataclass
class FunctionHypothesis:
    summary: str
    confidence: float
    rationale: list[str]
    supporting_terms: list[str] = field(default_factory=list)
    recommended_next_steps: list[str] = field(default_factory=list)
    source: str = "heuristic"
    quality: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "FunctionHypothesis":
        return cls(
            summary=str(raw.get("summary", "")),
            confidence=float(raw.get("confidence", 0.0)),
            rationale=list(raw.get("rationale", []) or []),
            supporting_terms=list(raw.get("supporting_terms", []) or []),
            recommended_next_steps=list(raw.get("recommended_next_steps", []) or []),
            source=str(raw.get("source", "heuristic")),
            quality=dict(raw.get("quality", {}) or {}),
        )


@dataclass
class EntityEvidence:
    entity_id: str
    entity_type: str
    canonical_name: str | None = None
    description: str | None = None
    aliases: list[str] = field(default_factory=list)
    organism: str | None = None
    source: str = "unknown"
    reviewed: bool | None = None
    confidence: float = 0.0

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "EntityEvidence":
        return cls(
            entity_id=str(raw.get("entity_id", "")),
            entity_type=str(raw.get("entity_type", "unknown")),
            canonical_name=raw.get("canonical_name"),
            description=raw.get("description"),
            aliases=list(raw.get("aliases", []) or []),
            organism=raw.get("organism"),
            source=str(raw.get("source", "unknown")),
            reviewed=raw.get("reviewed"),
            confidence=float(raw.get("confidence", 0.0)),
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
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ResearchPlan:
    paper_type: str
    central_question: str
    hypothesis: str
    required_evidence: list[str] = field(default_factory=list)
    expected_outputs: list[str] = field(default_factory=list)
    target_length: str = "standard"
    style_name: str = "final_research_paper"
    online_first: bool = True
    allow_code_generation: bool = False

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ResearchPlan":
        return cls(
            paper_type=str(raw.get("paper_type", "computational_bioinformatics_research_paper")),
            central_question=str(raw.get("central_question", "")),
            hypothesis=str(raw.get("hypothesis", "")),
            required_evidence=list(raw.get("required_evidence", []) or []),
            expected_outputs=list(raw.get("expected_outputs", []) or []),
            target_length=str(raw.get("target_length", "standard")),
            style_name=str(raw.get("style_name", "final_research_paper")),
            online_first=bool(raw.get("online_first", True)),
            allow_code_generation=bool(raw.get("allow_code_generation", False)),
        )


@dataclass
class SourceRecord:
    source_id: str
    url: str
    title: str
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    source_type: str = "website"
    trust_score: float = 0.0
    citation: str = ""
    local_path: str | None = None
    used_for_claims: list[str] = field(default_factory=list)
    notes: str = ""
    source_tier: str = "Tier 3"
    provider: str | None = None
    database_name: str | None = None
    evidence_level: str = "reference"
    normalized_query: str | None = None
    accessions: list[str] = field(default_factory=list)
    retrieval_parameters: dict[str, Any] = field(default_factory=dict)
    retrieved_at: str | None = None
    version: str | None = None
    source_claim_links: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "SourceRecord":
        return cls(
            source_id=str(raw.get("source_id", "")),
            url=str(raw.get("url", "")),
            title=str(raw.get("title", "")),
            authors=list(raw.get("authors", []) or []),
            year=None if raw.get("year") is None else int(raw.get("year")),
            source_type=str(raw.get("source_type", "website")),
            trust_score=float(raw.get("trust_score", 0.0)),
            citation=str(raw.get("citation", "")),
            local_path=raw.get("local_path"),
            used_for_claims=list(raw.get("used_for_claims", []) or []),
            notes=str(raw.get("notes", "")),
            source_tier=str(raw.get("source_tier", "Tier 3")),
            provider=raw.get("provider"),
            database_name=raw.get("database_name"),
            evidence_level=str(raw.get("evidence_level", "reference")),
            normalized_query=raw.get("normalized_query"),
            accessions=list(raw.get("accessions", []) or []),
            retrieval_parameters=dict(raw.get("retrieval_parameters", {}) or {}),
            retrieved_at=raw.get("retrieved_at"),
            version=raw.get("version"),
            source_claim_links=list(raw.get("source_claim_links", []) or []),
            metadata=dict(raw.get("metadata", {}) or {}),
        )


@dataclass
class ClaimRecord:
    claim_id: str
    claim: str
    supporting_sources: list[str] = field(default_factory=list)
    contradicting_sources: list[str] = field(default_factory=list)
    evidence_type: str = "literature"
    confidence: str = "medium"
    paper_section: str = "Introduction"
    notes: str = ""

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ClaimRecord":
        return cls(
            claim_id=str(raw.get("claim_id", "")),
            claim=str(raw.get("claim", "")),
            supporting_sources=list(raw.get("supporting_sources", []) or []),
            contradicting_sources=list(raw.get("contradicting_sources", []) or []),
            evidence_type=str(raw.get("evidence_type", "literature")),
            confidence=str(raw.get("confidence", "medium")),
            paper_section=str(raw.get("paper_section", "Introduction")),
            notes=str(raw.get("notes", "")),
        )


@dataclass
class CitationRecord:
    source_id: str
    doi: str | None = None
    url: str | None = None
    bibtex: str = ""
    used_in_sections: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "CitationRecord":
        return cls(
            source_id=str(raw.get("source_id", "")),
            doi=raw.get("doi"),
            url=raw.get("url"),
            bibtex=str(raw.get("bibtex", "")),
            used_in_sections=list(raw.get("used_in_sections", []) or []),
        )


@dataclass
class ManuscriptSectionPlan:
    name: str
    purpose: str
    required_claims: list[str] = field(default_factory=list)
    required_sources: list[str] = field(default_factory=list)
    required_evidence: list[str] = field(default_factory=list)
    required_citations: list[str] = field(default_factory=list)
    required_pipeline_outputs: list[str] = field(default_factory=list)
    required_figures: list[str] = field(default_factory=list)
    required_limitations: list[str] = field(default_factory=list)
    missing_information: list[str] = field(default_factory=list)


@dataclass
class ManuscriptPlan:
    title: str
    abstract_claims: list[str] = field(default_factory=list)
    sections: list[ManuscriptSectionPlan] = field(default_factory=list)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ManuscriptPlan":
        return cls(
            title=str(raw.get("title", "")),
            abstract_claims=list(raw.get("abstract_claims", []) or []),
            sections=[
                ManuscriptSectionPlan(
                    name=str(item.get("name", "")),
                    purpose=str(item.get("purpose", "")),
                    required_claims=list(item.get("required_claims", []) or []),
                    required_sources=list(item.get("required_sources", []) or []),
                    required_evidence=list(item.get("required_evidence", []) or []),
                    required_citations=list(item.get("required_citations", []) or []),
                    required_pipeline_outputs=list(item.get("required_pipeline_outputs", []) or []),
                    required_figures=list(item.get("required_figures", []) or []),
                    required_limitations=list(item.get("required_limitations", []) or []),
                    missing_information=list(item.get("missing_information", []) or []),
                )
                for item in (raw.get("sections", []) or [])
            ],
        )


@dataclass
class SectionDraft:
    section_name: str
    content: str
    citations: list[str] = field(default_factory=list)
    claim_ids: list[str] = field(default_factory=list)


@dataclass
class FigurePlan:
    figure_id: str
    title: str
    description: str
    artifact_path: str | None = None


@dataclass
class TablePlan:
    table_id: str
    title: str
    description: str
    artifact_path: str | None = None


@dataclass
class PaperValidationReport:
    passed: bool
    checks: list[dict[str, Any]] = field(default_factory=list)
    score: dict[str, Any] = field(default_factory=dict)
    summary: str = ""
    readiness_tiers: dict[str, Any] = field(default_factory=dict)


@dataclass
class EvidenceGraph:
    nodes: list[dict[str, Any]] = field(default_factory=list)
    edges: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ContradictionRecord:
    claim_id: str
    supporting_sources: list[str] = field(default_factory=list)
    contradicting_sources: list[str] = field(default_factory=list)
    preferred_sources: list[str] = field(default_factory=list)
    rationale: str = ""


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
