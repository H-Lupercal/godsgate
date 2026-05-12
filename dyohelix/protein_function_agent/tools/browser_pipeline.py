from __future__ import annotations

import json
from typing import Any

from protein_function_agent.app.config import AgentConfig
from protein_function_agent.models.schemas import ToolResult, ToolSpec
from protein_function_agent.tools.base import Tool
from protein_function_agent.utils.http import request_text


class BrowserPipelineTool(Tool):
    spec = ToolSpec(
        name="run_browser_pipeline",
        description="Submit an artifact to a configured browser/workflow system and parse returned results.",
        input_schema={"pipeline_target": "string", "input_artifacts": "object", "parameters": "object"},
        output_schema={"execution_summary": "object", "links": "array", "parsed_results": "array"},
    )

    def __init__(self, config: AgentConfig | None = None) -> None:
        self.config = config or AgentConfig.from_env()

    def run(self, **kwargs: Any) -> ToolResult:
        if not self.config.browser_pipeline_url:
            return ToolResult(
                name=self.spec.name,
                ok=False,
                content={"configured": False},
                error="PFA_BROWSER_PIPELINE_URL is not configured",
            )
        payload = json.dumps(
            {
                "pipeline_target": kwargs.get("pipeline_target"),
                "input_artifacts": kwargs.get("input_artifacts", {}),
                "parameters": kwargs.get("parameters", {}),
            }
        ).encode("utf-8")
        text = request_text(
            self.config.browser_pipeline_url,
            method="POST",
            data=payload,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            config=self.config,
        )
        try:
            content = json.loads(text)
        except json.JSONDecodeError:
            content = {"execution_summary": {"raw_response": text}, "links": [], "parsed_results": []}
        return ToolResult(name=self.spec.name, ok=True, content=content)

