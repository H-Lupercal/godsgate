from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from bioagent.agent.hermes import HermesAdapter
from bioagent.agent.hermes_inference import HermesInferenceClient
from bioagent.agent.openclaw import OpenClawAdapter
from bioagent.config import Settings
from bioagent.databases import build_database_service
from bioagent.integrations.alignment import AlignmentController
from bioagent.models import BlastHit, DomainAnnotation, FunctionHypothesis, SequenceRecord, SequenceType
from bioagent.pipeline.domains import DomainAnnotator
from bioagent.pipeline.homology import HomologySearchEngine
from bioagent.pipeline.inference import FunctionInferenceEngine
from bioagent.pipeline.input_parser import parse_input
from bioagent.pipeline.preprocessing import preprocess_sequence
from bioagent.pipeline.retrieval import RetrievalOrchestrator
from bioagent.research.sources import build_database_sources, build_literature_sources


@dataclass
class AutonomousBioPipeline:
    settings: Settings

    def __post_init__(self) -> None:
        self.database_service = build_database_service(self.settings)
        self.retrieval = RetrievalOrchestrator(
            settings_root=self.settings,
            settings=self.settings.retrieval,
            default_organism=self.settings.pipeline.default_organism,
        )
        self.homology = HomologySearchEngine(
            self.settings.blast,
            max_workers=max(self.settings.pipeline.parallel_workers, 1),
        )
        self.domains = DomainAnnotator(self.settings.domains)
        self.inference = FunctionInferenceEngine(HermesInferenceClient(self.settings.hermes))
        self.alignment = AlignmentController(self.settings.alignment)

    @classmethod
    def from_config(cls, config_path: str | None = None) -> "AutonomousBioPipeline":
        return cls(Settings.load(config_path))

    def run(
        self,
        raw_input: str,
        agent_name: str | None = None,
        workflow_path: str | None = None,
        runtime_options: dict[str, object] | None = None,
    ) -> dict[str, object]:
        return self.agent_adapter(agent_name or self.settings.pipeline.default_agent, workflow_path).run(
            raw_input,
            runtime_options=runtime_options,
        )

    def agent_adapter(self, agent_name: str = "hermes", workflow_path: str | None = None):
        normalized_name = agent_name.strip().lower()
        if normalized_name == "openclaw":
            return OpenClawAdapter(self, workflow_path=workflow_path)
        if normalized_name == "hermes":
            return HermesAdapter(self, workflow_path=workflow_path)
        raise ValueError(f"Unsupported agent backend '{agent_name}'.")

    def workflow_path_for_agent(self, agent_name: str) -> str:
        normalized_name = agent_name.strip().lower()
        return str(Path(self.settings.pipeline.workflow_root) / f"{normalized_name}_workflow.yaml")

    def fetch_sequence(self, query: str) -> SequenceRecord:
        return self.retrieval.resolve(parse_input(query))

    def run_blast(
        self,
        sequence: str,
        sequence_type: str | None = None,
        program: str | None = None,
    ) -> list[BlastHit]:
        parsed = parse_input(sequence) if sequence_type is None else None
        query_sequence = parsed.sequence if parsed and parsed.sequence else sequence
        query_type = parsed.sequence_type.value if parsed else sequence_type
        selected_program = program
        if not selected_program:
            selected_program = "blastp" if query_type == "PROTEIN" else "blastn"
        database = self.settings.blast.nr_database if selected_program in {"blastp", "blastx"} else self.settings.blast.nt_database
        return self.homology.controller.run(query_sequence, selected_program, database)

    def run_alignment(self, sequences: list[tuple[str, str]], program: str | None = None) -> str:
        return self.alignment.run(sequences, program=program)

    def annotate_domains(
        self,
        sequence: str,
        descriptions: list[str] | None = None,
    ) -> list[DomainAnnotation]:
        parsed = parse_input(sequence)
        normalized_sequence = parsed.sequence if parsed.sequence else sequence
        base_record = SequenceRecord(
            identifier="tool_sequence",
            sequence=normalized_sequence,
            sequence_type=parsed.sequence_type if parsed.sequence else SequenceType.UNKNOWN,
            source="tool_call",
        )
        domain_record = self._domain_target_record(base_record, preprocess_sequence(base_record))
        hits = [
            BlastHit(
                accession=f"heuristic_{index}",
                description=description,
                organism="unknown",
                identity=0.0,
                coverage=0.0,
                evalue=1.0,
                bitscore=0.0,
                source_program="heuristic",
            )
            for index, description in enumerate(descriptions or [], start=1)
        ]
        return self.domains.annotate(domain_record, hits)

    def summarize_function(
        self,
        top_hits: list[BlastHit | dict],
        domains: list[DomainAnnotation | dict],
        sequence_type: str = "UNKNOWN",
    ) -> FunctionHypothesis:
        record = SequenceRecord(
            identifier="summary_target",
            sequence="",
            sequence_type=SequenceType[sequence_type] if sequence_type in SequenceType.__members__ else SequenceType.UNKNOWN,
        )
        normalized_hits = [hit if isinstance(hit, BlastHit) else BlastHit(**hit) for hit in top_hits]
        normalized_domains = [domain if isinstance(domain, DomainAnnotation) else DomainAnnotation(**domain) for domain in domains]
        return self.inference.infer(record, normalized_hits, normalized_domains, [])

    def agent_manifest(self, agent_name: str = "hermes", workflow_path: str | None = None) -> dict[str, object]:
        return self.agent_adapter(agent_name, workflow_path).export_manifest()

    def openclaw_manifest(self) -> dict[str, object]:
        return self.agent_manifest("openclaw")

    def hermes_manifest(self) -> dict[str, object]:
        return self.agent_manifest("hermes")

    def search_literature(self, topic: str) -> list[dict[str, object]]:
        return [item.__dict__ for item in build_literature_sources(topic)]

    def search_databases(self, topic: str) -> list[dict[str, object]]:
        return [item.__dict__ for item in build_database_sources(topic, settings=self.settings)]

    def read_source(self, url: str) -> dict[str, object]:
        return {
            "url": url,
            "title": url.rsplit("/", 1)[-1] or url,
            "summary": "Deferred online retrieval placeholder. The workflow captured the source URL for later inspection.",
        }

    def _build_alignment_query(
        self,
        record: SequenceRecord,
        preprocessing: dict[str, object],
        ranked_hits: list[BlastHit],
    ) -> tuple[str, str, str, list[BlastHit]]:
        if record.sequence_type == SequenceType.PROTEIN:
            comparable_hits = [hit for hit in ranked_hits if hit.source_program == "blastp"]
            return record.identifier, record.sequence.rstrip("*"), "protein", comparable_hits

        translated_protein = str(preprocessing.get("translated_protein") or "").rstrip("*")
        protein_hits = [hit for hit in ranked_hits if hit.source_program == "blastx"]
        if translated_protein and protein_hits:
            return f"{record.identifier}_translated", translated_protein, "protein", protein_hits

        nucleotide_hits = [hit for hit in ranked_hits if hit.source_program == "blastn"]
        return record.identifier, record.sequence, "nucleotide", nucleotide_hits

    def _alignment_sequence_from_record(self, record: SequenceRecord, query_mode: str) -> str | None:
        if query_mode == "protein":
            if record.sequence_type == SequenceType.PROTEIN:
                return record.sequence.rstrip("*")
            translated = str(preprocess_sequence(record).get("translated_protein") or "").rstrip("*")
            return translated or None
        if record.sequence_type in {SequenceType.DNA, SequenceType.RNA}:
            return record.sequence
        return None

    def _domain_target_record(self, record: SequenceRecord, preprocessing: dict[str, object]) -> SequenceRecord:
        translated = str(preprocessing.get("translated_protein") or "")
        if record.sequence_type in {SequenceType.DNA, SequenceType.RNA} and translated:
            return SequenceRecord(
                identifier=f"{record.identifier}_translated",
                sequence=translated,
                sequence_type=SequenceType.PROTEIN,
                organism=record.organism,
                source=record.source,
                annotations=record.annotations,
                metadata=record.metadata,
            )
        return record
