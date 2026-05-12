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
            name="annotate_domains",
            description="Annotate domains using hmmscan when available, otherwise keyword heuristics.",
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
    return registry


def fetch_ncbi_data(query: str):
    return get_default_pipeline().fetch_sequence(query)


def run_blast(sequence: str, sequence_type: str | None = None, program: str | None = None):
    return get_default_pipeline().run_blast(sequence, sequence_type, program)


def run_alignment(sequences: list[tuple[str, str]], program: str | None = None):
    return get_default_pipeline().run_alignment(sequences, program)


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
