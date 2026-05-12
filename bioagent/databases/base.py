from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class TaskContext:
    raw_input: str
    biological_object: str
    task_intent: str
    organism: str | None = None
    normalized_query: str | None = None
    sequence_type: str | None = None
    accessions: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class QueryPlan:
    connector_name: str
    query: str
    normalized_query: str
    parameters: dict[str, Any] = field(default_factory=dict)
    accepted_inputs: list[str] = field(default_factory=list)
    route_reason: str | None = None
    confidence: float | None = None
    fallback_tools: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)


@dataclass
class ValidationReport:
    valid: bool
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ConnectorExecution:
    connector_name: str
    score: float
    reason: str
    fallback_tools: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)


class DatabaseConnector:
    name: str = "base"
    accepted_inputs: list[str] = []
    output_types: list[str] = []
    trust_level: str = "reference"

    def can_handle(self, task: TaskContext) -> float:
        raise NotImplementedError

    def prepare_query(self, input_obj: TaskContext) -> QueryPlan:
        raise NotImplementedError

    def submit(self, query: QueryPlan) -> Any:
        raise NotImplementedError

    def parse(self, raw_result: Any):
        raise NotImplementedError

    def normalize(self, parsed_result):
        return parsed_result

    def validate(self, result) -> ValidationReport:
        raise NotImplementedError

    def capability_metadata(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "supports": list(self.output_types),
            "input_types": list(self.accepted_inputs),
            "output_types": list(self.output_types),
            "trust_tier": self.trust_level,
        }

    def health_check(self) -> ValidationReport:
        return ValidationReport(valid=True, metadata={"connector": self.name, "health": "not_checked"})
