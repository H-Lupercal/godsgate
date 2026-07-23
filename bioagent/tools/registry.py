from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable

if TYPE_CHECKING:
    from bioagent.controller import AutonomousBioPipeline


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[..., Any]
    version: str = "1.0"
    input_schema: dict[str, Any] | None = None
    output_schema: dict[str, Any] | None = None
    examples: list[dict[str, Any]] | None = None
    errors: list[dict[str, Any]] | None = None


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    def call(self, name: str, **kwargs) -> Any:
        return self._tools[name].handler(**kwargs)

    def manifest(self) -> list[dict[str, Any]]:
        return [
            {
                "name": spec.name,
                "description": spec.description,
                "parameters": spec.parameters,
                "version": spec.version,
                "input_schema": spec.input_schema,
                "output_schema": spec.output_schema,
                "examples": spec.examples or [],
                "errors": spec.errors or [],
            }
            for spec in self._tools.values()
        ]


_DEFAULT_PIPELINE: "AutonomousBioPipeline | None" = None


def configure_default_pipeline(pipeline: "AutonomousBioPipeline") -> None:
    global _DEFAULT_PIPELINE
    _DEFAULT_PIPELINE = pipeline


def get_default_pipeline() -> "AutonomousBioPipeline":
    global _DEFAULT_PIPELINE
    if _DEFAULT_PIPELINE is None:
        from bioagent.controller import AutonomousBioPipeline

        _DEFAULT_PIPELINE = AutonomousBioPipeline.from_config(None)
    return _DEFAULT_PIPELINE


def build_tool_registry(pipeline: "AutonomousBioPipeline") -> ToolRegistry:
    registry = ToolRegistry()
    model_evidence_schema = {
        "type": "object",
        "required": ["model", "claim_tier", "prediction", "provenance"],
        "properties": {
            "model": {"type": "string"},
            "model_version": {"type": "string"},
            "tool": {"type": "string"},
            "input_ref": {"type": "object"},
            "prediction": {"type": "object"},
            "confidence_name": {"type": "string"},
            "confidence_value": {"type": ["number", "null"]},
            "calibration_class": {"type": "string"},
            "claim_tier": {"type": "string"},
            "provenance": {"type": "object"},
            "warnings": {"type": "array", "items": {"type": "string"}},
            "blockers": {"type": "array", "items": {"type": "string"}},
            "function_hypothesis": {"type": "object"},
        },
    }
    registry.register(
        ToolSpec(
            name="get_hosted_setup_status",
            description=(
                "Get secret-free hosted-provider onboarding status, acquisition links, "
                "environment variable names, and the secure credential-file path."
            ),
            parameters={},
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            output_schema={"type": "object"},
            handler=lambda: __import__(
                "bioagent.onboarding", fromlist=["refresh_hosted_provider_setup"]
            ).refresh_hosted_provider_setup(pipeline.settings),
        )
    )
    registry.register(
        ToolSpec(
            name="repair_hosted_setup",
            description=(
                "Diagnose a hosted-provider connection or run a bounded automatic repair. "
                "Manual API keys must be entered in Godsgate's local Provider Setup dialog."
            ),
            parameters={"provider": "str", "action": "diagnose|repair"},
            input_schema={
                "type": "object",
                "required": ["provider", "action"],
                "properties": {
                    "provider": {
                        "type": "string",
                        "enum": [
                            "galaxy",
                            "biohub",
                            "nvidia",
                            "modal",
                            "ncbi",
                            "openalex",
                            "hermes",
                        ],
                    },
                    "action": {"type": "string", "enum": ["diagnose", "repair"]},
                },
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
            handler=lambda provider, action: __import__(
                "bioagent.provider_setup", fromlist=["repair_hosted_setup"]
            ).repair_hosted_setup(provider, action),
        )
    )
    registry.register(
        ToolSpec(
            name="search_literature",
            description="Build an online-first literature search seed list for a research topic.",
            parameters={"topic": "str"},
            input_schema={
                "type": "object",
                "required": ["topic"],
                "properties": {"topic": {"type": "string"}},
                "additionalProperties": False,
            },
            output_schema={"type": "array", "items": {"type": "object"}},
            handler=lambda topic: pipeline.search_literature(topic),
        )
    )
    registry.register(
        ToolSpec(
            name="search_databases",
            description="Build database search seed records for a research topic.",
            parameters={"topic": "str"},
            input_schema={
                "type": "object",
                "required": ["topic"],
                "properties": {"topic": {"type": "string"}},
                "additionalProperties": False,
            },
            output_schema={"type": "array", "items": {"type": "object"}},
            handler=lambda topic: pipeline.search_databases(topic),
        )
    )
    registry.register(
        ToolSpec(
            name="discover_public_datasets",
            description="Discover public datasets that may be stageable as Galaxy pipeline inputs.",
            parameters={"topic": "str", "analysis_subtype": "str|None"},
            input_schema={
                "type": "object",
                "required": ["topic"],
                "properties": {
                    "topic": {"type": "string"},
                    "analysis_subtype": {"type": ["string", "null"]},
                },
                "additionalProperties": False,
            },
            output_schema={"type": "array", "items": {"type": "object"}},
            handler=lambda topic, analysis_subtype=None: pipeline.discover_public_datasets(topic, analysis_subtype=analysis_subtype),
        )
    )
    registry.register(
        ToolSpec(
            name="stage_public_dataset",
            description="Download or copy a selected public dataset candidate into a validated Galaxy input contract.",
            parameters={"candidate_id": "str", "analysis_subtype": "str", "output_dir": "str"},
            input_schema={
                "type": "object",
                "required": ["candidate_id", "analysis_subtype", "output_dir"],
                "properties": {
                    "candidate_id": {"type": "string"},
                    "analysis_subtype": {"type": "string"},
                    "output_dir": {"type": "string"},
                },
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
            handler=lambda candidate_id, analysis_subtype, output_dir: pipeline.stage_public_dataset(candidate_id, analysis_subtype, output_dir),
        )
    )
    registry.register(
        ToolSpec(
            name="resolve_pipeline_inputs",
            description="Discover and stage missing public data inputs for a Galaxy analysis subtype.",
            parameters={"topic": "str", "analysis_subtype": "str", "runtime_options": "dict|None", "output_dir": "str"},
            input_schema={
                "type": "object",
                "required": ["topic", "analysis_subtype", "output_dir"],
                "properties": {
                    "topic": {"type": "string"},
                    "analysis_subtype": {"type": "string"},
                    "runtime_options": {"type": ["object", "null"]},
                    "output_dir": {"type": "string"},
                },
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
            handler=lambda topic, analysis_subtype, output_dir, runtime_options=None: pipeline.resolve_pipeline_inputs(
                topic,
                analysis_subtype,
                runtime_options=runtime_options,
                output_dir=output_dir,
            ),
        )
    )
    registry.register(
        ToolSpec(
            name="list_galaxy_workflows",
            description="List trusted and legacy Galaxy workflow registry entries for a server or analysis subtype.",
            parameters={"analysis_subtype": "str|None", "galaxy_server": "str|None"},
            input_schema={
                "type": "object",
                "properties": {
                    "analysis_subtype": {"type": ["string", "null"]},
                    "galaxy_server": {"type": ["string", "null"]},
                },
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
            handler=lambda analysis_subtype=None, galaxy_server=None: pipeline.list_galaxy_workflows(
                analysis_subtype=analysis_subtype,
                galaxy_server=galaxy_server,
            ),
        )
    )
    registry.register(
        ToolSpec(
            name="discover_galaxy_workflows",
            description="Discover account-visible and published/importable Galaxy workflows for an analysis subtype.",
            parameters={"analysis_subtype": "str", "topic": "str|None", "galaxy_server": "str|None"},
            input_schema={
                "type": "object",
                "required": ["analysis_subtype"],
                "properties": {
                    "analysis_subtype": {"type": "string"},
                    "topic": {"type": ["string", "null"]},
                    "galaxy_server": {"type": ["string", "null"]},
                },
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
            handler=lambda analysis_subtype, topic=None, galaxy_server=None: pipeline.discover_galaxy_workflows(
                analysis_subtype,
                topic=topic,
                galaxy_server=galaxy_server,
            ),
        )
    )
    registry.register(
        ToolSpec(
            name="discover_galaxy_capabilities",
            description="Discover normalized Galaxy workflow and tool candidates for a supported analysis subtype.",
            parameters={"analysis_subtype": "str", "topic": "str|None", "galaxy_server": "str|None"},
            input_schema={
                "type": "object",
                "required": ["analysis_subtype"],
                "properties": {
                    "analysis_subtype": {"type": "string"},
                    "topic": {"type": ["string", "null"]},
                    "galaxy_server": {"type": ["string", "null"]},
                },
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
            handler=lambda analysis_subtype, topic=None, galaxy_server=None: pipeline.discover_galaxy_capabilities(
                analysis_subtype,
                topic=topic,
                galaxy_server=galaxy_server,
            ),
        )
    )
    registry.register(
        ToolSpec(
            name="plan_galaxy_execution",
            description="Plan a safe Galaxy workflow or supported single-tool execution route.",
            parameters={"topic": "str", "analysis_subtype": "str", "runtime_options": "dict|None", "galaxy_server": "str|None"},
            input_schema={
                "type": "object",
                "required": ["topic", "analysis_subtype"],
                "properties": {
                    "topic": {"type": "string"},
                    "analysis_subtype": {"type": "string"},
                    "runtime_options": {"type": ["object", "null"]},
                    "galaxy_server": {"type": ["string", "null"]},
                },
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
            handler=lambda topic, analysis_subtype, runtime_options=None, galaxy_server=None: pipeline.plan_galaxy_execution(
                topic,
                analysis_subtype,
                runtime_options=runtime_options,
                galaxy_server=galaxy_server,
            ),
        )
    )
    registry.register(
        ToolSpec(
            name="validate_galaxy_capability_plan",
            description="Validate whether a Galaxy capability plan is auto-runnable, review-required, or blocked.",
            parameters={"plan": "dict"},
            input_schema={
                "type": "object",
                "required": ["plan"],
                "properties": {"plan": {"type": "object"}},
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
            handler=lambda plan: pipeline.validate_galaxy_capability_plan(plan),
        )
    )
    registry.register(
        ToolSpec(
            name="validate_galaxy_workflow_registry",
            description="Validate trusted Galaxy workflow registry entries against the configured Galaxy server.",
            parameters={"analysis_subtype": "str|None", "galaxy_server": "str|None"},
            input_schema={
                "type": "object",
                "properties": {
                    "analysis_subtype": {"type": ["string", "null"]},
                    "galaxy_server": {"type": ["string", "null"]},
                },
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
            handler=lambda analysis_subtype=None, galaxy_server=None: pipeline.validate_galaxy_workflow_registry(
                analysis_subtype=analysis_subtype,
                galaxy_server=galaxy_server,
            ),
        )
    )
    registry.register(
        ToolSpec(
            name="list_galaxy_tools",
            description="List trusted Galaxy tool registry entries for a server or analysis subtype.",
            parameters={"analysis_subtype": "str|None", "galaxy_server": "str|None"},
            input_schema={
                "type": "object",
                "properties": {
                    "analysis_subtype": {"type": ["string", "null"]},
                    "galaxy_server": {"type": ["string", "null"]},
                },
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
            handler=lambda analysis_subtype=None, galaxy_server=None: pipeline.list_galaxy_tools(
                analysis_subtype=analysis_subtype,
                galaxy_server=galaxy_server,
            ),
        )
    )
    registry.register(
        ToolSpec(
            name="validate_galaxy_tool_registry",
            description="Validate trusted Galaxy tool registry entries against the configured Galaxy server.",
            parameters={"analysis_subtype": "str|None", "galaxy_server": "str|None"},
            input_schema={
                "type": "object",
                "properties": {
                    "analysis_subtype": {"type": ["string", "null"]},
                    "galaxy_server": {"type": ["string", "null"]},
                },
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
            handler=lambda analysis_subtype=None, galaxy_server=None: pipeline.validate_galaxy_tool_registry(
                analysis_subtype=analysis_subtype,
                galaxy_server=galaxy_server,
            ),
        )
    )
    registry.register(
        ToolSpec(
            name="read_source",
            description="Read and summarize a captured research URL.",
            parameters={"url": "str"},
            input_schema={
                "type": "object",
                "required": ["url"],
                "properties": {"url": {"type": "string"}},
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
            handler=lambda url: pipeline.read_source(url),
        )
    )
    registry.register(
        ToolSpec(
            name="fetch_ncbi_data",
            description="Resolve a gene symbol, accession, or sequence into a normalized sequence record.",
            parameters={"query": "str"},
            input_schema={
                "type": "object",
                "required": ["query"],
                "properties": {"query": {"type": "string"}},
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "required": ["identifier", "sequence", "sequence_type", "source", "annotations", "metadata"],
                "properties": {
                    "identifier": {"type": "string"},
                    "sequence": {"type": "string"},
                    "sequence_type": {"type": "string"},
                    "organism": {"type": ["string", "null"]},
                    "source": {"type": "string"},
                    "annotations": {"type": "object"},
                    "metadata": {"type": "object"},
                },
            },
            examples=[
                {"input": {"query": "TP53"}, "output": {"identifier": "P04637", "sequence_type": "PROTEIN"}},
            ],
            handler=lambda query: pipeline.fetch_sequence(query),
        )
    )
    registry.register(
        ToolSpec(
            name="run_blast",
            description="Run a local BLAST-style search against configured databases.",
            parameters={"sequence": "str", "sequence_type": "str|None", "program": "str|None"},
            input_schema={
                "type": "object",
                "required": ["sequence"],
                "properties": {
                    "sequence": {"type": "string"},
                    "sequence_type": {"type": ["string", "null"]},
                    "program": {"type": ["string", "null"]},
                },
                "additionalProperties": False,
            },
            output_schema={
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["accession", "description", "organism", "identity", "coverage", "evalue", "bitscore", "source_program"],
                    "properties": {
                        "accession": {"type": "string"},
                        "description": {"type": "string"},
                        "organism": {"type": "string"},
                        "identity": {"type": "number"},
                        "coverage": {"type": "number"},
                        "evalue": {"type": "number"},
                        "bitscore": {"type": "number"},
                        "source_program": {"type": "string"},
                        "taxonomy_id": {"type": ["string", "null"]},
                        "classification": {"type": ["string", "null"]},
                        "annotations": {"type": "object"},
                    },
                },
            },
            errors=[
                {"type": "BlastUnavailableError", "when": "BLAST binaries are missing or disabled."},
            ],
            handler=lambda sequence, sequence_type=None, program=None: pipeline.run_blast(sequence, sequence_type, program),
        )
    )
    registry.register(
        ToolSpec(
            name="run_alignment",
            description="Run MAFFT or Clustal Omega on provided sequences.",
            parameters={"sequences": "list[tuple[str, str]]", "program": "str|None"},
            input_schema={
                "type": "object",
                "required": ["sequences"],
                "properties": {
                    "sequences": {
                        "type": "array",
                        "items": {"type": "array", "prefixItems": [{"type": "string"}, {"type": "string"}], "minItems": 2, "maxItems": 2},
                        "minItems": 2,
                    },
                    "program": {"type": ["string", "null"]},
                },
                "additionalProperties": False,
            },
            output_schema={"type": "string", "description": "Alignment output in FASTA format."},
            errors=[
                {"type": "AlignmentUnavailableError", "when": "Alignment tools are missing or alignment is disabled."},
            ],
            handler=lambda sequences, program=None: pipeline.run_alignment(sequences, program),
        )
    )
    registry.register(
        ToolSpec(
            name="run_phylogeny",
            description="Infer a maximum-likelihood phylogenetic tree from an alignment using IQ-TREE.",
            parameters={"alignment": "str", "model": "str|None"},
            input_schema={
                "type": "object",
                "required": ["alignment"],
                "properties": {
                    "alignment": {"type": "string", "description": "Aligned sequences in FASTA format."},
                    "model": {"type": ["string", "null"], "description": "IQ-TREE -m model; null uses configured default."},
                },
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "required": ["program", "newick", "n_taxa"],
                "properties": {
                    "program": {"type": "string"},
                    "newick": {"type": "string"},
                    "best_model": {"type": "string"},
                    "n_taxa": {"type": "integer"},
                    "ufboot_replicates": {"type": "integer"},
                    "support_values_present": {"type": "boolean"},
                },
            },
            errors=[
                {"type": "IqtreeUnavailableError", "when": "IQ-TREE is not installed or is disabled."},
                {"type": "IqtreePrerequisiteError", "when": "Fewer than the minimum required taxa, or no tree produced."},
            ],
            handler=lambda alignment, model=None: pipeline.run_phylogeny(alignment, model),
        )
    )
    registry.register(
        ToolSpec(
            name="build_profile_hmm",
            description="Build a custom profile HMM from an alignment and optionally search sequences against it using HMMER.",
            parameters={"alignment": "str", "sequences": "str|None", "profile_name": "str|None"},
            input_schema={
                "type": "object",
                "required": ["alignment"],
                "properties": {
                    "alignment": {"type": "string", "description": "Aligned sequences in FASTA format."},
                    "sequences": {"type": ["string", "null"], "description": "Optional FASTA targets for hmmsearch."},
                    "profile_name": {"type": ["string", "null"]},
                },
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "required": ["profile_name", "searched", "hits"],
                "properties": {
                    "profile_name": {"type": "string"},
                    "n_sequences_in_alignment": {"type": "integer"},
                    "hmm_path": {"type": ["string", "null"]},
                    "searched": {"type": "boolean"},
                    "hits": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "target_name": {"type": "string"},
                                "accession": {"type": ["string", "null"]},
                                "evalue": {"type": "number"},
                                "score": {"type": "number"},
                                "description": {"type": "string"},
                            },
                        },
                    },
                },
            },
            errors=[
                {"type": "ProfileHmmUnavailableError", "when": "hmmbuild/hmmsearch are not installed or are disabled."},
            ],
            handler=lambda alignment, sequences=None, profile_name="custom": pipeline.build_profile_hmm(
                alignment,
                sequences,
                profile_name=profile_name or "custom",
            ),
        )
    )
    registry.register(
        ToolSpec(
            name="reconcile_gene_tree",
            description="Reconcile a gene family against a provided species tree with GeneRax.",
            parameters={
                "alignment": "str",
                "species_tree": "str",
                "gene_to_species": "dict[str, str]",
                "starting_gene_tree": "str|None",
                "family_name": "str|None",
            },
            input_schema={
                "type": "object",
                "required": ["alignment", "species_tree", "gene_to_species"],
                "properties": {
                    "alignment": {"type": "string"},
                    "species_tree": {"type": "string", "description": "Species tree in Newick format."},
                    "gene_to_species": {"type": "object", "additionalProperties": {"type": "string"}},
                    "starting_gene_tree": {"type": ["string", "null"]},
                    "family_name": {"type": ["string", "null"]},
                },
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "required": ["program", "reconciled_gene_tree_newick"],
                "properties": {
                    "program": {"type": "string"},
                    "rec_model": {"type": "string"},
                    "family_name": {"type": "string"},
                    "reconciled_gene_tree_newick": {"type": "string"},
                    "species_tree_newick": {"type": "string"},
                    "duplications": {"type": ["integer", "null"]},
                    "transfers": {"type": ["integer", "null"]},
                    "losses": {"type": ["integer", "null"]},
                },
            },
            errors=[
                {"type": "GeneraxUnavailableError", "when": "GeneRax is not installed or is disabled."},
                {"type": "GeneraxPrerequisiteError", "when": "Missing species tree, mapping, or reconciled output."},
            ],
            handler=lambda alignment, species_tree, gene_to_species, starting_gene_tree=None, family_name="family_1": pipeline.reconcile_gene_tree(
                alignment,
                species_tree,
                gene_to_species,
                starting_gene_tree=starting_gene_tree,
                family_name=family_name or "family_1",
            ),
        )
    )
    registry.register(
        ToolSpec(
            name="fetch_alphafold_structure",
            description="Fetch a precomputed AlphaFold DB structure (mmCIF/PDB) for a UniProt accession. No GPU.",
            parameters={"accession": "str"},
            input_schema={
                "type": "object",
                "required": ["accession"],
                "properties": {"accession": {"type": "string", "description": "UniProt accession, e.g. P00520."}},
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "required": ["uniprot_accession", "structure_format", "structure_text"],
                "properties": {
                    "uniprot_accession": {"type": "string"},
                    "entry_id": {"type": "string"},
                    "model_version": {"type": "string"},
                    "structure_format": {"type": "string"},
                    "structure_text": {"type": "string"},
                    "mean_plddt": {"type": ["number", "null"]},
                    "source_url": {"type": "string"},
                    "model_created_date": {"type": "string"},
                },
            },
            errors=[
                {"type": "AlphafoldUnavailableError", "when": "AlphaFold DB lookup is disabled."},
                {"type": "AlphafoldNotFoundError", "when": "No AlphaFold model or structure exists for the accession."},
            ],
            handler=lambda accession: pipeline.fetch_alphafold_structure(accession),
        )
    )
    registry.register(
        ToolSpec(
            name="predict_variant_effect",
            description="Predict human missense variant pathogenicity from AlphaMissense precomputed predictions (local, no GPU). Output is a labeled prediction, non-clinical.",
            parameters={"uniprot_accession": "str", "protein_variant": "str"},
            input_schema={
                "type": "object",
                "required": ["uniprot_accession", "protein_variant"],
                "properties": {
                    "uniprot_accession": {"type": "string", "description": "UniProt accession, e.g. P04637."},
                    "protein_variant": {"type": "string", "description": "AlphaMissense short variant, e.g. R175H."},
                },
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "required": ["model", "claim_tier", "prediction", "provenance"],
                "properties": {
                    "model": {"type": "string"},
                    "model_version": {"type": "string"},
                    "tool": {"type": "string"},
                    "input_ref": {"type": "object"},
                    "prediction": {"type": "object"},
                    "confidence_name": {"type": "string"},
                    "confidence_value": {"type": ["number", "null"]},
                    "calibration_class": {"type": "string"},
                    "claim_tier": {"type": "string"},
                    "provenance": {"type": "object"},
                    "warnings": {"type": "array", "items": {"type": "string"}},
                    "blockers": {"type": "array", "items": {"type": "string"}},
                },
            },
            errors=[
                {"type": "AlphaMissenseUnavailableError", "when": "AlphaMissense is disabled or the local predictions TSV is not configured/present."},
                {"type": "AlphaMissenseNotFoundError", "when": "No AlphaMissense prediction exists for the accession or variant."},
                {"type": "ValueError", "when": "protein_variant is not in short form such as V2L."},
            ],
            handler=lambda uniprot_accession, protein_variant: pipeline.predict_variant_effect(uniprot_accession, protein_variant),
        )
    )
    registry.register(
        ToolSpec(
            name="predict_membrane_topology",
            description="Predict protein membrane topology with DeepTMHMM/BioLib. Output is prediction-tier model evidence.",
            parameters={"sequence": "str", "sequence_id": "str|None"},
            input_schema={"type": "object", "required": ["sequence"], "properties": {"sequence": {"type": "string"}, "sequence_id": {"type": ["string", "null"]}}, "additionalProperties": False},
            output_schema=model_evidence_schema,
            errors=[{"type": "LocalModelUnavailableError", "when": "BioLib/DTU runner license, SDK, or config is missing."}],
            handler=lambda sequence, sequence_id="query": pipeline.predict_membrane_topology(sequence, sequence_id or "query"),
        )
    )
    registry.register(
        ToolSpec(
            name="predict_signal_peptide",
            description="Predict protein signal peptide/secretion class with SignalP 6.0/BioLib. Output is prediction-tier model evidence.",
            parameters={"sequence": "str", "sequence_id": "str|None"},
            input_schema={"type": "object", "required": ["sequence"], "properties": {"sequence": {"type": "string"}, "sequence_id": {"type": ["string", "null"]}}, "additionalProperties": False},
            output_schema=model_evidence_schema,
            errors=[{"type": "LocalModelUnavailableError", "when": "BioLib/DTU runner license, SDK, or config is missing."}],
            handler=lambda sequence, sequence_id="query": pipeline.predict_signal_peptide(sequence, sequence_id or "query"),
        )
    )
    registry.register(
        ToolSpec(
            name="predict_subcellular_localization",
            description="Predict protein subcellular localization with a hosted DeepLoc 2.1 endpoint. Output is prediction-tier model evidence.",
            parameters={"sequence": "str", "sequence_id": "str|None"},
            input_schema={"type": "object", "required": ["sequence"], "properties": {"sequence": {"type": "string"}, "sequence_id": {"type": ["string", "null"]}}, "additionalProperties": False},
            output_schema=model_evidence_schema,
            errors=[{"type": "ModelServiceRequestError", "when": "The managed DeepLoc endpoint is missing or unavailable."}],
            handler=lambda sequence, sequence_id="query": pipeline.predict_subcellular_localization(sequence, sequence_id or "query"),
        )
    )
    registry.register(
        ToolSpec(
            name="predict_enzyme_function",
            description="Predict EC/GO function with a configured CLEAN/DeepFRI-style backend. Output is prediction-tier model evidence.",
            parameters={"sequence": "str", "sequence_id": "str|None"},
            input_schema={"type": "object", "required": ["sequence"], "properties": {"sequence": {"type": "string"}, "sequence_id": {"type": ["string", "null"]}}, "additionalProperties": False},
            output_schema=model_evidence_schema,
            errors=[{"type": "LocalModelUnavailableError", "when": "Backend license, repo, or weights are missing."}],
            handler=lambda sequence, sequence_id="query": pipeline.predict_enzyme_function(sequence, sequence_id or "query"),
        )
    )
    registry.register(
        ToolSpec(
            name="predict_complex_affinity",
            description="Predict complex structure and model-native affinity fields with hosted BioNeMo Boltz-2. Not therapeutic evidence.",
            parameters={"components": "list[dict]", "predict_affinity": "bool|None", "query_id": "str|None"},
            input_schema={"type": "object", "required": ["components"], "properties": {"components": {"type": "array", "items": {"type": "object"}}, "predict_affinity": {"type": ["boolean", "null"]}, "query_id": {"type": ["string", "null"]}}, "additionalProperties": False},
            output_schema=model_evidence_schema,
            errors=[{"type": "ModelServiceAuthError", "when": "NVIDIA/NGC API key is missing or rejected."}],
            handler=lambda components, predict_affinity=True, query_id="complex": pipeline.predict_complex_affinity(components, bool(predict_affinity), query_id or "complex"),
        )
    )
    registry.register(
        ToolSpec(
            name="predict_structure_nim",
            description="Predict protein structure with hosted BioNeMo OpenFold3. Output is prediction-tier model evidence.",
            parameters={"sequence": "str", "query_id": "str|None"},
            input_schema={"type": "object", "required": ["sequence"], "properties": {"sequence": {"type": "string"}, "query_id": {"type": ["string", "null"]}}, "additionalProperties": False},
            output_schema=model_evidence_schema,
            errors=[{"type": "ModelServiceAuthError", "when": "NVIDIA/NGC API key is missing or rejected."}],
            handler=lambda sequence, query_id="query": pipeline.predict_structure_nim(sequence, query_id or "query"),
        )
    )
    registry.register(
        ToolSpec(
            name="score_genomic_variant",
            description="Score a sequence with hosted BioNeMo Evo 2. Output is hypothesis-tier unless separately calibrated.",
            parameters={"sequence": "str", "query_id": "str|None"},
            input_schema={"type": "object", "required": ["sequence"], "properties": {"sequence": {"type": "string"}, "query_id": {"type": ["string", "null"]}}, "additionalProperties": False},
            output_schema=model_evidence_schema,
            errors=[{"type": "ModelServiceAuthError", "when": "NVIDIA/NGC API key is missing or rejected."}],
            handler=lambda sequence, query_id="variant": pipeline.score_genomic_variant(sequence, query_id or "variant"),
        )
    )
    registry.register(
        ToolSpec(
            name="predict_protein_structure",
            description="Predict a protein structure with the configured structure backend, normally only after AlphaFold DB misses.",
            parameters={"sequence": "str", "query_id": "str|None"},
            input_schema={"type": "object", "required": ["sequence"], "properties": {"sequence": {"type": "string"}, "query_id": {"type": ["string", "null"]}}, "additionalProperties": False},
            output_schema=model_evidence_schema,
            errors=[{"type": "LocalModelUnavailableError", "when": "Selected backend credentials, weights, license, or GPU are missing."}],
            handler=lambda sequence, query_id="query": pipeline.predict_protein_structure(sequence, query_id or "query"),
        )
    )
    registry.register(
        ToolSpec(
            name="embed_protein_sequence",
            description="Generate an ESM/Biohub protein embedding artifact. Embeddings are hypothesis-tier representations, not biological claims.",
            parameters={"sequence": "str", "sequence_id": "str|None"},
            input_schema={"type": "object", "required": ["sequence"], "properties": {"sequence": {"type": "string"}, "sequence_id": {"type": ["string", "null"]}}, "additionalProperties": False},
            output_schema=model_evidence_schema,
            errors=[{"type": "ModelServiceAuthError", "when": "Biohub token is missing or rejected."}],
            handler=lambda sequence, sequence_id="query": pipeline.embed_protein_sequence(sequence, sequence_id or "query"),
        )
    )
    registry.register(
        ToolSpec(
            name="fetch_metagenomic_structure",
            description="Fetch a best-effort ESM Atlas predicted metagenomic structure. Prefer AlphaFold DB when available.",
            parameters={"identifier": "str"},
            input_schema={"type": "object", "required": ["identifier"], "properties": {"identifier": {"type": "string"}}, "additionalProperties": False},
            output_schema=model_evidence_schema,
            errors=[
                {"type": "ModelServiceDisabledError", "when": "ESM Atlas lookup is disabled."},
                {"type": "ModelServiceNotFoundError", "when": "ESM Atlas returns HTTP 404 for the identifier."},
                {"type": "ModelServiceRequestError", "when": "ESM Atlas is unavailable, rate limited, or returns invalid PDB output."},
            ],
            handler=lambda identifier: pipeline.fetch_metagenomic_structure(identifier),
        )
    )
    registry.register(
        ToolSpec(
            name="predict_complex_local",
            description="Predict complex structure and optional affinity with local Boltz-2/Chai. Requires weights/license/GPU gates.",
            parameters={"components": "list[dict]", "predict_affinity": "bool|None", "query_id": "str|None"},
            input_schema={"type": "object", "required": ["components"], "properties": {"components": {"type": "array", "items": {"type": "object"}}, "predict_affinity": {"type": ["boolean", "null"]}, "query_id": {"type": ["string", "null"]}}, "additionalProperties": False},
            output_schema=model_evidence_schema,
            errors=[{"type": "LocalModelUnavailableError", "when": "Weights, license, backend, or GPU are missing."}],
            handler=lambda components, predict_affinity=True, query_id="complex": pipeline.predict_complex_local(components, bool(predict_affinity), query_id or "complex"),
        )
    )
    registry.register(
        ToolSpec(
            name="design_protein_backbone",
            description="HYPOTHESIS-ONLY, not validated: design a protein backbone candidate with design mode.",
            parameters={"target_spec": "dict", "query_id": "str|None"},
            input_schema={"type": "object", "required": ["target_spec"], "properties": {"target_spec": {"type": "object"}, "query_id": {"type": ["string", "null"]}}, "additionalProperties": False},
            output_schema=model_evidence_schema,
            errors=[{"type": "LocalModelUnavailableError", "when": "Design mode is disabled, biosecurity ack is missing, or weights/GPU are absent."}],
            handler=lambda target_spec, query_id="design": pipeline.design_protein_backbone(target_spec, query_id or "design"),
        )
    )
    registry.register(
        ToolSpec(
            name="design_protein_sequence",
            description="HYPOTHESIS-ONLY, not validated: design sequence candidates for a provided backbone.",
            parameters={"backbone_pdb": "str", "query_id": "str|None"},
            input_schema={"type": "object", "required": ["backbone_pdb"], "properties": {"backbone_pdb": {"type": "string"}, "query_id": {"type": ["string", "null"]}}, "additionalProperties": False},
            output_schema=model_evidence_schema,
            errors=[{"type": "LocalModelUnavailableError", "when": "Design mode is disabled, biosecurity ack is missing, or weights/GPU are absent."}],
            handler=lambda backbone_pdb, query_id="design": pipeline.design_protein_sequence(backbone_pdb, query_id or "design"),
        )
    )
    registry.register(
        ToolSpec(
            name="dock_ligand",
            description="HYPOTHESIS-ONLY, not validated: generate docking-pose hypotheses with design mode.",
            parameters={"receptor_pdb": "str", "ligand": "str", "query_id": "str|None"},
            input_schema={"type": "object", "required": ["receptor_pdb", "ligand"], "properties": {"receptor_pdb": {"type": "string"}, "ligand": {"type": "string"}, "query_id": {"type": ["string", "null"]}}, "additionalProperties": False},
            output_schema=model_evidence_schema,
            errors=[{"type": "LocalModelUnavailableError", "when": "Design mode is disabled, biosecurity ack is missing, or weights/GPU are absent."}],
            handler=lambda receptor_pdb, ligand, query_id="dock": pipeline.dock_ligand(receptor_pdb, ligand, query_id or "dock"),
        )
    )
    registry.register(
        ToolSpec(
            name="predict_complex_alphafold3",
            description="Predict a complex with local AlphaFold 3 under request-only non-commercial terms. Prefer Boltz-2/Chai/OpenFold3 when possible.",
            parameters={"components": "list[dict]", "query_id": "str|None"},
            input_schema={"type": "object", "required": ["components"], "properties": {"components": {"type": "array", "items": {"type": "object"}}, "query_id": {"type": ["string", "null"]}}, "additionalProperties": False},
            output_schema=model_evidence_schema,
            errors=[{"type": "LocalModelUnavailableError", "when": "AF3 terms, non-commercial ack, weights, databases, or GPU are missing."}],
            handler=lambda components, query_id="complex": pipeline.predict_complex_alphafold3(components, query_id or "complex"),
        )
    )
    registry.register(
        ToolSpec(
            name="run_structure_search",
            description="Search for structural homologs with Foldseek, from a provided structure or a UniProt accession (auto-fetched from AlphaFold DB). Finds remote homologs sequence search misses.",
            parameters={"structure": "str|None", "accession": "str|None", "structure_format": "str|None", "query_id": "str|None"},
            input_schema={
                "type": "object",
                "properties": {
                    "structure": {"type": ["string", "null"], "description": "Query structure text (mmCIF or PDB). If null, accession is required."},
                    "accession": {"type": ["string", "null"], "description": "UniProt accession to fetch the query structure from AlphaFold DB when structure is null."},
                    "structure_format": {"type": ["string", "null"], "description": "cif | pdb; describes the provided structure. Defaults to cif."},
                    "query_id": {"type": ["string", "null"]},
                },
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "required": ["query_id", "source_program", "backend", "hits"],
                "properties": {
                    "query_id": {"type": "string"},
                    "source_program": {"type": "string"},
                    "backend": {"type": "string"},
                    "database": {"type": "string"},
                    "hits": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "target": {"type": "string"},
                                "target_description": {"type": "string"},
                                "tm_score": {"type": ["number", "null"]},
                                "evalue": {"type": ["number", "null"]},
                                "probability": {"type": ["number", "null"]},
                                "seq_identity": {"type": ["number", "null"]},
                                "query_coverage": {"type": ["number", "null"]},
                                "target_coverage": {"type": ["number", "null"]},
                                "source": {"type": "string"},
                            },
                        },
                    },
                },
            },
            errors=[
                {"type": "FoldseekUnavailableError", "when": "Foldseek is disabled, or no local binary+database and remote is disabled."},
                {"type": "FoldseekPrerequisiteError", "when": "Local search selected but the query structure or local database is missing."},
                {"type": "FoldseekRemoteError", "when": "The remote Foldseek search failed to submit, complete, or parse."},
                {"type": "AlphafoldNotFoundError", "when": "accession was given but AlphaFold DB has no structure for it."},
                {"type": "ValueError", "when": "Neither structure nor accession was provided."},
            ],
            handler=lambda structure=None, accession=None, structure_format="cif", query_id="query": pipeline.run_structure_search(
                structure=structure,
                accession=accession,
                structure_format=structure_format or "cif",
                query_id=query_id or "query",
            ),
        )
    )
    registry.register(
        ToolSpec(
            name="annotate_domains",
            description="Annotate protein domains with hosted Galaxy InterProScan/Pfam; optional keyword heuristics remain evidence-labeled.",
            parameters={"sequence": "str", "descriptions": "list[str]|None"},
            input_schema={
                "type": "object",
                "required": ["sequence"],
                "properties": {
                    "sequence": {"type": "string"},
                    "descriptions": {"type": ["array", "null"], "items": {"type": "string"}},
                },
                "additionalProperties": False,
            },
            output_schema={
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["name", "description", "evidence"],
                    "properties": {
                        "name": {"type": "string"},
                        "accession": {"type": ["string", "null"]},
                        "description": {"type": "string"},
                        "start": {"type": ["integer", "null"]},
                        "end": {"type": ["integer", "null"]},
                        "evidence": {"type": "string"},
                    },
                },
            },
            handler=lambda sequence, descriptions=None: pipeline.annotate_domains(sequence, descriptions),
        )
    )
    registry.register(
        ToolSpec(
            name="summarize_function",
            description="Infer a biological function summary from homolog and domain evidence.",
            parameters={"top_hits": "list", "domains": "list", "sequence_type": "str"},
            input_schema={
                "type": "object",
                "required": ["top_hits", "domains", "sequence_type"],
                "properties": {
                    "top_hits": {"type": "array"},
                    "domains": {"type": "array"},
                    "sequence_type": {"type": "string"},
                },
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "required": ["summary", "confidence", "rationale", "supporting_terms", "recommended_next_steps", "source"],
                "properties": {
                    "summary": {"type": "string"},
                    "confidence": {"type": "number"},
                    "rationale": {"type": "array", "items": {"type": "string"}},
                    "supporting_terms": {"type": "array", "items": {"type": "string"}},
                    "recommended_next_steps": {"type": "array", "items": {"type": "string"}},
                    "source": {"type": "string"},
                },
            },
            handler=lambda top_hits, domains, sequence_type="UNKNOWN": pipeline.summarize_function(top_hits, domains, sequence_type),
        )
    )
    registry.register(
        ToolSpec(
            name="route_analysis_workflow",
            description="Classify a research topic into literature-only, local pipeline, Galaxy pipeline, or blocked execution.",
            parameters={"topic": "str", "galaxy_server": "str|None"},
            input_schema={
                "type": "object",
                "required": ["topic"],
                "properties": {"topic": {"type": "string"}, "galaxy_server": {"type": ["string", "null"]}},
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
            handler=lambda topic, galaxy_server=None: pipeline.route_analysis_workflow(
                topic,
                runtime_options={"galaxy_server": galaxy_server} if galaxy_server else None,
            ),
        )
    )
    registry.register(
        ToolSpec(
            name="submit_galaxy_job",
            description="Submit a Galaxy job using the configured Galaxy server profile and API key.",
            parameters={"job_type": "str", "inputs": "dict", "output_dir": "str", "history_name": "str|None", "galaxy_server": "str|None"},
            input_schema={
                "type": "object",
                "required": ["job_type", "inputs", "output_dir"],
                "properties": {
                    "job_type": {"type": "string"},
                    "inputs": {"type": "object"},
                    "output_dir": {"type": "string"},
                    "history_name": {"type": ["string", "null"]},
                    "galaxy_server": {"type": ["string", "null"]},
                },
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
            handler=lambda job_type, inputs, output_dir, history_name=None, galaxy_server=None: pipeline.submit_galaxy_job(
                job_type,
                inputs,
                output_dir,
                history_name,
                galaxy_server=galaxy_server,
            ),
        )
    )
    registry.register(
        ToolSpec(
            name="poll_galaxy_job",
            description="Poll the status of a submitted Galaxy job.",
            parameters={"history_id": "str", "job_id": "str", "tool_id": "str|None", "output_path": "str|None", "galaxy_server": "str|None"},
            input_schema={
                "type": "object",
                "required": ["history_id", "job_id"],
                "properties": {
                    "history_id": {"type": "string"},
                    "job_id": {"type": "string"},
                    "tool_id": {"type": ["string", "null"]},
                    "output_path": {"type": ["string", "null"]},
                    "galaxy_server": {"type": ["string", "null"]},
                },
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
            handler=lambda history_id, job_id, tool_id=None, output_path=None, galaxy_server=None: pipeline.poll_galaxy_job(
                history_id,
                job_id,
                tool_id or "",
                output_path,
                galaxy_server=galaxy_server,
            ),
        )
    )
    registry.register(
        ToolSpec(
            name="download_galaxy_artifact",
            description="Download a Galaxy dataset artifact for a completed job.",
            parameters={"history_id": "str", "job_id": "str", "dataset_id": "str", "destination": "str|None", "galaxy_server": "str|None"},
            input_schema={
                "type": "object",
                "required": ["history_id", "job_id", "dataset_id"],
                "properties": {
                    "history_id": {"type": "string"},
                    "job_id": {"type": "string"},
                    "dataset_id": {"type": "string"},
                    "destination": {"type": ["string", "null"]},
                    "galaxy_server": {"type": ["string", "null"]},
                },
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
            handler=lambda history_id, job_id, dataset_id, destination=None, galaxy_server=None: pipeline.download_galaxy_artifact(
                history_id,
                job_id,
                dataset_id,
                destination,
                galaxy_server=galaxy_server,
            ),
        )
    )
    registry.register(
        ToolSpec(
            name="inspect_galaxy_histories",
            description="List histories visible to the configured Galaxy API key.",
            parameters={"galaxy_server": "str|None"},
            input_schema={"type": "object", "properties": {"galaxy_server": {"type": ["string", "null"]}}, "additionalProperties": False},
            output_schema={"type": "array", "items": {"type": "object"}},
            handler=lambda galaxy_server=None: pipeline.inspect_galaxy_histories(galaxy_server=galaxy_server),
        )
    )
    return registry


def fetch_ncbi_data(query: str):
    return get_default_pipeline().fetch_sequence(query)


def run_blast(sequence: str, sequence_type: str | None = None, program: str | None = None):
    return get_default_pipeline().run_blast(sequence, sequence_type, program)


def run_alignment(sequences: list[tuple[str, str]], program: str | None = None):
    return get_default_pipeline().run_alignment(sequences, program)


def predict_variant_effect(uniprot_accession: str, protein_variant: str):
    return get_default_pipeline().predict_variant_effect(uniprot_accession, protein_variant)


def predict_membrane_topology(sequence: str, sequence_id: str | None = None):
    return get_default_pipeline().predict_membrane_topology(sequence, sequence_id or "query")


def predict_signal_peptide(sequence: str, sequence_id: str | None = None):
    return get_default_pipeline().predict_signal_peptide(sequence, sequence_id or "query")


def predict_subcellular_localization(sequence: str, sequence_id: str | None = None):
    return get_default_pipeline().predict_subcellular_localization(sequence, sequence_id or "query")


def predict_enzyme_function(sequence: str, sequence_id: str | None = None):
    return get_default_pipeline().predict_enzyme_function(sequence, sequence_id or "query")


def predict_complex_affinity(components: list[dict], predict_affinity: bool = True, query_id: str | None = None):
    return get_default_pipeline().predict_complex_affinity(components, predict_affinity, query_id or "complex")


def predict_structure_nim(sequence: str, query_id: str | None = None):
    return get_default_pipeline().predict_structure_nim(sequence, query_id or "query")


def score_genomic_variant(sequence: str, query_id: str | None = None):
    return get_default_pipeline().score_genomic_variant(sequence, query_id or "variant")


def predict_protein_structure(sequence: str, query_id: str | None = None):
    return get_default_pipeline().predict_protein_structure(sequence, query_id or "query")


def embed_protein_sequence(sequence: str, sequence_id: str | None = None):
    return get_default_pipeline().embed_protein_sequence(sequence, sequence_id or "query")


def fetch_metagenomic_structure(identifier: str):
    return get_default_pipeline().fetch_metagenomic_structure(identifier)


def predict_complex_local(components: list[dict], predict_affinity: bool = True, query_id: str | None = None):
    return get_default_pipeline().predict_complex_local(components, predict_affinity, query_id or "complex")


def design_protein_backbone(target_spec: dict, query_id: str | None = None):
    return get_default_pipeline().design_protein_backbone(target_spec, query_id or "design")


def design_protein_sequence(backbone_pdb: str, query_id: str | None = None):
    return get_default_pipeline().design_protein_sequence(backbone_pdb, query_id or "design")


def dock_ligand(receptor_pdb: str, ligand: str, query_id: str | None = None):
    return get_default_pipeline().dock_ligand(receptor_pdb, ligand, query_id or "dock")


def predict_complex_alphafold3(components: list[dict], query_id: str | None = None):
    return get_default_pipeline().predict_complex_alphafold3(components, query_id or "complex")


def annotate_domains(sequence: str, descriptions: list[str] | None = None):
    return get_default_pipeline().annotate_domains(sequence, descriptions)


def summarize_function(top_hits: list, domains: list, sequence_type: str = "UNKNOWN"):
    return get_default_pipeline().summarize_function(top_hits, domains, sequence_type)


def search_literature(topic: str):
    return get_default_pipeline().search_literature(topic)


def search_databases(topic: str):
    return get_default_pipeline().search_databases(topic)


def read_source(url: str):
    return get_default_pipeline().read_source(url)


def route_analysis_workflow(topic: str):
    return get_default_pipeline().route_analysis_workflow(topic)


def submit_galaxy_job(job_type: str, inputs: dict[str, object], output_dir: str, history_name: str | None = None):
    return get_default_pipeline().submit_galaxy_job(job_type, inputs, output_dir, history_name)


def poll_galaxy_job(history_id: str, job_id: str, tool_id: str | None = None, output_path: str | None = None):
    return get_default_pipeline().poll_galaxy_job(history_id, job_id, tool_id or "", output_path)


def download_galaxy_artifact(history_id: str, job_id: str, dataset_id: str, destination: str | None = None):
    return get_default_pipeline().download_galaxy_artifact(history_id, job_id, dataset_id, destination)


def inspect_galaxy_histories():
    return get_default_pipeline().inspect_galaxy_histories()


def list_galaxy_workflows(analysis_subtype: str | None = None, galaxy_server: str | None = None):
    return get_default_pipeline().list_galaxy_workflows(analysis_subtype=analysis_subtype, galaxy_server=galaxy_server)


def discover_galaxy_workflows(analysis_subtype: str, topic: str | None = None, galaxy_server: str | None = None):
    return get_default_pipeline().discover_galaxy_workflows(analysis_subtype, topic=topic, galaxy_server=galaxy_server)


def validate_galaxy_workflow_registry(analysis_subtype: str | None = None, galaxy_server: str | None = None):
    return get_default_pipeline().validate_galaxy_workflow_registry(analysis_subtype=analysis_subtype, galaxy_server=galaxy_server)
