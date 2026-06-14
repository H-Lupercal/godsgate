from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from bioagent.agent.prompt import render_system_prompt
from bioagent.tools.registry import build_tool_registry
from bioagent.workflow import load_workflow
from bioagent.workflow.executor import WorkflowExecutor

if TYPE_CHECKING:
    from bioagent.controller import AutonomousBioPipeline


@dataclass
class OpenClawAdapter:
    pipeline: "AutonomousBioPipeline"
    workflow_path: str | None = None

    def run(
        self,
        raw_input: str,
        resume_state_path: str | None = None,
        resume_allow_input_mismatch: bool = False,
        report_formats: list[str] | None = None,
        runtime_options: dict[str, object] | None = None,
        launch_context: dict[str, object] | None = None,
    ) -> dict[str, object]:
        workflow = self._workflow()
        return WorkflowExecutor(self.pipeline, workflow, agent_name="openclaw").run(
            raw_input,
            resume_state_path=resume_state_path,
            resume_allow_input_mismatch=resume_allow_input_mismatch,
            report_formats=report_formats,
            runtime_options=runtime_options,
            launch_context=launch_context,
        )

    def export_manifest(self) -> dict[str, object]:
        workflow = self._workflow()
        registry = build_tool_registry(self.pipeline)
        return {
            "name": workflow.name,
            "runtime": workflow.runtime,
            "mode": workflow.mode,
            "entrypoint": workflow.entrypoint,
            "llm": workflow.llm,
            "prompt_file": workflow.prompt.system_prompt_file,
            "system_prompt": render_system_prompt("openclaw"),
            "tools": registry.manifest(),
            "output_root": workflow.state.run_directory,
            "execution": workflow.raw.get("execution", {}),
            "retrieval": workflow.raw.get("retrieval", {}),
            "homology": workflow.raw.get("homology", {}),
            "follow_up": workflow.raw.get("follow_up", {}),
            "branching_rules": workflow.raw.get("branching_rules", []),
        }

    def _workflow(self):
        workflow_path = Path(self.workflow_path or self.pipeline.workflow_path_for_agent("openclaw"))
        return load_workflow(workflow_path)
