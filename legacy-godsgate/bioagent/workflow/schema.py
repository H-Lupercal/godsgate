from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


DEFAULT_WORKFLOW_STEPS = [
    "parse_input",
    "resolve_sequence",
    "preprocess",
    "homology_search",
    "hit_analysis",
    "domain_annotation",
    "function_inference",
    "convergence",
    "reporting",
]


@dataclass
class WorkflowPrompt:
    system_prompt_file: str

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "WorkflowPrompt":
        return cls(system_prompt_file=str((raw or {}).get("system_prompt_file", "")))


@dataclass
class WorkflowState:
    run_directory: str = "outputs"
    persist_intermediate_results: bool = True

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "WorkflowState":
        raw = raw or {}
        return cls(
            run_directory=str(raw.get("run_directory", "outputs")),
            persist_intermediate_results=bool(raw.get("persist_intermediate_results", True)),
        )


@dataclass
class WorkflowExecution:
    planner: str = "rule-driven"
    max_iterations: int = 3
    retry_failed_steps: int = 2
    require_local_tools: bool = False
    steps: list[str] = field(default_factory=lambda: list(DEFAULT_WORKFLOW_STEPS))

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "WorkflowExecution":
        raw = raw or {}
        return cls(
            planner=str(raw.get("planner", "rule-driven")),
            max_iterations=int(raw.get("max_iterations", 3)),
            retry_failed_steps=int(raw.get("retry_failed_steps", 2)),
            require_local_tools=bool(raw.get("require_local_tools", False)),
            steps=list(raw.get("steps", DEFAULT_WORKFLOW_STEPS)),
        )


@dataclass
class WorkflowRetrieval:
    strategy: str = "local_first"
    sources: list[str] = field(default_factory=lambda: ["local_mirror", "ncbi", "ensembl", "uniprot"])

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "WorkflowRetrieval":
        raw = raw or {}
        return cls(
            strategy=str(raw.get("strategy", "local_first")),
            sources=list(raw.get("sources", ["local_mirror", "ncbi", "ensembl", "uniprot"])),
        )


@dataclass
class RelaxedHitPolicy:
    enabled: bool = True
    evalue_multiplier: float = 1000.0
    identity_floor: float = 15.0
    coverage_floor: float = 20.0

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "RelaxedHitPolicy":
        raw = raw or {}
        return cls(
            enabled=bool(raw.get("enabled", True)),
            evalue_multiplier=float(raw.get("evalue_multiplier", 1000.0)),
            identity_floor=float(raw.get("identity_floor", 15.0)),
            coverage_floor=float(raw.get("coverage_floor", 20.0)),
        )


@dataclass
class WorkflowHomology:
    plan_by_sequence_type: dict[str, list[str]] = field(default_factory=dict)
    databases: dict[str, str] = field(default_factory=dict)
    relaxed_filters: RelaxedHitPolicy = field(default_factory=RelaxedHitPolicy)

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "WorkflowHomology":
        raw = raw or {}
        return cls(
            plan_by_sequence_type={str(key): list(value) for key, value in (raw.get("plan_by_sequence_type", {}) or {}).items()},
            databases={str(key): str(value) for key, value in (raw.get("databases", {}) or {}).items()},
            relaxed_filters=RelaxedHitPolicy.from_dict(raw.get("relaxed_filters")),
        )


@dataclass
class WorkflowAlignment:
    enabled: bool = False
    top_hits: int = 3
    preferred_program: str | None = None

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "WorkflowAlignment":
        raw = raw or {}
        return cls(
            enabled=bool(raw.get("enabled", False)),
            top_hits=int(raw.get("top_hits", 3)),
            preferred_program=None if raw.get("preferred_program") is None else str(raw.get("preferred_program")),
        )


@dataclass
class WorkflowFollowUp:
    confidence_threshold: float = 0.55
    alignment: WorkflowAlignment = field(default_factory=WorkflowAlignment)

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "WorkflowFollowUp":
        raw = raw or {}
        return cls(
            confidence_threshold=float(raw.get("confidence_threshold", 0.55)),
            alignment=WorkflowAlignment.from_dict(raw.get("alignment")),
        )


@dataclass
class WorkflowConvergence:
    enabled: bool = True
    max_passes: int = 3
    minimum_improvement_delta: float = 0.05
    stop_on_high_confidence_convergence: bool = True
    allow_target_reselection: bool = True
    trust_policy: str = "conservative"

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "WorkflowConvergence":
        raw = raw or {}
        return cls(
            enabled=bool(raw.get("enabled", True)),
            max_passes=int(raw.get("max_passes", 3)),
            minimum_improvement_delta=float(raw.get("minimum_improvement_delta", 0.05)),
            stop_on_high_confidence_convergence=bool(raw.get("stop_on_high_confidence_convergence", True)),
            allow_target_reselection=bool(raw.get("allow_target_reselection", True)),
            trust_policy=str(raw.get("trust_policy", "conservative")),
        )


@dataclass
class WorkflowRule:
    when: str
    condition: str
    action: str
    params: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "WorkflowRule":
        then_block = raw.get("then", {})
        if isinstance(then_block, str):
            action = then_block
            params: dict[str, Any] = {}
        else:
            action = str((then_block or {}).get("action", ""))
            params = {str(key): value for key, value in (then_block or {}).items() if key != "action"}
        return cls(
            when=str(raw.get("when", "")),
            condition=str(raw.get("if", "")),
            action=action,
            params=params,
        )


@dataclass
class WorkflowConfig:
    name: str
    runtime: str
    mode: str
    entrypoint: str
    llm: dict[str, Any]
    prompt: WorkflowPrompt
    state: WorkflowState
    execution: WorkflowExecution
    retrieval: WorkflowRetrieval
    homology: WorkflowHomology
    follow_up: WorkflowFollowUp
    convergence: WorkflowConvergence
    tools: list[dict[str, Any]] = field(default_factory=list)
    policy: dict[str, Any] = field(default_factory=dict)
    branching_rules: list[WorkflowRule] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)

    def effective_steps(self) -> list[str]:
        steps = list(self.execution.steps)
        if self.convergence.enabled and "convergence" not in steps and "reporting" in steps:
            insertion_index = steps.index("reporting")
            steps.insert(insertion_index, "convergence")
        return steps

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "WorkflowConfig":
        return cls(
            name=str(raw.get("name", "local-bioagent")),
            runtime=str(raw.get("runtime", raw.get("agent", "hermes"))),
            mode=str(raw.get("mode", "autonomous")),
            entrypoint=str(raw.get("entrypoint", "bioagent.cli:main")),
            llm=dict(raw.get("llm", {})),
            prompt=WorkflowPrompt.from_dict(raw.get("prompt")),
            state=WorkflowState.from_dict(raw.get("state")),
            execution=WorkflowExecution.from_dict(raw.get("execution")),
            retrieval=WorkflowRetrieval.from_dict(raw.get("retrieval")),
            homology=WorkflowHomology.from_dict(raw.get("homology")),
            follow_up=WorkflowFollowUp.from_dict(raw.get("follow_up")),
            convergence=WorkflowConvergence.from_dict(raw.get("convergence")),
            tools=list(raw.get("tools", [])),
            policy=dict(raw.get("policy", {}) or {}),
            branching_rules=[WorkflowRule.from_dict(item) for item in raw.get("branching_rules", [])],
            raw=raw,
        )
