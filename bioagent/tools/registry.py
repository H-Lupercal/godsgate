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
