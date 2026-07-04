from __future__ import annotations

from pathlib import Path
import json
import re

from bioagent.config import Settings
from bioagent.databases import build_database_service
from bioagent.databases.schemas import EvidenceBundle
from bioagent.models import SourceRecord, to_jsonable
from bioagent.research.evidence_contract import EvidenceContract, build_evidence_contract, build_query_plan, query_is_broad
from bioagent.research.literature_connectors import NetworkIdentity, fetch_literature_sources
from bioagent.research.query_expansion import classify_facet_coverage, expand_facet_queries
from bioagent.research.source_quality import partition_sources_by_quality, source_evidence_quality


ACCESSION_PATTERN = re.compile(r"\b(?:[A-Z]{1,3}_\d+(?:\.\d+)?|[A-Z]{2,4}\d{5,}(?:\.\d+)?|[A-NR-Z][0-9][A-Z0-9]{3}[0-9])\b")
GENE_SYMBOL_PATTERN = re.compile(r"\b[A-Z][A-Z0-9-]{1,15}\b")
GENE_EXCLUSIONS = {
    "BLAST",
    "CDD",
    "DNA",
    "EGFR-STYLE",
    "FASTA",
    "HMMER",
    "INTERPRO",
    "MAFFT",
    "NCBI",
    "PFAM",
    "RNA",
    "RNA-SEQ",
    "SARS",
    "SEQ",
}
DESCRIPTOR_TERMS = (
    "canonical",
    "protein",
    "gene",
    "domain",
    "domains",
    "sequence",
    "similarity",
    "ortholog",
    "orthologs",
    "variation",
    "host",
    "range",
    "differential",
    "expression",
    "pathway",
    "enrichment",
    "evidence",
)
QUERY_STOPWORDS = {
    "a",
    "and",
    "against",
    "be",
    "by",
    "can",
    "combining",
    "compare",
    "could",
    "from",
    "for",
    "identify",
    "in",
    "is",
    "of",
    "online",
    "produce",
    "retrieve",
    "run",
    "summarize",
    "the",
    "to",
    "using",
    "with",
}


def build_literature_sources(
    topic: str,
    *,
    context: str | None = None,
    evidence_contract: EvidenceContract | None = None,
    settings: Settings | None = None,
) -> list[SourceRecord]:
    normalized = " ".join(topic.split())
    contract = evidence_contract or build_evidence_contract(normalized, context=context)
    query_plan = build_literature_query_plan(normalized, context=context, evidence_contract=contract)
    runnable = [item for item in query_plan if item.get("query") and not item.get("broad")]
    primary_query = str(runnable[0]["query"]) if runnable else normalized
    identity = NetworkIdentity.from_settings(settings)
    retrieval_settings = getattr(settings, "retrieval", None)
    target = max(1, int(getattr(retrieval_settings, "facet_target_resolved", 2) or 2))
    max_variants = max(1, int(getattr(retrieval_settings, "max_query_variants_per_facet", 4) or 4))
    expansion_on = bool(getattr(retrieval_settings, "facet_expansion_enabled", True))
    collected: list[SourceRecord] = []
    if not expansion_on:
        fallback = [{"query": primary_query, "role_id": "role-1"}]
        for item in runnable or fallback:
            query = str(item["query"])
            role_id = str(item.get("role_id", "role-1"))
            for source in fetch_literature_sources(query, max_results_per_connector=3, identity=identity):
                source.metadata["connector_query"] = query
                source.metadata["query_role_id"] = role_id
                source.metadata["query_variant"] = query
                collected.append(source)
    else:
        facets = runnable or [{"query": normalized, "role_id": "role-1", "required_terms": contract.required_terms[:8]}]
        for item in facets:
            role_id = str(item.get("role_id", "role-1"))
            primary = str(item["query"])
            required_terms = [str(term) for term in list(item.get("required_terms", []) or [])]
            variants = expand_facet_queries(primary, required_terms, max_variants=max_variants) or [primary]
            resolved_count = 0
            tried: list[str] = []
            blocked: list[dict[str, object]] = []
            facet_sources: list[SourceRecord] = []
            for variant in variants:
                tried.append(variant)
                fetched = fetch_literature_sources(variant, max_results_per_connector=3, identity=identity)
                for source in fetched:
                    source.metadata["connector_query"] = variant
                    source.metadata["query_role_id"] = role_id
                    source.metadata["query_variant"] = variant
                    status = str(source.metadata.get("resolution_status") or "")
                    if status == "resolved":
                        resolved_count += 1
                    elif status == "unavailable":
                        blocked.append(
                            {
                                "connector": source.database_name,
                                "failure": str(source.metadata.get("connector_failure") or "unknown"),
                                "http_status": source.metadata.get("http_status"),
                            }
                        )
                    facet_sources.append(source)
                if resolved_count >= target:
                    break
            facet_status = classify_facet_coverage(resolved_count, blocked, target_resolved=target)
            untried = [variant for variant in variants if variant not in tried]
            for source in facet_sources:
                source.metadata["facet_status"] = facet_status
                source.metadata["facet_variants_tried"] = list(tried)
                source.metadata["facet_variants_untried"] = list(untried)
            collected.extend(facet_sources)
    sources = _deduplicate_sources(collected)
    for source in sources:
        source.metadata["original_prompt"] = normalized
        source.metadata["derived_literature_queries"] = [str(item["query"]) for item in query_plan if item.get("query")]
        source.metadata["query_plan"] = query_plan
        source.metadata["relevance_query"] = str(source.metadata.get("connector_query") or primary_query)
        source.metadata["evidence_contract"] = contract.to_dict()
    return sources


def derive_literature_queries(topic: str, *, context: str | None = None) -> list[str]:
    plan = build_literature_query_plan(topic, context=context)
    return [str(item["query"]) for item in plan if item.get("query") and not item.get("broad")]


def build_literature_query_plan(
    topic: str,
    *,
    context: str | None = None,
    evidence_contract: EvidenceContract | None = None,
) -> list[dict[str, object]]:
    normalized = " ".join(topic.split())
    context_text = " ".join(str(context or "").split())
    combined = " ".join(part for part in (context_text, normalized) if part).strip()
    if not combined:
        return []

    accession = _first_accession(combined)
    gene = _first_gene_symbol(context_text) or _first_gene_symbol(normalized)
    organism = _organism_hint(context_text) or _organism_hint(normalized)
    descriptors = _descriptor_terms(context_text or normalized)

    contract = evidence_contract or build_evidence_contract(normalized, context=context_text)
    direct_target = accession or gene
    if direct_target and (context_text or len(contract.required_terms) <= 10):
        parts: list[str] = [direct_target]
        if organism:
            parts.append(organism)
        parts.extend(descriptors)
        compact = _dedupe_words(" ".join(parts))
        if compact:
            broad, reason = query_is_broad(compact, contract)
            return [
                {
                    "query": compact,
                    "role_id": "direct-target",
                    "broad": broad,
                    "broad_reason": reason,
                    "required_terms": [term for term in compact.split() if term],
                }
            ]
    plan = build_query_plan(contract)
    if plan:
        return plan
    compact = _compact_free_text_query(normalized)
    broad, reason = query_is_broad(compact, contract) if compact else (True, "empty_query")
    return [{"query": compact or normalized, "role_id": "free-text", "broad": broad, "broad_reason": reason, "required_terms": contract.required_terms[:8]}]


def build_database_evidence_bundle(topic: str, settings: Settings | None = None) -> EvidenceBundle:
    if settings is None:
        settings = Settings()
    service = build_database_service(settings)
    bundle = service.collect_database_evidence(topic)
    if bundle.source_records:
        return bundle
    if not settings.databases.seed_fallback:
        return bundle
    bundle.source_records = _seed_database_sources(topic)
    bundle.warnings.append("database_router_used_seed_fallback")
    return bundle


def build_database_sources(topic: str, settings: Settings | None = None) -> list[SourceRecord]:
    bundle = build_database_evidence_bundle(topic, settings=settings)
    if bundle.source_records:
        return bundle.source_records
    return _seed_database_sources(topic)


def _seed_database_sources(topic: str) -> list[SourceRecord]:
    normalized = " ".join(topic.split())
    slug = _slug(normalized)
    sources = [
        SourceRecord(
            source_id="S-101",
            url=f"https://www.ncbi.nlm.nih.gov/gene/?term={slug}",
            title=f"NCBI Gene search for {normalized}",
            authors=["NCBI"],
            year=2026,
            source_type="database",
            citation=f"NCBI Gene search for {normalized}.",
            notes="Placeholder database search seed. This is not a resolved database retrieval result.",
            source_tier="Tier 1",
            provider="NCBI",
            database_name="NCBI Gene",
            evidence_level="curated",
            normalized_query=normalized,
            retrieved_at="2026-01-01T00:00:00Z",
            metadata={"provider": "NCBI Gene", "seed_only": True, "resolution_status": "placeholder", "evidence_quality": "seed_placeholder"},
        ),
        SourceRecord(
            source_id="S-102",
            url=f"https://www.uniprot.org/uniprotkb?query={slug}",
            title=f"UniProt search for {normalized}",
            authors=["UniProt Consortium"],
            year=2026,
            source_type="database",
            citation=f"UniProt search for {normalized}.",
            notes="Placeholder database search seed. This is not a resolved database retrieval result.",
            source_tier="Tier 1",
            provider="UniProt Consortium",
            database_name="UniProt",
            evidence_level="curated",
            normalized_query=normalized,
            retrieved_at="2026-01-01T00:00:00Z",
            metadata={"provider": "UniProt", "seed_only": True, "resolution_status": "placeholder", "evidence_quality": "seed_placeholder"},
        ),
        SourceRecord(
            source_id="S-103",
            url=f"https://www.ensembl.org/Multi/Search/Results?q={slug}",
            title=f"Ensembl search for {normalized}",
            authors=["Ensembl"],
            year=2026,
            source_type="database",
            citation=f"Ensembl search for {normalized}.",
            notes="Placeholder database search seed. This is not a resolved database retrieval result.",
            source_tier="Tier 1",
            provider="Ensembl",
            database_name="Ensembl",
            evidence_level="curated",
            normalized_query=normalized,
            retrieved_at="2026-01-01T00:00:00Z",
            metadata={"provider": "Ensembl", "seed_only": True, "resolution_status": "placeholder", "evidence_quality": "seed_placeholder"},
        ),
    ]
    accessions = re.findall(r"\b(?:GSE\d+|PRJNA\d+|SRR\d+|P\d{5}|[A-Z]{1,3}_?\d{3,})\b", normalized, flags=re.IGNORECASE)
    for index, accession in enumerate(accessions, start=1):
        sources.append(
            SourceRecord(
                source_id=f"S-11{index}",
                url=f"https://www.ncbi.nlm.nih.gov/search/all/?term={accession}",
                title=f"NCBI accession lookup for {accession}",
                authors=["NCBI"],
                year=2026,
                source_type="database",
                citation=f"NCBI lookup for accession {accession}.",
                notes="Placeholder accession search seed derived from structured user input.",
                source_tier="Tier 1",
                provider="NCBI",
                database_name="NCBI",
                evidence_level="reference",
                normalized_query=normalized,
                accessions=[accession],
                retrieved_at="2026-01-01T00:00:00Z",
                metadata={"provider": "NCBI", "accession": accession, "seed_only": True, "resolution_status": "placeholder", "evidence_quality": "seed_placeholder"},
            )
        )
    return sources


def write_source_outputs(
    output_dir: str | Path,
    sources: list[SourceRecord],
    summaries: list[dict] | None = None,
    raw_results: list[dict] | None = None,
    route_plan: list[dict] | None = None,
) -> dict[str, str]:
    evidence_dir = Path(output_dir) / "evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    sources_path = evidence_dir / "sources.json"
    diagnostics_path = evidence_dir / "source_diagnostics.json"
    query_plan_path = evidence_dir / "query_plan.json"
    facet_coverage_path = evidence_dir / "facet_coverage.json"
    sources_path.write_text(json.dumps(to_jsonable(sources), indent=2), encoding="utf-8")
    diagnostics_path.write_text(json.dumps(to_jsonable(build_source_diagnostics(sources)), indent=2), encoding="utf-8")
    query_plan_path.write_text(json.dumps(to_jsonable(build_query_plan_diagnostics(sources)), indent=2), encoding="utf-8")
    facet_coverage_path.write_text(json.dumps(to_jsonable(build_facet_coverage_diagnostics(sources)), indent=2), encoding="utf-8")
    paths = {
        "sources": str(sources_path),
        "source_diagnostics": str(diagnostics_path),
        "query_plan": str(query_plan_path),
        "facet_coverage": str(facet_coverage_path),
    }
    if summaries is not None:
        summaries_path = evidence_dir / "source_summaries.json"
        summaries_path.write_text(json.dumps(to_jsonable(summaries), indent=2), encoding="utf-8")
        paths["source_summaries"] = str(summaries_path)
    if raw_results is not None:
        raw_path = evidence_dir / "database_raw_results.json"
        raw_path.write_text(json.dumps(to_jsonable(raw_results), indent=2), encoding="utf-8")
        paths["database_raw_results"] = str(raw_path)
    if route_plan is not None:
        route_path = evidence_dir / "route_plan.json"
        route_path.write_text(json.dumps(to_jsonable(route_plan), indent=2), encoding="utf-8")
        paths["route_plan"] = str(route_path)
    return paths


def build_source_diagnostics(sources: list[SourceRecord]) -> dict[str, object]:
    groups = partition_sources_by_quality(sources)
    quality_counts = {name: len(items) for name, items in groups.items()}
    counted_sources = [source.source_id for source in groups["resolved"]]
    rejected_sources: list[dict[str, object]] = []
    for source in sources:
        quality = source_evidence_quality(source)
        if quality == "resolved":
            continue
        metadata = dict(source.metadata or {})
        rejected_sources.append(
            {
                "source_id": source.source_id,
                "title": source.title,
                "reason": quality,
                "topic_relevance_status": metadata.get("topic_relevance_status"),
                "resolution_status": metadata.get("resolution_status"),
                "topic_relevance_score": metadata.get("topic_relevance_score"),
                "matched_topic_facets": metadata.get("matched_topic_facets", []),
                "covered_evidence_roles": metadata.get("covered_evidence_roles", []),
                "readiness_blockers": metadata.get("readiness_blockers", []),
                "connector_query": metadata.get("connector_query"),
            }
        )
    duplicates = [
        {"source_id": source.source_id, "deduplicated_source_ids": list(source.metadata.get("deduplicated_source_ids", []) or [])}
        for source in sources
        if source.metadata.get("deduplicated_source_ids")
    ]
    return {
        "source_count": len(sources),
        "quality_counts": quality_counts,
        "counted_sources": counted_sources,
        "rejected_sources": rejected_sources,
        "deduplicated_sources": duplicates,
    }


def build_query_plan_diagnostics(sources: list[SourceRecord]) -> dict[str, object]:
    for source in sources:
        raw_plan = source.metadata.get("query_plan") if isinstance(source.metadata, dict) else None
        if isinstance(raw_plan, list):
            return {"queries": raw_plan}
    return {"queries": []}


def build_facet_coverage_diagnostics(sources: list[SourceRecord]) -> dict[str, object]:
    by_role: dict[str, dict[str, object]] = {}
    for source in sources:
        role_id = str(source.metadata.get("query_role_id") or "")
        if not role_id:
            continue
        entry = by_role.setdefault(
            role_id,
            {
                "role_id": role_id,
                "status": str(source.metadata.get("facet_status") or "uncovered"),
                "variants_tried": list(source.metadata.get("facet_variants_tried", []) or []),
                "variants_untried": list(source.metadata.get("facet_variants_untried", []) or []),
                "resolved_count": 0,
                "blocked_connectors": [],
            },
        )
        status = str(source.metadata.get("resolution_status") or "")
        if status == "resolved":
            entry["resolved_count"] = int(entry["resolved_count"]) + 1
        elif status == "unavailable":
            blocked = list(entry["blocked_connectors"])
            blocked.append(
                {
                    "connector": source.database_name,
                    "failure": str(source.metadata.get("connector_failure") or "unknown"),
                    "http_status": source.metadata.get("http_status"),
                }
            )
            entry["blocked_connectors"] = blocked
    facets = list(by_role.values())
    summary = {
        "target_per_facet": None,
        "covered": sum(1 for facet in facets if facet["status"] == "covered"),
        "sparse": sum(1 for facet in facets if facet["status"] == "sparse"),
        "uncovered": sum(1 for facet in facets if facet["status"] == "uncovered"),
        "blocked_by_source": sum(1 for facet in facets if facet["status"] == "blocked_by_source"),
    }
    return {"facets": facets, "summary": summary}


def _deduplicate_sources(sources: list[SourceRecord]) -> list[SourceRecord]:
    selected: dict[str, SourceRecord] = {}
    ordered_keys: list[str] = []
    for source in sources:
        key = _dedupe_key(source)
        if not key:
            key = f"source:{source.source_id}"
        if key not in selected:
            selected[key] = source
            ordered_keys.append(key)
            continue
        current = selected[key]
        winner, rejected = _preferred_duplicate(current, source)
        prior_rejected = list(winner.metadata.get("deduplicated_source_ids", []) or [])
        if rejected.source_id not in prior_rejected:
            prior_rejected.append(rejected.source_id)
        for previous in list(current.metadata.get("deduplicated_source_ids", []) or []) + list(source.metadata.get("deduplicated_source_ids", []) or []):
            if previous != winner.source_id and previous not in prior_rejected:
                prior_rejected.append(previous)
        winner.metadata["deduplicated_source_ids"] = prior_rejected
        selected[key] = winner
    return [selected[key] for key in ordered_keys]


def _preferred_duplicate(left: SourceRecord, right: SourceRecord) -> tuple[SourceRecord, SourceRecord]:
    left_key = _source_preference_key(left)
    right_key = _source_preference_key(right)
    if right_key > left_key:
        return right, left
    return left, right


def _source_preference_key(source: SourceRecord) -> tuple[int, float, int]:
    quality_rank = {"resolved": 3, "resolved_off_topic": 2, "preview_only": 1, "seed_placeholder": 0}.get(source_evidence_quality(source), 0)
    type_rank = {"paper": 3, "database": 3, "preprint": 2, "website": 1}.get(source.source_type, 0)
    return (quality_rank, float(source.trust_score), type_rank)


def _dedupe_key(source: SourceRecord) -> str:
    metadata = dict(source.metadata or {})
    doi = str(metadata.get("doi") or "").strip().lower()
    if doi:
        return f"doi:{doi.removeprefix('https://doi.org/')}"
    accessions = [str(item).strip().lower() for item in list(source.accessions or metadata.get("accessions", []) or []) if str(item).strip()]
    if accessions:
        return f"accession:{accessions[0]}"
    normalized_title = re.sub(r"[^a-z0-9]+", " ", source.title.lower()).strip()
    if normalized_title:
        return f"title:{normalized_title}"
    return ""


def _slug(value: str) -> str:
    return re.sub(r"\s+", "+", value.strip())


def _first_accession(value: str) -> str | None:
    match = ACCESSION_PATTERN.search(value)
    return match.group(0) if match else None


def _first_gene_symbol(value: str) -> str | None:
    for match in GENE_SYMBOL_PATTERN.finditer(value):
        raw_token = match.group(0).strip()
        if raw_token.endswith("-"):
            continue
        if raw_token != raw_token.upper():
            continue
        token = raw_token.upper()
        if token in GENE_EXCLUSIONS:
            continue
        if token.startswith("RNA"):
            continue
        if any(char.isdigit() for char in token) or 3 <= len(token) <= 6:
            return token
    return None


def _organism_hint(value: str) -> str | None:
    lowered = value.lower()
    hits: list[str] = []
    if "homo sapiens" in lowered or "human" in lowered:
        hits.append("Homo sapiens")
    if "mus musculus" in lowered or "mouse" in lowered or "murine" in lowered:
        hits.append("Mus musculus")
    if "danio rerio" in lowered or "zebrafish" in lowered or "zebra fish" in lowered:
        hits.append("Danio rerio")
    if "sars-cov-2" in lowered or "sars cov 2" in lowered:
        hits.append("SARS-CoV-2")
    if len(set(hits)) == 1:
        return hits[0]
    return None


def _descriptor_terms(value: str) -> list[str]:
    lowered = re.sub(r"[/_-]+", " ", value.lower())
    terms: list[str] = []
    for term in DESCRIPTOR_TERMS:
        if re.search(rf"\b{re.escape(term)}\b", lowered):
            normalized = "domain" if term == "domains" else ("ortholog" if term == "orthologs" else term)
            if normalized not in terms:
                terms.append(normalized)
    return terms


def _compact_free_text_query(value: str) -> str:
    tokens = [
        token
        for token in re.findall(r"[A-Za-z0-9-]+", value)
        if len(token) >= 3 and token.lower() not in QUERY_STOPWORDS and token.upper() not in GENE_EXCLUSIONS
    ]
    return _dedupe_words(" ".join(tokens[:10]))


def _dedupe_words(value: str) -> str:
    seen: set[str] = set()
    words: list[str] = []
    for word in value.split():
        key = word.lower()
        if key in seen:
            continue
        seen.add(key)
        words.append(word)
    return " ".join(words).strip()
