from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import re

from bioagent.agent.hermes import HermesAdapter
from bioagent.agent.hermes_inference import HermesInferenceClient
from bioagent.agent.openclaw import OpenClawAdapter
from bioagent.config import Settings
from bioagent.data_acquisition import PublicDatasetAcquisitionService
from bioagent.databases import build_database_service
from bioagent.galaxy_capabilities import (
    discover_galaxy_capabilities as discover_galaxy_capability_candidates,
    execute_trusted_galaxy_route as execute_trusted_galaxy_route_payload,
    plan_galaxy_execution as build_galaxy_execution_plan,
    validate_galaxy_capability_plan as validate_galaxy_capability_plan_payload,
)
from bioagent.galaxy_sources import TrustedSourceCatalog, diff_catalogs, refresh_catalog
from bioagent.galaxy_tools import GalaxyToolRegistry, apply_tool_registry_trust
from bioagent.galaxy_workflows import GalaxyWorkflowRegistry
from bioagent.integrations.alignment import AlignmentController
from bioagent.integrations.alphafold import AlphafoldClient, AlphafoldNotFoundError
from bioagent.integrations.alphafold3 import AlphaFold3Client
from bioagent.integrations.alphamissense import AlphaMissenseClient
from bioagent.integrations.bionemo_nim import BioNeMoClient
from bioagent.integrations.blast import BlastPrerequisiteError
from bioagent.integrations.design_mode import DesignModeClient
from bioagent.integrations.esm_atlas import EsmAtlasClient
from bioagent.integrations.esm_embeddings import EsmClient
from bioagent.integrations.foldseek import FoldseekController
from bioagent.integrations.function_prediction import FunctionPredictionClient
from bioagent.integrations.generax import GeneraxController
from bioagent.integrations.galaxy import GalaxyIntegrationError, GalaxyJobHandle, GalaxyService, GalaxyToolReviewRequired, GalaxyWorkflowReviewRequired
from bioagent.integrations.hmmer_profile import ProfileHmmController
from bioagent.integrations.iqtree import IqtreeController
from bioagent.integrations.local_complex import LocalComplexClient
from bioagent.integrations.modal_gateway import ModalGatewayClient
from bioagent.integrations.galaxy_tool_executor import GalaxyToolExecutor
from bioagent.integrations.protein_features import ProteinFeatureClient
from bioagent.integrations.structure_prediction import StructurePredictionClient
from bioagent.models import (
    AlphaFoldStructure,
    BlastHit,
    ComplexPrediction,
    DomainAnnotation,
    FunctionHypothesis,
    PhylogenyResult,
    PredictedStructure,
    ProfileHmmResult,
    ReconciliationResult,
    SequenceRecord,
    SequenceType,
    StructureSearchResult,
    to_jsonable,
)
from bioagent.pipeline.galaxy_contracts import contract_summary, load_dynamic_galaxy_contract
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
from bioagent.research.model_evidence import TierPolicy, build_model_evidence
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
        self.galaxy = GalaxyService(self.settings)
        self.galaxy_tools = GalaxyToolExecutor(self.settings)
        self.homology = HomologySearchEngine(
            self.settings.blast,
            diamond_settings=self.settings.diamond,
            max_workers=max(self.settings.pipeline.parallel_workers, 1),
            galaxy_executor=self.galaxy_tools,
        )
        self.domains = DomainAnnotator(
            self.settings.domains,
            executor=self.galaxy_tools,
        )
        self.inference = FunctionInferenceEngine(HermesInferenceClient(self.settings.hermes))
        self.alignment = AlignmentController(
            self.settings.alignment, executor=self.galaxy_tools
        )
        self.iqtree = IqtreeController(
            self.settings.iqtree, executor=self.galaxy_tools
        )
        self.profile_hmm = ProfileHmmController(
            self.settings.profile_hmm, executor=self.galaxy_tools
        )
        self.generax = GeneraxController(
            self.settings.generax, executor=self.galaxy_tools
        )
        self.alphafold = AlphafoldClient(self.settings.alphafold)
        self.modal_gateway = ModalGatewayClient(self.settings.modal_gateway)
        self.alphamissense = AlphaMissenseClient(
            self.settings.alphamissense,
            gateway=self.modal_gateway,
        )
        self.protein_features = ProteinFeatureClient(
            self.settings.protein_features,
            gateway=self.modal_gateway,
        )
        self.function_prediction = FunctionPredictionClient(
            self.settings.function_prediction,
            gateway=self.modal_gateway,
        )
        self.bionemo = BioNeMoClient(self.settings.bionemo)
        self.structure_prediction = StructurePredictionClient(
            self.settings.structure_prediction,
            bionemo=self.bionemo,
            gateway=self.modal_gateway,
        )
        self.esm = EsmClient(self.settings.esm)
        self.esm_atlas = EsmAtlasClient(self.settings.esm_atlas)
        self.local_complex = LocalComplexClient(
            self.settings.local_complex,
            gateway=self.modal_gateway,
        )
        self.design = DesignModeClient(
            self.settings.design_mode,
            gateway=self.modal_gateway,
        )
        self.alphafold3 = AlphaFold3Client(
            self.settings.alphafold3,
            gateway=self.modal_gateway,
        )
        self.foldseek = FoldseekController(
            self.settings.foldseek,
            remote_only=True,
        )
        self.data_acquisition = PublicDatasetAcquisitionService(self.settings)
        self.workflow_registry = GalaxyWorkflowRegistry.load(self.settings.galaxy_workflow_registry.workflow_registry_path)
        self.tool_registry = GalaxyToolRegistry.load(self.settings.galaxy_tool_registry.tool_registry_path)

    @classmethod
    def from_config(cls, config_path: str | None = None) -> "AutonomousBioPipeline":
        return cls(Settings.load(config_path))

    def run(
        self,
        raw_input: str,
        agent_name: str | None = None,
        workflow_path: str | None = None,
        runtime_options: dict[str, object] | None = None,
        launch_context: dict[str, object] | None = None,
    ) -> dict[str, object]:
        return self.agent_adapter(agent_name or self.settings.pipeline.default_agent, workflow_path).run(
            raw_input,
            runtime_options=runtime_options,
            launch_context=launch_context,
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

    def run_phylogeny(self, alignment: str, model: str | None = None) -> PhylogenyResult:
        return self.iqtree.run(alignment, model=model)

    def build_profile_hmm(
        self,
        alignment: str,
        sequences: str | None = None,
        profile_name: str = "custom",
    ) -> ProfileHmmResult:
        return self.profile_hmm.build_and_search(alignment, sequences, profile_name=profile_name)

    def reconcile_gene_tree(
        self,
        alignment: str,
        species_tree: str,
        gene_to_species: dict[str, str],
        starting_gene_tree: str | None = None,
        family_name: str = "family_1",
    ) -> ReconciliationResult:
        return self.generax.reconcile(
            alignment,
            species_tree,
            gene_to_species,
            starting_gene_tree_newick=starting_gene_tree,
            family_name=family_name,
        )

    def fetch_alphafold_structure(self, accession: str) -> AlphaFoldStructure:
        return self.alphafold.fetch_structure(accession)

    def predict_variant_effect(self, accession: str, protein_variant: str) -> dict[str, object]:
        prediction = self.alphamissense.lookup(accession, protein_variant)
        policy = TierPolicy(
            high_classes=frozenset({"likely_pathogenic", "likely_benign"}),
            low_classes=frozenset({"ambiguous"}),
            high_score_min=self.settings.alphamissense.likely_pathogenic_min,
            low_score_max=self.settings.alphamissense.likely_benign_max,
        )
        model_version = self.settings.alphamissense.dataset_version or prediction.dataset_version
        access_date = datetime.now(timezone.utc).date().isoformat()
        input_ref = {
            "uniprot_accession": prediction.uniprot_accession,
            "protein_variant": prediction.protein_variant,
        }
        record = build_model_evidence(
            model="AlphaMissense",
            model_version=model_version,
            tool="predict_variant_effect",
            input_ref=input_ref,
            prediction=to_jsonable(prediction),
            confidence_name="am_pathogenicity",
            confidence_value=prediction.am_pathogenicity,
            calibration_class=prediction.am_class,
            provenance={
                "backend": "alphamissense-dataset",
                "input_hash": _model_input_hash(input_ref),
                "executed_at": _utc_now(),
                "source": "AlphaMissense",
                "source_url": prediction.source_url or self.settings.alphamissense.source_url,
                "license": self.settings.alphamissense.license,
                "access_date": access_date,
                "dataset_version": model_version,
                "remote_data": False,
                "cached": True,
            },
            policy=policy,
        )
        return record.to_dict()

    def predict_membrane_topology(self, sequence: str, sequence_id: str = "query") -> dict[str, object]:
        prediction = self.protein_features.predict_topology(sequence, sequence_id)
        return self._model_record(
            model=prediction.model,
            model_version=prediction.model_version,
            tool="predict_membrane_topology",
            input_ref={"sequence_id": sequence_id, "length": len(sequence)},
            prediction=to_jsonable(prediction),
            confidence_name="probability",
            confidence_value=prediction.probability,
            calibration_class="",
            policy=TierPolicy(high_score_min=0.70, low_score_max=0.70),
            source_url=prediction.source_url,
            license_text="BioLib/DTU runner license acknowledged; see external-tool-sources snapshot",
            caveat="Topology is a model prediction, not a measured membrane experiment.",
            remote_data=True,
        )

    def predict_signal_peptide(self, sequence: str, sequence_id: str = "query") -> dict[str, object]:
        prediction = self.protein_features.predict_signal_peptide(sequence, sequence_id)
        return self._model_record(
            model=prediction.model,
            model_version=prediction.model_version,
            tool="predict_signal_peptide",
            input_ref={"sequence_id": sequence_id, "length": len(sequence)},
            prediction=to_jsonable(prediction),
            confidence_name="probability",
            confidence_value=prediction.probability,
            calibration_class="",
            policy=TierPolicy(high_score_min=0.70, low_score_max=0.70),
            source_url=prediction.source_url,
            license_text="BioLib/DTU runner license acknowledged; see external-tool-sources snapshot",
            caveat="Signal peptide status is predicted and should be validated experimentally.",
            remote_data=True,
        )

    def predict_subcellular_localization(self, sequence: str, sequence_id: str = "query") -> dict[str, object]:
        prediction = self.protein_features.predict_localization(sequence, sequence_id)
        return self._model_record(
            model=prediction.model,
            model_version=prediction.model_version,
            tool="predict_subcellular_localization",
            input_ref={"sequence_id": sequence_id, "length": len(sequence)},
            prediction=to_jsonable(prediction),
            confidence_name="likelihood",
            confidence_value=prediction.probability,
            calibration_class="",
            policy=TierPolicy(high_score_min=0.70, low_score_max=0.70),
            source_url=prediction.source_url,
            license_text="BioLib/DTU runner license acknowledged; see external-tool-sources snapshot",
            caveat="Localization is predicted and should not be treated as observed compartment evidence.",
            remote_data=True,
        )

    def predict_enzyme_function(self, sequence: str, sequence_id: str = "query") -> dict[str, object]:
        prediction = self.function_prediction.predict_function(sequence, sequence_id)
        record = self._model_record(
            model=prediction.model,
            model_version=prediction.model_version,
            tool="predict_enzyme_function",
            input_ref={"sequence_id": sequence_id, "length": len(sequence)},
            prediction=to_jsonable(prediction),
            confidence_name="model_score",
            confidence_value=prediction.top_score,
            calibration_class="",
            policy=TierPolicy(
                high_score_min=self.settings.function_prediction.confidence_threshold,
                low_score_max=self.settings.function_prediction.confidence_threshold,
            ),
            source_url=prediction.source_url,
            license_text="Function prediction backend license acknowledged; see external-tool-sources snapshot",
            caveat="Function is predicted from learned representation, not from a homolog or direct assay.",
        )
        record["function_hypothesis"] = to_jsonable(
            FunctionHypothesis(
                summary=", ".join(prediction.ec_numbers or prediction.go_terms) or "No high-confidence function assignment.",
                confidence=float(prediction.top_score or 0.0),
                rationale=["Predicted by model backend; not observed experimental evidence."],
                supporting_terms=list(prediction.ec_numbers or prediction.go_terms),
                recommended_next_steps=["Validate with homology, domain, structure, and experimental evidence before manuscript claims."],
                source=prediction.model.lower(),
            )
        )
        return record

    def predict_complex_affinity(
        self,
        components: list[dict[str, object]],
        predict_affinity: bool = True,
        query_id: str = "complex",
    ) -> dict[str, object]:
        prediction = self.bionemo.predict_complex([dict(item) for item in components], predict_affinity=predict_affinity, query_id=query_id)
        return self._complex_record(prediction, tool="predict_complex_affinity", license_text="NVIDIA BioNeMo NIM terms; see external-tool-sources snapshot", remote_data=True)

    def predict_structure_nim(self, sequence: str, query_id: str = "query") -> dict[str, object]:
        prediction = self.bionemo.fold(sequence, query_id=query_id)
        return self._structure_record(prediction, tool="predict_structure_nim", license_text="NVIDIA BioNeMo NIM terms; see external-tool-sources snapshot", remote_data=True)

    def score_genomic_variant(self, sequence: str, query_id: str = "variant") -> dict[str, object]:
        prediction = self.bionemo.score_genomic(sequence, query_id=query_id)
        return self._model_record(
            model=prediction.model,
            model_version=prediction.model_version,
            tool="score_genomic_variant",
            input_ref={"query_id": query_id, "length": len(sequence)},
            prediction=to_jsonable(prediction),
            confidence_name=prediction.score_name,
            confidence_value=None,
            calibration_class="",
            policy=TierPolicy(),
            source_url=prediction.source_url,
            license_text="NVIDIA BioNeMo NIM terms; see external-tool-sources snapshot",
            caveat="Genomic foundation-model score is hypothesis-tier unless separately calibrated.",
            remote_data=True,
        )

    def predict_protein_structure(self, sequence: str, query_id: str = "query") -> dict[str, object]:
        prediction = self.structure_prediction.predict_structure(sequence, query_id=query_id)
        backend = self.structure_prediction._backend()
        return self._structure_record(
            prediction,
            tool="predict_protein_structure",
            license_text="Structure prediction backend license acknowledged; see external-tool-sources snapshot",
            backend=backend,
            remote_data=backend in {"biohub_structure", "openfold3_nim"},
        )

    def fold_then_search(
        self,
        sequence: str | None = None,
        accession: str | None = None,
        query_id: str = "query",
    ) -> StructureSearchResult:
        if accession and self.settings.structure_prediction.predict_only_on_afdb_miss:
            try:
                fetched = self.alphafold.fetch_structure(accession)
                return self.foldseek.search(fetched.structure_text, structure_format=fetched.structure_format, query_id=accession)
            except AlphafoldNotFoundError:
                pass
        if not sequence:
            raise ValueError("fold_then_search requires a sequence when AlphaFold DB lookup misses or no accession is provided.")
        predicted = self.structure_prediction.predict_structure(sequence, query_id=query_id)
        return self.foldseek.search(predicted.structure_text, structure_format=predicted.structure_format, query_id=predicted.query_id)

    def embed_protein_sequence(self, sequence: str, sequence_id: str = "query") -> dict[str, object]:
        prediction = self.esm.embed(sequence, sequence_id)
        return self._model_record(
            model=prediction.model,
            model_version=prediction.model_version,
            tool="embed_protein_sequence",
            input_ref={"sequence_id": sequence_id, "length": len(sequence)},
            prediction=to_jsonable(prediction),
            confidence_name="",
            confidence_value=None,
            calibration_class="",
            policy=TierPolicy(),
            source_url=prediction.source_url,
            license_text="ESM/Biohub terms; see external-tool-sources snapshot",
            caveat="Embedding is a sequence representation, not a biological claim.",
            remote_data=True,
        )

    def fetch_metagenomic_structure(self, identifier: str) -> dict[str, object]:
        prediction = self.esm_atlas.fetch_structure(identifier)
        return self._structure_record(prediction, tool="fetch_metagenomic_structure", license_text="ESM Atlas terms; see external-tool-sources snapshot", remote_data=True)

    def predict_complex_local(
        self,
        components: list[dict[str, object]],
        predict_affinity: bool = True,
        query_id: str = "complex",
    ) -> dict[str, object]:
        prediction = self.local_complex.predict_complex([dict(item) for item in components], predict_affinity=predict_affinity, query_id=query_id)
        return self._complex_record(prediction, tool="predict_complex_local", license_text="Local complex backend license acknowledged; see external-tool-sources snapshot")

    def design_protein_backbone(self, target_spec: dict[str, object], query_id: str = "design") -> dict[str, object]:
        candidates = self.design.design_backbone(dict(target_spec or {}), query_id=query_id)
        return self._design_record(
            model="RFdiffusion",
            tool="design_protein_backbone",
            input_ref={"query_id": query_id},
            prediction={"candidates": to_jsonable(candidates)},
        )

    def design_protein_sequence(self, backbone_pdb: str, query_id: str = "design") -> dict[str, object]:
        candidates = self.design.design_sequence(backbone_pdb, query_id=query_id)
        return self._design_record(
            model="ProteinMPNN",
            tool="design_protein_sequence",
            input_ref={"query_id": query_id},
            prediction={"candidates": to_jsonable(candidates)},
        )

    def dock_ligand(self, receptor_pdb: str, ligand: str, query_id: str = "dock") -> dict[str, object]:
        poses = self.design.dock_ligand(receptor_pdb, ligand, query_id=query_id)
        return self._design_record(
            model="DiffDock",
            tool="dock_ligand",
            input_ref={"query_id": query_id, "ligand": ligand},
            prediction={"poses": to_jsonable(poses)},
        )

    def predict_complex_alphafold3(
        self,
        components: list[dict[str, object]],
        query_id: str = "complex",
    ) -> dict[str, object]:
        prediction = self.alphafold3.predict_complex([dict(item) for item in components], query_id=query_id)
        return self._complex_record(
            prediction,
            tool="predict_complex_alphafold3",
            license_text="AlphaFold 3 request-only non-commercial terms acknowledged; see external-tool-sources snapshot",
            caveat="AlphaFold 3 output is predicted under non-commercial terms and is not observed evidence.",
        )

    def run_structure_search(
        self,
        structure: str | None = None,
        accession: str | None = None,
        structure_format: str = "cif",
        query_id: str = "query",
    ) -> StructureSearchResult:
        resolved_structure = structure
        resolved_format = structure_format
        resolved_query = query_id
        if not resolved_structure:
            if not accession:
                raise ValueError("run_structure_search requires either a structure or a UniProt accession.")
            fetched = self.alphafold.fetch_structure(accession)
            resolved_structure = fetched.structure_text
            resolved_format = fetched.structure_format
            resolved_query = accession
        return self.foldseek.search(resolved_structure, structure_format=resolved_format, query_id=resolved_query)

    def _model_record(
        self,
        *,
        model: str,
        model_version: str,
        tool: str,
        input_ref: dict[str, object],
        prediction: dict[str, object],
        confidence_name: str,
        confidence_value: float | None,
        calibration_class: str,
        policy: TierPolicy,
        source_url: str = "",
        license_text: str = "",
        caveat: str = "",
        backend: str = "",
        remote_data: bool = False,
        cached: bool = False,
    ) -> dict[str, object]:
        record = build_model_evidence(
            model=model,
            model_version=model_version,
            tool=tool,
            input_ref=input_ref,
            prediction=prediction,
            confidence_name=confidence_name,
            confidence_value=confidence_value,
            calibration_class=calibration_class,
            provenance={
                "backend": backend or tool,
                "input_hash": _model_input_hash(input_ref),
                "executed_at": _utc_now(),
                "source": model,
                "source_url": source_url,
                "license": license_text,
                "access_date": datetime.now(timezone.utc).date().isoformat(),
                "dataset_version": model_version,
                "caveat": caveat,
                "remote_data": remote_data,
                "cached": cached,
            },
            policy=policy,
        )
        return record.to_dict()

    def _structure_record(
        self,
        prediction: PredictedStructure,
        *,
        tool: str,
        license_text: str,
        backend: str = "",
        remote_data: bool = False,
    ) -> dict[str, object]:
        return self._model_record(
            model=prediction.model,
            model_version=prediction.model_version,
            tool=tool,
            input_ref={"query_id": prediction.query_id},
            prediction=to_jsonable(prediction),
            confidence_name="mean_plddt",
            confidence_value=prediction.mean_plddt,
            calibration_class="",
            policy=TierPolicy(high_score_min=0.70, low_score_max=0.70),
            source_url=prediction.source_url,
            license_text=license_text,
            caveat="Structure is predicted, not experimentally determined.",
            backend=backend,
            remote_data=remote_data,
        )

    def _complex_record(
        self,
        prediction: ComplexPrediction,
        *,
        tool: str,
        license_text: str,
        caveat: str = "Predicted affinity/complex structure is not a therapeutic or binding-validation claim.",
        remote_data: bool = False,
    ) -> dict[str, object]:
        return self._model_record(
            model=prediction.model,
            model_version=prediction.model_version,
            tool=tool,
            input_ref={"query_id": prediction.query_id, "components": to_jsonable(prediction.components)},
            prediction=to_jsonable(prediction),
            confidence_name="mean_confidence",
            confidence_value=prediction.mean_confidence,
            calibration_class="",
            policy=TierPolicy(high_score_min=0.70, low_score_max=0.70),
            source_url=prediction.source_url,
            license_text=license_text,
            caveat=caveat,
            remote_data=remote_data,
        )

    def _design_record(
        self,
        *,
        model: str,
        tool: str,
        input_ref: dict[str, object],
        prediction: dict[str, object],
    ) -> dict[str, object]:
        return self._model_record(
            model=model,
            model_version="",
            tool=tool,
            input_ref=input_ref,
            prediction=prediction,
            confidence_name="",
            confidence_value=None,
            calibration_class="",
            policy=TierPolicy(),
            source_url="",
            license_text="Design mode backend license acknowledged; see external-tool-sources snapshot",
            caveat=(
                "De-novo design/docking hypothesis. NOT experimentally validated; NOT a claim of "
                "function, safety, or activity. Generated under Godsgate design mode with biosecurity acknowledgment."
            ),
        )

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
        return [item.__dict__ for item in build_literature_sources(topic, settings=self.settings)]

    def search_databases(self, topic: str) -> list[dict[str, object]]:
        return [item.__dict__ for item in build_database_sources(topic, settings=self.settings)]

    def discover_public_datasets(self, topic: str, analysis_subtype: str | None = None, runtime_options: dict[str, object] | None = None) -> list[dict[str, object]]:
        return [item.to_dict() for item in self.data_acquisition.discover(topic, analysis_subtype=analysis_subtype, runtime_options=runtime_options)]

    def stage_public_dataset(self, candidate_id: str, analysis_subtype: str, output_dir: str) -> dict[str, object]:
        return self.data_acquisition.stage(candidate_id, analysis_subtype, output_dir).to_dict()

    def resolve_pipeline_inputs(
        self,
        topic: str,
        analysis_subtype: str,
        runtime_options: dict[str, object] | None = None,
        output_dir: str | Path = "analysis",
    ) -> dict[str, object]:
        return self.data_acquisition.resolve_pipeline_inputs(topic, analysis_subtype, runtime_options, output_dir)

    def list_galaxy_workflows(self, analysis_subtype: str | None = None, galaxy_server: str | None = None) -> dict[str, object]:
        server_name, client = self.galaxy.client_for(requested=galaxy_server)
        file_entries = [
            entry.to_dict()
            for entry in self.workflow_registry.entries_for(
                server_name=server_name,
                analysis_subtype=analysis_subtype or "",
                include_candidates=True,
            )
        ] if analysis_subtype else [entry.to_dict() for entry in self.workflow_registry.entries if entry.server_name == server_name]
        legacy_entries = [
            entry.to_dict()
            for entry in GalaxyWorkflowRegistry.legacy_entries(server_name, client.settings.workflow_mappings)
            if not analysis_subtype or entry.supports(analysis_subtype)
        ]
        return {
            "server_name": server_name,
            "registry_path": str(self.workflow_registry.path),
            "entries": file_entries,
            "legacy_entries": legacy_entries,
        }

    def discover_galaxy_workflows(self, analysis_subtype: str, topic: str | None = None, galaxy_server: str | None = None) -> dict[str, object]:
        server_name, client = self.galaxy.client_for(requested=galaxy_server)
        candidates = client.discover_workflow_candidates(analysis_subtype)
        return {
            "server_name": server_name,
            "analysis_subtype": analysis_subtype,
            "topic": topic,
            "candidate_count": len(candidates),
            "candidates": candidates,
        }

    def discover_galaxy_capabilities(self, analysis_subtype: str, topic: str | None = None, galaxy_server: str | None = None) -> dict[str, object]:
        server_name, client = self.galaxy.client_for(requested=galaxy_server)
        candidates = discover_galaxy_capability_candidates(client, analysis_subtype)
        return {
            "server_name": server_name,
            "analysis_subtype": analysis_subtype,
            "topic": topic,
            "candidate_count": len(candidates),
            "candidates": [candidate.to_dict() for candidate in candidates],
        }

    def plan_galaxy_execution(
        self,
        topic: str,
        analysis_subtype: str,
        runtime_options: dict[str, object] | None = None,
        galaxy_server: str | None = None,
    ) -> dict[str, object]:
        server_name, client = self.galaxy.client_for(requested=galaxy_server, runtime_options=runtime_options)
        try:
            contract = load_dynamic_galaxy_contract(
                topic=topic,
                runtime_options=runtime_options,
                scientific_goal="general_genomics",
                analysis_subtype=analysis_subtype,
            )
        except Exception as exc:
            return {
                "server_name": server_name,
                "analysis_subtype": analysis_subtype,
                "topic": topic,
                "plan": {
                    "execution_kind": "blocked",
                    "capability_id": "",
                    "confidence": 0.0,
                    "reason": str(exc),
                    "input_bindings": {},
                    "parameter_bindings": {},
                    "output_expectations": {},
                    "auto_run_eligible": False,
                    "review_required": False,
                    "blocking_issues": ["contract_unavailable"],
                    "metadata": {},
                },
            }
        candidates = discover_galaxy_capability_candidates(client, analysis_subtype)
        candidates = apply_tool_registry_trust(
            candidates,
            self.tool_registry,
            server_name=server_name,
            analysis_subtype=analysis_subtype,
        )
        plan = build_galaxy_execution_plan(
            analysis_subtype=analysis_subtype,
            contract=contract,
            candidates=candidates,
            policy={
                "allow_high_confidence_tools": True,
                "require_validation_for_result_roles": bool(self.settings.galaxy_tool_registry.require_validation_for_result_roles),
                "result_bearing_output_roles": list(self.settings.galaxy_tool_registry.result_bearing_output_roles),
            },
        )
        return {
            "server_name": server_name,
            "analysis_subtype": analysis_subtype,
            "topic": topic,
            "contract_summary": contract_summary(contract),
            "candidate_count": len(candidates),
            "plan": plan.to_dict(),
        }

    def validate_galaxy_capability_plan(self, plan: dict[str, object]) -> dict[str, object]:
        return validate_galaxy_capability_plan_payload(plan)

    def execute_trusted_galaxy_route(
        self,
        plan: dict[str, object],
        *,
        inputs: dict[str, object],
        download_dir: str | Path,
    ) -> dict[str, object]:
        return execute_trusted_galaxy_route_payload(plan, self.galaxy, inputs=inputs, download_dir=download_dir)

    def validate_galaxy_workflow_registry(self, analysis_subtype: str | None = None, galaxy_server: str | None = None) -> dict[str, object]:
        server_name, client = self.galaxy.client_for(requested=galaxy_server)
        return self.workflow_registry.validate(client=client, server_name=server_name, analysis_subtype=analysis_subtype)

    def list_galaxy_tools(self, analysis_subtype: str | None = None, galaxy_server: str | None = None) -> dict[str, object]:
        server_name, _client = self.galaxy.client_for(requested=galaxy_server)
        entries = (
            [
                entry.to_dict()
                for entry in self.tool_registry.entries_for(
                    server_name=server_name,
                    analysis_subtype=analysis_subtype,
                    include_candidates=True,
                )
            ]
            if analysis_subtype
            else [entry.to_dict() for entry in self.tool_registry.entries if entry.server_name == server_name]
        )
        return {
            "server_name": server_name,
            "registry_path": str(self.tool_registry.path),
            "entries": entries,
        }

    def validate_galaxy_tool_registry(self, analysis_subtype: str | None = None, galaxy_server: str | None = None) -> dict[str, object]:
        server_name, client = self.galaxy.client_for(requested=galaxy_server)
        return self.tool_registry.validate(client=client, server_name=server_name, analysis_subtype=analysis_subtype)

    def list_galaxy_trusted_sources(self, kind: str | None = None, analysis_subtype: str | None = None) -> dict[str, object]:
        catalog = TrustedSourceCatalog.load(self.settings.galaxy_tool_registry.trusted_sources_path)
        return {
            "path": str(catalog.path),
            "entries": [entry.to_dict() for entry in catalog.entries_for(kind=kind, analysis_subtype=analysis_subtype)],
        }

    def refresh_galaxy_trusted_sources(
        self,
        source_ids: list[str] | None = None,
        ref: str | None = None,
        branch: str = "main",
    ) -> dict[str, object]:
        catalog = TrustedSourceCatalog.load(self.settings.galaxy_tool_registry.trusted_sources_path)
        proposed, results = refresh_catalog(catalog, only_source_ids=source_ids, ref=ref, branch=branch)
        proposed.path = Path(self.settings.galaxy_tool_registry.proposed_sources_path)
        proposed.save()
        return {
            "proposed_path": str(proposed.path),
            "results": [result.__dict__ for result in results],
            "diff": diff_catalogs(catalog, proposed),
        }

    def diff_galaxy_trusted_sources(self) -> dict[str, object]:
        current = TrustedSourceCatalog.load(self.settings.galaxy_tool_registry.trusted_sources_path)
        proposed = TrustedSourceCatalog.load(self.settings.galaxy_tool_registry.proposed_sources_path)
        return {
            "current_path": str(current.path),
            "proposed_path": str(proposed.path),
            "diff": diff_catalogs(current, proposed),
        }

    def apply_galaxy_trusted_sources_proposal(self) -> dict[str, object]:
        proposed = TrustedSourceCatalog.load(self.settings.galaxy_tool_registry.proposed_sources_path)
        if not proposed.entries:
            raise LookupError("No proposed trusted-source catalog to apply.")
        proposed.path = Path(self.settings.galaxy_tool_registry.trusted_sources_path)
        proposed.save()
        return {"applied_path": str(proposed.path), "entry_count": len(proposed.entries)}

    def promote_galaxy_tool_candidate(
        self,
        source_id: str,
        analysis_subtype: str | None = None,
        galaxy_server: str | None = None,
        registry_id: str | None = None,
        validated: bool = False,
        evidence: str | None = None,
    ) -> dict[str, object]:
        server_name, _client = self.galaxy.client_for(requested=galaxy_server)
        catalog = TrustedSourceCatalog.load(self.settings.galaxy_tool_registry.trusted_sources_path)
        source = catalog.get(source_id)
        if source is None or source.kind != "tool":
            raise LookupError(f"Trusted source '{source_id}' was not found as a tool entry in {catalog.path}.")
        if analysis_subtype and not source.supports(analysis_subtype):
            raise ValueError(f"Trusted source '{source_id}' does not support analysis subtype '{analysis_subtype}'.")
        status = "trusted_provenance"
        validation_payload: dict[str, object] = {}
        if validated:
            if not evidence:
                raise ValueError("Promotion to trusted_validated requires --evidence pointing at a successful run artifact.")
            status = "trusted_validated"
            validation_payload = {"evidence_path": str(evidence), "recorded_by": "galaxy-tools promote --validated"}
        entry = self.tool_registry.promote_from_source(
            source,
            server_name=server_name,
            registry_id=registry_id,
            status=status,
            validation=validation_payload,
            analysis_subtype=analysis_subtype,
        )
        self.tool_registry.save()
        return {"ok": True, "registry_path": str(self.tool_registry.path), "entry": entry.to_dict()}

    def disable_galaxy_tool(self, registry_id: str, galaxy_server: str | None = None) -> dict[str, object]:
        server_name, _client = self.galaxy.client_for(requested=galaxy_server)
        entry = next(
            (item for item in self.tool_registry.entries if item.registry_id == registry_id and item.server_name == server_name),
            None,
        )
        if entry is None:
            raise LookupError(f"Galaxy tool registry entry '{registry_id}' was not found for server '{server_name}'.")
        entry.status = "disabled"
        self.tool_registry.save()
        return {"ok": True, "registry_path": str(self.tool_registry.path), "entry": entry.to_dict()}

    def promote_galaxy_workflow_candidate(
        self,
        candidate_id: str | None = None,
        analysis_subtype: str | None = None,
        galaxy_server: str | None = None,
        registry_id: str | None = None,
        source_id: str | None = None,
        workflow_id: str | None = None,
        validated: bool = False,
        evidence: str | None = None,
    ) -> dict[str, object]:
        server_name, client = self.galaxy.client_for(requested=galaxy_server)
        status = "trusted_provenance"
        validation_payload: dict[str, object] = {}
        if validated:
            if not evidence:
                raise ValueError("Promotion to trusted_validated requires --evidence pointing at a successful run artifact.")
            status = "trusted_validated"
            validation_payload = {"evidence_path": str(evidence), "recorded_by": "galaxy-workflows promote --validated"}
        if source_id:
            catalog = TrustedSourceCatalog.load(self.settings.galaxy_tool_registry.trusted_sources_path)
            source = catalog.get(source_id)
            if source is None or source.kind != "workflow":
                raise LookupError(f"Trusted source '{source_id}' was not found as a workflow entry in {catalog.path}.")
            resolved_subtype = str(analysis_subtype or (source.analysis_subtypes[0] if source.analysis_subtypes else "")).strip()
            if not resolved_subtype:
                raise ValueError("Workflow source promotion requires --analysis-subtype when the source has no analysis_subtypes.")
            if not source.supports(resolved_subtype):
                raise ValueError(f"Trusted source '{source_id}' does not support analysis subtype '{resolved_subtype}'.")
            bound_workflow_id = str(workflow_id or candidate_id or "").strip()
            if not bound_workflow_id:
                bound_workflow_id = self._resolve_workflow_source_candidate_id(client, source, resolved_subtype)
            entry = self.workflow_registry.promote_from_source(
                source,
                workflow_id=bound_workflow_id,
                server_name=server_name,
                registry_id=registry_id,
                status=status,
                validation=validation_payload,
                analysis_subtype=resolved_subtype,
            )
            self.workflow_registry.save()
            return {"ok": True, "registry_path": str(self.workflow_registry.path), "entry": entry.to_dict()}
        if not candidate_id or not analysis_subtype:
            raise ValueError("Galaxy workflow promotion requires candidate_id and analysis_subtype, or source_id with workflow_id.")
        candidates = client.discover_workflow_candidates(analysis_subtype)
        candidate = next((item for item in candidates if str(item.get("id") or item.get("candidate_id")) == candidate_id), None)
        if candidate is None:
            raise LookupError(f"Galaxy workflow candidate '{candidate_id}' was not found for analysis subtype '{analysis_subtype}'.")
        workflow_mapping = dict(client.settings.workflow_mappings.get(analysis_subtype, {}) or {})
        resolution = select_galaxy_workflow(
            topic=f"{analysis_subtype} workflow promotion",
            server_name=server_name,
            scientific_goal="general_genomics",
            workflow_mapping=workflow_mapping,
            contract=_workflow_registry_contract_stub(analysis_subtype, workflow_mapping),
            discovered_candidates=[candidate],
            registry_entries=[],
            review_required_for_untrusted=True,
            hermes=HermesInferenceClient(self.settings.hermes),
            server_metadata_minimum=0.0,
            server_confidence_minimum=0.0,
        )
        selected_candidate = dict(resolution.get("selected_candidate") or candidate)
        selected_candidate.setdefault("id", candidate_id)
        selected_candidate.setdefault("source", candidate.get("source", "account"))
        entry = self.workflow_registry.promote_candidate(
            selected_candidate,
            analysis_subtype=analysis_subtype,
            server_name=server_name,
            registry_id=registry_id,
        )
        if validated:
            entry.status = "trusted_validated"
            entry.validation = dict(validation_payload)
        self.workflow_registry.save()
        return {"ok": True, "registry_path": str(self.workflow_registry.path), "entry": entry.to_dict()}

    def _resolve_workflow_source_candidate_id(self, client: object, source: object, analysis_subtype: str) -> str:
        candidates = client.discover_workflow_candidates(analysis_subtype)  # type: ignore[attr-defined]
        keywords = [str(item).strip().lower() for item in list(getattr(source, "selection_keywords", []) or []) if str(item).strip()]
        for candidate in candidates:
            haystack = " ".join(
                str(candidate.get(field, "")).lower()
                for field in ("id", "name", "annotation", "description")
                if isinstance(candidate, dict)
            )
            if any(keyword in haystack for keyword in keywords):
                return str(candidate.get("id") or candidate.get("candidate_id") or "").strip()
        raise LookupError(
            f"No discovered workflow candidate matched trusted source '{getattr(source, 'source_id', '')}' for analysis subtype '{analysis_subtype}'. "
            "Pass --workflow-id to bind the source explicitly."
        )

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
        workflow_artifact_dir = Path(output_dir).parent / "galaxy_workflows"
        capability_artifact_dir = Path(output_dir).parent / "galaxy_capabilities"
        tool_artifact_dir = Path(output_dir).parent / "galaxy_tools"
        discovered_candidates: list[dict[str, object]] = []
        registry_validation: dict[str, object] = {}
        try:
            discovered_candidates = client.discover_workflow_candidates(analysis_subtype)
            registry_entries = [
                entry.to_selector_candidate()
                for entry in self.workflow_registry.entries_for(
                    server_name=server_name,
                    analysis_subtype=analysis_subtype,
                    include_candidates=False,
                )
            ]
            registry_entries.extend(
                entry.to_selector_candidate()
                for entry in GalaxyWorkflowRegistry.legacy_entries(server_name, client.settings.workflow_mappings)
                if entry.supports(analysis_subtype)
            )
            registry_validation = self.workflow_registry.validate(client=client, server_name=server_name, analysis_subtype=analysis_subtype)
            workflow_resolution = select_galaxy_workflow(
                topic=topic or f"{analysis_subtype} analysis",
                server_name=server_name,
                scientific_goal=scientific_goal,
                workflow_mapping=workflow_mapping,
                contract=contract,
                discovered_candidates=discovered_candidates,
                registry_entries=registry_entries,
                review_required_for_untrusted=bool(self.settings.galaxy_workflow_registry.review_required_for_untrusted),
                hermes=HermesInferenceClient(self.settings.hermes),
                server_metadata_minimum=float(client.settings.minimum_workflow_metadata_score),
                server_confidence_minimum=max(
                    float(client.settings.minimum_workflow_confidence),
                    float(self.settings.galaxy_workflow_registry.minimum_registry_confidence),
                ),
            )
            _write_galaxy_workflow_artifacts(
                workflow_artifact_dir,
                candidates=discovered_candidates,
                selected_workflow=workflow_resolution,
                registry_validation=registry_validation,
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
            _write_galaxy_workflow_artifacts(
                workflow_artifact_dir,
                candidates=[],
                selected_workflow=workflow_resolution,
                registry_validation={
                    "ok": False,
                    "path": self.settings.galaxy_workflow_registry.workflow_registry_path,
                    "entry_count": 0,
                    "checks": [],
                    "error": str(exc),
                },
            )
        if workflow_resolution.get("selected_workflow_id") and not workflow_resolution.get("input_role_mapping"):
            workflow_resolution["input_role_mapping"] = dict(workflow_mapping.get("input_roles", {}) or {})
        if workflow_resolution.get("selected_workflow_id") and not workflow_resolution.get("output_role_mapping"):
            workflow_resolution["output_role_mapping"] = dict(workflow_mapping.get("output_roles", {}) or {})

        try:
            capability_candidates = discover_galaxy_capability_candidates(client, analysis_subtype)
        except Exception:
            capability_candidates = []
        capability_candidates = apply_tool_registry_trust(
            capability_candidates,
            self.tool_registry,
            server_name=server_name,
            analysis_subtype=analysis_subtype,
        )
        capability_plan = build_galaxy_execution_plan(
            analysis_subtype=analysis_subtype,
            contract=contract,
            candidates=capability_candidates,
            policy={
                "allow_high_confidence_tools": True,
                "require_validation_for_result_roles": bool(self.settings.galaxy_tool_registry.require_validation_for_result_roles),
                "result_bearing_output_roles": list(self.settings.galaxy_tool_registry.result_bearing_output_roles),
            },
            workflow_resolution=workflow_resolution,
        )
        _write_galaxy_capability_artifacts(
            capability_artifact_dir,
            candidates=[candidate.to_dict() for candidate in capability_candidates],
            selected_plan=capability_plan.to_dict(),
        )

        if capability_plan.review_required:
            is_workflow_review = "workflow_review_required" in capability_plan.blocking_issues
            review_config_path = (
                self.settings.galaxy_workflow_registry.workflow_registry_path
                if is_workflow_review
                else self.settings.galaxy_tool_registry.tool_registry_path
            )
            review_payload = _capability_review_payload(
                capability_plan.to_dict(),
                workflow_resolution,
                server_name=server_name,
                analysis_subtype=analysis_subtype,
                config_path=review_config_path,
            )
            _write_galaxy_capability_artifacts(
                capability_artifact_dir,
                candidates=[candidate.to_dict() for candidate in capability_candidates],
                selected_plan=capability_plan.to_dict(),
                review_required=review_payload,
            )
            if is_workflow_review:
                _write_galaxy_workflow_artifacts(
                    workflow_artifact_dir,
                    candidates=discovered_candidates,
                    selected_workflow=workflow_resolution,
                    registry_validation=registry_validation,
                    review_required=review_payload,
                )
                raise GalaxyWorkflowReviewRequired(review_payload)
            tool_review_payload = _tool_review_payload(
                capability_plan.to_dict(),
                server_name=server_name,
                analysis_subtype=analysis_subtype,
                tool_registry_path=self.settings.galaxy_tool_registry.tool_registry_path,
                trusted_sources_path=self.settings.galaxy_tool_registry.trusted_sources_path,
            )
            _write_galaxy_tool_artifacts(
                tool_artifact_dir,
                candidates=[candidate.to_dict() for candidate in capability_candidates],
                selected_plan=capability_plan.to_dict(),
                review_required=tool_review_payload,
            )
            raise GalaxyToolReviewRequired(tool_review_payload)
        if not capability_plan.auto_run_eligible:
            _write_galaxy_capability_artifacts(
                capability_artifact_dir,
                candidates=[candidate.to_dict() for candidate in capability_candidates],
                selected_plan=capability_plan.to_dict(),
                blocking_payload={
                    "message": capability_plan.reason,
                    "blocking_issues": list(capability_plan.blocking_issues),
                    "analysis_subtype": analysis_subtype,
                    "server_name": server_name,
                },
            )
            raise GalaxyIntegrationError(capability_plan.reason or "No safe Galaxy capability execution plan is available.")

        downloaded_outputs: dict[str, str]
        if capability_plan.execution_kind == "workflow":
            planned_resolution = dict(capability_plan.metadata.get("workflow_resolution", {}) or workflow_resolution)
            if capability_plan.input_bindings:
                planned_resolution["input_role_mapping"] = dict(capability_plan.input_bindings)
            if capability_plan.output_expectations:
                planned_resolution["output_role_mapping"] = dict(capability_plan.output_expectations)
            selected_candidate = dict(planned_resolution.get("selected_candidate") or {})
            if (
                not bool(self.settings.galaxy_workflow_registry.allow_trusted_imports)
                and bool(selected_candidate.get("requires_import") or selected_candidate.get("importable"))
            ):
                raise GalaxyIntegrationError("Trusted Galaxy workflow imports are disabled by galaxy_workflow_registry.allow_trusted_imports.")
            workflow_resolution = planned_resolution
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
            handle = client.wait_for_completion(handle)
            downloaded_outputs = client.collect_workflow_outputs(
                handle,
                analysis_type=analysis_subtype,
                destination_dir=output_dir,
                workflow_resolution=workflow_resolution,
            )
        elif capability_plan.execution_kind == "tool":
            handle = client.submit_tool_run(
                tool_id=capability_plan.capability_id,
                input_paths=dict(contract.get("input_files", {}) or {}),
                input_bindings={str(key): str(value) for key, value in capability_plan.input_bindings.items()},
                parameter_bindings=capability_plan.parameter_bindings,
                output_dir=output_dir,
                history_name=history_name,
            )
            handle = client.wait_for_completion(handle)
            downloaded_outputs = client.collect_tool_outputs(
                handle,
                destination_dir=output_dir,
                output_expectations=capability_plan.output_expectations,
            )
        else:
            raise GalaxyIntegrationError(capability_plan.reason or "No safe Galaxy capability execution plan is available.")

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
                "capability_plan": capability_plan.to_dict(),
                "capability_execution_kind": capability_plan.execution_kind,
                "capability_id": capability_plan.capability_id,
                "data_acquisition": dict((runtime_options or {}).get("data_acquisition", {}) or {}),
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
            "capability_plan": capability_plan.to_dict(),
            "analysis_summary": analysis_summary,
        }

    def ensure_homology_plan_ready(self, plan: list[dict[str, str]]) -> None:
        if not self.settings.blast.enabled:
            return
        missing: list[str] = []
        seen: set[tuple[str, str]] = set()
        for item in plan:
            database = str(item.get("database", "")).strip()
            if not database:
                continue
            route = self.homology.router.resolve(item)
            key = (route.backend_name, database)
            if key in seen:
                continue
            seen.add(key)
            try:
                route.controller.ensure_database_ready(database)  # type: ignore[attr-defined]
            except BlastPrerequisiteError as exc:
                missing.append(str(exc))
            except Exception as exc:
                if route.backend_name == "diamond_local":
                    missing.append(str(exc))
                else:
                    raise
        if missing:
            raise BlastPrerequisiteError("; ".join(missing))

    def _build_alignment_query(
        self,
        record: SequenceRecord,
        preprocessing: dict[str, object],
        ranked_hits: list[BlastHit],
    ) -> tuple[str, str, str, list[BlastHit]]:
        if record.sequence_type == SequenceType.PROTEIN:
            comparable_hits = [hit for hit in ranked_hits if _hit_matches_program(hit, "blastp")]
            return record.identifier, record.sequence.rstrip("*"), "protein", comparable_hits

        translated_protein = str(preprocessing.get("translated_protein") or "").rstrip("*")
        protein_hits = [hit for hit in ranked_hits if _hit_matches_program(hit, "blastx")]
        if translated_protein and protein_hits:
            return f"{record.identifier}_translated", translated_protein, "protein", protein_hits

        nucleotide_hits = [hit for hit in ranked_hits if _hit_matches_program(hit, "blastn")]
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


def _workflow_registry_contract_stub(analysis_subtype: str, workflow_mapping: dict[str, object]) -> dict[str, object]:
    input_roles = dict(workflow_mapping.get("input_roles", {}) or {})
    output_roles = dict(workflow_mapping.get("output_roles", {}) or {})
    return {
        "analysis_subtype": analysis_subtype,
        "scientific_goal": "general_genomics",
        "input_files": {str(role): "" for role in input_roles},
        "expected_output_roles": list(output_roles),
    }


def _write_galaxy_workflow_artifacts(
    artifact_dir: Path,
    *,
    candidates: list[dict[str, object]],
    selected_workflow: dict[str, object],
    registry_validation: dict[str, object],
    review_required: dict[str, object] | None = None,
) -> None:
    artifact_dir.mkdir(parents=True, exist_ok=True)
    (artifact_dir / "candidates.json").write_text(json.dumps(candidates, indent=2), encoding="utf-8")
    (artifact_dir / "selected_workflow.json").write_text(json.dumps(selected_workflow, indent=2), encoding="utf-8")
    (artifact_dir / "registry_validation.json").write_text(json.dumps(registry_validation, indent=2), encoding="utf-8")
    if review_required is not None:
        (artifact_dir / "workflow_review_required.json").write_text(json.dumps(review_required, indent=2), encoding="utf-8")


def _write_galaxy_capability_artifacts(
    artifact_dir: Path,
    *,
    candidates: list[dict[str, object]],
    selected_plan: dict[str, object],
    review_required: dict[str, object] | None = None,
    blocking_payload: dict[str, object] | None = None,
) -> None:
    artifact_dir.mkdir(parents=True, exist_ok=True)
    (artifact_dir / "candidates.json").write_text(json.dumps(candidates, indent=2), encoding="utf-8")
    (artifact_dir / "selected_plan.json").write_text(json.dumps(selected_plan, indent=2), encoding="utf-8")
    (artifact_dir / "input_bindings.json").write_text(json.dumps(dict(selected_plan.get("input_bindings", {}) or {}), indent=2), encoding="utf-8")
    (artifact_dir / "parameter_bindings.json").write_text(json.dumps(dict(selected_plan.get("parameter_bindings", {}) or {}), indent=2), encoding="utf-8")
    if review_required is not None:
        (artifact_dir / "review_required.json").write_text(json.dumps(review_required, indent=2), encoding="utf-8")
    if blocking_payload is not None:
        (artifact_dir / "blocking_issues.json").write_text(json.dumps(blocking_payload, indent=2), encoding="utf-8")


def _write_galaxy_tool_artifacts(
    artifact_dir: Path,
    *,
    candidates: list[dict[str, object]],
    selected_plan: dict[str, object],
    review_required: dict[str, object] | None = None,
    blocking_payload: dict[str, object] | None = None,
) -> None:
    artifact_dir.mkdir(parents=True, exist_ok=True)
    (artifact_dir / "candidates.json").write_text(json.dumps(candidates, indent=2), encoding="utf-8")
    (artifact_dir / "selected_plan.json").write_text(json.dumps(selected_plan, indent=2), encoding="utf-8")
    (artifact_dir / "input_bindings.json").write_text(json.dumps(dict(selected_plan.get("input_bindings", {}) or {}), indent=2), encoding="utf-8")
    (artifact_dir / "parameter_bindings.json").write_text(json.dumps(dict(selected_plan.get("parameter_bindings", {}) or {}), indent=2), encoding="utf-8")
    if review_required is not None:
        (artifact_dir / "tool_review_required.json").write_text(json.dumps(review_required, indent=2), encoding="utf-8")
    if blocking_payload is not None:
        (artifact_dir / "tool_blocking_issues.json").write_text(json.dumps(blocking_payload, indent=2), encoding="utf-8")


def _workflow_review_payload(
    workflow_resolution: dict[str, object],
    *,
    server_name: str,
    analysis_subtype: str,
    config_path: str,
) -> dict[str, object]:
    selected_candidate = dict(workflow_resolution.get("selected_candidate", {}) or {})
    candidate_id = str(selected_candidate.get("candidate_id") or selected_candidate.get("id") or "").strip()
    promotion_command = (
        "python3 -m bioagent.cli galaxy-workflows promote "
        f"--candidate-id {candidate_id} --analysis-subtype {analysis_subtype}"
    )
    return {
        "message": "Galaxy workflow review is required before auto-run.",
        "server_name": server_name,
        "analysis_subtype": analysis_subtype,
        "registry_path": config_path,
        "selected_candidate": selected_candidate,
        "workflow_candidates_considered": list(workflow_resolution.get("workflow_candidates_considered", []) or []),
        "promotion_command": promotion_command,
        "blocking_issue": "workflow_review_required",
    }


def _capability_review_payload(
    capability_plan: dict[str, object],
    workflow_resolution: dict[str, object],
    *,
    server_name: str,
    analysis_subtype: str,
    config_path: str,
) -> dict[str, object]:
    if "workflow_review_required" in list(capability_plan.get("blocking_issues", []) or []):
        return _workflow_review_payload(
            workflow_resolution,
            server_name=server_name,
            analysis_subtype=analysis_subtype,
            config_path=config_path,
        )
    return {
        "message": "Galaxy capability review is required before auto-run.",
        "server_name": server_name,
        "analysis_subtype": analysis_subtype,
        "registry_path": config_path,
        "selected_plan": capability_plan,
        "blocking_issue": "tool_review_required",
    }


def _tool_review_payload(
    capability_plan: dict[str, object],
    *,
    server_name: str,
    analysis_subtype: str,
    tool_registry_path: str,
    trusted_sources_path: str,
) -> dict[str, object]:
    candidate = dict(dict(capability_plan.get("metadata", {}) or {}).get("candidate", {}) or {})
    tool_id = str(candidate.get("capability_id") or capability_plan.get("capability_id") or "").strip()
    promotion_command = (
        "python3 -m bioagent.cli galaxy-tools promote "
        "--source-id <source-id-from-configs/galaxy_trusted_sources.toml> "
        f"--analysis-subtype {analysis_subtype}"
    )
    return {
        "message": "Galaxy tool review is required before auto-run.",
        "server_name": server_name,
        "analysis_subtype": analysis_subtype,
        "tool_registry_path": tool_registry_path,
        "trusted_sources_path": trusted_sources_path,
        "discovered_tool_id": tool_id,
        "selected_plan": capability_plan,
        "blocking_issues": list(capability_plan.get("blocking_issues", []) or []),
        "promotion_command": promotion_command,
        "blocking_issue": "tool_review_required",
    }


def _hit_matches_program(hit: BlastHit, program: str) -> bool:
    source = str(hit.source_program or "")
    return source == program or source == f"diamond_{program}" or str(hit.annotations.get("program", "")) == f"diamond_{program}"


def _model_input_hash(input_ref: dict[str, object]) -> str:
    encoded = json.dumps(
        to_jsonable(input_ref),
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
