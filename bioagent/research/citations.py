from __future__ import annotations

from pathlib import Path
import json

from bioagent.models import CitationRecord, ClaimRecord, SourceRecord, to_jsonable


def build_citations(sources: list[SourceRecord], claims: list[ClaimRecord]) -> list[CitationRecord]:
    sections_by_source: dict[str, set[str]] = {}
    for claim in claims:
        for source_id in claim.supporting_sources:
            sections_by_source.setdefault(source_id, set()).add(claim.paper_section)
    records: list[CitationRecord] = []
    for source in sources:
        if source.source_id not in sections_by_source:
            continue
        author_stub = source.authors[0] if source.authors else "Unknown"
        bibtex = (
            f"@misc{{{source.source_id},\n"
            f"  author = {{{author_stub}}},\n"
            f"  title = {{{source.title}}},\n"
            f"  year = {{{source.year or 2026}}},\n"
            f"  url = {{{source.url}}}\n"
            f"}}\n"
        )
        records.append(
            CitationRecord(
                source_id=source.source_id,
                doi=str(source.metadata.get("doi")) if source.metadata.get("doi") else None,
                url=source.url,
                bibtex=bibtex,
                used_in_sections=sorted(sections_by_source.get(source.source_id, set())),
            )
        )
    return records


def write_citation_outputs(output_dir: str | Path, citations: list[CitationRecord]) -> dict[str, str]:
    manuscript_dir = Path(output_dir) / "manuscript"
    manuscript_dir.mkdir(parents=True, exist_ok=True)
    bib_path = manuscript_dir / "references.bib"
    json_path = manuscript_dir / "references.json"
    md_path = manuscript_dir / "references.md"
    bib_path.write_text("\n".join(item.bibtex.strip() for item in citations) + "\n", encoding="utf-8")
    json_path.write_text(json.dumps(to_jsonable(citations), indent=2), encoding="utf-8")
    md_path.write_text(
        "# References\n\n"
        + "\n".join(f"- {item.source_id}: {item.url or item.doi or 'no link available'}" for item in citations)
        + "\n",
        encoding="utf-8",
    )
    return {"references_bib": str(bib_path), "references_json": str(json_path), "references_md": str(md_path)}
