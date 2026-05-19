from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

from bioagent.agent.hermes import HermesAdapter
from bioagent.agent.hermes_inference import HermesInferenceClient
from bioagent.agent.openclaw import OpenClawAdapter
from bioagent.config import Settings
from bioagent.databases import build_database_service
from bioagent.integrations.alignment import AlignmentController
from bioagent.integrations.blast import BlastPrerequisiteError
from bioagent.integrations.galaxy import GalaxyJobHandle, GalaxyService
from bioagent.models import BlastHit, DomainAnnotation, FunctionHypothesis, SequenceRecord, SequenceType
from bioagent.pipeline.galaxy_contracts import contract_summary
from bioagent.pipeline.galaxy_outputs import normalize_dynamic_galaxy_outputs
from bioagent.pipeline.domains import DomainAnnotator
from bioagent.pipeline.homology import HomologySearchEngine
from bioagent.pipeline.inference import FunctionInferenceEngine
from bioagent.pipeline.input_parser import parse_input
from bioagent.pipeline.preprocessing import preprocess_sequence
from bioagent.pipeline.retrieval import RetrievalOrchestrator
from bioagent.research.planning import build_research_plan
from bioagent.research.sources import build_database_sources, build_literature_sources
from bioagent.research.execution import build_capability_status, decide_execution_mode
from bioagent.research.galaxy_workflow_selector import select_galaxy_workflow
from bioagent.utils import http_get_text, safe_http_call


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
        self.galaxy = GalaxyService(self.settings)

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
        self.homology.controller.ensure_database_ready(database)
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
        return self.inference.infer(record, normalized_hits, normalized_domains, [], None)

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
        text = safe_http_call(http_get_text, url, timeout=self.settings.retrieval.timeout_seconds)
        fallback_title = url.rstrip("/").rsplit("/", 1)[-1] or url
        if not text:
            return {
                "url": url,
                "title": fallback_title,
                "summary": f"Source could not be fetched from {url}. The workflow kept the URL as unresolved evidence for later inspection.",
                "retrieval_mode": "unresolved",
                "evidence_quality": "seed_placeholder",
            }
        title = _html_title(text) or fallback_title
        summary = _html_summary(text)
        return {
            "url": url,
            "title": title,
            "summary": summary,
            "retrieval_mode": "live_preview",
            "evidence_quality": "preview_only",
        }

    def route_analysis_workflow(self, topic: str, runtime_options: dict[str, object] | None = None) -> dict[str, object]:
        plan = build_research_plan(topic)
        return decide_execution_mode(topic, plan, self.settings, runtime_options=runtime_options)

    def submit_galaxy_job(
        self,
        job_type: str,
        inputs: dict[str, object],
        output_dir: str,
        history_name: str | None = None,
        galaxy_server: str | None = None,
        runtime_options: dict[str, object] | None = None,
    ) -> dict[str, object]:
        server_name, client = self.galaxy.client_for(requested=galaxy_server, runtime_options=runtime_options)
        handle = client.submit_job(job_type=job_type, inputs=inputs, output_dir=output_dir, history_name=history_name)
        return {
            "server_name": server_name,
            "history_id": handle.history_id,
            "job_id": handle.job_id,
            "tool_id": handle.tool_id,
            "state": handle.state,
            "host": handle.host,
            "output_path": handle.output_path,
            "metadata": handle.metadata or {},
        }

    def poll_galaxy_job(
        self,
        history_id: str,
        job_id: str,
        tool_id: str = "",
        output_path: str | None = None,
        galaxy_server: str | None = None,
        runtime_options: dict[str, object] | None = None,
    ) -> dict[str, object]:
        server_name, client = self.galaxy.client_for(requested=galaxy_server, runtime_options=runtime_options)
        handle = client.poll_job(
            GalaxyJobHandle(
                history_id=history_id,
                job_id=job_id,
                tool_id=tool_id,
                state="submitted",
                host=client.settings.url,
                server_name=server_name,
                output_path=output_path,
            )
        )
        return {
            "server_name": server_name,
            "history_id": handle.history_id,
            "job_id": handle.job_id,
            "tool_id": handle.tool_id,
            "state": handle.state,
            "host": handle.host,
            "output_path": handle.output_path,
            "metadata": handle.metadata or {},
        }

    def download_galaxy_artifact(
        self,
        history_id: str,
        job_id: str,
        dataset_id: str,
        destination: str | None = None,
        galaxy_server: str | None = None,
        runtime_options: dict[str, object] | None = None,
    ) -> dict[str, object]:
        server_name, client = self.galaxy.client_for(requested=galaxy_server, runtime_options=runtime_options)
        handle = GalaxyJobHandle(
            history_id=history_id,
            job_id=job_id,
            tool_id="",
            state="ok",
            host=client.settings.url,
            server_name=server_name,
            output_path=destination,
        )
        path = client.download_artifact(handle, dataset_id, destination=destination)
        return {"dataset_id": dataset_id, "output_path": path, "history_id": history_id, "job_id": job_id, "server_name": server_name}

    def inspect_galaxy_histories(self, galaxy_server: str | None = None, runtime_options: dict[str, object] | None = None) -> list[dict[str, object]]:
        _, client = self.galaxy.client_for(requested=galaxy_server, runtime_options=runtime_options)
        return client.inspect_histories()

    def capability_status(self) -> dict[str, object]:
        return build_capability_status(self.settings)

    def run_bulk_rnaseq_analysis(
        self,
        *,
        contract: dict[str, object],
        output_dir: str,
        galaxy_server: str | None = None,
        runtime_options: dict[str, object] | None = None,
        history_name: str | None = None,
        topic: str = "",
    ) -> dict[str, object]:
        return self.run_dynamic_galaxy_analysis(
            topic=topic,
            contract=contract,
            output_dir=output_dir,
            galaxy_server=galaxy_server,
            runtime_options=runtime_options,
            history_name=history_name,
        )

    def run_dynamic_galaxy_analysis(
        self,
        *,
        topic: str,
        contract: dict[str, object],
        output_dir: str,
        galaxy_server: str | None = None,
        runtime_options: dict[str, object] | None = None,
        history_name: str | None = None,
    ) -> dict[str, object]:
        server_name, client = self.galaxy.client_for(requested=galaxy_server, runtime_options=runtime_options)
        analysis_subtype = str(contract.get("analysis_subtype", "")).strip()
        scientific_goal = str(contract.get("scientific_goal", "general_genomics")).strip() or "general_genomics"
        workflow_mapping = dict(client.settings.workflow_mappings.get(analysis_subtype, {}) or {})
        try:
            discovered_candidates = client.discover_workflow_candidates(analysis_subtype)
            workflow_resolution = select_galaxy_workflow(
                topic=topic or f"{analysis_subtype} analysis",
                server_name=server_name,
                scientific_goal=scientific_goal,
                workflow_mapping=workflow_mapping,
                contract=contract,
                discovered_candidates=discovered_candidates,
                hermes=HermesInferenceClient(self.settings.hermes),
                server_metadata_minimum=float(client.settings.minimum_workflow_metadata_score),
                server_confidence_minimum=float(client.settings.minimum_workflow_confidence),
            )
        except Exception as exc:
            workflow_resolution = {
                "selection_mode": "fallback_configured_mapping",
                "selected_workflow_id": str(workflow_mapping.get("workflow_id", "")).strip(),
                "workflow_selection_confidence": 0.0,
                "workflow_selection_reason": "Workflow discovery failed; using configured fallback mapping.",
                "fallback_reason": f"workflow_discovery_failed:{exc}",
                "workflow_candidates_considered": [],
                "selected_candidate": None,
                "input_role_mapping": {},
                "output_role_mapping": {},
            }
        handle = client.submit_workflow_run(
            analysis_type=analysis_subtype,
            input_paths=dict(contract.get("input_files", {}) or {}),
            output_dir=output_dir,
            history_name=history_name,
            parameters={
                "analysis_subtype": analysis_subtype,
                "contract_summary": contract_summary(contract),
                "contrasts": list(contract.get("contrasts", []) or []),
                "gene_identifier_type": str(contract.get("gene_identifier_type", "unknown")),
            },
            workflow_resolution=workflow_resolution,
        )
        handle = client.poll_job(handle)
        downloaded_outputs = client.collect_workflow_outputs(
            handle,
            analysis_type=analysis_subtype,
            destination_dir=output_dir,
            workflow_resolution=workflow_resolution,
        )
        analysis_summary = normalize_dynamic_galaxy_outputs(
            contract,
            output_dir=Path(output_dir).parent,
            provenance={
                "server_name": server_name,
                "history_id": handle.history_id,
                "job_id": handle.job_id,
                "invocation_id": handle.invocation_id,
                "workflow_id": handle.workflow_id,
                "state": handle.state,
                "workflow_selection_mode": workflow_resolution.get("selection_mode"),
                "workflow_selection_confidence": workflow_resolution.get("workflow_selection_confidence"),
                "workflow_selection_reason": workflow_resolution.get("workflow_selection_reason"),
                "workflow_candidates_considered": workflow_resolution.get("workflow_candidates_considered", []),
                "fallback_reason": workflow_resolution.get("fallback_reason"),
                "input_role_mapping": workflow_resolution.get("input_role_mapping", {}),
                "output_role_mapping": workflow_resolution.get("output_role_mapping", {}),
            },
            downloaded_outputs=downloaded_outputs,
        )
        return {
            "server_name": server_name,
            "history_id": handle.history_id,
            "job_id": handle.job_id,
            "invocation_id": handle.invocation_id,
            "workflow_id": handle.workflow_id,
            "state": handle.state,
            "host": handle.host,
            "output_path": handle.output_path,
            "metadata": handle.metadata or {},
            "downloaded_outputs": downloaded_outputs,
            "workflow_resolution": workflow_resolution,
            "analysis_summary": analysis_summary,
        }

    def ensure_homology_plan_ready(self, plan: list[dict[str, str]]) -> None:
        if not self.settings.blast.enabled:
            return
        missing: list[str] = []
        seen: set[str] = set()
        for item in plan:
            database = str(item.get("database", "")).strip()
            if not database or database in seen:
                continue
            seen.add(database)
            try:
                self.homology.controller.ensure_database_ready(database)
            except BlastPrerequisiteError as exc:
                missing.append(str(exc))
        if missing:
            raise BlastPrerequisiteError("; ".join(missing))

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


def _html_title(text: str) -> str | None:
    match = re.search(r"<title[^>]*>(.*?)</title>", text, flags=re.IGNORECASE | re.DOTALL)
    if not match:
        return None
    return _clean_html_text(match.group(1)) or None


def _html_summary(text: str, max_length: int = 500) -> str:
    cleaned = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", text)
    cleaned = re.sub(r"(?s)<[^>]+>", " ", cleaned)
    cleaned = _clean_html_text(cleaned)
    return cleaned[:max_length].rstrip() if cleaned else "Fetched source did not expose readable text."


def _clean_html_text(text: str) -> str:
    entities = {
        "&amp;": "&",
        "&lt;": "<",
        "&gt;": ">",
        "&quot;": '"',
        "&#39;": "'",
        "&nbsp;": " ",
    }
    cleaned = text
    for entity, replacement in entities.items():
        cleaned = cleaned.replace(entity, replacement)
    return re.sub(r"\s+", " ", cleaned).strip()
