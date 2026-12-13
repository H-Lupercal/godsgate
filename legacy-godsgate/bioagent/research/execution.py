from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import json
import re
import shutil

from bioagent.config import Settings
from bioagent.integrations.blast import inspect_blast_database, remote_blast_available
from bioagent.integrations.alphamissense import AlphaMissenseClient
from bioagent.integrations.alphafold3 import AlphaFold3Client
from bioagent.integrations.bionemo_nim import BioNeMoClient
from bioagent.integrations.design_mode import DesignModeClient
from bioagent.integrations.esm_atlas import EsmAtlasClient
from bioagent.integrations.esm_embeddings import EsmClient
from bioagent.integrations.function_prediction import FunctionPredictionClient
from bioagent.integrations.galaxy import GalaxyClient, classify_galaxy_execution_status, galaxy_work_executed, resolve_galaxy_server
from bioagent.integrations.local_complex import LocalComplexClient
from bioagent.integrations.modal_gateway import ModalGatewayClient
from bioagent.integrations.model_service import (
    CapabilityReadiness,
    ModelBlocker,
    ModelLifecycleState,
    normalize_model_blocker,
)
from bioagent.integrations.protein_features import ProteinFeatureClient
from bioagent.integrations.structure_prediction import StructurePredictionClient
from bioagent.models import ResearchPlan
from bioagent.pipeline.galaxy_contracts import can_load_dynamic_galaxy_contract
from bioagent.pipeline.input_parser import looks_like_sequence, parse_input


NONSEQUENCE_BRANCHES = {
    "singlecell": "nonsequence_pipeline_singlecell",
    "microbiology": "nonsequence_pipeline_microbiology",
    "biodiversity_genomics": "nonsequence_pipeline_biodiversity",
    "imaging": "nonsequence_pipeline_imaging",
}
EXECUTABLE_NONSEQUENCE_BRANCHES = {
    "bulk_rnaseq_count_matrix": "nonsequence_pipeline_bulk_rnaseq",
    "singlecell_count_matrix": "nonsequence_pipeline_singlecell_dynamic",
    "microbiology_taxonomy_table": "nonsequence_pipeline_microbiology_dynamic",
    "biodiversity_assembly_annotation": "nonsequence_pipeline_biodiversity_dynamic",
    "imaging_segmentation": "nonsequence_pipeline_imaging_dynamic",
    "generic_galaxy_workflow": "nonsequence_pipeline_dynamic_galaxy",
}
SEQUENCE_REQUIRED_PHRASES = (
    "uncharacterized sequence",
    "nucleotide sequence",
    "protein sequence",
    "amino acid sequence",
    "raw sequence",
    "coding gene",
    "noncoding rna",
    "uninformative fragment",
)
SEQUENCE_CLASSIFICATION_PHRASES = (
    "protein family",
    "what evidence supports that classification",
    "belong to",
    "sequence classification",
)
ACCESSION_PATTERN = re.compile(r"\b(?:[A-Z]{1,3}_\d+(?:\.\d+)?|[A-Z]{2,4}\d{5,}(?:\.\d+)?|[A-NR-Z][0-9][A-Z0-9]{3}[0-9])\b")
DATASET_ACCESSION_PATTERN = re.compile(
    r"\b(?:GSE\d+|GSM\d+|SRP\d+|SRR\d+|ERR\d+|DRR\d+|PRJNA\d+|ERP\d+|E-MTAB-\d+|E-GEOD-\d+)\b",
    re.IGNORECASE,
)
GENE_SYMBOL_PATTERN = re.compile(r"\b[A-Z][A-Z0-9-]{1,15}\b")
GENE_TARGET_EXCLUSIONS = {
    "BLAST",
    "CDD",
    "DNA",
    "FASTA",
    "GEO",
    "HMMER",
    "INTERPRO",
    "MAFFT",
    "NCBI",
    "PFAM",
    "RNA",
    "RNA-SEQ",
    "SARS",
}
PIPELINE_RUN_STATUSES = ("PIPELINE_EXECUTED", "PIPELINE_BLOCKED", "PIPELINE_SKIPPED", "LITERATURE_ONLY")


def derive_pipeline_run_status(
    execution_decision: dict[str, object] | None,
    galaxy_jobs: list[dict[str, object]] | None,
) -> str:
    """Classify whether the pipeline step executed, blocked, skipped, or stayed literature-only."""

    decision = dict(execution_decision or {})
    execution_mode = str(decision.get("execution_mode") or "")
    branch = str(decision.get("branch") or "")
    needs_pipeline = bool(decision.get("needs_pipeline"))
    executable = bool(decision.get("executable"))
    contract_status = str(decision.get("execution_contract_status") or "")
    jobs_ran = galaxy_work_executed(galaxy_jobs)

    executed = jobs_ran or (
        execution_mode == "local_pipeline"
        and executable
        and contract_status != "not_executable"
    )
    if executed:
        return "PIPELINE_EXECUTED"
    if execution_mode == "blocked" or contract_status == "not_executable":
        return "PIPELINE_BLOCKED"
    if not needs_pipeline and branch == "literature_only":
        return "LITERATURE_ONLY"
    return "PIPELINE_SKIPPED"


def build_intent_profile(topic: str, runtime_options: dict[str, object] | None = None) -> dict[str, object]:
    runtime_options = dict(runtime_options or {})
    normalized = " ".join(topic.split())
    lowered = normalized.lower()
    try:
        parsed = parse_input(normalized)
    except Exception:
        parsed = None
    classification = _classify_project(normalized, lowered, parsed)
    missing_sequence_payload = _requires_sequence_payload(normalized, lowered, parsed, classification)

    work_mode = str(runtime_options.get("work_mode", "")).strip().lower()
    if work_mode not in {"research_only", "pipeline_only", "research_and_pipeline"}:
        research_mode = str(runtime_options.get("research_mode", "auto")).strip().lower()
        pipeline_mode_option = str(runtime_options.get("pipeline_mode", "auto")).strip().lower()
        if research_mode == "never":
            work_mode = "pipeline_only"
        elif pipeline_mode_option == "never":
            work_mode = "research_only"
        elif pipeline_mode_option == "always":
            work_mode = "research_and_pipeline"
        elif classification["input_type"] in {"sequence", "count_matrix", "reads_or_alignments", "assembly", "image", "taxonomy_or_metagenomics"}:
            work_mode = "research_and_pipeline"
        elif _looks_pipeline_or_workflow_request(lowered) and _looks_research_evidence_request(lowered):
            work_mode = "research_and_pipeline"
        elif _looks_pure_research_request(lowered):
            work_mode = "research_only"
        else:
            work_mode = "research_and_pipeline"

    pipeline_mode = str(runtime_options.get("pipeline_mode", "auto")).strip().lower() or "auto"
    if pipeline_mode not in {"always", "auto", "never"}:
        pipeline_mode = "auto"

    primary_output = str(runtime_options.get("primary_output", "")).strip().lower()
    if primary_output not in {"paper", "evidence_pack", "analysis_run", "undecided"}:
        if work_mode == "pipeline_only":
            primary_output = "analysis_run"
        elif _looks_evidence_pack_request(lowered):
            primary_output = "evidence_pack"
        elif _looks_paper_request(lowered) or work_mode in {"research_only", "research_and_pipeline"}:
            primary_output = "paper"
        else:
            primary_output = "undecided"

    organism_or_context = str(runtime_options.get("context", runtime_options.get("organism_or_context", ""))).strip()
    subject_type = classification["input_type"]
    if parsed is not None and parsed.kind.value == "gene_symbol":
        subject_type = "gene_symbol"
    elif parsed is not None and parsed.kind.value == "accession":
        subject_type = "accession"
    elif subject_type == "generic_text":
        subject_type = "free_text"

    needs_followup = False if missing_sequence_payload else _needs_intent_followup(
        normalized,
        lowered,
        classification=classification,
        work_mode=work_mode,
        pipeline_mode=pipeline_mode,
        primary_output=primary_output,
        organism_or_context=organism_or_context,
    )
    clarification_source = "missing_required_input" if missing_sequence_payload else ("user_answered" if _intent_answered_by_user(runtime_options) else "inferred_default")
    return {
        "work_mode": work_mode,
        "pipeline_mode": pipeline_mode,
        "subject_type": subject_type,
        "scientific_goal": classification["scientific_goal"],
        "primary_output": primary_output,
        "organism_or_context": organism_or_context or None,
        "clarification_source": clarification_source,
        "needs_followup": needs_followup,
        "questions": _clarification_questions(classification, primary_output, organism_or_context) if needs_followup else [],
        "missing_requirements": ["sequence_or_accession"] if missing_sequence_payload else [],
    }


def decide_execution_mode(
    topic: str,
    plan: ResearchPlan,
    settings: Settings,
    runtime_options: dict[str, object] | None = None,
) -> dict[str, object]:
    runtime_options = dict(runtime_options or {})
    normalized = " ".join(topic.split())
    lowered = normalized.lower()
    context_sequence_candidate = _context_sequence_candidate(runtime_options)
    context_pipeline_target = _context_pipeline_target_candidate(runtime_options)
    topic_pipeline_target = _topic_pipeline_target_candidate(normalized)
    embedded_sequence_candidate = _embedded_sequence_candidate(normalized)
    intent_profile = build_intent_profile(topic, runtime_options)
    pipeline_mode = str(intent_profile.get("pipeline_mode", "auto"))
    work_mode = str(intent_profile.get("work_mode", "research_and_pipeline"))
    research_mode = str(runtime_options.get("research_mode", "auto")).strip().lower() or "auto"
    try:
        parsed = parse_input(normalized)
    except Exception:
        parsed = None
    classification = _classify_project(normalized, lowered, parsed)
    selected_server = _selected_galaxy_server(settings, classification["scientific_goal"], runtime_options)
    galaxy_ready = _galaxy_server_ready(settings, selected_server)

    evidence_review_terms = ("review", "survey", "literature", "evidence synthesis", "meta-analysis")
    is_review_request = any(term in lowered for term in evidence_review_terms)
    dataset_accession = _dataset_accession_candidate(normalized)
    is_sequence_like = parsed is not None and (
        parsed.sequence is not None or (parsed.kind.value == "accession" and not _is_dataset_accession(str(parsed.query or dataset_accession or "")))
    )
    looks_like_single_symbol = parsed is not None and parsed.kind.value == "gene_symbol" and " " not in normalized
    missing_sequence_payload = _requires_sequence_payload(normalized, lowered, parsed, classification)
    branch = "literature_only"
    route = "literature_only"
    execution_mode = "literature_only"
    executable = False
    required_prerequisites: list[str] = []
    missing_pipeline_target_prerequisites = [
        "Provide a sequence, accession, gene target, or supported non-sequence input files for forced pipeline execution."
    ]
    wants_research = work_mode != "pipeline_only" and (research_mode == "always" or research_mode == "auto" or is_review_request)
    pipeline_disabled = pipeline_mode == "never"
    pipeline_requested = work_mode != "research_only" and not pipeline_disabled
    branch_reason = "no_computational_trigger"

    if wants_research and not pipeline_requested and is_review_request:
        branch_reason = "literature_review_request"

    if pipeline_requested and embedded_sequence_candidate:
        blocking = _pipeline_blockers(settings)
        route = _sequence_pipeline_route(blocking, galaxy_ready)
        branch = "sequence_pipeline_galaxy" if route == "galaxy_pipeline" else "sequence_pipeline_local"
        executable = True
        branch_reason = "embedded_sequence"
        classification["input_type"] = "sequence"
        classification["analysis_subtype"] = "sequence"
        if route == "local_pipeline" and blocking:
            branch = "blocked"
            executable = False
            required_prerequisites = blocking
    elif pipeline_requested and context_pipeline_target:
        blocking = _pipeline_blockers(settings)
        route = _sequence_pipeline_route(blocking, galaxy_ready)
        branch = "sequence_pipeline_galaxy" if route == "galaxy_pipeline" else "sequence_pipeline_local"
        executable = True
        branch_reason = "context_gene_or_accession"
        classification["input_type"] = "accession" if ACCESSION_PATTERN.search(context_pipeline_target) else "sequence"
        classification["analysis_subtype"] = "sequence"
        if route == "local_pipeline" and blocking:
            branch = "blocked"
            executable = False
            required_prerequisites = blocking
    elif pipeline_requested and context_sequence_candidate:
        blocking = _pipeline_blockers(settings)
        route = _sequence_pipeline_route(blocking, galaxy_ready)
        branch = "sequence_pipeline_galaxy" if route == "galaxy_pipeline" else "sequence_pipeline_local"
        executable = True
        branch_reason = "context_sequence_or_accession"
        classification["input_type"] = "accession"
        classification["analysis_subtype"] = "sequence"
        if route == "local_pipeline" and blocking:
            branch = "blocked"
            executable = False
            required_prerequisites = blocking
    elif pipeline_requested and classification["input_type"] == "generic_text" and topic_pipeline_target:
        blocking = _pipeline_blockers(settings)
        route = _sequence_pipeline_route(blocking, galaxy_ready)
        branch = "sequence_pipeline_galaxy" if route == "galaxy_pipeline" else "sequence_pipeline_local"
        executable = True
        branch_reason = "topic_gene_or_accession"
        classification["input_type"] = "accession" if ACCESSION_PATTERN.search(topic_pipeline_target) else "sequence"
        classification["analysis_subtype"] = "sequence"
        if route == "local_pipeline" and blocking:
            branch = "blocked"
            executable = False
            required_prerequisites = blocking
    elif pipeline_requested and (is_sequence_like or looks_like_single_symbol):
        blocking = _pipeline_blockers(settings)
        route = _sequence_pipeline_route(blocking, galaxy_ready)
        branch = "sequence_pipeline_galaxy" if route == "galaxy_pipeline" else "sequence_pipeline_local"
        executable = True
        branch_reason = "sequence_like_input"
        if route == "local_pipeline" and blocking:
            branch = "blocked"
            executable = False
            required_prerequisites = blocking
    if pipeline_requested and classification["input_type"] == "reads_or_alignments" and _auto_data_enabled(settings, runtime_options):
        classification["analysis_subtype"] = "generic_galaxy_workflow"
    dynamic_analysis_subtype = _dynamic_analysis_subtype(classification, runtime_options, settings=settings)
    if pipeline_requested and dynamic_analysis_subtype in EXECUTABLE_NONSEQUENCE_BRANCHES:
        branch = EXECUTABLE_NONSEQUENCE_BRANCHES[str(dynamic_analysis_subtype)]
        route = "galaxy_pipeline"
        classification["analysis_subtype"] = str(dynamic_analysis_subtype)
        branch_reason = f"analysis_subtype:{classification['analysis_subtype']}"
        missing_dynamic_inputs = _missing_dynamic_input_options(classification["analysis_subtype"], runtime_options)
        acquisition_pending = bool(missing_dynamic_inputs) and _auto_data_enabled(settings, runtime_options)
        required_prerequisites = _dynamic_galaxy_prerequisites(classification["analysis_subtype"], runtime_options, settings, selected_server)
        if acquisition_pending:
            required_prerequisites = [
                item
                for item in required_prerequisites
                if not item.startswith("Missing required runtime option:")
                and not item.startswith("Generic dynamic Galaxy execution requires at least one")
                and not item.startswith("The runtime inputs are incomplete")
            ]
        executable = not required_prerequisites
        if executable:
            execution_mode = "data_acquisition_pending" if acquisition_pending else "galaxy_pipeline"
        else:
            execution_mode = "blocked"
    elif pipeline_requested and classification["scientific_goal"] in NONSEQUENCE_BRANCHES:
        branch = NONSEQUENCE_BRANCHES[classification["scientific_goal"]]
        route = "nonsequence_pipeline"
        executable = False
        branch_reason = f"scientific_goal:{classification['scientific_goal']}"
        required_prerequisites = _nonsequence_prerequisites(classification["scientific_goal"], settings, selected_server)
    elif pipeline_requested and classification["input_type"] in {"count_matrix", "reads_or_alignments", "assembly", "image", "taxonomy_or_metagenomics"}:
        branch = "nonsequence_pipeline_unconfigured"
        route = "nonsequence_pipeline"
        executable = False
        branch_reason = f"input_type:{classification['input_type']}"
        required_prerequisites = ["No supported non-sequence pipeline branch is configured for this input type."]
    elif pipeline_requested and classification["input_type"] == "generic_text":
        branch_reason = "forced_godsgate_for_general_request" if pipeline_mode == "always" else "no_computational_trigger"
        if pipeline_mode == "always":
            branch = "blocked_missing_pipeline_target"
            route = "local_pipeline"
            execution_mode = "blocked"
            executable = False
            branch_reason = "missing_pipeline_target"
            required_prerequisites = list(missing_pipeline_target_prerequisites)
    if missing_sequence_payload and not context_sequence_candidate and not is_sequence_like and not looks_like_single_symbol:
        branch = "blocked"
        route = "local_pipeline"
        execution_mode = "blocked"
        executable = False
        branch_reason = "missing_sequence_or_accession"
        required_prerequisites = ["Sequence or accession required for this sequence-analysis request."]

    if pipeline_mode == "always" and branch == "literature_only":
        branch = "blocked_missing_pipeline_target"
        route = "local_pipeline"
        execution_mode = "blocked"
        executable = False
        branch_reason = "missing_pipeline_target"
        required_prerequisites = list(missing_pipeline_target_prerequisites)

    needs_pipeline = branch not in {"literature_only"}
    blocking_issues = required_prerequisites if execution_mode == "blocked" or branch == "blocked" else []
    if branch == "sequence_pipeline_galaxy":
        execution_mode = "galaxy_pipeline"
    elif branch == "sequence_pipeline_local":
        execution_mode = "local_pipeline"
    elif branch == "blocked":
        execution_mode = "blocked"

    remote_tools_only = (
        str(settings.execution_policy.scientific_tool_execution or "").strip().lower()
        == "remote_only"
    )
    if remote_tools_only and branch == "sequence_pipeline_local":
        if galaxy_ready:
            branch = "sequence_pipeline_galaxy"
            route = "galaxy_pipeline"
            execution_mode = "galaxy_pipeline"
        else:
            branch = "blocked"
            route = "hosted_pipeline"
            execution_mode = "blocked"
            executable = False
            required_prerequisites = [
                "Configure and authenticate a hosted Galaxy scientific-tool provider."
            ]
            blocking_issues = list(required_prerequisites)
    elif remote_tools_only and route == "local_pipeline":
        route = "hosted_pipeline"

    return _decision(
        execution_mode=execution_mode,
        needs_pipeline=needs_pipeline,
        route=route,
        branch=branch,
        executable=executable,
        reason=_decision_reason(branch, branch_reason, intent_profile),
        routing_reason=branch_reason,
        selected_server=selected_server,
        classification=classification,
        blocking_issues=blocking_issues,
        required_prerequisites=required_prerequisites,
        pipeline_mode=pipeline_mode,
        research_mode=research_mode,
        intent_profile=intent_profile,
        result_mode=_initial_result_mode(execution_mode, branch_reason),
        query_override=embedded_sequence_candidate or context_pipeline_target or context_sequence_candidate or topic_pipeline_target,
        data_acquisition={
            "enabled": _auto_data_enabled(settings, runtime_options),
            "missing_input_roles": _missing_dynamic_input_options(classification["analysis_subtype"], runtime_options),
        }
        if execution_mode == "data_acquisition_pending"
        else None,
    )


def build_capability_status(settings: Settings) -> dict[str, object]:
    from bioagent.agent.hermes_inference import HermesInferenceClient

    scientific_remote_only = (
        str(settings.execution_policy.scientific_tool_execution or "").lower()
        == "remote_only"
    )

    blast_root = Path(settings.blast.database_root)
    pfam_path = Path(settings.domains.pfam_database)
    hermes_probe = HermesInferenceClient(settings.hermes).readiness_probe()
    nt_ready = _blast_db_present(blast_root, settings.blast.nt_database)
    nr_ready = _blast_db_present(blast_root, settings.blast.nr_database)
    nt_metadata = inspect_blast_database(str(blast_root), settings.blast.nt_database) if nt_ready else None
    nr_metadata = inspect_blast_database(str(blast_root), settings.blast.nr_database) if nr_ready else None
    remote_mode = str(getattr(settings.blast, "remote_mode", "fallback") or "fallback").strip().lower()
    if remote_mode not in {"never", "fallback", "always"}:
        remote_mode = "fallback"
    remote_ready = remote_blast_available(settings.blast)
    galaxy_server_statuses = _galaxy_server_statuses(settings)
    galaxy_legacy_ready = any(server.enabled and bool(server.api_key.strip()) for server in settings.galaxy_servers.values()) or bool(settings.galaxy.api_key.strip())
    galaxy_authenticated = any(bool(dict(payload).get("authenticated")) for payload in galaxy_server_statuses.values())
    galaxy_reachable = any(bool(dict(payload).get("service_reachable")) for payload in galaxy_server_statuses.values())
    galaxy_execution_ready = any(str(dict(payload).get("status") or "") in {"ready", "completed"} for payload in galaxy_server_statuses.values())
    galaxy_blocker = next((str(dict(payload).get("blocker")) for payload in galaxy_server_statuses.values() if dict(payload).get("blocker")), None)
    galaxy_detail = next((str(dict(payload).get("detail")) for payload in galaxy_server_statuses.values() if dict(payload).get("detail")), "")
    modal_gateway = ModalGatewayClient(settings.modal_gateway)
    alphamissense_client = AlphaMissenseClient(settings.alphamissense, gateway=modal_gateway)
    alphamissense_status = alphamissense_client.status()
    if settings.alphamissense.enabled:
        alphamissense_readiness = modal_gateway.operation_readiness("alphamissense")
    else:
        alphamissense_readiness = CapabilityReadiness.blocked(
            ModelBlocker.DISABLED,
            detail="Hosted AlphaMissense lookup is disabled.",
            provider="modal",
            backend="alphamissense",
        )
    protein_features_client = ProteinFeatureClient(settings.protein_features, gateway=modal_gateway)
    protein_features_readiness = _client_readiness(
        protein_features_client,
        provider="biolib",
        backend="protein-features",
    )
    localization_readiness = _coerce_readiness(
        protein_features_client.localization_readiness(),
        provider="biolib",
        backend="deeploc-2.1",
    )
    function_prediction_client = FunctionPredictionClient(settings.function_prediction, gateway=modal_gateway)
    function_prediction_readiness = _client_readiness(
        function_prediction_client,
        provider="modal",
        backend=str(settings.function_prediction.backend or "function-prediction"),
    )
    bionemo_client = BioNeMoClient(settings.bionemo)
    boltz2_nim_readiness = _coerce_readiness(
        bionemo_client.operation_readiness("boltz2"),
        provider="nvidia",
        backend="boltz2",
    )
    openfold3_nim_readiness = _coerce_readiness(
        bionemo_client.operation_readiness("openfold3"),
        provider="nvidia",
        backend="openfold3",
    )
    evo2_scoring_readiness = _coerce_readiness(
        bionemo_client.genomic_scoring_readiness(),
        provider="nvidia",
        backend="evo2-nim",
    )
    structure_prediction_client = StructurePredictionClient(
        settings.structure_prediction,
        bionemo=bionemo_client,
        gateway=modal_gateway,
    )
    structure_backend = structure_prediction_client._backend()
    structure_provider = (
        "biohub"
        if structure_backend == "biohub_structure"
        else "nvidia"
        if structure_backend == "openfold3_nim"
        else "modal"
    )
    structure_prediction_readiness = _client_readiness(
        structure_prediction_client,
        provider=structure_provider,
        backend=structure_backend,
    )
    esm_client = EsmClient(settings.esm)
    esm_readiness = _client_readiness(
        esm_client,
        provider="biohub",
        backend=str(settings.esm.model or "esm"),
    )
    esm_atlas_ready = bool(settings.esm_atlas.enabled and EsmAtlasClient(settings.esm_atlas).available())
    esm_atlas_readiness = _coerce_readiness(
        (
            esm_atlas_ready,
            None if esm_atlas_ready else ("disabled" if not settings.esm_atlas.enabled else "esmatlas_unavailable"),
        ),
        provider="esm-atlas",
        backend="esm-atlas-api",
    )
    local_complex_client = LocalComplexClient(settings.local_complex, gateway=modal_gateway)
    boltz2_readiness = _client_readiness(
        local_complex_client,
        provider="modal",
        backend="boltz2",
        readiness_args=("boltz2",),
    )
    chai1_readiness = _client_readiness(
        local_complex_client,
        provider="modal",
        backend="chai1",
        readiness_args=("chai1",),
    )
    design_client = DesignModeClient(settings.design_mode, gateway=modal_gateway)
    design_readiness = _client_readiness(
        design_client,
        provider="modal",
        backend="design-mode",
    )
    alphafold3_client = AlphaFold3Client(settings.alphafold3, gateway=modal_gateway)
    alphafold3_readiness = _client_readiness(
        alphafold3_client,
        provider="modal",
        backend="alphafold3",
    )
    statuses = {
        "blast_nt": {
            "configured": settings.blast.enabled,
            "ready": False if scientific_remote_only else (bool(nt_metadata.get("query_ready")) if nt_metadata else nt_ready),
            "database": settings.blast.nt_database,
            "provider": "galaxy" if scientific_remote_only else "local",
            "blocker": ModelBlocker.LIVE_PROBE_UNSUPPORTED.value if scientific_remote_only else None,
            "metadata": _blast_metadata_payload(nt_metadata, nt_ready, settings.blast.nt_database, blast_root),
        },
        "blast_nr": {
            "configured": settings.blast.enabled,
            "ready": False if scientific_remote_only else (bool(nr_metadata.get("query_ready")) if nr_metadata else nr_ready),
            "database": settings.blast.nr_database,
            "provider": "galaxy" if scientific_remote_only else "local",
            "blocker": ModelBlocker.LIVE_PROBE_UNSUPPORTED.value if scientific_remote_only else None,
            "metadata": _blast_metadata_payload(nr_metadata, nr_ready, settings.blast.nr_database, blast_root),
        },
        "remote_blast": {
            "configured": bool(settings.blast.enabled and remote_mode != "never" and getattr(settings.blast, "remote_fallback", True)),
            "ready": False if scientific_remote_only else remote_ready,
            "mode": remote_mode,
            "provider": "galaxy" if scientific_remote_only else "NCBI BLAST",
            "blocker": ModelBlocker.LIVE_PROBE_UNSUPPORTED.value if scientific_remote_only else None,
            "databases": {"nt": settings.blast.nt_database, "nr": settings.blast.nr_database},
        },
        "pfam": {
            "configured": settings.domains.enabled,
            "ready": False if scientific_remote_only else pfam_path.exists(),
            "provider": "galaxy" if scientific_remote_only else "local",
            "blocker": ModelBlocker.LIVE_PROBE_UNSUPPORTED.value if scientific_remote_only else None,
        },
        "alignment": {
            "configured": settings.alignment.enabled,
            "ready": False if scientific_remote_only else settings.alignment.enabled,
            "provider": "galaxy" if scientific_remote_only else "local",
            "blocker": ModelBlocker.LIVE_PROBE_UNSUPPORTED.value if scientific_remote_only else None,
        },
        "phylogeny": {
            "configured": settings.iqtree.enabled,
            "ready": False if scientific_remote_only else bool(settings.iqtree.enabled and _iqtree_binary_ready(settings)),
            "tool": "IQ-TREE",
            "provider": "galaxy" if scientific_remote_only else "local",
            "blocker": ModelBlocker.LIVE_PROBE_UNSUPPORTED.value if scientific_remote_only else None,
        },
        "profile_hmm": {
            "configured": settings.profile_hmm.enabled,
            "ready": False if scientific_remote_only else bool(
                settings.profile_hmm.enabled
                and shutil.which(settings.profile_hmm.hmmbuild_bin)
                and shutil.which(settings.profile_hmm.hmmsearch_bin)
            ),
            "tool": "HMMER (hmmbuild/hmmsearch)",
            "provider": "galaxy" if scientific_remote_only else "local",
            "blocker": ModelBlocker.LIVE_PROBE_UNSUPPORTED.value if scientific_remote_only else None,
        },
        "reconciliation": {
            "configured": settings.generax.enabled,
            "ready": False if scientific_remote_only else bool(settings.generax.enabled and shutil.which(settings.generax.generax_bin)),
            "tool": "GeneRax",
            "provider": "galaxy" if scientific_remote_only else "local",
            "blocker": ModelBlocker.MANAGED_ENDPOINT_MISSING.value if scientific_remote_only else None,
        },
        "structure_search": {
            "configured": settings.foldseek.enabled,
            "ready": False if scientific_remote_only else _foldseek_ready(settings),
            "tool": "Foldseek",
            "backend": "foldseek_search_api" if scientific_remote_only else _foldseek_backend(settings),
            "provider": "foldseek" if scientific_remote_only else "local",
            "blocker": ModelBlocker.LIVE_PROBE_UNSUPPORTED.value if scientific_remote_only else None,
            "remote_mode": str(getattr(settings.foldseek, "remote_mode", "fallback") or "fallback"),
        },
        "alphafold_db": {
            "configured": settings.alphafold.enabled,
            "ready": bool(settings.alphafold.enabled),
            "tool": "AlphaFold DB API",
        },
        "variant_effect_missense": {
            **_model_capability(
                settings.alphamissense.enabled, "AlphaMissense (precomputed)", alphamissense_readiness
            ),
            "dataset_status": alphamissense_status,
        },
        "protein_topology": _model_capability(
            settings.protein_features.enabled, "DeepTMHMM (BioLib)", protein_features_readiness
        ),
        "signal_peptide": _model_capability(
            settings.protein_features.enabled, "SignalP 6.0 (BioLib)", protein_features_readiness
        ),
        "subcellular_localization": _model_capability(
            settings.protein_features.enabled,
            "DeepLoc 2.1 (managed endpoint)",
            localization_readiness,
        ),
        "function_prediction_ec": _model_capability(
            settings.function_prediction.enabled, "CLEAN/DeepFRI", function_prediction_readiness
        ),
        "complex_affinity_boltz2_nim": _model_capability(
            settings.bionemo.enabled, "BioNeMo Boltz-2 NIM", boltz2_nim_readiness
        ),
        "structure_prediction_openfold3_nim": _model_capability(
            settings.bionemo.enabled, "BioNeMo OpenFold3 NIM", openfold3_nim_readiness
        ),
        "genomic_scoring_evo2_nim": _model_capability(
            settings.bionemo.enabled, "BioNeMo Evo 2 NIM", evo2_scoring_readiness
        ),
        "structure_prediction": _model_capability(
            settings.structure_prediction.enabled, structure_backend, structure_prediction_readiness
        ),
        "protein_embeddings_esm": _model_capability(
            settings.esm.enabled, "ESM/Biohub embeddings", esm_readiness
        ),
        "metagenomic_structure_esmatlas": _model_capability(
            settings.esm_atlas.enabled, "ESM Atlas", esm_atlas_readiness
        ),
        "complex_prediction_boltz2_local": _model_capability(
            settings.local_complex.enabled, "Boltz-2 hosted (compatibility tool name)", boltz2_readiness
        ),
        "complex_prediction_chai1": _model_capability(
            settings.local_complex.enabled, "Chai-1 hosted", chai1_readiness
        ),
        "protein_design_rfdiffusion": _model_capability(
            settings.design_mode.enabled, "RFdiffusion", design_readiness
        ),
        "sequence_design_proteinmpnn": _model_capability(
            settings.design_mode.enabled, "ProteinMPNN", design_readiness
        ),
        "docking_diffdock": _model_capability(
            settings.design_mode.enabled, "DiffDock", design_readiness
        ),
        "complex_prediction_alphafold3": _model_capability(
            settings.alphafold3.enabled, "AlphaFold 3 hosted", alphafold3_readiness
        ),
        "pathology_imaging_gigatime": _model_capability(
            False,
            "GigaTIME (track-only)",
            _disabled_readiness(provider="track-only", backend="gigatime"),
        ),
        "variant_calling_parabricks": _model_capability(
            False,
            "Parabricks/DeepVariant (track-only)",
            _disabled_readiness(provider="track-only", backend="parabricks"),
        ),
        "genomic_fm_evo2_beyond_lookup": _model_capability(
            False,
            "Evo 2 beyond lookup (track-only)",
            _disabled_readiness(provider="track-only", backend="evo2"),
        ),
        "hermes_inference": {"configured": settings.hermes.enabled, "ready": bool(hermes_probe.get("ok"))},
        "galaxy": {
            "configured": any(server.enabled for server in settings.galaxy_servers.values()) or settings.galaxy.enabled,
            "ready": galaxy_legacy_ready,
            "service_reachable": galaxy_reachable,
            "authenticated": galaxy_authenticated,
            "work_executed": False,
            "status": "ready" if galaxy_execution_ready else "blocked",
            "blocker": None if galaxy_execution_ready else galaxy_blocker,
            "detail": galaxy_detail,
            "default_server": settings.default_galaxy_server,
            "servers": galaxy_server_statuses,
        },
    }
    return statuses


def _client_readiness(
    client: object,
    *,
    provider: str = "",
    backend: str = "",
    readiness_args: tuple[object, ...] = (),
) -> CapabilityReadiness:
    readiness = getattr(client, "readiness", None)
    if callable(readiness):
        try:
            return _coerce_readiness(
                readiness(*readiness_args),
                provider=provider,
                backend=backend,
            )
        except Exception as exc:
            return _coerce_readiness(
                (False, str(getattr(exc, "blocker", None) or exc.__class__.__name__)),
                provider=provider,
                backend=backend,
            )
    available = getattr(client, "available", None)
    try:
        if callable(available) and available():
            return CapabilityReadiness.configured_ready(provider=provider, backend=backend)
    except Exception as exc:
        return _coerce_readiness(
            (False, str(getattr(exc, "blocker", None) or exc.__class__.__name__)),
            provider=provider,
            backend=backend,
        )
    try:
        ensure = getattr(client, "_ensure")
        ensure()
    except Exception as exc:
        return _coerce_readiness(
            (False, str(getattr(exc, "blocker", None) or exc.__class__.__name__)),
            provider=provider,
            backend=backend,
        )
    return _coerce_readiness(
        (False, "service_unconfigured"),
        provider=provider,
        backend=backend,
    )


def _coerce_readiness(
    value: CapabilityReadiness | tuple[bool, str | None],
    *,
    provider: str,
    backend: str,
) -> CapabilityReadiness:
    if isinstance(value, CapabilityReadiness):
        normalized = normalize_model_blocker(value.blocker)
        if normalized not in ModelBlocker._value2member_map_ and normalized is not None:
            normalized = ModelBlocker.PROVIDER_UNAVAILABLE.value
        return replace(
            value,
            blocker=normalized,
            provider=value.provider or provider,
            backend=value.backend or backend,
        )
    ready, legacy_blocker = value
    if ready:
        return CapabilityReadiness.configured_ready(provider=provider, backend=backend)
    normalized = normalize_model_blocker(legacy_blocker)
    if normalized not in ModelBlocker._value2member_map_:
        normalized = ModelBlocker.PROVIDER_UNAVAILABLE.value
    state = (
        ModelLifecycleState.DISABLED
        if normalized == ModelBlocker.DISABLED.value
        else ModelLifecycleState.BLOCKED
    )
    return CapabilityReadiness(
        state=state,
        ready_local=False,
        live_verified=False,
        blocker=normalized,
        detail=str(legacy_blocker or ""),
        provider=provider,
        backend=backend,
    )


def _force_stub_blocker(
    readiness: CapabilityReadiness,
    blocker: ModelBlocker,
    detail: str,
) -> CapabilityReadiness:
    if not readiness.ready_local:
        return readiness
    return CapabilityReadiness.blocked(
        blocker,
        detail=detail,
        provider=readiness.provider,
        backend=readiness.backend,
    )


def _disabled_readiness(*, provider: str, backend: str) -> CapabilityReadiness:
    return CapabilityReadiness(
        state=ModelLifecycleState.DISABLED,
        ready_local=False,
        blocker=ModelBlocker.DISABLED.value,
        detail="This capability is outside the executable project scope.",
        provider=provider,
        backend=backend,
    )


def _model_capability(
    configured: bool,
    tool: str,
    readiness: CapabilityReadiness,
) -> dict[str, object]:
    if not configured:
        disabled_blocker = (
            ModelBlocker.UNSAFE_DESIGN_MODE_DISABLED.value
            if readiness.blocker == ModelBlocker.UNSAFE_DESIGN_MODE_DISABLED.value
            else ModelBlocker.DISABLED.value
        )
        readiness = replace(
            readiness,
            state=ModelLifecycleState.DISABLED,
            ready_local=False,
            live_verified=False,
            blocker=disabled_blocker,
        )
    payload = readiness.to_dict()
    payload["configured"] = bool(configured)
    payload["tool"] = tool
    if not payload.get("model"):
        payload["model"] = readiness.backend or tool
    if readiness.provider in {"biohub", "nvidia", "biolib", "esm-atlas", "modal"}:
        payload["remote_data"] = True
        if payload.get("accelerator") == "unspecified":
            payload["accelerator"] = "provider-managed"
    elif payload.get("accelerator") == "unspecified":
        payload["accelerator"] = "local"
    return payload


def _iqtree_binary_ready(settings: Settings) -> bool:
    candidates = [settings.iqtree.iqtree_bin, "iqtree2", "iqtree"]
    return any(bool(name) and shutil.which(str(name)) is not None for name in candidates)


def _foldseek_ready(settings: Settings) -> bool:
    foldseek = settings.foldseek
    if not foldseek.enabled:
        return False
    target = str(getattr(foldseek, "target_database", "") or "").strip()
    local_ok = shutil.which(foldseek.foldseek_bin) is not None and bool(target) and Path(target).exists()
    remote_ok = str(getattr(foldseek, "remote_mode", "fallback") or "fallback").strip().lower() != "never"
    return bool(local_ok or remote_ok)


def _foldseek_backend(settings: Settings) -> str:
    foldseek = settings.foldseek
    target = str(getattr(foldseek, "target_database", "") or "").strip()
    local_ok = shutil.which(foldseek.foldseek_bin) is not None and bool(target) and Path(target).exists()
    mode = str(getattr(foldseek, "remote_mode", "fallback") or "fallback").strip().lower()
    if mode == "always":
        return "remote"
    if local_ok:
        return "local"
    return "remote" if mode != "never" else "unavailable"


def _galaxy_server_statuses(settings: Settings) -> dict[str, dict[str, object]]:
    server_items = list(settings.galaxy_servers.items())
    if not server_items:
        server_items = [("legacy", settings.galaxy)]
    statuses: dict[str, dict[str, object]] = {}
    for name, server in server_items:
        legacy_ready = bool(server.enabled and server.api_key.strip())
        if server.enabled:
            probe = _galaxy_authenticated_probe(server, name)
        else:
            probe = {
                "server_name": name,
                "service_reachable": False,
                "authenticated": False,
                "status_code": None,
                "blocker": "galaxy_disabled",
                "detail": "Galaxy integration is disabled.",
            }
        honest = classify_galaxy_execution_status(probe, [])
        statuses[name] = {
            "configured": bool(server.enabled),
            "ready": legacy_ready,
            "service_reachable": bool(honest.get("service_reachable")),
            "authenticated": bool(honest.get("authenticated")),
            "work_executed": bool(honest.get("work_executed")),
            "status": str(honest.get("status") or "blocked"),
            "blocker": honest.get("blocker"),
            "detail": str(honest.get("detail") or ""),
            "message": str(honest.get("message") or ""),
            "status_code": honest.get("status_code"),
            "url": server.url if hasattr(server, "url") else server.base_url,
            "domains": list(getattr(server, "domains", []) or []),
            "workflow_mappings": sorted(list(getattr(server, "workflow_mappings", {}) or {})),
            "workflow_availability": _workflow_availability_payload(getattr(server, "workflow_mappings", {}) or {}),
            "dynamic_workflow_discovery": bool(getattr(server, "dynamic_workflow_discovery", False)),
            "minimum_workflow_metadata_score": float(getattr(server, "minimum_workflow_metadata_score", 0.0)),
            "minimum_workflow_confidence": float(getattr(server, "minimum_workflow_confidence", 0.0)),
        }
    return statuses


def _galaxy_authenticated_probe(server: object, name: str) -> dict[str, object]:
    try:
        return GalaxyClient(server, server_name=name).authenticated_probe(timeout=10.0)
    except Exception as exc:
        return {
            "server_name": name,
            "service_reachable": False,
            "authenticated": False,
            "status_code": None,
            "blocker": "probe_error",
            "detail": f"Galaxy probe error: {exc}",
        }


def write_execution_artifacts(
    output_dir: str | Path,
    *,
    execution_decision: dict[str, object],
    capability_status: dict[str, object],
    galaxy_jobs: list[dict[str, object]] | None = None,
) -> dict[str, str]:
    analysis_dir = Path(output_dir) / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    environment_dir = Path(output_dir) / "environment"
    environment_dir.mkdir(parents=True, exist_ok=True)

    decisions_path = analysis_dir / "workflow_decisions.json"
    summary_path = analysis_dir / "execution_summary.json"
    galaxy_jobs_path = analysis_dir / "galaxy_jobs.json"
    capability_path = environment_dir / "capability_status.json"
    latest_workflow_resolution = {}
    if galaxy_jobs:
        latest_workflow_resolution = dict((galaxy_jobs[-1] or {}).get("workflow_resolution", {}) or {})

    decisions_path.write_text(json.dumps(execution_decision, indent=2), encoding="utf-8")
    summary_path.write_text(
        json.dumps(
            {
                "execution_mode": execution_decision.get("execution_mode"),
                "pipeline_run_status": derive_pipeline_run_status(execution_decision, galaxy_jobs or []),
                "result_mode": execution_decision.get("result_mode"),
                "route": execution_decision.get("route"),
                "galaxy_server": execution_decision.get("galaxy_server"),
                "routing_reason": execution_decision.get("routing_reason"),
                "input_type": execution_decision.get("input_type"),
                "analysis_subtype": execution_decision.get("analysis_subtype"),
                "scientific_goal": execution_decision.get("scientific_goal"),
                "scientific_quality": execution_decision.get("scientific_quality"),
                "branch": execution_decision.get("branch"),
                "executable": execution_decision.get("executable"),
                "needs_pipeline": execution_decision.get("needs_pipeline"),
                "required_prerequisites": execution_decision.get("required_prerequisites", []),
                "execution_contract_status": execution_decision.get("execution_contract_status"),
                "violated_execution_contracts": execution_decision.get("violated_execution_contracts", []),
                "pipeline_mode": execution_decision.get("pipeline_mode"),
                "research_mode": execution_decision.get("research_mode"),
                "user_controlled": execution_decision.get("user_controlled"),
                "intent_profile": execution_decision.get("intent_profile"),
                "blocking_issues": execution_decision.get("blocking_issues", []),
                "workflow_selection_mode": latest_workflow_resolution.get("selection_mode"),
                "workflow_selection_confidence": latest_workflow_resolution.get("workflow_selection_confidence"),
                "workflow_selection_reason": latest_workflow_resolution.get("workflow_selection_reason"),
                "workflow_fallback_reason": latest_workflow_resolution.get("fallback_reason"),
                "query_override": execution_decision.get("query_override"),
                "data_acquisition": execution_decision.get("data_acquisition"),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    galaxy_jobs_path.write_text(json.dumps(galaxy_jobs or [], indent=2), encoding="utf-8")
    capability_path.write_text(json.dumps(capability_status, indent=2), encoding="utf-8")
    return {
        "workflow_decisions": str(decisions_path),
        "execution_summary": str(summary_path),
        "galaxy_jobs": str(galaxy_jobs_path),
        "capability_status": str(capability_path),
    }


def _pipeline_blockers(settings: Settings) -> list[str]:
    blockers: list[str] = []
    blast_root = Path(settings.blast.database_root)
    remote_ready = remote_blast_available(settings.blast)
    if settings.blast.enabled and not remote_ready and not _blast_db_present(blast_root, settings.blast.nt_database):
        blockers.append(f"missing BLAST database: {settings.blast.nt_database}")
    if settings.blast.enabled and not remote_ready and not _blast_db_present(blast_root, settings.blast.nr_database):
        blockers.append(f"missing BLAST database: {settings.blast.nr_database}")
    if settings.domains.enabled and not Path(settings.domains.pfam_database).exists():
        blockers.append("missing Pfam-A.hmm")
    return blockers


def _sequence_pipeline_route(local_blockers: list[str], galaxy_ready: bool) -> str:
    if not local_blockers:
        return "local_pipeline"
    return "galaxy_pipeline" if galaxy_ready else "local_pipeline"


def _blast_db_present(root: Path, db_name: str) -> bool:
    suffixes = [".nhr", ".nin", ".nsq", ".phr", ".pin", ".psq", ".nal", ".pal"]
    base = root / db_name
    return any(base.with_suffix(suffix).exists() for suffix in suffixes)


def _blast_metadata_payload(metadata: dict[str, object] | None, present: bool, db_name: str, blast_root: Path) -> dict[str, object]:
    payload = dict(metadata or {})
    payload.setdefault("database", db_name)
    payload.setdefault("query_ready", present)
    payload.setdefault("scientific_quality", "unknown")
    payload.setdefault("sequence_count", None)
    payload.setdefault("total_bases_or_residues", payload.get("residue_count"))
    payload.setdefault("looks_like_smoke_test", False)
    payload.setdefault("is_tiny", False)
    payload["publication_ready"] = _blast_publication_ready(payload)
    payload["install_command"] = f"bioagent datasets blast --database {db_name} --install --force"
    payload["configured_path"] = str(blast_root / db_name)
    return payload


def _blast_publication_ready(metadata: dict[str, object]) -> bool:
    return bool(
        metadata.get("query_ready")
        and str(metadata.get("scientific_quality", "")).lower() == "full"
        and not metadata.get("looks_like_smoke_test")
        and not metadata.get("is_tiny")
    )


def _workflow_availability_payload(workflow_mappings: dict[str, dict[str, object]]) -> dict[str, dict[str, object]]:
    availability: dict[str, dict[str, object]] = {}
    for analysis_type, raw_mapping in sorted((workflow_mappings or {}).items()):
        mapping = dict(raw_mapping or {})
        workflow_id = str(mapping.get("workflow_id") or "").strip()
        preferred_names = [str(item) for item in list(mapping.get("preferred_workflow_names", []) or []) if str(item).strip()]
        if workflow_id and not _looks_like_placeholder_workflow_id(workflow_id, str(analysis_type)):
            selection_mode = "configured_workflow_id"
        elif preferred_names:
            selection_mode = "dynamic_preferred_name"
        else:
            selection_mode = "unconfigured"
        availability[str(analysis_type)] = {
            "configured": selection_mode != "unconfigured",
            "workflow_id": workflow_id,
            "selection_mode": selection_mode,
            "description": str(mapping.get("description") or ""),
            "input_roles": dict(mapping.get("input_roles", {}) or {}),
            "output_roles": dict(mapping.get("output_roles", {}) or {}),
        }
    return availability


def _looks_like_placeholder_workflow_id(workflow_id: str, analysis_type: str) -> bool:
    normalized = workflow_id.strip().lower()
    if not normalized:
        return True
    if normalized == analysis_type.strip().lower():
        return True
    return any(token in normalized for token in ("todo", "example", "placeholder", "your-workflow-id", "workflow_id"))


def _classify_project(normalized: str, lowered: str, parsed) -> dict[str, str]:
    input_type = "generic_text"
    analysis_subtype = "generic_text"
    dataset_accession = _dataset_accession_candidate(normalized)
    if dataset_accession:
        if dataset_accession.upper().startswith(("GSE", "GSM", "E-MTAB", "E-GEOD")):
            input_type = "count_matrix"
            analysis_subtype = "bulk_rnaseq_count_matrix"
        else:
            input_type = "reads_or_alignments"
            analysis_subtype = "reads_or_alignments"
    elif parsed is not None and parsed.sequence is not None:
        input_type = "sequence"
        analysis_subtype = "sequence"
    elif parsed is not None and parsed.kind.value == "accession":
        input_type = "sequence"
        analysis_subtype = "sequence"
    elif _embedded_sequence_candidate(normalized):
        input_type = "sequence"
        analysis_subtype = "sequence"
    elif any(token in lowered for token in ("fastq", "bam", "vcf")):
        input_type = "reads_or_alignments"
        analysis_subtype = "reads_or_alignments"
    elif any(token in lowered for token in ("count matrix", "counts matrix", "10x", "scrna", "scRNA".lower(), "spatial transcriptomics")) or _looks_like_rnaseq_execution_request(lowered):
        input_type = "count_matrix"
        analysis_subtype = "bulk_rnaseq_count_matrix"
    elif any(token in lowered for token in ("assembly", "contig", "scaffold", "genome annotation")):
        input_type = "assembly"
        analysis_subtype = "biodiversity_assembly_annotation"
    elif any(token in lowered for token in ("image", "microscopy", "segmentation", "phenotyping")):
        input_type = "image"
        analysis_subtype = "imaging_segmentation"
    elif any(token in lowered for token in ("taxonomy table", "metagenome", "microbiome", "isolate")):
        input_type = "taxonomy_or_metagenomics"
        analysis_subtype = "microbiology_taxonomy_table"

    scientific_goal = "general_genomics"
    if any(token in lowered for token in ("single-cell", "single cell", "scrna", "scRNA".lower(), "spatial omics", "spatial transcriptomics", "cell clustering", "marker gene")):
        scientific_goal = "singlecell"
        if input_type == "count_matrix":
            analysis_subtype = "singlecell_count_matrix"
    elif any(token in lowered for token in ("microbiome", "metagenomics", "microbial genomics", "taxonomy", "taxonomic", "isolate", "pathogen")):
        scientific_goal = "microbiology"
    elif any(token in lowered for token in ("genome assembly", "genome annotation", "non-model", "biodiversity", "wild species", "braker", "maker", "funannotate")):
        scientific_goal = "biodiversity_genomics"
    elif any(token in lowered for token in ("microscopy", "image analysis", "image segmentation", "segmentation", "bioimage", "phenotyping")):
        scientific_goal = "imaging"
    elif input_type == "count_matrix":
        scientific_goal = "general_genomics"
        analysis_subtype = "bulk_rnaseq_count_matrix"
    if "galaxy tool" in lowered or "galaxy workflow" in lowered or (input_type == "generic_text" and "workflow" in lowered):
        analysis_subtype = "generic_galaxy_workflow"
    return {"input_type": input_type, "scientific_goal": scientific_goal, "analysis_subtype": analysis_subtype}


def _requires_sequence_payload(normalized: str, lowered: str, parsed, classification: dict[str, str]) -> bool:
    if parsed is not None and (parsed.sequence is not None or parsed.kind.value in {"accession", "gene_symbol"}):
        return False
    if classification["input_type"] != "generic_text":
        return False
    if any(phrase in lowered for phrase in SEQUENCE_REQUIRED_PHRASES):
        return True
    return "sequence" in lowered and any(phrase in lowered for phrase in SEQUENCE_CLASSIFICATION_PHRASES)


def _context_sequence_candidate(runtime_options: dict[str, object]) -> str | None:
    context = str(runtime_options.get("context") or runtime_options.get("organism_or_context") or "")
    match = ACCESSION_PATTERN.search(context)
    if match and not _is_dataset_accession(match.group(0)):
        return match.group(0)
    return None


def _context_pipeline_target_candidate(runtime_options: dict[str, object]) -> str | None:
    context = str(runtime_options.get("context") or runtime_options.get("organism_or_context") or "")
    return _pipeline_gene_target_candidate(context, include_organism=True)


def _topic_pipeline_target_candidate(value: str) -> str | None:
    return _pipeline_target_candidate(value, include_organism=True)


def _pipeline_target_candidate(value: str, *, include_organism: bool) -> str | None:
    normalized = " ".join(str(value or "").split())
    if not normalized:
        return None
    if _dataset_accession_candidate(normalized):
        return None
    accession = ACCESSION_PATTERN.search(normalized)
    if accession and not _is_dataset_accession(accession.group(0)):
        return accession.group(0)
    gene_symbol = _gene_symbol_candidate(normalized)
    if not gene_symbol:
        return None
    organism = _organism_hint(normalized) if include_organism else None
    return f"{gene_symbol} [{organism}]" if organism else gene_symbol


def _pipeline_gene_target_candidate(value: str, *, include_organism: bool) -> str | None:
    normalized = " ".join(str(value or "").split())
    if not normalized:
        return None
    if _dataset_accession_candidate(normalized):
        return None
    gene_symbol = _gene_symbol_candidate(normalized)
    if not gene_symbol:
        return None
    organism = _organism_hint(normalized) if include_organism else None
    return f"{gene_symbol} [{organism}]" if organism else gene_symbol


def _gene_symbol_candidate(value: str) -> str | None:
    for match in GENE_SYMBOL_PATTERN.finditer(value):
        raw_token = match.group(0).strip()
        if raw_token.endswith("-"):
            continue
        if raw_token != raw_token.upper():
            continue
        token = raw_token.upper()
        if token in GENE_TARGET_EXCLUSIONS:
            continue
        if token.startswith("RNA"):
            continue
        if token.startswith("SARS-"):
            continue
        if any(char.isdigit() for char in token) or 3 <= len(token) <= 6:
            return token
    return None


def _organism_hint(value: str) -> str | None:
    lowered = value.lower()
    hits: list[str] = []
    bracketed = _bracketed_organism_hint(value)
    if bracketed:
        return bracketed
    organism_aliases = {
        "homo sapiens": ("homo sapiens", "human"),
        "mus musculus": ("mus musculus", "mouse", "murine"),
        "danio rerio": ("danio rerio", "zebrafish", "zebra fish"),
        "arabidopsis thaliana": ("arabidopsis thaliana",),
        "oryza sativa": ("oryza sativa", "rice"),
        "candida auris": ("candida auris",),
        "zea mays": ("zea mays", "maize"),
        "triticum aestivum": ("triticum aestivum", "bread wheat"),
        "bacillus subtilis": ("bacillus subtilis",),
        "mycobacterium tuberculosis": ("mycobacterium tuberculosis",),
        "klebsiella pneumoniae": ("klebsiella pneumoniae",),
        "plasmodium falciparum": ("plasmodium falciparum",),
    }
    canonical_names = {
        "homo sapiens": "Homo sapiens",
        "mus musculus": "Mus musculus",
        "danio rerio": "Danio rerio",
        "arabidopsis thaliana": "Arabidopsis thaliana",
        "oryza sativa": "Oryza sativa",
        "candida auris": "Candida auris",
        "zea mays": "Zea mays",
        "triticum aestivum": "Triticum aestivum",
        "bacillus subtilis": "Bacillus subtilis",
        "mycobacterium tuberculosis": "Mycobacterium tuberculosis",
        "klebsiella pneumoniae": "Klebsiella pneumoniae",
        "plasmodium falciparum": "Plasmodium falciparum",
    }
    for canonical, aliases in organism_aliases.items():
        if any(alias in lowered for alias in aliases):
            hits.append(canonical_names[canonical])
    if "Homo sapiens" in hits:
        return "Homo sapiens"
    if len(set(hits)) == 1:
        return hits[0]
    return None


def _dataset_accession_candidate(value: str) -> str | None:
    match = DATASET_ACCESSION_PATTERN.search(str(value or ""))
    return match.group(0).upper() if match else None


def _is_dataset_accession(value: str) -> bool:
    return DATASET_ACCESSION_PATTERN.fullmatch(str(value or "").strip()) is not None


def _bracketed_organism_hint(value: str) -> str | None:
    match = re.search(r"(?:\[([A-Za-z][A-Za-z ._-]+?)\]|\(([A-Za-z][A-Za-z ._-]+?)\))", str(value or ""))
    if not match:
        return None
    raw = " ".join((match.group(1) or match.group(2) or "").replace("_", " ").split())
    if not raw or len(raw.split()) < 2:
        return None
    canonical = {
        "homo sapiens": "Homo sapiens",
        "mus musculus": "Mus musculus",
        "danio rerio": "Danio rerio",
        "arabidopsis thaliana": "Arabidopsis thaliana",
        "oryza sativa": "Oryza sativa",
        "candida auris": "Candida auris",
        "zea mays": "Zea mays",
        "triticum aestivum": "Triticum aestivum",
        "bacillus subtilis": "Bacillus subtilis",
        "mycobacterium tuberculosis": "Mycobacterium tuberculosis",
        "klebsiella pneumoniae": "Klebsiella pneumoniae",
        "plasmodium falciparum": "Plasmodium falciparum",
    }
    lowered = raw.lower()
    return canonical.get(lowered) or " ".join(part.capitalize() for part in raw.split())


def _embedded_sequence_candidate(value: str) -> str | None:
    for token in re.findall(r"\b[A-Za-z*]{20,}\b", value):
        if not token.isupper():
            continue
        if looks_like_sequence(token):
            parsed = parse_input(token)
            if parsed.sequence:
                return parsed.sequence
    return None


def _looks_like_rnaseq_execution_request(lowered: str) -> bool:
    has_rnaseq = any(token in lowered for token in ("rna-seq", "rnaseq", "rna seq", "transcriptome", "transcriptomic"))
    has_analysis = any(
        token in lowered
        for token in (
            "differential expression",
            "pathway enrichment",
            "treated",
            "untreated",
            "sample",
            "samples",
            "count data",
        )
    )
    return has_rnaseq and has_analysis


def _selected_galaxy_server(settings: Settings, scientific_goal: str, runtime_options: dict[str, object] | None) -> str:
    planner_selected = scientific_goal if scientific_goal != "general" else "base"
    server_name, _ = resolve_galaxy_server(settings, planner_selected=planner_selected, runtime_options=runtime_options)
    return server_name


def _galaxy_server_ready(settings: Settings, server_name: str) -> bool:
    if server_name in settings.galaxy_servers:
        server = settings.galaxy_servers[server_name]
        return bool(server.enabled and server.api_key.strip())
    return bool(settings.galaxy.enabled and settings.galaxy.api_key.strip())


def _decision(
    *,
    execution_mode: str,
    needs_pipeline: bool,
    route: str,
    branch: str,
    executable: bool,
    reason: str,
    routing_reason: str,
    selected_server: str,
    classification: dict[str, str],
    blocking_issues: list[str],
    required_prerequisites: list[str],
    pipeline_mode: str,
    research_mode: str,
    intent_profile: dict[str, object],
    result_mode: str,
    query_override: str | None = None,
    data_acquisition: dict[str, object] | None = None,
) -> dict[str, object]:
    payload = {
        "execution_mode": execution_mode,
        "needs_pipeline": needs_pipeline,
        "route": route,
        "branch": branch,
        "executable": executable,
        "reason": reason,
        "routing_reason": routing_reason,
        "galaxy_server": selected_server,
        "input_type": classification["input_type"],
        "analysis_subtype": classification["analysis_subtype"],
        "scientific_goal": classification["scientific_goal"],
        "blocking_issues": blocking_issues,
        "required_prerequisites": required_prerequisites,
        "pipeline_mode": pipeline_mode,
        "research_mode": research_mode,
        "intent_profile": intent_profile,
        "result_mode": result_mode,
        "user_controlled": True,
    }
    if query_override:
        payload["query_override"] = query_override
    if data_acquisition is not None:
        payload["data_acquisition"] = data_acquisition
    return payload


def _initial_result_mode(execution_mode: str, routing_reason: str) -> str:
    if execution_mode == "data_acquisition_pending":
        return "data_acquisition_pending"
    if execution_mode == "blocked" and routing_reason in {"missing_sequence_or_accession", "missing_pipeline_target"}:
        return "blocked_missing_input"
    if execution_mode == "blocked":
        return "blocked"
    return "completed"


def _looks_research_only(lowered: str) -> bool:
    return _looks_pure_research_request(lowered)


def _looks_research_evidence_request(lowered: str) -> bool:
    return any(term in lowered for term in ("review", "survey", "literature", "evidence synthesis", "meta-analysis"))


def _looks_pipeline_or_workflow_request(lowered: str) -> bool:
    return any(
        term in lowered
        for term in (
            "workflow",
            "pipeline",
            "bioinformatics workflow",
            "computational workflow",
            "run ",
            "execute",
            "execution",
            "conduct analysis",
            "analyze this",
            "analyze these",
            "analyze the provided",
        )
    )


def _looks_pure_research_request(lowered: str) -> bool:
    return _looks_research_evidence_request(lowered) and not _looks_pipeline_or_workflow_request(lowered)


def _looks_evidence_pack_request(lowered: str) -> bool:
    return any(term in lowered for term in ("evidence pack", "evidence bundle", "source pack"))


def _looks_paper_request(lowered: str) -> bool:
    return any(term in lowered for term in ("paper", "manuscript", "write up", "write-up", "report"))


def _intent_answered_by_user(runtime_options: dict[str, object]) -> bool:
    return any(key in runtime_options for key in ("work_mode", "pipeline_mode", "primary_output", "context", "organism_or_context"))


def _needs_intent_followup(
    normalized: str,
    lowered: str,
    *,
    classification: dict[str, str],
    work_mode: str,
    pipeline_mode: str,
    primary_output: str,
    organism_or_context: str,
) -> bool:
    if classification["input_type"] in {"sequence", "count_matrix", "reads_or_alignments", "assembly", "image", "taxonomy_or_metagenomics"}:
        return False
    ambiguous_run_request = "godsgate" in lowered and ("run" in lowered or "use" in lowered)
    mixed_research_and_pipeline = work_mode == "research_and_pipeline" and pipeline_mode == "auto" and classification["input_type"] == "generic_text"
    missing_output = primary_output == "undecided"
    context_free_broad_request = classification["scientific_goal"] == "general_genomics" and not organism_or_context and len(normalized.split()) < 6
    return bool(ambiguous_run_request or mixed_research_and_pipeline or missing_output or context_free_broad_request)


def _clarification_questions(classification: dict[str, str], primary_output: str, organism_or_context: str) -> list[str]:
    questions = [
        "What kind of work do you want: research, pipeline execution, or both?",
        "Should pipeline execution be forced, automatic, or skipped?",
    ]
    if classification["input_type"] == "generic_text" or primary_output == "undecided" or not organism_or_context:
        questions.append("What is the main subject, organism/context, or output you care about most?")
    return questions


def _nonsequence_prerequisites(scientific_goal: str, settings: Settings, selected_server: str) -> list[str]:
    server_ready = _galaxy_server_ready(settings, selected_server)
    if server_ready:
        return [f"No supported executable tool mapping is configured yet for the '{scientific_goal}' non-sequence branch on Galaxy server '{selected_server}'."]
    return [
        f"Galaxy server '{selected_server}' is not ready for the '{scientific_goal}' branch.",
        "No supported executable tool mapping is configured yet for this non-sequence branch.",
    ]


def _dynamic_galaxy_prerequisites(analysis_subtype: str, runtime_options: dict[str, object], settings: Settings, selected_server: str) -> list[str]:
    prerequisites: list[str] = []
    subtype_requirements = {
        "bulk_rnaseq_count_matrix": ("count_matrix_path", "sample_sheet_path"),
        "singlecell_count_matrix": ("count_matrix_path", "sample_sheet_path"),
        "microbiology_taxonomy_table": ("taxonomy_table_path",),
        "biodiversity_assembly_annotation": ("assembly_fasta_path",),
        "imaging_segmentation": ("image_input_path",),
    }
    for option_name in subtype_requirements.get(analysis_subtype, ()):
        path_value = str(runtime_options.get(option_name, "")).strip()
        if not path_value:
            if analysis_subtype == "generic_galaxy_workflow":
                continue
            prerequisites.append(f"Missing required runtime option: {option_name}")
        elif not Path(path_value).is_file():
            prerequisites.append(f"Input file does not exist for {option_name}: {path_value}")
    if analysis_subtype == "generic_galaxy_workflow":
        inputs = runtime_options.get("galaxy_inputs") or []
        if not inputs:
            prerequisites.append("Generic dynamic Galaxy execution requires at least one --galaxy-input role=path value.")
    if not can_load_dynamic_galaxy_contract(runtime_options=runtime_options, analysis_subtype=analysis_subtype):
        prerequisites.append(f"The runtime inputs are incomplete for dynamic Galaxy subtype '{analysis_subtype}'.")
    if not _galaxy_server_ready(settings, selected_server):
        prerequisites.append(f"Galaxy server '{selected_server}' is not ready for dynamic Galaxy execution.")
    return prerequisites


def _dynamic_analysis_subtype(classification: dict[str, str], runtime_options: dict[str, object], settings: Settings | None = None) -> str | None:
    analysis_subtype = str(classification.get("analysis_subtype", "")).strip()
    if analysis_subtype == "bulk_rnaseq_count_matrix":
        return analysis_subtype
    if analysis_subtype in EXECUTABLE_NONSEQUENCE_BRANCHES and can_load_dynamic_galaxy_contract(runtime_options=runtime_options, analysis_subtype=analysis_subtype):
        return analysis_subtype
    if settings is not None and analysis_subtype in EXECUTABLE_NONSEQUENCE_BRANCHES and _auto_data_enabled(settings, runtime_options):
        return analysis_subtype
    if runtime_options.get("galaxy_inputs"):
        return "generic_galaxy_workflow"
    return None


def _auto_data_enabled(settings: Settings, runtime_options: dict[str, object]) -> bool:
    if not getattr(settings, "dataset_acquisition", None):
        return False
    if not bool(settings.dataset_acquisition.enabled):
        return False
    if bool(runtime_options.get("no_auto_data")):
        return False
    return True


def _missing_dynamic_input_options(analysis_subtype: str, runtime_options: dict[str, object]) -> list[str]:
    subtype_requirements = {
        "bulk_rnaseq_count_matrix": ("count_matrix_path", "sample_sheet_path"),
        "singlecell_count_matrix": ("count_matrix_path", "sample_sheet_path"),
        "microbiology_taxonomy_table": ("taxonomy_table_path",),
        "biodiversity_assembly_annotation": ("assembly_fasta_path",),
        "imaging_segmentation": ("image_input_path",),
    }
    missing = [option for option in subtype_requirements.get(analysis_subtype, ()) if not str(runtime_options.get(option, "")).strip()]
    if analysis_subtype == "generic_galaxy_workflow" and not runtime_options.get("galaxy_inputs"):
        missing.append("galaxy_inputs")
    return missing


def _decision_reason(branch: str, routing_reason: str, intent_profile: dict[str, object]) -> str:
    if branch == "literature_only":
        if intent_profile.get("work_mode") == "research_only":
            return "The run was limited to research/evidence gathering by user intent."
        if routing_reason == "forced_godsgate_for_general_request":
            return "Godsgate will process the request as a research-first run without automatic sequence analysis."
        return "No executable computational branch was selected for this request."
    if branch == "blocked":
        if routing_reason == "missing_sequence_or_accession":
            return "This request implies sequence-level analysis, but no raw sequence, FASTA, accession, or single-gene target was provided."
        return "Sequence-like input requires real analysis, but local prerequisites are missing."
    if branch == "blocked_missing_pipeline_target":
        return "Forced pipeline execution was requested, but no concrete sequence, accession, gene target, or supported non-sequence input files were provided."
    if branch in {"sequence_pipeline_local", "sequence_pipeline_galaxy"}:
        return "Sequence-like input requires computational analysis."
    if branch == "nonsequence_pipeline_bulk_rnaseq":
        return "Bulk RNA-seq count-matrix analysis requires a Galaxy-backed non-sequence execution branch with validated metadata."
    if branch in {
        "nonsequence_pipeline_singlecell_dynamic",
        "nonsequence_pipeline_microbiology_dynamic",
        "nonsequence_pipeline_biodiversity_dynamic",
        "nonsequence_pipeline_imaging_dynamic",
        "nonsequence_pipeline_dynamic_galaxy",
    }:
        return "A dynamic Galaxy workflow branch was selected and will only auto-run when discovery, input mapping, and output normalization guardrails pass."
    if branch.startswith("nonsequence_pipeline_"):
        return "A non-sequence pipeline branch was selected, but V1 only records the planned branch and prerequisites unless a supported executable tool mapping exists."
    return "Execution branch selected."
