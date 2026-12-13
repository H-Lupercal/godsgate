from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bioagent.config import RetrievalSettings, Settings
from bioagent.models import SourceRecord
from bioagent.research.evidence_contract import EvidenceContract, EvidenceRole
from bioagent.research.sources import build_facet_coverage_diagnostics, build_literature_sources, write_source_outputs


class FacetedRetrievalTests(unittest.TestCase):
    def test_facet_expansion_retries_early_stops_and_classifies_coverage(self) -> None:
        settings = Settings(retrieval=RetrievalSettings(max_query_variants_per_facet=4, facet_target_resolved=2))
        calls: list[str] = []

        def fake_fetch(query: str, **kwargs) -> list[SourceRecord]:
            calls.append(query)
            if query == "anti-phage defense system":
                return [_source("covered-1", query), _source("covered-2", query)]
            if query == "rna-seq knockout response":
                return [_source("retry-placeholder", query, status="placeholder", database_name="Crossref")]
            if query in {"rna seq knockout response", "rnaseq knockout response", "transcriptome knockout response"}:
                return [_source("retry-1", query), _source("retry-2", query)]
            if "blocked" in query:
                return [
                    _source(
                        "blocked-openalex",
                        query,
                        status="unavailable",
                        database_name="OpenAlex",
                        connector_failure="access_denied",
                        http_status=401,
                    )
                ]
            if "quiet" in query:
                return [_source("quiet-placeholder", query, status="placeholder", database_name="Europe PMC")]
            return [_source("fallback-placeholder", query, status="placeholder", database_name="Crossref")]

        with patch("bioagent.research.sources.fetch_literature_sources", side_effect=fake_fetch):
            sources = build_literature_sources(
                "anti-phage defense system transcriptome knockout response",
                evidence_contract=_contract(),
                settings=settings,
            )

        by_role = _by_role(sources)
        self.assertEqual(by_role["covered"]["facet_status"], "covered")
        self.assertEqual(by_role["covered"]["facet_variants_tried"], ["anti-phage defense system"])
        self.assertGreater(len(by_role["covered"]["facet_variants_untried"]), 0)
        self.assertEqual(by_role["retry"]["facet_status"], "covered")
        self.assertGreaterEqual(len(by_role["retry"]["facet_variants_tried"]), 2)
        self.assertEqual(by_role["blocked"]["facet_status"], "blocked_by_source")
        self.assertEqual(by_role["uncovered"]["facet_status"], "uncovered")

        diagnostics = build_facet_coverage_diagnostics(sources)
        self.assertEqual(diagnostics["summary"]["covered"], 2)
        self.assertEqual(diagnostics["summary"]["blocked_by_source"], 1)
        self.assertEqual(diagnostics["summary"]["uncovered"], 1)
        blocked = next(item for item in diagnostics["facets"] if item["role_id"] == "blocked")
        self.assertEqual(blocked["blocked_connectors"][0]["connector"], "OpenAlex")
        self.assertEqual(blocked["blocked_connectors"][0]["failure"], "access_denied")
        self.assertLessEqual(len(calls), 4 * settings.retrieval.max_query_variants_per_facet)

        with tempfile.TemporaryDirectory() as tempdir:
            paths = write_source_outputs(Path(tempdir), sources)
            written = json.loads(Path(paths["facet_coverage"]).read_text(encoding="utf-8"))

        self.assertEqual(written["summary"]["covered"], 2)

    def test_facet_expansion_flag_off_uses_one_query_per_role(self) -> None:
        settings = Settings(retrieval=RetrievalSettings(facet_expansion_enabled=False))
        calls: list[str] = []

        def fake_fetch(query: str, **kwargs) -> list[SourceRecord]:
            calls.append(query)
            return [_source(f"legacy-{len(calls)}", query)]

        with patch("bioagent.research.sources.fetch_literature_sources", side_effect=fake_fetch):
            sources = build_literature_sources(
                "anti-phage defense system transcriptome knockout response",
                evidence_contract=_contract(),
                settings=settings,
            )

        self.assertEqual(
            calls,
            [
                "anti-phage defense system",
                "rna-seq knockout response",
                "phage blocked source",
                "transcriptome quiet evidence",
            ],
        )
        self.assertEqual({source.metadata["query_variant"] for source in sources}, set(calls))
        self.assertTrue(all(source.metadata["query_role_id"] for source in sources))


def _contract() -> EvidenceContract:
    return EvidenceContract(
        original_prompt="anti-phage defense system transcriptome knockout response",
        required_terms=[
            "anti-phage",
            "defense",
            "system",
            "rna-seq",
            "knockout",
            "response",
            "phage",
            "blocked",
            "transcriptome",
            "quiet",
        ],
        evidence_roles=[
            EvidenceRole("covered", "anti-phage defense system", ["anti-phage", "defense", "system"], 2),
            EvidenceRole("retry", "rna-seq knockout response", ["rna-seq", "knockout", "response"], 2),
            EvidenceRole("blocked", "phage blocked source", ["phage", "blocked", "source"], 2),
            EvidenceRole("uncovered", "transcriptome quiet evidence", ["transcriptome", "quiet", "evidence"], 2),
        ],
        minimum_covered_roles=2,
    )


def _source(
    source_id: str,
    query: str,
    *,
    status: str = "resolved",
    database_name: str = "PubMed",
    connector_failure: str | None = None,
    http_status: int | None = None,
) -> SourceRecord:
    metadata = {
        "resolution_status": status,
        "evidence_quality": "resolved" if status == "resolved" else "source_unavailable" if status == "unavailable" else "seed_placeholder",
    }
    if connector_failure:
        metadata["connector_failure"] = connector_failure
    if http_status is not None:
        metadata["http_status"] = http_status
    return SourceRecord(
        source_id=f"L-{source_id}",
        url=f"https://example.org/{source_id}",
        title=f"{source_id} evidence for {query}",
        source_type="paper",
        provider=database_name,
        database_name=database_name,
        metadata=metadata,
    )


def _by_role(sources: list[SourceRecord]) -> dict[str, dict[str, object]]:
    by_role: dict[str, dict[str, object]] = {}
    for source in sources:
        role_id = str(source.metadata.get("query_role_id") or "")
        by_role.setdefault(role_id, dict(source.metadata))
    return by_role


if __name__ == "__main__":
    unittest.main()
