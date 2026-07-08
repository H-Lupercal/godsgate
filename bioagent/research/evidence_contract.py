from __future__ import annotations

from dataclasses import dataclass, field
import math
import re
from typing import Any

from bioagent.models import SourceRecord


GENERIC_MANUSCRIPT_TERMS = {
    "about",
    "and",
    "asking",
    "backed",
    "based",
    "cautious",
    "cited",
    "comparative",
    "computational",
    "database",
    "databases",
    "evidence",
    "find",
    "generate",
    "grounded",
    "literature",
    "manuscript",
    "notes",
    "online",
    "paper",
    "prioritizing",
    "produce",
    "report",
    "research",
    "review",
    "source",
    "sources",
    "study",
    "summarize",
    "table",
    "tables",
    "the",
    "using",
    "whether",
    "with",
    "write",
}

CONNECTOR_QUERY_TERMS = {
    "evidence",
    "lookup",
    "record",
    "resolved",
    "search",
}

METHOD_TERMS = {
    "accession",
    "allele",
    "blast",
    "count",
    "dataset",
    "domain",
    "expression",
    "gene",
    "genotype",
    "homolog",
    "lncrna",
    "matrix",
    "motif",
    "noncoding",
    "ortholog",
    "protein",
    "rna",
    "rnaseq",
    "sequence",
    "transcriptome",
    "variant",
    "workflow",
}


@dataclass
class EvidenceRole:
    role_id: str
    query: str
    required_terms: list[str]
    minimum_match_count: int
    broad: bool = False
    broad_reason: str = ""


@dataclass
class EvidenceContract:
    original_prompt: str
    context: str = ""
    required_terms: list[str] = field(default_factory=list)
    entities: list[str] = field(default_factory=list)
    organisms: list[str] = field(default_factory=list)
    concepts: list[str] = field(default_factory=list)
    methods: list[str] = field(default_factory=list)
    acronyms: list[str] = field(default_factory=list)
    evidence_roles: list[EvidenceRole] = field(default_factory=list)
    minimum_resolved_sources: int = 3
    minimum_covered_roles: int = 1

    def to_dict(self) -> dict[str, object]:
        return {
            "original_prompt": self.original_prompt,
            "context": self.context,
            "required_terms": list(self.required_terms),
            "entities": list(self.entities),
            "organisms": list(self.organisms),
            "concepts": list(self.concepts),
            "methods": list(self.methods),
            "acronyms": list(self.acronyms),
            "evidence_roles": [
                {
                    "role_id": role.role_id,
                    "query": role.query,
                    "required_terms": list(role.required_terms),
                    "minimum_match_count": role.minimum_match_count,
                    "broad": role.broad,
                    "broad_reason": role.broad_reason,
                }
                for role in self.evidence_roles
            ],
            "minimum_resolved_sources": self.minimum_resolved_sources,
            "minimum_covered_roles": self.minimum_covered_roles,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "EvidenceContract":
        roles = [
            EvidenceRole(
                role_id=str(item.get("role_id", "")),
                query=str(item.get("query", "")),
                required_terms=[str(term) for term in list(item.get("required_terms", []) or [])],
                minimum_match_count=int(item.get("minimum_match_count", 1) or 1),
                broad=bool(item.get("broad", False)),
                broad_reason=str(item.get("broad_reason", "")),
            )
            for item in list(raw.get("evidence_roles", []) or [])
            if isinstance(item, dict)
        ]
        return cls(
            original_prompt=str(raw.get("original_prompt", "")),
            context=str(raw.get("context", "")),
            required_terms=[str(term) for term in list(raw.get("required_terms", []) or [])],
            entities=[str(term) for term in list(raw.get("entities", []) or [])],
            organisms=[str(term) for term in list(raw.get("organisms", []) or [])],
            concepts=[str(term) for term in list(raw.get("concepts", []) or [])],
            methods=[str(term) for term in list(raw.get("methods", []) or [])],
            acronyms=[str(term) for term in list(raw.get("acronyms", []) or [])],
            evidence_roles=roles,
            minimum_resolved_sources=int(raw.get("minimum_resolved_sources", 3) or 3),
            minimum_covered_roles=int(raw.get("minimum_covered_roles", 1) or 1),
        )


def build_evidence_contract(topic: str, *, context: str | None = None, intent_contract: dict[str, Any] | None = None) -> EvidenceContract:
    original_prompt = " ".join(str(topic or "").split())
    context_text = " ".join(str(context or "").split())
    intent_queries = " ".join(str(item) for item in list((intent_contract or {}).get("classification_queries", []) or []))
    combined = " ".join(part for part in (context_text, original_prompt, intent_queries) if part).strip()
    required_terms = _dedupe(_important_terms(combined))
    entities = _dedupe(_entity_terms(combined))
    organisms = _dedupe(_organism_terms(combined))
    methods = [term for term in required_terms if term in METHOD_TERMS]
    concepts = [term for term in required_terms if term not in set(entities) | set(organisms) | set(methods)]
    acronyms = _dedupe([_normalize_token(token) for token in re.findall(r"\b[A-Z][A-Z0-9-]{1,8}\b", combined) if _normalize_token(token)])
    roles = _build_roles(original_prompt, context_text, required_terms)
    if not roles and required_terms:
        roles = [_role_from_terms("role-1", required_terms[:10])]
    return EvidenceContract(
        original_prompt=original_prompt,
        context=context_text,
        required_terms=required_terms,
        entities=entities,
        organisms=organisms,
        concepts=concepts,
        methods=methods,
        acronyms=acronyms,
        evidence_roles=roles,
        minimum_covered_roles=1 if len(roles) <= 2 else 2,
    )


def build_query_plan(contract: EvidenceContract) -> list[dict[str, object]]:
    if not contract.evidence_roles:
        query = " ".join(contract.required_terms[:8])
        broad, reason = query_is_broad(query, contract)
        return [{"query": query, "role_id": "role-1", "broad": broad, "broad_reason": reason, "required_terms": contract.required_terms[:8]}] if query else []
    plan: list[dict[str, object]] = []
    seen: set[str] = set()
    for role in contract.evidence_roles:
        query = _query_from_terms(role.required_terms)
        if not query or query in seen:
            continue
        seen.add(query)
        broad, reason = query_is_broad(query, contract)
        plan.append(
            {
                "query": query,
                "role_id": role.role_id,
                "broad": broad,
                "broad_reason": reason,
                "required_terms": list(role.required_terms),
            }
        )
    return plan


def query_is_broad(query: str, contract: EvidenceContract) -> tuple[bool, str]:
    query_terms = [term for term in _important_terms(query) if term not in CONNECTOR_QUERY_TERMS]
    if len(query_terms) < 2:
        return True, "too_few_topic_anchors"
    short_terms = [term for term in query_terms if len(term) <= 5 and term.isalnum()]
    if len(query_terms) <= 2 and short_terms and not any(term in contract.required_terms for term in query_terms if term not in short_terms):
        return True, "acronym_or_short_term_only"
    contract_terms = set(contract.required_terms)
    if contract_terms and len(contract_terms & set(query_terms)) < min(2, len(contract_terms)):
        return True, "query_terms_not_in_topic_contract"
    return False, ""


def assess_source_against_contract(
    source: SourceRecord,
    contract: EvidenceContract,
    *,
    connector_query: str | None = None,
) -> dict[str, object]:
    text_terms = set(_important_terms(_source_relevance_text(source, contract.original_prompt, connector_query=connector_query)))
    required_terms = set(contract.required_terms)
    matched_terms = sorted(required_terms & text_terms)
    role_audits: list[dict[str, object]] = []
    covered_roles: list[str] = []
    for role in contract.evidence_roles:
        role_terms = set(role.required_terms)
        matched_role_terms = sorted(role_terms & text_terms)
        covered = len(matched_role_terms) >= role.minimum_match_count
        role_audits.append(
            {
                "role_id": role.role_id,
                "query": role.query,
                "matched_terms": matched_role_terms,
                "missing_terms": sorted(role_terms - text_terms),
                "minimum_match_count": role.minimum_match_count,
                "covered": covered,
            }
        )
        if covered:
            covered_roles.append(role.role_id)
    query = connector_query or str((source.metadata or {}).get("relevance_query") or "")
    broad_query, broad_reason = query_is_broad(query, contract) if query else (False, "")
    query_terms = [term for term in _important_terms(query) if term not in CONNECTOR_QUERY_TERMS]
    short_query_terms = {term for term in query_terms if len(term) <= 5 and term not in set(contract.required_terms)}
    non_short_matches = [term for term in matched_terms if term not in short_query_terms and term not in set(contract.acronyms)]
    blockers: list[str] = []
    status = "relevant" if covered_roles else "off_topic"
    if broad_query:
        blockers.append("query_too_broad_for_readiness")
    if not covered_roles:
        blockers.append("source_topic_facets_missing")
    if short_query_terms and not covered_roles and len(non_short_matches) < 2:
        blockers.append("ambiguous_acronym_sources")
        status = "ambiguous_unresolved"
    role_score = 0.0
    if role_audits:
        role_score = max(
            (len(list(item["matched_terms"])) / max(1, len(list(next(role.required_terms for role in contract.evidence_roles if role.role_id == item["role_id"])))))
            for item in role_audits
        )
    term_score = len(matched_terms) / max(1, len(required_terms)) if required_terms else 0.0
    score = round(min(1.0, max(role_score, term_score)), 4)
    return {
        "score": score,
        "status": status,
        "matched_terms": matched_terms,
        "missing_terms": sorted(required_terms - text_terms),
        "covered_evidence_roles": covered_roles,
        "role_audits": role_audits,
        "readiness_blockers": blockers,
        "broad_query": broad_query,
        "broad_query_reason": broad_reason,
    }


def _build_roles(prompt: str, context: str, required_terms: list[str]) -> list[EvidenceRole]:
    text = " ".join(part for part in (context, prompt) if part).strip()
    segments = [segment.strip() for segment in re.split(r"[,.;?]|\s+-\s+|\b(?:prioritizing|including|such as)\b", text) if segment.strip()]
    roles: list[EvidenceRole] = []
    seen: set[tuple[str, ...]] = set()
    for segment in segments:
        terms = _important_terms(segment)
        if len(terms) < 3:
            continue
        selected = _dedupe(terms[:10])
        key = tuple(selected)
        if key in seen:
            continue
        seen.add(key)
        roles.append(_role_from_terms(f"role-{len(roles) + 1}", selected))
        if len(roles) >= 8:
            break
    if len(roles) == 1 and len(required_terms) > 10:
        for chunk_start in range(0, min(len(required_terms), 24), 8):
            chunk = required_terms[chunk_start : chunk_start + 8]
            if len(chunk) >= 3 and tuple(chunk) not in seen:
                roles.append(_role_from_terms(f"role-{len(roles) + 1}", chunk))
            if len(roles) >= 4:
                break
    return roles


def _role_from_terms(role_id: str, terms: list[str]) -> EvidenceRole:
    unique = _dedupe([term for term in terms if term not in GENERIC_MANUSCRIPT_TERMS])
    minimum = max(2, math.ceil(len(unique) * 0.45)) if len(unique) >= 3 else max(1, len(unique))
    query = _query_from_terms(unique)
    return EvidenceRole(role_id=role_id, query=query, required_terms=unique, minimum_match_count=minimum)


def _query_from_terms(terms: list[str]) -> str:
    return " ".join(_dedupe(terms)[:8])


def _important_terms(value: str) -> list[str]:
    terms: list[str] = []
    for token in re.findall(r"[A-Za-z0-9]+", value):
        normalized = _normalize_token(token)
        if not normalized:
            continue
        if normalized in GENERIC_MANUSCRIPT_TERMS:
            continue
        if len(normalized) < 3 and not any(char.isdigit() for char in normalized):
            continue
        terms.append(normalized)
    return _dedupe(terms)


def _entity_terms(value: str) -> list[str]:
    return [
        term
        for term in (_normalize_token(token) for token in re.findall(r"\b[A-Z][A-Z0-9-]{1,15}\b", value))
        if term and term not in GENERIC_MANUSCRIPT_TERMS
    ]


def _organism_terms(value: str) -> list[str]:
    terms: list[str] = []
    for genus, species in re.findall(r"\b([A-Z][a-z]{2,})\s+([a-z][a-z-]{2,})\b", value):
        terms.extend([_normalize_token(genus), _normalize_token(species)])
    return [term for term in _dedupe(terms) if term]


def _normalize_token(token: str) -> str:
    lowered = token.lower().strip("-_")
    replacements = {
        "lncrnas": "lncrna",
        "lncrna": "lncrna",
        "noncoding": "noncoding",
        "rnas": "rna",
        "rna-seq": "rnaseq",
        "rnaseq": "rnaseq",
        "domains": "domain",
        "homologs": "homolog",
        "orthologs": "ortholog",
        "variants": "variant",
    }
    if lowered in replacements:
        return replacements[lowered]
    if len(lowered) > 4 and lowered.endswith("ies"):
        return f"{lowered[:-3]}y"
    if len(lowered) > 4 and lowered.endswith("s") and not lowered.endswith(("ss", "sis", "ous", "us")):
        return lowered[:-1]
    return lowered


def _source_relevance_text(source: SourceRecord, original_prompt: str, *, connector_query: str | None = None) -> str:
    metadata = dict(source.metadata or {})
    fields = [
        source.title,
        source.notes,
        str(metadata.get("abstract", "")),
        str(metadata.get("evidence_snippet", "")),
        " ".join(source.accessions),
        str(metadata.get("doi", "")),
        str(metadata.get("pmid", "")),
    ]
    query_echoes = [original_prompt, connector_query or "", str(metadata.get("query", "")), str(metadata.get("relevance_query", ""))]
    cleaned: list[str] = []
    for source_field in fields:
        value = " ".join(str(source_field or "").split())
        lowered = value.lower()
        if not value:
            continue
        if any(echo and " ".join(echo.lower().split()) in lowered for echo in query_echoes):
            continue
        if any(phrase in lowered for phrase in ("resolved record for", "search for", "lookup for", "included as a literature discovery surface")):
            continue
        cleaned.append(value)
    return " ".join(cleaned)


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if not value or value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result
