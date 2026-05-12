from __future__ import annotations

from pathlib import Path
import csv

from bioagent.models import ClaimRecord, SourceRecord


def generate_tables(output_dir: str | Path, sources: list[SourceRecord], claims: list[ClaimRecord]) -> list[str]:
    tables_dir = Path(output_dir) / "analysis" / "tables"
    tables_dir.mkdir(parents=True, exist_ok=True)
    sources_path = tables_dir / "table_1_sources.csv"
    claims_path = tables_dir / "table_2_claims.csv"
    with sources_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["source_id", "title", "source_type", "trust_score", "source_tier"])
        writer.writeheader()
        for source in sources:
            writer.writerow(
                {
                    "source_id": source.source_id,
                    "title": source.title,
                    "source_type": source.source_type,
                    "trust_score": source.trust_score,
                    "source_tier": source.source_tier,
                }
            )
    with claims_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["claim_id", "paper_section", "evidence_type", "confidence"])
        writer.writeheader()
        for claim in claims:
            writer.writerow(
                {
                    "claim_id": claim.claim_id,
                    "paper_section": claim.paper_section,
                    "evidence_type": claim.evidence_type,
                    "confidence": claim.confidence,
                }
            )
    return [str(sources_path), str(claims_path)]
