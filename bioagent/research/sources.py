from __future__ import annotations

from pathlib import Path
import json
import re

from bioagent.config import Settings
from bioagent.databases import build_database_service
from bioagent.databases.schemas import EvidenceBundle
from bioagent.models import SourceRecord, to_jsonable
from bioagent.research.literature_connectors import fetch_literature_sources


def build_literature_sources(topic: str) -> list[SourceRecord]:
    normalized = " ".join(topic.split())
    return fetch_literature_sources(normalized)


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
    sources_path.write_text(json.dumps(to_jsonable(sources), indent=2), encoding="utf-8")
    paths = {"sources": str(sources_path)}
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


def _slug(value: str) -> str:
    return re.sub(r"\s+", "+", value.strip())
