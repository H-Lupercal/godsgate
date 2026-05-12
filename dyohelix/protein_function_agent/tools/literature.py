from __future__ import annotations

from typing import Any

from protein_function_agent.app.config import AgentConfig
from protein_function_agent.models.schemas import ToolResult, ToolSpec
from protein_function_agent.tools.base import Tool
from protein_function_agent.tools.resolver import NCBI_EUTILS
from protein_function_agent.utils.http import request_json


class FetchLiteratureContextTool(Tool):
    spec = ToolSpec(
        name="fetch_literature_context",
        description="Fetch PubMed literature snippets for contextual enrichment only.",
        input_schema={"terms": "array"},
        output_schema={"papers": "array"},
    )

    def __init__(self, config: AgentConfig | None = None) -> None:
        self.config = config or AgentConfig.from_env()

    def run(self, **kwargs: Any) -> ToolResult:
        terms = [str(item) for item in kwargs.get("terms", []) if item]
        query = " OR ".join(f'"{term[:120]}"' for term in terms[:3])
        if not query:
            return ToolResult(name=self.spec.name, ok=False, content={}, error="terms are required")
        ids = self._search(query)
        papers = self._summaries(ids[:5]) if ids else []
        return ToolResult(
            name=self.spec.name,
            ok=bool(papers),
            content={"papers": papers, "query": query},
            error=None if papers else "no literature context found",
        )

    def _search(self, query: str) -> list[str]:
        params = {
            "db": "pubmed",
            "term": query,
            "retmode": "json",
            "retmax": 5,
            "tool": self.config.ncbi_tool,
            "email": self.config.ncbi_email,
            "api_key": self.config.ncbi_api_key,
        }
        try:
            data = request_json(f"{NCBI_EUTILS}/esearch.fcgi", params=params, config=self.config)
        except Exception:
            return []
        return list(data.get("esearchresult", {}).get("idlist", []))

    def _summaries(self, ids: list[str]) -> list[dict[str, Any]]:
        if not ids:
            return []
        params = {
            "db": "pubmed",
            "id": ",".join(ids),
            "retmode": "json",
            "tool": self.config.ncbi_tool,
            "email": self.config.ncbi_email,
            "api_key": self.config.ncbi_api_key,
        }
        try:
            data = request_json(f"{NCBI_EUTILS}/esummary.fcgi", params=params, config=self.config)
        except Exception:
            return []
        result = data.get("result", {})
        papers: list[dict[str, Any]] = []
        for paper_id in result.get("uids", []):
            item = result.get(paper_id, {})
            papers.append(
                {
                    "id": paper_id,
                    "title": item.get("title"),
                    "source": item.get("source"),
                    "pubdate": item.get("pubdate"),
                    "authors": [author.get("name") for author in item.get("authors", [])[:5]],
                    "url": f"https://pubmed.ncbi.nlm.nih.gov/{paper_id}/",
                }
            )
        return papers

