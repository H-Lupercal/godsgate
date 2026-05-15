from __future__ import annotations

from dataclasses import dataclass, field, fields as dataclass_fields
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
class RetrievalSettings:
    enabled: bool = True
    timeout_seconds: int = 20
    email: str | None = None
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
class BlastSettings:
    enabled: bool = True
    database_root: str = "data/blast"
    nr_database: str = "nr"
    nt_database: str = "nt"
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
class HermesSettings:
    enabled: bool = True
    base_url: str = "http://127.0.0.1:8000"
    inference_path: str = "/v1/inference/function"
    timeout_seconds: int = 90
    temperature: float = 0.1


@dataclass
class GalaxySettings:
    enabled: bool = False
    base_url: str = "https://usegalaxy.org"
    api_key: str = ""
    history_name_prefix: str = "godsgate"
    default_tools: dict[str, str] = field(
        default_factory=lambda: {
            "blastp": "toolshed.g2.bx.psu.edu/repos/devteam/ncbi_blast_plus/ncbi_blastp_wrapper/2.13.0+galaxy0",
            "blastn": "toolshed.g2.bx.psu.edu/repos/devteam/ncbi_blast_plus/ncbi_blastn_wrapper/2.13.0+galaxy0",
        }
    )
    poll_interval_seconds: int = 10
    download_dir: str = "analysis/galaxy"
    browser_fallback: bool = True


@dataclass
class Settings:
    pipeline: PipelineSettings = field(default_factory=PipelineSettings)
    retrieval: RetrievalSettings = field(default_factory=RetrievalSettings)
    databases: DatabaseSettings = field(default_factory=DatabaseSettings)
    blast: BlastSettings = field(default_factory=BlastSettings)
    domains: DomainSettings = field(default_factory=DomainSettings)
    alignment: AlignmentSettings = field(default_factory=AlignmentSettings)
    hermes: HermesSettings = field(default_factory=HermesSettings)
    galaxy: GalaxySettings = field(default_factory=GalaxySettings)

    @classmethod
    def load(cls, path: str | Path | None = None) -> "Settings":
        if path is None:
            return cls()
        config_path = Path(path)
        with config_path.open("rb") as handle:
            raw = tomllib.load(handle)
        return cls(
            pipeline=PipelineSettings(**_filter_known_keys(PipelineSettings, raw.get("pipeline", {}))),
            retrieval=RetrievalSettings(**_filter_known_keys(RetrievalSettings, raw.get("retrieval", {}))),
            databases=DatabaseSettings(**_filter_known_keys(DatabaseSettings, raw.get("databases", {}))),
            blast=BlastSettings(**_filter_known_keys(BlastSettings, raw.get("blast", {}))),
            domains=DomainSettings(**_filter_known_keys(DomainSettings, raw.get("domains", {}))),
            alignment=AlignmentSettings(**_filter_known_keys(AlignmentSettings, raw.get("alignment", {}))),
            hermes=HermesSettings(**_filter_known_keys(HermesSettings, raw.get("hermes", {}))),
            galaxy=GalaxySettings(**_filter_known_keys(GalaxySettings, raw.get("galaxy", {}))),
        )


def settings_to_toml(settings: Settings) -> str:
    sections = {
        "pipeline": settings.pipeline.__dict__,
        "retrieval": settings.retrieval.__dict__,
        "databases": settings.databases.__dict__,
        "blast": settings.blast.__dict__,
        "domains": settings.domains.__dict__,
        "alignment": settings.alignment.__dict__,
        "hermes": settings.hermes.__dict__,
        "galaxy": settings.galaxy.__dict__,
    }
    lines: list[str] = []
    for section_name, values in sections.items():
        lines.append(f"[{section_name}]")
        for key, value in values.items():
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
