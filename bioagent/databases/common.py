from __future__ import annotations

from typing import Any
import hashlib
import urllib.parse

from bioagent.databases.base import DatabaseConnector, QueryPlan, TaskContext, ValidationReport
from bioagent.databases.schemas import NormalizedResult, build_source_record
from bioagent.utils import safe_http_call


class SeededConnector(DatabaseConnector):
    provider: str = ""
    database_name: str = ""
    base_score: float = 0.1
    base_url: str = ""
    query_param: str = "query"
    citation_stub: str = ""
    source_note: str = ""
    source_tier: str = "Tier 1"
    trust_score: float = 0.85
    claim_template: str | None = None
    confidence: str = "medium"
    paper_section: str = "Methods"
    specialty: str | None = None
    routed_subreason: str | None = None
    overlap_group: str | None = None
    fallback_tier: str | None = None

    def __init__(self, settings) -> None:
        self.settings = settings

    def prepare_query(self, input_obj: TaskContext) -> QueryPlan:
        return QueryPlan(
            connector_name=self.name,
            query=input_obj.raw_input,
            normalized_query=input_obj.normalized_query or input_obj.raw_input,
            parameters={
                "task_intent": input_obj.task_intent,
                "biological_object": input_obj.biological_object,
                **({"routed_subreason": self.routed_subreason} if self.routed_subreason else {}),
                **({"overlap_group": self.overlap_group} if self.overlap_group else {}),
                **({"fallback_tier": self.fallback_tier} if self.fallback_tier else {}),
            },
            accepted_inputs=list(self.accepted_inputs),
            route_reason=f"{self.database_name} is a preferred source for {input_obj.task_intent}.",
        )

    def submit(self, query: QueryPlan) -> Any:
        payload = safe_http_call(self._fetch, query) or {"query": query.normalized_query, "seed_only": True}
        if isinstance(payload, dict):
            payload.setdefault("parameters", dict(query.parameters))
            payload.setdefault("route_reason", query.route_reason)
            payload.setdefault("route_confidence", query.confidence)
            payload.setdefault("fallback_tools", list(query.fallback_tools))
            payload.setdefault("risks", list(query.risks))
            if self.specialty:
                payload.setdefault("specialty", self.specialty)
            if self.overlap_group:
                payload.setdefault("overlap_group", self.overlap_group)
            if self.fallback_tier:
                payload.setdefault("fallback_tier", self.fallback_tier)
        return payload

    def parse(self, raw_result: Any) -> NormalizedResult:
        normalized_query = str(raw_result.get("query", ""))
        digest = hashlib.md5(f"{self.name}:{normalized_query}".encode("utf-8")).hexdigest()[:8]
        source = build_source_record(
            source_id=f"S-{self.name}-{digest}",
            provider=self.provider,
            database_name=self.database_name,
            title=f"{self.database_name} search for {normalized_query}",
            url=self.build_url(normalized_query),
            source_tier=self.source_tier,
            trust_score=self.trust_score,
            citation=f"{self.provider} {self.database_name} search for {normalized_query}.",
            notes=self.source_note,
            normalized_query=normalized_query,
            evidence_level=self.trust_level,
            accessions=list(raw_result.get("accessions", []) or []),
            retrieval_parameters=dict(raw_result.get("parameters", {}) or {}),
            version=raw_result.get("version"),
            metadata={
                **({key: value for key, value in raw_result.items() if key not in {"query"}}),
                **({"specialty": self.specialty} if self.specialty else {}),
                **({"overlap_group": self.overlap_group} if self.overlap_group else {}),
                **({"fallback_tier": self.fallback_tier} if self.fallback_tier else {}),
                "resolution_status": "placeholder" if raw_result.get("seed_only") else "resolved",
                "evidence_quality": "seed_placeholder" if raw_result.get("seed_only") else "resolved",
            },
        )
        claim_records = []
        if self.claim_template:
            claim_text = self.claim_template.format(query=normalized_query, database_name=self.database_name)
            claim_records.append(
                build_claim_record(
                    claim_id=f"C-{self.name}-{digest}",
                    claim=claim_text,
                    supporting_sources=[source.source_id],
                    contradicting_sources=list(raw_result.get("contradicting_sources", []) or []),
                    evidence_type=str(raw_result.get("claim_evidence_type", "database")),
                    confidence=str(raw_result.get("confidence", self.confidence)),
                    paper_section=str(raw_result.get("paper_section", self.paper_section)),
                    notes=str(raw_result.get("claim_notes", "")),
                )
            )
        return NormalizedResult(
            connector_name=self.name,
            query=normalized_query,
            source_records=[source],
            claim_records=claim_records,
            raw_payloads=[dict(raw_result)],
        )

    def normalize(self, parsed_result: NormalizedResult) -> NormalizedResult:
        return parsed_result

    def validate(self, result: NormalizedResult) -> ValidationReport:
        warnings = list(result.warnings)
        if result.raw_payloads:
            first = result.raw_payloads[0]
            if first.get("seed_only"):
                warnings.append("connector_used_structured_seed_fallback")
        return ValidationReport(valid=bool(result.source_records), warnings=warnings)

    def capability_metadata(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "provider": self.provider,
            "database_name": self.database_name,
            "supports": list(self.output_types),
            "input_types": list(self.accepted_inputs),
            "output_types": list(self.output_types),
            "trust_tier": self.trust_level,
            "preferred_for": [self.routed_subreason or self.database_name.lower().replace(" ", "_")],
            "fallback_for": [self.fallback_tier] if self.fallback_tier else [],
            "rate_limits": {},
            "requires_api_key": False,
            "resolution_mode": "seeded-http-wrapper",
        }

    def health_check(self) -> ValidationReport:
        sample = self.submit(
            QueryPlan(
                connector_name=self.name,
                query="TP53",
                normalized_query="TP53",
                parameters={"health_check": True},
                accepted_inputs=list(self.accepted_inputs),
            )
        )
        valid = isinstance(sample, dict) and bool(sample.get("query"))
        return ValidationReport(valid=valid, metadata={"connector": self.name, "sample_query": "TP53"})

    def build_url(self, normalized_query: str) -> str:
        return f"{self.base_url}{urllib.parse.quote_plus(normalized_query)}"

    def _fetch(self, query: QueryPlan) -> Any:
        return None


def safe_get_text(func, *args, **kwargs):
    return safe_http_call(func, *args, **kwargs)


def build_claim_record(
    *,
    claim_id: str,
    claim: str,
    supporting_sources: list[str],
    contradicting_sources: list[str] | None = None,
    evidence_type: str = "database",
    confidence: str = "medium",
    paper_section: str = "Methods",
    notes: str = "",
):
    from bioagent.models import ClaimRecord

    return ClaimRecord(
        claim_id=claim_id,
        claim=claim,
        supporting_sources=list(supporting_sources),
        contradicting_sources=list(contradicting_sources or []),
        evidence_type=evidence_type,
        confidence=confidence,
        paper_section=paper_section,
        notes=notes,
    )
