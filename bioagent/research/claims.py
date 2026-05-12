from __future__ import annotations

from pathlib import Path
import csv
import json

from bioagent.models import ClaimRecord, ResearchPlan, SourceRecord, to_jsonable


def build_claims_matrix(
    plan: ResearchPlan,
    sources: list[SourceRecord],
    *,
    pipeline_used: bool,
) -> list[ClaimRecord]:
    source_ids = [source.source_id for source in sources[:3]]
    claims = [
        ClaimRecord(
            claim_id="C-001",
            claim=f"{plan.central_question} has enough literature context to support a focused manuscript introduction.",
            supporting_sources=source_ids[:2],
            evidence_type="literature",
            confidence="high",
            paper_section="Introduction",
        ),
        ClaimRecord(
            claim_id="C-002",
            claim="Primary databases can provide a structured evidence layer for methods and background framing.",
            supporting_sources=source_ids,
            evidence_type="database",
            confidence="medium",
            paper_section="Methods",
        ),
    ]
    if pipeline_used:
        claims.append(
            ClaimRecord(
                claim_id="C-003",
                claim="Godsgate pipeline outputs were incorporated only after the workflow determined they were necessary.",
                supporting_sources=[],
                evidence_type="pipeline_result",
                confidence="medium",
                paper_section="Results",
            )
        )
    else:
        claims.append(
            ClaimRecord(
                claim_id="C-003",
                claim="The workflow did not require sequence-level execution for the current topic and remained online-first.",
                supporting_sources=source_ids[:1],
                evidence_type="literature",
                confidence="medium",
                paper_section="Methods",
            )
        )
    claims.append(
        ClaimRecord(
            claim_id="C-004",
            claim="Limitations and novelty framing are explicitly preserved to avoid overstating the evidence base.",
            supporting_sources=source_ids[:1],
            evidence_type="literature",
            confidence="high",
            paper_section="Discussion",
        )
    )
    return claims


def write_claim_outputs(output_dir: str | Path, claims: list[ClaimRecord]) -> dict[str, str]:
    evidence_dir = Path(output_dir) / "evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    json_path = evidence_dir / "claims_matrix.json"
    csv_path = evidence_dir / "claims_matrix.csv"
    json_path.write_text(json.dumps(to_jsonable(claims), indent=2), encoding="utf-8")
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["claim_id", "claim", "supporting_sources", "evidence_type", "confidence", "paper_section", "notes"],
        )
        writer.writeheader()
        for claim in claims:
            writer.writerow(
                {
                    "claim_id": claim.claim_id,
                    "claim": claim.claim,
                    "supporting_sources": ";".join(claim.supporting_sources),
                    "evidence_type": claim.evidence_type,
                    "confidence": claim.confidence,
                    "paper_section": claim.paper_section,
                    "notes": claim.notes,
                }
            )
    return {"claims_json": str(json_path), "claims_csv": str(csv_path)}
