from __future__ import annotations

import json
from typing import Any

from protein_function_agent.models.schemas import Evidence, ToolCall, ToolResult, new_uuid


class EvidenceStore:
    def __init__(self) -> None:
        self._items: list[Evidence] = []
        self._fingerprints: set[str] = set()

    def all(self) -> list[Evidence]:
        return list(self._items)

    def by_type(self, entity_type: str) -> list[Evidence]:
        return [item for item in self._items if item.entity_type == entity_type]

    def add(
        self,
        *,
        source_type: str,
        source_name: str,
        retrieved_at: str,
        entity_type: str,
        content: dict[str, Any],
        relevance_score: float,
        provenance: dict[str, Any],
    ) -> Evidence:
        fingerprint = json.dumps(
            {
                "source_name": source_name,
                "entity_type": entity_type,
                "stable_id": content.get("id")
                or content.get("primary_id")
                or content.get("accession")
                or content.get("title")
                or content,
            },
            sort_keys=True,
            default=str,
        )
        existing = self._find_by_fingerprint(fingerprint)
        if existing is not None:
            return existing
        evidence = Evidence(
            evidence_id=new_uuid(),
            source_type=source_type,  # type: ignore[arg-type]
            source_name=source_name,
            retrieved_at=retrieved_at,
            entity_type=entity_type,  # type: ignore[arg-type]
            content=content,
            relevance_score=relevance_score,
            provenance=provenance,
        )
        self._items.append(evidence)
        self._fingerprints.add(fingerprint)
        return evidence

    def ingest_tool_result(self, call: ToolCall, result: ToolResult) -> list[Evidence]:
        if result.name == "run_homology_search" and result.content.get("hits"):
            metadata = result.content.get("search_metadata", {})
            provider = metadata.get("provider") or "NCBI BLAST"
            return [
                self.add(
                    source_type="tool",
                    source_name=str(provider),
                    retrieved_at=result.retrieved_at,
                    entity_type="sequence_hit",
                    content=hit,
                    relevance_score=max(0.1, 1.0 - (float(hit.get("rank", 1)) - 1.0) * 0.08),
                    provenance={
                        "tool": result.name,
                        "query": metadata.get("rid"),
                        "url": metadata.get("url"),
                        "provider": provider,
                        "search_strategy": metadata.get("search_strategy"),
                    },
                )
                for hit in result.content.get("hits", [])
            ]
        if not result.ok:
            return []
        if result.name == "classify_sequence":
            return [
                self.add(
                    source_type="analysis",
                    source_name=result.name,
                    retrieved_at=result.retrieved_at,
                    entity_type="classification",
                    content=result.content,
                    relevance_score=1.0,
                    provenance={"tool": result.name, "query": "raw_sequence"},
                )
            ]
        if result.name == "resolve_identifier":
            return [
                self.add(
                    source_type="database",
                    source_name=record.get("source", result.name),
                    retrieved_at=result.retrieved_at,
                    entity_type="resolution",
                    content=record,
                    relevance_score=max(0.1, 1.0 - (float(record.get("rank", 1)) - 1.0) * 0.12),
                    provenance={"tool": result.name, "query": call.arguments.get("identifier")},
                )
                for record in result.content.get("candidate_records", [])
            ]
        if result.name == "run_homology_search":
            return []
        if result.name == "run_domain_search":
            job = result.content.get("job", {})
            return [
                self.add(
                    source_type="tool",
                    source_name="InterProScan",
                    retrieved_at=result.retrieved_at,
                    entity_type="domain",
                    content=domain,
                    relevance_score=max(0.1, 1.0 - index * 0.04),
                    provenance={"tool": result.name, "query": job.get("job_id"), "url": job.get("url")},
                )
                for index, domain in enumerate(result.content.get("domains", []))
            ]
        if result.name == "fetch_annotation_context":
            return [
                self.add(
                    source_type="database",
                    source_name=annotation.get("source", "UniProtKB"),
                    retrieved_at=result.retrieved_at,
                    entity_type="annotation",
                    content=annotation,
                    relevance_score=max(0.1, 1.0 - (float(annotation.get("rank", 1)) - 1.0) * 0.1),
                    provenance={"tool": result.name, "query": call.arguments.get("entity_ids")},
                )
                for annotation in result.content.get("annotations", [])
            ]
        if result.name == "fetch_literature_context":
            return [
                self.add(
                    source_type="literature",
                    source_name="PubMed",
                    retrieved_at=result.retrieved_at,
                    entity_type="paper_context",
                    content=paper,
                    relevance_score=max(0.1, 0.55 - index * 0.04),
                    provenance={"tool": result.name, "query": result.content.get("query"), "url": paper.get("url")},
                )
                for index, paper in enumerate(result.content.get("papers", []))
            ]
        return [
            self.add(
                source_type="tool",
                source_name=result.name,
                retrieved_at=result.retrieved_at,
                entity_type="other",
                content=result.content,
                relevance_score=0.3,
                provenance={"tool": result.name, "query": call.arguments},
            )
        ]

    def _find_by_fingerprint(self, fingerprint: str) -> Evidence | None:
        if fingerprint not in self._fingerprints:
            return None
        for item in self._items:
            candidate = json.dumps(
                {
                    "source_name": item.source_name,
                    "entity_type": item.entity_type,
                    "stable_id": item.content.get("id")
                    or item.content.get("primary_id")
                    or item.content.get("accession")
                    or item.content.get("title")
                    or item.content,
                },
                sort_keys=True,
                default=str,
            )
            if candidate == fingerprint:
                return item
        return None
