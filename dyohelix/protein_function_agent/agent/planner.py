from __future__ import annotations

import json
from typing import Any

from protein_function_agent.models.schemas import (
    Evidence,
    Hypothesis,
    ResolvedEntity,
    RunOptions,
    ToolCall,
)
from protein_function_agent.utils.http import request_text


class RuleBasedPlanner:
    """Deterministic V1 planner that keeps the control plane outside the LLM."""

    def plan(
        self,
        *,
        resolved_entity: ResolvedEntity,
        evidence: list[Evidence],
        hypotheses: list[Hypothesis],
        options: RunOptions,
        iteration: int,
        executed_tools: set[str],
    ) -> list[ToolCall]:
        if iteration >= options.max_iterations:
            return []
        if not resolved_entity.protein_sequence:
            return []
        evidence_types = {item.entity_type for item in evidence}
        if "sequence_hit" not in evidence_types and "run_homology_search" not in executed_tools:
            search_strategy = "blastp_fragment_nr_broad" if resolved_entity.is_partial else "blastp_swissprot_broad"
            return [
                ToolCall(
                    name="run_homology_search",
                    arguments={
                        "sequence": resolved_entity.protein_sequence,
                        "sequence_type": "protein",
                        "organism_scope": None,
                        "search_strategy": search_strategy,
                    },
                    reason=(
                        "Broad curated homology evidence is missing; start with fragment-aware search first."
                        if resolved_entity.is_partial
                        else "Broad curated homology evidence is missing; start with functional homologs before organism-specific refinement."
                    ),
                )
            ]
        if "domain" not in evidence_types and "run_domain_search" not in executed_tools:
            return [
                ToolCall(
                    name="run_domain_search",
                    arguments={"protein_sequence": resolved_entity.protein_sequence},
                    reason="Domain and motif evidence is needed to test mechanistic hypotheses.",
                )
            ]
        if "annotation" not in evidence_types and "fetch_annotation_context" not in executed_tools:
            entity_ids, names = _annotation_targets(resolved_entity, evidence)
            if entity_ids or names:
                return [
                    ToolCall(
                        name="fetch_annotation_context",
                        arguments={"entity_ids": entity_ids, "names": names},
                        reason="Curated annotation context is needed for the top matched entities.",
                    )
                ]
        if "paper_context" not in evidence_types and "fetch_literature_context" not in executed_tools:
            terms = _literature_terms(resolved_entity, evidence)
            if terms:
                return [
                    ToolCall(
                        name="fetch_literature_context",
                        arguments={"terms": terms},
                        reason="Literature can enrich context after primary evidence has been collected.",
                    )
                ]
        return []


class OllamaPlanner:
    """Optional local-LLM planner adapter.

    The returned action is still validated by the ToolRouter. This class is not
    used by default because the V1 deterministic planner is easier to test and
    keeps threshold/loop control outside the LLM.
    """

    def __init__(self, model: str, endpoint: str = "http://127.0.0.1:11434/api/generate") -> None:
        self.model = model
        self.endpoint = endpoint

    def plan(self, **kwargs: Any) -> list[ToolCall]:
        prompt = (
            "Return JSON with an actions array. Each action must contain name, arguments, and reason.\n"
            f"Context:\n{json.dumps(_planner_context(kwargs), default=str)[:8000]}"
        )
        try:
            text = request_text(
                self.endpoint,
                method="POST",
                data=json.dumps(
                    {
                        "model": self.model,
                        "prompt": prompt,
                        "stream": False,
                        "format": "json",
                    }
                ).encode("utf-8"),
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                attempts=1,
            )
            data = json.loads(text)
        except Exception:
            return RuleBasedPlanner().plan(**kwargs)
        raw = data.get("response") or data.get("message", {}).get("content") or "{}"
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return RuleBasedPlanner().plan(**kwargs)
        actions = parsed.get("actions", [])
        return [
            ToolCall(
                name=str(action.get("name")),
                arguments=dict(action.get("arguments", {})),
                reason=str(action.get("reason", "LLM-selected action")),
            )
            for action in actions
            if action.get("name")
        ]


def _annotation_targets(resolved_entity: ResolvedEntity, evidence: list[Evidence]) -> tuple[list[str], list[str]]:
    entity_ids: list[str] = []
    names: list[str] = []
    if resolved_entity.primary_id and resolved_entity.source == "UniProtKB":
        entity_ids.append(resolved_entity.primary_id)
    for item in sorted(evidence, key=lambda evidence_item: evidence_item.relevance_score, reverse=True):
        if item.entity_type == "sequence_hit":
            hit_id = item.content.get("accession") or item.content.get("id")
            name = item.content.get("name")
            if hit_id and hit_id not in entity_ids:
                entity_ids.append(hit_id)
            if name and name not in names:
                names.append(name)
    return entity_ids[:5], names[:5]


def _literature_terms(resolved_entity: ResolvedEntity, evidence: list[Evidence]) -> list[str]:
    terms: list[str] = []
    for item in evidence:
        if item.entity_type == "annotation" and item.content.get("name"):
            terms.append(str(item.content["name"]))
        if item.entity_type == "domain" and item.content.get("name"):
            terms.append(str(item.content["name"]))
    if resolved_entity.name:
        terms.append(resolved_entity.name)
    deduped: list[str] = []
    for term in terms:
        if term not in deduped:
            deduped.append(term)
    return deduped[:3]


def _planner_context(kwargs: dict[str, Any]) -> dict[str, Any]:
    return {
        "resolved_entity": kwargs.get("resolved_entity"),
        "evidence": kwargs.get("evidence"),
        "hypotheses": kwargs.get("hypotheses"),
        "options": kwargs.get("options"),
        "iteration": kwargs.get("iteration"),
        "executed_tools": list(kwargs.get("executed_tools", set())),
    }
