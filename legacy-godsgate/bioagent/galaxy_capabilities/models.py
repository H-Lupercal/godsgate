from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class GalaxyCapabilityCandidate:
    capability_type: str
    capability_id: str
    name: str
    source: str = ""
    owner: str = ""
    section: str = ""
    description: str = ""
    input_steps: list[dict[str, Any]] = field(default_factory=list)
    tool_inputs: dict[str, Any] = field(default_factory=dict)
    missing_tools: list[Any] = field(default_factory=list)
    published: bool = False
    importable: bool = False
    requires_import: bool = False
    runnable: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_workflow(
        cls,
        *,
        workflow_id: str,
        name: str,
        source: str = "",
        owner: str = "",
        input_steps: list[dict[str, Any]] | None = None,
        missing_tools: list[Any] | None = None,
        published: bool = False,
        importable: bool = False,
        requires_import: bool = False,
        description: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> "GalaxyCapabilityCandidate":
        missing = list(missing_tools or [])
        return cls(
            capability_type="workflow",
            capability_id=str(workflow_id).strip(),
            name=str(name).strip(),
            source=str(source).strip(),
            owner=str(owner).strip(),
            description=str(description).strip(),
            input_steps=[dict(item) for item in list(input_steps or []) if isinstance(item, dict)],
            missing_tools=missing,
            published=bool(published),
            importable=bool(importable),
            requires_import=bool(requires_import),
            runnable=bool(str(workflow_id).strip() and not missing),
            metadata=dict(metadata or {}),
        )

    @classmethod
    def from_tool(
        cls,
        *,
        tool_id: str,
        name: str,
        section: str = "",
        description: str = "",
        inputs: dict[str, Any] | None = None,
        source: str = "galaxy_tool",
        metadata: dict[str, Any] | None = None,
    ) -> "GalaxyCapabilityCandidate":
        return cls(
            capability_type="tool",
            capability_id=str(tool_id).strip(),
            name=str(name).strip(),
            source=str(source).strip() or "galaxy_tool",
            section=str(section).strip(),
            description=str(description).strip(),
            tool_inputs=dict(inputs or {}),
            runnable=bool(str(tool_id).strip()),
            metadata=dict(metadata or {}),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "capability_type": self.capability_type,
            "capability_id": self.capability_id,
            "name": self.name,
            "source": self.source,
            "owner": self.owner,
            "section": self.section,
            "description": self.description,
            "input_steps": [dict(item) for item in self.input_steps],
            "tool_inputs": dict(self.tool_inputs),
            "missing_tools": list(self.missing_tools),
            "published": self.published,
            "importable": self.importable,
            "requires_import": self.requires_import,
            "runnable": self.runnable,
            "metadata": dict(self.metadata),
        }


@dataclass(frozen=True)
class GalaxyExecutionPlan:
    execution_kind: str
    capability_id: str = ""
    confidence: float = 0.0
    reason: str = ""
    input_bindings: dict[str, Any] = field(default_factory=dict)
    parameter_bindings: dict[str, Any] = field(default_factory=dict)
    output_expectations: dict[str, Any] = field(default_factory=dict)
    auto_run_eligible: bool = False
    review_required: bool = False
    blocking_issues: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "execution_kind": self.execution_kind,
            "capability_id": self.capability_id,
            "confidence": self.confidence,
            "reason": self.reason,
            "input_bindings": dict(self.input_bindings),
            "parameter_bindings": dict(self.parameter_bindings),
            "output_expectations": dict(self.output_expectations),
            "auto_run_eligible": self.auto_run_eligible,
            "review_required": self.review_required,
            "blocking_issues": list(self.blocking_issues),
            "metadata": dict(self.metadata),
        }
