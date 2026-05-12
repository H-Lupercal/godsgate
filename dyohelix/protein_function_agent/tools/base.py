from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from protein_function_agent.models.schemas import ToolResult, ToolSpec


class ToolExecutionError(RuntimeError):
    """Raised when a structured tool cannot complete its operation."""


class Tool(ABC):
    spec: ToolSpec

    @abstractmethod
    def run(self, **kwargs: Any) -> ToolResult:
        """Execute the tool and return a standardized result."""

