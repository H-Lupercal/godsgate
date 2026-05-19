from __future__ import annotations

import unittest

from bioagent.models import SourceRecord
from bioagent.research.claims import build_claims_matrix
from bioagent.research.planning import build_research_plan
from bioagent.research.validators import validate_claims, validate_methods


def _source(source_id: str, *, source_type: str, quality: str, database_name: str = "") -> SourceRecord:
    return SourceRecord(
        source_id=source_id,
        url=f"https://example.org/{source_id}",
        title=f"Source {source_id}",
        authors=["Godsgate"],
        year=2026,
        source_type=source_type,
        trust_score=0.9,
        citation=f"Citation for {source_id}.",
        notes="",
        source_tier="Tier 1",
        provider=database_name or "Crossref",
        database_name=database_name,
        evidence_level="metadata",
        normalized_query="TP53",
        retrieved_at="2026-01-01T00:00:00Z",
        metadata={"evidence_quality": quality, "resolution_status": "resolved" if quality == "resolved" else "placeholder", "version": "current"},
    )


class ResearchValidationTests(unittest.TestCase):
    def test_claim_matrix_supports_methods_claim_with_resolved_literature_when_databases_are_degraded(self) -> None:
        sources = [
            _source("L-crossref-1", source_type="paper", quality="resolved", database_name="Crossref"),
            _source("L-openalex-1", source_type="website", quality="resolved", database_name="OpenAlex"),
            _source("S-pfam-seed", source_type="database", quality="seed_placeholder", database_name="Pfam"),
        ]

        claims = build_claims_matrix(build_research_plan("TP53 domain evidence"), sources, pipeline_used=False)
        check = validate_claims(claims, sources)

        self.assertTrue(check["passed"])
        methods_claim = next(claim for claim in claims if claim.claim_id == "C-002")
        self.assertTrue(methods_claim.supporting_sources)

    def test_methods_validation_allows_resolved_sources_with_degraded_placeholders(self) -> None:
        sources = [
            _source("L-crossref-1", source_type="paper", quality="resolved", database_name="Crossref"),
            _source("S-pfam-seed", source_type="database", quality="seed_placeholder", database_name="Pfam"),
        ]

        check = validate_methods(sources, [], execution_decision={"execution_mode": "literature_only", "needs_pipeline": False})

        self.assertTrue(check["passed"])
        self.assertEqual(check["degraded_source_count"], 1)


if __name__ == "__main__":
    unittest.main()
