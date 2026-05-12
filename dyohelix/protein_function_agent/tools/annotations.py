from __future__ import annotations

from typing import Any

from protein_function_agent.app.config import AgentConfig
from protein_function_agent.models.schemas import ToolResult, ToolSpec
from protein_function_agent.tools.base import Tool
from protein_function_agent.tools.resolver import (
    UNIPROT_ACCESSION_RE,
    UNIPROT_BASE,
    _parse_uniprot_record,
)
from protein_function_agent.utils.http import request_json


class FetchAnnotationContextTool(Tool):
    spec = ToolSpec(
        name="fetch_annotation_context",
        description="Fetch curated annotation, ontology, pathway, and organism context for matched entities.",
        input_schema={"entity_ids": "array", "names": "array"},
        output_schema={"annotations": "array"},
    )

    def __init__(self, config: AgentConfig | None = None) -> None:
        self.config = config or AgentConfig.from_env()

    def run(self, **kwargs: Any) -> ToolResult:
        entity_ids = [str(item) for item in kwargs.get("entity_ids", []) if item]
        names = [str(item) for item in kwargs.get("names", []) if item]
        annotations: list[dict[str, Any]] = []
        for entity_id in entity_ids[:5]:
            annotations.extend(self._fetch_by_id(entity_id))
        if not annotations:
            for name in names[:3]:
                annotations.extend(self._search_by_name(name))
        return ToolResult(
            name=self.spec.name,
            ok=bool(annotations),
            content={"annotations": annotations},
            error=None if annotations else "no annotation context found",
        )

    def _fetch_by_id(self, entity_id: str) -> list[dict[str, Any]]:
        accession = entity_id.split(".")[0]
        if not UNIPROT_ACCESSION_RE.match(accession):
            return []
        try:
            data = request_json(f"{UNIPROT_BASE}/{accession}.json", config=self.config)
        except Exception:
            return []
        return [_parse_uniprot_record(data, rank=1, query=entity_id)]

    def _search_by_name(self, name: str) -> list[dict[str, Any]]:
        try:
            data = request_json(
                f"{UNIPROT_BASE}/search",
                params={"query": name, "format": "json", "size": 3},
                config=self.config,
            )
        except Exception:
            return []
        return [
            _parse_uniprot_record(record, rank=index, query=name)
            for index, record in enumerate(data.get("results", []), start=1)
        ]

