from __future__ import annotations

from typing import Any

from protein_function_agent.models.schemas import (
    NormalizedInput,
    ResolvedEntity,
    SequenceClassification,
    ToolCall,
    ToolResult,
    TraceEvent,
    now_utc,
)
from protein_function_agent.services.evidence_service import EvidenceStore
from protein_function_agent.tools.registry import ToolRouter


class IdentificationService:
    def __init__(self, router: ToolRouter) -> None:
        self.router = router

    def identify(
        self,
        normalized: NormalizedInput,
        evidence: EvidenceStore,
        trace: list[TraceEvent],
    ) -> ResolvedEntity:
        if normalized.input_mode == "identifier":
            return self._identify_identifier(normalized, evidence, trace)
        return self._identify_sequence(normalized, evidence, trace)

    def _identify_identifier(
        self,
        normalized: NormalizedInput,
        evidence: EvidenceStore,
        trace: list[TraceEvent],
    ) -> ResolvedEntity:
        call = ToolCall(
            name="resolve_identifier",
            arguments={"identifier": normalized.normalized_value, "organism_hint": normalized.organism_hint},
            reason="Identifier inputs must be resolved before protein-centric inference.",
        )
        result = self.router.call(call.name, call.arguments)
        evidence.ingest_tool_result(call, result)
        _trace_tool(trace, "IDENTIFIED", call, result)
        candidates = result.content.get("candidate_records", []) if result.ok else []
        if not candidates:
            return ResolvedEntity(
                type="unknown",
                primary_id=normalized.normalized_value,
                organism=None,
                symbol=None,
                sequence_type="unknown",
                coding_status="uncertain",
                protein_sequence=None,
                nucleotide_sequence=None,
                is_partial=True,
                resolution_confidence=0.0,
                name=None,
                source=None,
            )
        candidate = _select_best_candidate(candidates)
        if candidate.get("protein_sequence"):
            return _entity_from_candidate(candidate)
        if candidate.get("nucleotide_sequence"):
            return self._entity_from_nucleotide_candidate(candidate, evidence, trace)
        return _entity_from_candidate(candidate)

    def _identify_sequence(
        self,
        normalized: NormalizedInput,
        evidence: EvidenceStore,
        trace: list[TraceEvent],
    ) -> ResolvedEntity:
        call = ToolCall(
            name="classify_sequence",
            arguments={"raw_sequence": normalized.normalized_value},
            reason="Raw sequence inputs must be classified and coding-plausibility checked.",
        )
        result = self.router.call(call.name, call.arguments)
        evidence.ingest_tool_result(call, result)
        _trace_tool(trace, "IDENTIFIED", call, result)
        if not result.ok:
            return ResolvedEntity(
                type="unknown",
                primary_id=normalized.input_id,
                organism=normalized.organism_hint,
                symbol=None,
                sequence_type="unknown",
                coding_status="uncertain",
                protein_sequence=None,
                nucleotide_sequence=normalized.normalized_value,
                is_partial=True,
                resolution_confidence=0.0,
                name=None,
                source="input",
            )
        classification = _classification_from_content(result.content)
        if classification.probable_type == "protein":
            return ResolvedEntity(
                type="sequence_fragment",
                primary_id=normalized.input_id,
                organism=normalized.organism_hint,
                symbol=None,
                sequence_type="protein",
                coding_status="coding",
                protein_sequence=classification.normalized_sequence,
                nucleotide_sequence=None,
                is_partial=bool(classification.warnings),
                resolution_confidence=0.75,
                name="raw protein sequence",
                source="input",
            )
        if classification.probable_type in {"dna", "rna"}:
            best = classification.translation_candidates[0] if classification.translation_candidates else None
            coding_status = _coding_status(classification.coding_plausibility)
            protein_sequence = best.protein_sequence if best and len(best.protein_sequence) >= 5 else None
            return ResolvedEntity(
                type="sequence_fragment",
                primary_id=normalized.input_id,
                organism=normalized.organism_hint,
                symbol=None,
                sequence_type=classification.probable_type,
                coding_status=coding_status,
                protein_sequence=protein_sequence,
                nucleotide_sequence=classification.normalized_sequence,
                is_partial=best.is_partial if best else True,
                resolution_confidence=round(max(0.1, classification.coding_plausibility), 4),
                name="translated coding sequence candidate" if protein_sequence else "raw nucleotide sequence",
                source="input",
            )
        return ResolvedEntity(
            type="unknown",
            primary_id=normalized.input_id,
            organism=normalized.organism_hint,
            symbol=None,
            sequence_type="unknown",
            coding_status="uncertain",
            protein_sequence=None,
            nucleotide_sequence=classification.normalized_sequence,
            is_partial=True,
            resolution_confidence=0.0,
            name=None,
            source="input",
        )

    def _entity_from_nucleotide_candidate(
        self,
        candidate: dict[str, Any],
        evidence: EvidenceStore,
        trace: list[TraceEvent],
    ) -> ResolvedEntity:
        call = ToolCall(
            name="classify_sequence",
            arguments={"raw_sequence": candidate["nucleotide_sequence"]},
            reason="Nucleotide records are translated before protein-function inference.",
        )
        result = self.router.call(call.name, call.arguments)
        evidence.ingest_tool_result(call, result)
        _trace_tool(trace, "IDENTIFIED", call, result)
        if not result.ok:
            return _entity_from_candidate(candidate)
        classification = _classification_from_content(result.content)
        best = classification.translation_candidates[0] if classification.translation_candidates else None
        entity = _entity_from_candidate(candidate)
        entity.protein_sequence = best.protein_sequence if best else None
        entity.coding_status = _coding_status(classification.coding_plausibility)
        entity.is_partial = best.is_partial if best else True
        entity.resolution_confidence = max(entity.resolution_confidence, classification.coding_plausibility)
        return entity


def _select_best_candidate(candidates: list[dict[str, Any]]) -> dict[str, Any]:
    return sorted(
        candidates,
        key=lambda item: (
            not bool(item.get("protein_sequence")),
            not bool(item.get("reviewed")),
            float(item.get("rank", 99)),
        ),
    )[0]


def _entity_from_candidate(candidate: dict[str, Any]) -> ResolvedEntity:
    has_protein = bool(candidate.get("protein_sequence"))
    has_nucleotide = bool(candidate.get("nucleotide_sequence"))
    sequence_type = "protein" if has_protein else candidate.get("sequence_type", "unknown")
    confidence = 0.85 if candidate.get("reviewed") else 0.7
    if not has_protein and not has_nucleotide:
        confidence = 0.4
    return ResolvedEntity(
        type=candidate.get("type", "unknown"),
        primary_id=candidate.get("primary_id") or "",
        organism=candidate.get("organism"),
        symbol=candidate.get("symbol"),
        sequence_type=sequence_type,
        coding_status=candidate.get("coding_status", "coding" if has_protein else "uncertain"),
        protein_sequence=candidate.get("protein_sequence"),
        nucleotide_sequence=candidate.get("nucleotide_sequence"),
        is_partial=False,
        resolution_confidence=confidence,
        name=candidate.get("name"),
        source=candidate.get("source"),
    )


def _classification_from_content(content: dict[str, Any]) -> SequenceClassification:
    return SequenceClassification(
        probable_type=content.get("probable_type", "unknown"),
        is_valid=bool(content.get("is_valid")),
        normalized_sequence=content.get("normalized_sequence", ""),
        coding_plausibility=float(content.get("coding_plausibility", 0.0)),
        warnings=list(content.get("warnings", [])),
        translation_candidates=[
            _candidate_from_mapping(item) for item in content.get("translation_candidates", [])
        ],
    )


def _candidate_from_mapping(item: dict[str, Any]):
    from protein_function_agent.models.schemas import TranslationCandidate

    return TranslationCandidate(
        frame=int(item.get("frame", 1)),
        strand=item.get("strand", "+"),
        protein_sequence=item.get("protein_sequence", ""),
        starts=int(item.get("starts", 0)),
        stops=int(item.get("stops", 0)),
        internal_stops=int(item.get("internal_stops", 0)),
        length_nt=int(item.get("length_nt", 0)),
        coding_score=float(item.get("coding_score", 0.0)),
        is_partial=bool(item.get("is_partial", True)),
    )


def _coding_status(plausibility: float) -> str:
    if plausibility >= 0.45:
        return "coding"
    if plausibility >= 0.2:
        return "uncertain"
    return "noncoding"


def _trace_tool(trace: list[TraceEvent], state: str, call: ToolCall, result: ToolResult) -> None:
    trace.append(
        TraceEvent(
            timestamp=now_utc(),
            state=state,
            event="tool_called",
            tool_name=call.name,
            parameters=_compact_parameters(call.arguments),
            summary=f"{call.name} {'succeeded' if result.ok else 'failed'}: {call.reason}",
            error=result.error,
        )
    )


def _compact_parameters(parameters: dict[str, Any]) -> dict[str, Any]:
    compacted = dict(parameters)
    for key in ("raw_sequence", "sequence", "protein_sequence"):
        value = compacted.get(key)
        if isinstance(value, str) and len(value) > 80:
            compacted[key] = f"{value[:40]}...{value[-20:]} ({len(value)} chars)"
    return compacted
