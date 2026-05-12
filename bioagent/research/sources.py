from __future__ import annotations

from pathlib import Path
import json
import re

from bioagent.models import SourceRecord, to_jsonable


def build_literature_sources(topic: str) -> list[SourceRecord]:
    normalized = " ".join(topic.split())
    slug = _slug(normalized)
    year = 2026
    sources = [
        SourceRecord(
            source_id="S-001",
            url=f"https://pubmed.ncbi.nlm.nih.gov/?term={slug}",
            title=f"PubMed search results for {normalized}",
            authors=["NCBI"],
            year=year,
            source_type="database",
            citation=f"NCBI PubMed search for {normalized} ({year}).",
            notes="Primary literature search seed.",
            source_tier="Tier 1",
            metadata={"query": normalized, "provider": "PubMed"},
        ),
        SourceRecord(
            source_id="S-002",
            url=f"https://www.biorxiv.org/search/{slug}",
            title=f"bioRxiv search results for {normalized}",
            authors=["bioRxiv"],
            year=year,
            source_type="preprint",
            citation=f"bioRxiv search for {normalized} ({year}).",
            notes="Preprint search seed.",
            source_tier="Tier 2",
            metadata={"query": normalized, "provider": "bioRxiv"},
        ),
        SourceRecord(
            source_id="S-003",
            url=f"https://www.researchsquare.com/search?query={slug}",
            title=f"Research Square search results for {normalized}",
            authors=["Research Square"],
            year=year,
            source_type="preprint",
            citation=f"Research Square search for {normalized} ({year}).",
            notes="Fallback preprint search seed.",
            source_tier="Tier 2",
            metadata={"query": normalized, "provider": "Research Square"},
        ),
    ]
    return sources


def build_database_sources(topic: str) -> list[SourceRecord]:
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
            notes="Gene-centric database context.",
            source_tier="Tier 1",
            metadata={"provider": "NCBI Gene"},
        ),
        SourceRecord(
            source_id="S-102",
            url=f"https://www.uniprot.org/uniprotkb?query={slug}",
            title=f"UniProt search for {normalized}",
            authors=["UniProt Consortium"],
            year=2026,
            source_type="database",
            citation=f"UniProt search for {normalized}.",
            notes="Protein annotation context.",
            source_tier="Tier 1",
            metadata={"provider": "UniProt"},
        ),
        SourceRecord(
            source_id="S-103",
            url=f"https://www.ensembl.org/Multi/Search/Results?q={slug}",
            title=f"Ensembl search for {normalized}",
            authors=["Ensembl"],
            year=2026,
            source_type="database",
            citation=f"Ensembl search for {normalized}.",
            notes="Genome/transcript context.",
            source_tier="Tier 1",
            metadata={"provider": "Ensembl"},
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
                notes="Detected structured identifier from user input.",
                source_tier="Tier 1",
                metadata={"provider": "NCBI", "accession": accession},
            )
        )
    return sources


def write_source_outputs(output_dir: str | Path, sources: list[SourceRecord], summaries: list[dict] | None = None) -> dict[str, str]:
    evidence_dir = Path(output_dir) / "evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    sources_path = evidence_dir / "sources.json"
    sources_path.write_text(json.dumps(to_jsonable(sources), indent=2), encoding="utf-8")
    paths = {"sources": str(sources_path)}
    if summaries is not None:
        summaries_path = evidence_dir / "source_summaries.json"
        summaries_path.write_text(json.dumps(to_jsonable(summaries), indent=2), encoding="utf-8")
        paths["source_summaries"] = str(summaries_path)
    return paths


def _slug(value: str) -> str:
    return re.sub(r"\s+", "+", value.strip())
