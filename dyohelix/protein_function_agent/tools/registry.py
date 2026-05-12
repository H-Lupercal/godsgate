from __future__ import annotations

import threading
from typing import Any

from protein_function_agent.app.config import AgentConfig
from protein_function_agent.models.schemas import ToolResult, ToolSpec
from protein_function_agent.tools.annotations import FetchAnnotationContextTool
from protein_function_agent.tools.base import Tool
from protein_function_agent.tools.browser_pipeline import BrowserPipelineTool
from protein_function_agent.tools.domains import RunDomainSearchTool
from protein_function_agent.tools.homology import RunHomologySearchTool
from protein_function_agent.tools.literature import FetchLiteratureContextTool
from protein_function_agent.tools.resolver import ResolveIdentifierTool
from protein_function_agent.tools.sequence_classifier import ClassifySequenceTool


class ToolRouter:
    def __init__(self, *, concurrency_limits: dict[str, int] | None = None) -> None:
        self._tools: dict[str, Tool] = {}
        self._semaphores = {
            name: threading.BoundedSemaphore(max(1, int(limit)))
            for name, limit in (concurrency_limits or {}).items()
        }

    def register(self, tool: Tool) -> None:
        self._tools[tool.spec.name] = tool

    def specs(self) -> list[ToolSpec]:
        return [tool.spec for tool in self._tools.values()]

    def call(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        tool = self._tools.get(name)
        if tool is None:
            return ToolResult(
                name=name,
                ok=False,
                content={},
                error=f"tool is not registered: {name}",
            )
        try:
            semaphore = self._semaphores.get(name)
            if semaphore is None:
                return tool.run(**arguments)
            with semaphore:
                return tool.run(**arguments)
        except Exception as exc:  # Tool router boundary: record and continue.
            return ToolResult(name=name, ok=False, content={}, error=str(exc))


def build_default_router(config: AgentConfig | None = None) -> ToolRouter:
    config = config or AgentConfig.from_env()
    router = ToolRouter(
        concurrency_limits={
            "run_homology_search": config.max_concurrent_homology_searches,
            "run_domain_search": config.max_concurrent_domain_jobs,
        }
    )
    router.register(ClassifySequenceTool())
    router.register(ResolveIdentifierTool(config=config))
    router.register(RunHomologySearchTool(config=config))
    router.register(RunDomainSearchTool(config=config))
    router.register(FetchAnnotationContextTool(config=config))
    router.register(FetchLiteratureContextTool(config=config))
    router.register(BrowserPipelineTool(config=config))
    return router
