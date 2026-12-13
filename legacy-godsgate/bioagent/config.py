from __future__ import annotations

from dataclasses import dataclass, field, fields as dataclass_fields
import os
from pathlib import Path
import tomllib


@dataclass
class PipelineSettings:
    default_organism: str = "Homo_sapiens"
    default_agent: str = "hermes"
    workflow_root: str = "configs"
    parallel_workers: int = 4
    output_root: str = "outputs"


@dataclass
class ExecutionPolicySettings:
    model_execution: str = "remote_only"
    scientific_tool_execution: str = "remote_only"
    allow_public_lookup_without_auth: bool = True


@dataclass
class HostedEndpointSettings:
    enabled: bool = False
    base_url: str = ""
    auth_scheme: str = "bearer"
    credential_env: str = ""
    timeout_seconds: int = 900
    health_path: str = "/v1/health/ready"


@dataclass
class ModalGatewaySettings:
    enabled: bool = False
    base_url: str = ""
    proxy_token_id: str = field(default="", repr=False)
    proxy_token_secret: str = field(default="", repr=False)
    timeout_seconds: int = 7200
    health_path: str = "/v1/health/ready"


@dataclass
class RetrievalSettings:
    enabled: bool = True
    timeout_seconds: int = 20
    email: str | None = None
    ncbi_api_key: str = field(default="", repr=False)
    openalex_api_key: str = field(default="", repr=False)
    facet_expansion_enabled: bool = True
    facet_target_resolved: int = 2
    max_query_variants_per_facet: int = 4
    local_mirror_root: str = "data/retrieval"
    prefer_local_mirror: bool = True
    persist_remote_results: bool = True
    remote_fallback: bool = True
    cache_policy: str = "refresh_on_stale"  # strict_offline | refresh_on_stale | immutable_snapshot
    cache_ttl_seconds: int = 0  # 0 means never stale


@dataclass
class DatabaseSettings:
    enabled: bool = True
    prefer_remote: bool = False
    timeout_seconds: int = 20
    retry_attempts: int = 1
    seed_fallback: bool = False
    route_retrieval: bool = True
    enabled_connectors: list[str] = field(
        default_factory=lambda: [
            "ncbi_gene",
            "ncbi_genbank",
            "ncbi_refseq",
            "ncbi_protein",
            "ncbi_blast",
            "geo",
            "uniprot",
            "ensembl",
            "ensembl_genomes",
            "pfam",
            "cdd",
            "pdb",
            "rfam",
            "kegg",
            "reactome",
            "eggnog",
            "string",
            "prosite",
            "panther",
            "arrayexpress",
            "noncode",
            "mirbase",
            "smart",
            "cath",
            "brenda",
            "cazy",
            "merops",
            "biogrid",
            "orthodb",
            "ucsc",
            "ena",
            "ddbj",
            "scop",
            "superfamily",
            "tigrfams",
            "biocyc",
            "oma",
        ]
    )
    trust_overrides: dict[str, float] = field(default_factory=dict)
    supported_connectors: list[str] = field(
        default_factory=lambda: [
            "ncbi_gene",
            "ncbi_genbank",
            "ncbi_refseq",
            "ncbi_protein",
            "ncbi_blast",
            "uniprot",
            "ensembl",
            "rfam",
            "noncode",
            "mirbase",
            "kegg",
            "reactome",
            "pfam",
            "cdd",
            "pdb",
        ]
    )
    experimental_connectors: list[str] = field(
        default_factory=lambda: [
            "ensembl_genomes",
            "geo",
            "arrayexpress",
            "eggnog",
            "string",
            "panther",
            "smart",
            "cath",
            "brenda",
            "cazy",
            "merops",
            "biogrid",
            "orthodb",
            "ucsc",
            "ena",
            "ddbj",
            "scop",
            "superfamily",
            "tigrfams",
            "biocyc",
            "oma",
            "prosite",
        ]
    )
    disabled_connectors: list[str] = field(default_factory=list)


@dataclass
class DatasetAcquisitionSettings:
    enabled: bool = True
    cache_dir: str = "data/public_datasets"
    max_candidates: int = 10
    max_download_bytes: int = 2_000_000_000
    allow_direct_url_downloads: bool = True
    auto_submit_galaxy: bool = True
    minimum_candidate_confidence: float = 0.75
    local_bulk_rnaseq_fallback: bool = False


@dataclass
class GalaxyWorkflowRegistrySettings:
    workflow_registry_path: str = "configs/galaxy_workflows.toml"
    allow_trusted_imports: bool = True
    review_required_for_untrusted: bool = True
    minimum_registry_confidence: float = 0.80


@dataclass
class GalaxyToolRegistrySettings:
    tool_registry_path: str = "configs/galaxy_tools.toml"
    trusted_sources_path: str = "configs/galaxy_trusted_sources.toml"
    proposed_sources_path: str = "configs/galaxy_trusted_sources.proposed.toml"
    review_required_for_untrusted: bool = True
    require_validation_for_result_roles: bool = False
    result_bearing_output_roles: list[str] = field(
        default_factory=lambda: [
            "differential_expression",
            "enrichment",
            "clusters",
            "marker_genes",
            "taxonomic_profile",
            "abundance_summary",
            "annotation",
            "segmentation",
        ]
    )


@dataclass
class NoveltySettings:
    mode: str = "synthesis"  # synthesis | sequence | off


@dataclass
class BlastSettings:
    enabled: bool = True
    database_root: str = "data/blast"
    nr_database: str = "nr"
    nt_database: str = "nt"
    curated_protein_database: str = ""
    curated_nucleotide_database: str = ""
    blastn_bin: str = "blastn"
    blastp_bin: str = "blastp"
    blastx_bin: str = "blastx"
    tblastn_bin: str = "tblastn"
    max_target_seqs: int = 25
    evalue_threshold: float = 1e-5
    identity_threshold: float = 25.0
    coverage_threshold: float = 40.0
    parallel_variants: bool = True
    short_query_threshold: int = 30
    short_query_word_size: int = 4
    remote_fallback: bool = True
    remote_mode: str = "fallback"  # never | fallback | always
    remote_timeout_seconds: int = 900
    homology_remote_timeout_seconds: int = 900


@dataclass
class DiamondSettings:
    enabled: bool = True
    diamond_bin: str = "diamond"
    database_root: str = "data/diamond"
    protein_database: str = "swissprot"
    sensitivity: str = "very-sensitive"
    max_target_seqs: int = 25
    evalue_threshold: float = 1e-5
    timeout_seconds: int = 480
    prefer_for_protein: bool = True


@dataclass
class DomainSettings:
    enabled: bool = True
    hmmscan_bin: str = "hmmscan"
    pfam_database: str = "data/domains/Pfam-A.hmm"
    heuristic_fallback: bool = True


@dataclass
class AlignmentSettings:
    enabled: bool = True
    mafft_bin: str = "mafft"
    clustalo_bin: str = "clustalo"
    preferred_program: str = "mafft"


@dataclass
class IqtreeSettings:
    enabled: bool = True
    iqtree_bin: str = "iqtree3"
    model: str = "MFP"
    ufboot_replicates: int = 1000
    threads: str = "AUTO"
    min_sequences: int = 4
    timeout_seconds: int = 1800


@dataclass
class ProfileHmmSettings:
    enabled: bool = True
    hmmbuild_bin: str = "hmmbuild"
    hmmsearch_bin: str = "hmmsearch"
    evalue_threshold: float = 1e-5
    timeout_seconds: int = 600


@dataclass
class GeneraxSettings:
    enabled: bool = True
    generax_bin: str = "generax"
    rec_model: str = "UndatedDTL"
    subst_model: str = "LG+G"
    strategy: str = "SPR"
    timeout_seconds: int = 1800


@dataclass
class AlphafoldSettings:
    enabled: bool = True
    base_url: str = "https://alphafold.ebi.ac.uk"
    prediction_path: str = "/api/prediction/"
    structure_format: str = "cif"
    timeout_seconds: int = 30
    cache_dir: str = "data/cache/alphafold"


@dataclass
class AlphaMissenseSettings:
    enabled: bool = True
    predictions_path: str = ""
    index_path: str = ""
    dataset_version: str = ""
    source_url: str = "https://console.cloud.google.com/storage/browser/dm_alphamissense"
    license: str = "CC-BY-NC-SA-4.0"
    likely_benign_max: float = 0.34
    likely_pathogenic_min: float = 0.564
    timeout_seconds: int = 30


@dataclass
class ProteinFeatureSettings:
    enabled: bool = False
    backend: str = "unavailable"
    biolib_token: str = field(default="", repr=False)
    deeptmhmm_app: str = "DTU/DeepTMHMM"
    signalp_app: str = "DTU/SignalP-6"
    deeploc_app: str = "DTU/DeepLoc-2.1"
    use_context: str = "academic"
    license_accepted: bool = False
    timeout_seconds: int = 600


@dataclass
class FunctionPredictionSettings:
    enabled: bool = True
    backend: str = "clean"
    clean_repo_path: str = ""
    clean_weights_path: str = ""
    deepfri_repo_path: str = ""
    deepfri_model_dir: str = ""
    deepfri_model_config: str = ""
    deepfri_ontology: str = "ec"
    license_accepted: bool = False
    max_ec_predictions: int = 5
    confidence_threshold: float = 0.5
    needs_gpu: bool = False
    timeout_seconds: int = 600


@dataclass
class NimEndpointSettings:
    enabled: bool = True
    base_url: str = ""
    operation_path: str = ""
    auth_mode: str = "bearer"
    credential_env: str = "GODSGATE_NGC_API_KEY"
    model_version: str = ""
    deployment_kind: str = "managed"
    health_path: str = "/v1/health/ready"


def _boltz2_endpoint() -> NimEndpointSettings:
    return NimEndpointSettings(
        base_url="https://health.api.nvidia.com",
        operation_path="/v1/biology/mit/boltz2/predict",
        model_version="2.2.1",
        deployment_kind="hosted",
        health_path="",
    )


def _openfold3_endpoint() -> NimEndpointSettings:
    return NimEndpointSettings(
        base_url="https://health.api.nvidia.com",
        operation_path="/v1/biology/openfold/openfold3/predict",
        model_version="1.5.0",
        deployment_kind="hosted",
        health_path="",
    )


def _evo2_endpoint() -> NimEndpointSettings:
    return NimEndpointSettings(
        base_url="https://health.api.nvidia.com",
        operation_path="/v1/biology/arc/evo2/generate",
        model_version="40b",
        deployment_kind="hosted",
        health_path="",
    )


def _managed_nim_endpoint(path: str) -> NimEndpointSettings:
    return NimEndpointSettings(operation_path=path, deployment_kind="managed")


@dataclass
class BioNeMoSettings:
    enabled: bool = False
    api_key: str = field(default="", repr=False)
    boltz2: NimEndpointSettings = field(default_factory=_boltz2_endpoint)
    openfold3: NimEndpointSettings = field(default_factory=_openfold3_endpoint)
    evo2: NimEndpointSettings = field(default_factory=_evo2_endpoint)
    rfdiffusion: NimEndpointSettings = field(
        default_factory=lambda: _managed_nim_endpoint("/v1/design/rfdiffusion")
    )
    proteinmpnn: NimEndpointSettings = field(
        default_factory=lambda: _managed_nim_endpoint("/v1/design/proteinmpnn")
    )
    diffdock: NimEndpointSettings = field(
        default_factory=lambda: _managed_nim_endpoint("/v1/docking/diffdock")
    )
    # Legacy shared fields are read for backward compatibility only. New
    # configuration should use the operation-specific endpoint objects above.
    base_url: str = "https://health.api.nvidia.com"
    boltz2_path: str = "/v1/biology/mit/boltz2/predict"
    openfold3_path: str = "/v1/biology/openfold/openfold3/predict"
    evo2_path: str = "/v1/biology/arc/evo2/generate"
    poll_interval_seconds: int = 5
    timeout_seconds: int = 900


@dataclass
class StructurePredictionSettings:
    enabled: bool = False
    backend: str = "biohub_structure"
    forge_token: str = field(default="", repr=False)
    forge_url: str = "https://biohub.ai"
    biohub_model: str = "esmfold2-fast-2026-05"
    esmfold_weights_dir: str = ""
    colabfold_bin: str = "colabfold_batch"
    colabfold_msa: str = ""
    colabfold_model_type: str = "alphafold2_ptm"
    colabfold_msa_mode: str = "single_sequence"
    license_accepted: bool = False
    needs_gpu: bool = True
    predict_only_on_afdb_miss: bool = True
    timeout_seconds: int = 1800


@dataclass
class EsmSettings:
    enabled: bool = False
    token: str = field(default="", repr=False)
    base_url: str = "https://biohub.ai"
    model: str = "esmc-600m-2024-12"
    use_context: str = "academic"
    embedding_store_dir: str = "data/cache/esm_embeddings"
    timeout_seconds: int = 120


@dataclass
class EsmAtlasSettings:
    enabled: bool = False
    base_url: str = "https://api.esmatlas.com"
    timeout_seconds: int = 30


@dataclass
class LocalComplexSettings:
    enabled: bool = False
    backend: str = "boltz2"
    boltz2_bin: str = "boltz"
    boltz2_weights_dir: str = ""
    boltz2_license_accepted: bool = True
    chai1_weights_dir: str = ""
    chai1_license_accepted: bool = False
    accelerator: str = "gpu"
    needs_gpu: bool = True
    timeout_seconds: int = 3600


@dataclass
class DesignModeSettings:
    enabled: bool = False
    biosecurity_ack: bool = False
    rfdiffusion_repo_path: str = ""
    proteinmpnn_repo_path: str = ""
    diffdock_repo_path: str = ""
    weights_dir: str = ""
    needs_gpu: bool = True
    max_candidates: int = 8
    timeout_seconds: int = 3600


@dataclass
class AlphaFold3Settings:
    enabled: bool = False
    weights_dir: str = ""
    weights_terms_accepted: bool = False
    non_commercial_ack: bool = False
    databases_dir: str = ""
    run_bin: str = "run_alphafold"
    model_seeds: list[int] = field(default_factory=lambda: [1])
    needs_gpu: bool = True
    timeout_seconds: int = 7200


@dataclass
class TrackOnlySettings:
    note: str = "Off-mission for a preprint automator; tracked, not implemented."


@dataclass
class FoldseekSettings:
    enabled: bool = True
    foldseek_bin: str = "foldseek"
    target_database: str = ""
    remote_mode: str = "fallback"
    remote_url: str = "https://search.foldseek.com"
    remote_databases: list[str] = field(default_factory=lambda: ["afdb50", "afdb-swissprot", "pdb100"])
    max_target_seqs: int = 100
    evalue_threshold: float = 1e-2
    timeout_seconds: int = 900
    remote_timeout_seconds: int = 900


@dataclass
class HermesSettings:
    enabled: bool = True
    base_url: str = "http://127.0.0.1:8765"
    inference_path: str = "/v1/inference/function"
    timeout_seconds: int = 90
    temperature: float = 0.1
    hermes_cli_bin: str = "hermes"
    model: str = ""
    max_turns: int = 1
    command_timeout_seconds: int = 240
    auth_token: str = field(default="", repr=False)


def _default_galaxy_tool_map() -> dict[str, str]:
    return {
        "blastp": "toolshed.g2.bx.psu.edu/repos/devteam/ncbi_blast_plus/ncbi_blastp_wrapper/2.13.0+galaxy0",
        "blastn": "toolshed.g2.bx.psu.edu/repos/devteam/ncbi_blast_plus/ncbi_blastn_wrapper/2.13.0+galaxy0",
    }


def _default_galaxy_workflow_map() -> dict[str, dict[str, object]]:
    return {
        "bulk_rnaseq_count_matrix": {
            "workflow_id": "",
            "description": "Bulk RNA-seq analysis from a count matrix and sample sheet.",
            "selection_keywords": [
                "bulk rna-seq",
                "rna-seq",
                "count matrix",
                "expression matrix",
                "differential expression",
                "deseq",
                "enrichment",
            ],
            "preferred_workflow_names": [],
            "minimum_selection_confidence": 0.7,
            "input_roles": {
                "count_matrix": "count_matrix",
                "sample_sheet": "sample_sheet",
            },
            "output_roles": {
                "qc_summary": "qc_summary",
                "differential_expression": "differential_expression",
                "enrichment": "enrichment",
                "contrasts": "contrasts",
            },
        },
        "singlecell_count_matrix": {
            "workflow_id": "",
            "description": "Single-cell count matrix analysis with clustering and marker discovery.",
            "selection_keywords": ["single cell", "scrna", "count matrix", "clustering", "marker gene", "scanpy", "seurat"],
            "preferred_workflow_names": [],
            "minimum_selection_confidence": 0.7,
            "input_roles": {
                "count_matrix": "count_matrix",
                "sample_sheet": "sample_sheet",
            },
            "output_roles": {
                "qc_summary": "qc_summary",
                "clusters": "clusters",
                "marker_genes": "marker_genes",
            },
        },
        "microbiology_taxonomy_table": {
            "workflow_id": "",
            "description": "Microbiology taxonomy or metagenomics table analysis.",
            "selection_keywords": ["microbiome", "metagenomics", "taxonomy", "kraken", "bracken", "isolate", "profiling"],
            "preferred_workflow_names": [],
            "minimum_selection_confidence": 0.7,
            "input_roles": {
                "taxonomy_table": "taxonomy_table",
            },
            "output_roles": {
                "taxonomy_profile": "taxonomy_profile",
                "qc_summary": "qc_summary",
            },
        },
        "biodiversity_assembly_annotation": {
            "workflow_id": "",
            "description": "Assembly or annotation workflow for biodiversity genomics.",
            "selection_keywords": ["assembly", "annotation", "non-model", "biodiversity", "braker", "maker", "funannotate"],
            "preferred_workflow_names": [],
            "minimum_selection_confidence": 0.7,
            "input_roles": {
                "assembly_fasta": "assembly_fasta",
            },
            "output_roles": {
                "assembly_summary": "assembly_summary",
                "annotation_summary": "annotation_summary",
            },
        },
        "imaging_segmentation": {
            "workflow_id": "",
            "description": "Microscopy or image segmentation workflow.",
            "selection_keywords": ["imaging", "microscopy", "segmentation", "cellpose", "bioimage", "phenotyping"],
            "preferred_workflow_names": [],
            "minimum_selection_confidence": 0.7,
            "input_roles": {
                "image_input": "image_input",
            },
            "output_roles": {
                "segmentation_summary": "segmentation_summary",
                "qc_summary": "qc_summary",
            },
        },
        "generic_galaxy_workflow": {
            "workflow_id": "",
            "description": "Generic Galaxy workflow execution using user-supplied role inputs.",
            "selection_keywords": ["workflow", "analysis", "galaxy"],
            "preferred_workflow_names": [],
            "minimum_selection_confidence": 0.75,
            "input_roles": {},
            "output_roles": {},
        }
    }


@dataclass
class GalaxySettings:
    enabled: bool = False
    base_url: str = "https://usegalaxy.org"
    api_key: str = field(default="", repr=False)
    history_name_prefix: str = "godsgate"
    default_tools: dict[str, str] = field(default_factory=_default_galaxy_tool_map)
    workflow_mappings: dict[str, dict[str, object]] = field(default_factory=_default_galaxy_workflow_map)
    dynamic_workflow_discovery: bool = True
    minimum_workflow_metadata_score: float = 0.6
    minimum_workflow_confidence: float = 0.7
    poll_interval_seconds: int = 10
    workflow_timeout_seconds: int = 3600
    download_dir: str = "analysis/galaxy"
    browser_fallback: bool = True


@dataclass
class GalaxyServerSettings:
    enabled: bool = False
    url: str = "https://usegalaxy.org"
    api_key: str = field(default="", repr=False)
    history_name_prefix: str = "godsgate"
    domains: list[str] = field(default_factory=list)
    default_tools: dict[str, str] = field(default_factory=_default_galaxy_tool_map)
    workflow_mappings: dict[str, dict[str, object]] = field(default_factory=dict)
    dynamic_workflow_discovery: bool = True
    minimum_workflow_metadata_score: float = 0.6
    minimum_workflow_confidence: float = 0.7
    poll_interval_seconds: int = 10
    workflow_timeout_seconds: int = 3600
    download_dir: str = "analysis/galaxy"
    browser_fallback: bool = True

    @property
    def base_url(self) -> str:
        return self.url


def _default_galaxy_servers() -> dict[str, GalaxyServerSettings]:
    return {
        "base": GalaxyServerSettings(
            url="https://usegalaxy.org",
            domains=[
                "general_genomics",
                "rnaseq",
                "variant_calling",
                "basic_workflows",
                "single_cell_rnaseq",
                "spatial_omics",
                "cell_clustering",
                "marker_gene_analysis",
                "microbiome",
                "metagenomics",
                "microbial_genomics",
                "taxonomy",
                "genome_assembly",
                "genome_annotation",
                "non_model_organisms",
                "biodiversity",
                "microscopy",
                "image_segmentation",
                "bioimage_analysis",
                "phenotyping",
            ],
            workflow_mappings=_default_galaxy_workflow_map(),
            download_dir="analysis/galaxy/base",
        )
    }


@dataclass
class Settings:
    pipeline: PipelineSettings = field(default_factory=PipelineSettings)
    execution_policy: ExecutionPolicySettings = field(default_factory=ExecutionPolicySettings)
    hosted_endpoint: HostedEndpointSettings = field(default_factory=HostedEndpointSettings)
    modal_gateway: ModalGatewaySettings = field(default_factory=ModalGatewaySettings)
    retrieval: RetrievalSettings = field(default_factory=RetrievalSettings)
    databases: DatabaseSettings = field(default_factory=DatabaseSettings)
    dataset_acquisition: DatasetAcquisitionSettings = field(default_factory=DatasetAcquisitionSettings)
    galaxy_workflow_registry: GalaxyWorkflowRegistrySettings = field(default_factory=GalaxyWorkflowRegistrySettings)
    galaxy_tool_registry: GalaxyToolRegistrySettings = field(default_factory=GalaxyToolRegistrySettings)
    novelty: NoveltySettings = field(default_factory=NoveltySettings)
    blast: BlastSettings = field(default_factory=BlastSettings)
    diamond: DiamondSettings = field(default_factory=DiamondSettings)
    domains: DomainSettings = field(default_factory=DomainSettings)
    alignment: AlignmentSettings = field(default_factory=AlignmentSettings)
    iqtree: IqtreeSettings = field(default_factory=IqtreeSettings)
    profile_hmm: ProfileHmmSettings = field(default_factory=ProfileHmmSettings)
    generax: GeneraxSettings = field(default_factory=GeneraxSettings)
    alphafold: AlphafoldSettings = field(default_factory=AlphafoldSettings)
    alphamissense: AlphaMissenseSettings = field(default_factory=AlphaMissenseSettings)
    protein_features: ProteinFeatureSettings = field(default_factory=ProteinFeatureSettings)
    function_prediction: FunctionPredictionSettings = field(default_factory=FunctionPredictionSettings)
    bionemo: BioNeMoSettings = field(default_factory=BioNeMoSettings)
    structure_prediction: StructurePredictionSettings = field(default_factory=StructurePredictionSettings)
    esm: EsmSettings = field(default_factory=EsmSettings)
    esm_atlas: EsmAtlasSettings = field(default_factory=EsmAtlasSettings)
    local_complex: LocalComplexSettings = field(default_factory=LocalComplexSettings)
    design_mode: DesignModeSettings = field(default_factory=DesignModeSettings)
    alphafold3: AlphaFold3Settings = field(default_factory=AlphaFold3Settings)
    track_only: TrackOnlySettings = field(default_factory=TrackOnlySettings)
    foldseek: FoldseekSettings = field(default_factory=FoldseekSettings)
    hermes: HermesSettings = field(default_factory=HermesSettings)
    galaxy: GalaxySettings = field(default_factory=GalaxySettings)
    default_galaxy_server: str = "base"
    galaxy_servers: dict[str, GalaxyServerSettings] = field(default_factory=_default_galaxy_servers)

    @classmethod
    def load(cls, path: str | Path | None = None) -> "Settings":
        if path is None:
            return _apply_environment_overrides(cls())
        config_path = Path(path)
        with config_path.open("rb") as handle:
            raw = tomllib.load(handle)
        legacy_galaxy = GalaxySettings(**_filter_known_keys(GalaxySettings, raw.get("galaxy", {})))
        galaxy_servers = _load_galaxy_servers(raw.get("galaxy_servers", {}), legacy_galaxy)
        settings = cls(
            pipeline=PipelineSettings(**_filter_known_keys(PipelineSettings, raw.get("pipeline", {}))),
            execution_policy=ExecutionPolicySettings(**_filter_known_keys(ExecutionPolicySettings, raw.get("execution_policy", {}))),
            hosted_endpoint=HostedEndpointSettings(**_filter_known_keys(HostedEndpointSettings, raw.get("hosted_endpoint", {}))),
            modal_gateway=ModalGatewaySettings(**_filter_known_keys(ModalGatewaySettings, raw.get("modal_gateway", {}))),
            retrieval=RetrievalSettings(**_filter_known_keys(RetrievalSettings, raw.get("retrieval", {}))),
            databases=DatabaseSettings(**_filter_known_keys(DatabaseSettings, raw.get("databases", {}))),
            dataset_acquisition=DatasetAcquisitionSettings(**_filter_known_keys(DatasetAcquisitionSettings, raw.get("dataset_acquisition", {}))),
            galaxy_workflow_registry=GalaxyWorkflowRegistrySettings(**_filter_known_keys(GalaxyWorkflowRegistrySettings, raw.get("galaxy_workflow_registry", {}))),
            galaxy_tool_registry=GalaxyToolRegistrySettings(**_filter_known_keys(GalaxyToolRegistrySettings, raw.get("galaxy_tool_registry", {}))),
            novelty=NoveltySettings(**_filter_known_keys(NoveltySettings, raw.get("novelty", {}))),
            blast=BlastSettings(**_filter_known_keys(BlastSettings, raw.get("blast", {}))),
            diamond=DiamondSettings(**_filter_known_keys(DiamondSettings, raw.get("diamond", {}))),
            domains=DomainSettings(**_filter_known_keys(DomainSettings, raw.get("domains", {}))),
            alignment=AlignmentSettings(**_filter_known_keys(AlignmentSettings, raw.get("alignment", {}))),
            iqtree=IqtreeSettings(**_filter_known_keys(IqtreeSettings, raw.get("iqtree", {}))),
            profile_hmm=ProfileHmmSettings(**_filter_known_keys(ProfileHmmSettings, raw.get("profile_hmm", {}))),
            generax=GeneraxSettings(**_filter_known_keys(GeneraxSettings, raw.get("generax", {}))),
            alphafold=AlphafoldSettings(**_filter_known_keys(AlphafoldSettings, raw.get("alphafold", {}))),
            alphamissense=AlphaMissenseSettings(**_filter_known_keys(AlphaMissenseSettings, raw.get("alphamissense", {}))),
            protein_features=ProteinFeatureSettings(**_filter_known_keys(ProteinFeatureSettings, raw.get("protein_features", {}))),
            function_prediction=FunctionPredictionSettings(**_filter_known_keys(FunctionPredictionSettings, raw.get("function_prediction", {}))),
            bionemo=_load_bionemo_settings(raw.get("bionemo", {})),
            structure_prediction=StructurePredictionSettings(**_filter_known_keys(StructurePredictionSettings, raw.get("structure_prediction", {}))),
            esm=EsmSettings(**_filter_known_keys(EsmSettings, raw.get("esm", {}))),
            esm_atlas=EsmAtlasSettings(**_filter_known_keys(EsmAtlasSettings, raw.get("esm_atlas", {}))),
            local_complex=LocalComplexSettings(**_filter_known_keys(LocalComplexSettings, raw.get("local_complex", {}))),
            design_mode=DesignModeSettings(**_filter_known_keys(DesignModeSettings, raw.get("design_mode", {}))),
            alphafold3=AlphaFold3Settings(**_filter_known_keys(AlphaFold3Settings, raw.get("alphafold3", {}))),
            track_only=TrackOnlySettings(**_filter_known_keys(TrackOnlySettings, raw.get("track_only", {}))),
            foldseek=FoldseekSettings(**_filter_known_keys(FoldseekSettings, raw.get("foldseek", {}))),
            hermes=HermesSettings(**_filter_known_keys(HermesSettings, raw.get("hermes", {}))),
            galaxy=legacy_galaxy,
            default_galaxy_server=str(raw.get("default_galaxy_server", "base") or "base"),
            galaxy_servers=galaxy_servers,
        )
        return _apply_environment_overrides(settings)


def settings_to_toml(settings: Settings) -> str:
    lines: list[str] = [f'default_galaxy_server = {_toml_value(settings.default_galaxy_server)}', ""]
    sections = {
        "pipeline": settings.pipeline.__dict__,
        "execution_policy": settings.execution_policy.__dict__,
        "hosted_endpoint": settings.hosted_endpoint.__dict__,
        "modal_gateway": settings.modal_gateway.__dict__,
        "retrieval": settings.retrieval.__dict__,
        "databases": settings.databases.__dict__,
        "dataset_acquisition": settings.dataset_acquisition.__dict__,
        "galaxy_workflow_registry": settings.galaxy_workflow_registry.__dict__,
        "galaxy_tool_registry": settings.galaxy_tool_registry.__dict__,
        "novelty": settings.novelty.__dict__,
        "blast": settings.blast.__dict__,
        "diamond": settings.diamond.__dict__,
        "domains": settings.domains.__dict__,
        "alignment": settings.alignment.__dict__,
        "iqtree": settings.iqtree.__dict__,
        "profile_hmm": settings.profile_hmm.__dict__,
        "generax": settings.generax.__dict__,
        "alphafold": settings.alphafold.__dict__,
        "alphamissense": settings.alphamissense.__dict__,
        "protein_features": settings.protein_features.__dict__,
        "function_prediction": settings.function_prediction.__dict__,
        "bionemo": _dataclass_tree(settings.bionemo),
        "structure_prediction": settings.structure_prediction.__dict__,
        "esm": settings.esm.__dict__,
        "esm_atlas": settings.esm_atlas.__dict__,
        "local_complex": settings.local_complex.__dict__,
        "design_mode": settings.design_mode.__dict__,
        "alphafold3": settings.alphafold3.__dict__,
        "track_only": settings.track_only.__dict__,
        "foldseek": settings.foldseek.__dict__,
        "hermes": settings.hermes.__dict__,
        "galaxy": settings.galaxy.__dict__,
    }
    for section_name, secret_keys in {
        "retrieval": ("ncbi_api_key", "openalex_api_key"),
        "protein_features": ("biolib_token",),
        "bionemo": ("api_key",),
        "structure_prediction": ("forge_token",),
        "esm": ("token",),
        "hermes": ("auth_token",),
        "modal_gateway": ("proxy_token_id", "proxy_token_secret"),
    }.items():
        sections[section_name] = dict(sections[section_name])
        for key in secret_keys:
            sections[section_name][key] = ""
    for section_name, values in sections.items():
        lines.append(f"[{section_name}]")
        for key, value in values.items():
            lines.append(f"{key} = {_toml_value(value)}")
        lines.append("")
    for server_name, server_settings in settings.galaxy_servers.items():
        lines.append(f"[galaxy_servers.{server_name}]")
        for key, value in server_settings.__dict__.items():
            lines.append(f"{key} = {_toml_value(value)}")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def _toml_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    if isinstance(value, dict):
        parts = [f"{str(key)} = {_toml_value(item)}" for key, item in value.items()]
        return "{ " + ", ".join(parts) + " }"
    if value is None:
        return '""'
    escaped = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _filter_known_keys(model_type, raw: dict) -> dict:
    allowed = {item.name for item in dataclass_fields(model_type)}
    return {key: value for key, value in dict(raw or {}).items() if key in allowed}


def _dataclass_tree(value):
    if hasattr(value, "__dataclass_fields__"):
        return {
            item.name: _dataclass_tree(getattr(value, item.name))
            for item in dataclass_fields(type(value))
        }
    if isinstance(value, dict):
        return {str(key): _dataclass_tree(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_dataclass_tree(item) for item in value]
    return value


def _load_bionemo_settings(raw: dict | None) -> BioNeMoSettings:
    payload = _filter_known_keys(BioNeMoSettings, dict(raw or {}))
    defaults = BioNeMoSettings()
    for name in ("boltz2", "openfold3", "evo2", "rfdiffusion", "proteinmpnn", "diffdock"):
        endpoint_raw = payload.get(name)
        if isinstance(endpoint_raw, dict):
            seeded = dict(getattr(defaults, name).__dict__)
            seeded.update(_filter_known_keys(NimEndpointSettings, endpoint_raw))
            payload[name] = NimEndpointSettings(**seeded)
    return BioNeMoSettings(**payload)


def _apply_environment_overrides(settings: Settings) -> Settings:
    base_key = os.environ.get("GODSGATE_GALAXY_BASE_API_KEY", "").strip()
    if base_key:
        if "base" in settings.galaxy_servers:
            settings.galaxy_servers["base"].api_key = base_key
        settings.galaxy.api_key = base_key
    ncbi_api_key = os.environ.get("GODSGATE_NCBI_API_KEY", "").strip()
    if ncbi_api_key:
        settings.retrieval.ncbi_api_key = ncbi_api_key
    openalex_api_key = os.environ.get("GODSGATE_OPENALEX_API_KEY", "").strip()
    if openalex_api_key:
        settings.retrieval.openalex_api_key = openalex_api_key
    hermes_token = os.environ.get("GODSGATE_HERMES_BRIDGE_TOKEN", "").strip()
    if hermes_token:
        settings.hermes.auth_token = hermes_token
    ngc_key = os.environ.get("GODSGATE_NGC_API_KEY", "").strip()
    if ngc_key and hasattr(settings, "bionemo"):
        settings.bionemo.api_key = ngc_key
    esm_token = (
        os.environ.get("GODSGATE_BIOHUB_API_TOKEN", "").strip()
        or os.environ.get("GODSGATE_ESM_FORGE_TOKEN", "").strip()
    )
    if esm_token:
        if hasattr(settings, "esm"):
            settings.esm.token = esm_token
        if hasattr(settings, "structure_prediction") and not settings.structure_prediction.forge_token:
            settings.structure_prediction.forge_token = esm_token
    modal_url = os.environ.get("GODSGATE_MODAL_GATEWAY_URL", "").strip()
    if modal_url:
        settings.modal_gateway.base_url = modal_url
        settings.modal_gateway.enabled = True
    modal_token_id = os.environ.get("GODSGATE_MODAL_PROXY_TOKEN_ID", "").strip()
    if modal_token_id:
        settings.modal_gateway.proxy_token_id = modal_token_id
    modal_token_secret = os.environ.get("GODSGATE_MODAL_PROXY_TOKEN_SECRET", "").strip()
    if modal_token_secret:
        settings.modal_gateway.proxy_token_secret = modal_token_secret
    return settings


def apply_environment_overrides(settings: Settings) -> Settings:
    """Refresh allowlisted runtime credentials on an existing settings graph.

    Provider clients retain references to the nested settings objects, so this
    mutating refresh also updates a long-running Godsgate/Hermes process without
    reconstructing clients or exposing credential values.
    """

    return _apply_environment_overrides(settings)


def _load_galaxy_servers(raw: dict | None, legacy: GalaxySettings) -> dict[str, GalaxyServerSettings]:
    seeded = _default_galaxy_servers()
    base_payload = dict(seeded["base"].__dict__)
    base_payload.update(_filter_known_keys(GalaxyServerSettings, dict((raw or {}).get("base", {}) or {})))
    loaded: dict[str, GalaxyServerSettings] = {"base": GalaxyServerSettings(**base_payload)}
    if raw:
        return loaded
    loaded["base"] = GalaxyServerSettings(
        enabled=legacy.enabled,
        url=legacy.base_url,
        api_key=legacy.api_key,
        history_name_prefix=legacy.history_name_prefix,
        domains=list(loaded["base"].domains),
        default_tools=dict(legacy.default_tools),
        workflow_mappings=dict(legacy.workflow_mappings or loaded["base"].workflow_mappings),
        dynamic_workflow_discovery=legacy.dynamic_workflow_discovery,
        minimum_workflow_metadata_score=legacy.minimum_workflow_metadata_score,
        minimum_workflow_confidence=legacy.minimum_workflow_confidence,
        poll_interval_seconds=legacy.poll_interval_seconds,
        workflow_timeout_seconds=legacy.workflow_timeout_seconds,
        download_dir=legacy.download_dir,
        browser_fallback=legacy.browser_fallback,
    )
    return loaded
