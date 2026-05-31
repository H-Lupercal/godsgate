from __future__ import annotations

import unittest

from bioagent.models import ClaimRecord, SectionDraft, SourceRecord
from bioagent.research.claims import build_claims_matrix
from bioagent.research.planning import build_research_plan
from bioagent.research.source_quality import source_evidence_quality
from bioagent.research.source_relevance import apply_source_relevance, score_source_relevance
from bioagent.research.novelty import build_novelty_claims
from bioagent.research.validators import (
    build_finish_validation_report,
    validate_claims,
    validate_evidence_quality,
    validate_methods,
    validate_reproducibility,
    validate_novelty,
    validate_results,
)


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

    def test_relevance_scoring_marks_reachable_off_topic_records_as_unresolved(self) -> None:
        source = _source("L-crossref-offtopic", source_type="paper", quality="resolved", database_name="Crossref")
        source.title = "Systematic discovery of recombinases for large DNA integration"
        source.metadata["abstract"] = "This paper describes genome engineering enzymes and cell line integration assays."

        score = score_source_relevance("CFTR conserved domains and cystic fibrosis evidence", source)
        apply_source_relevance("CFTR conserved domains and cystic fibrosis evidence", [source], threshold=0.2)

        self.assertLess(score, 0.2)
        self.assertEqual(source_evidence_quality(source), "resolved_off_topic")
        self.assertEqual(source.metadata["topic_relevance_status"], "off_topic")

    def test_relevance_scoring_ignores_resolver_query_echoes(self) -> None:
        query = "whether PHGDH dependency predicts serine starvation sensitivity in cancer cell lines"
        source = _source("L-crossref-query-echo", source_type="paper", quality="resolved", database_name="Crossref")
        source.title = "Mapping the Evidence on Metaverse Use in Cancer Control for Children and Adolescents"
        source.citation = f"Crossref resolved record for {query}."
        source.metadata["abstract"] = "Digital health services for pediatric oncology symptoms and metaverse interventions."
        source.metadata["evidence_snippet"] = "Digital health services for pediatric oncology symptoms."

        score = score_source_relevance(query, source)
        apply_source_relevance(query, [source], threshold=0.2)

        self.assertLess(score, 0.2)
        self.assertEqual(source_evidence_quality(source), "resolved_off_topic")

    def test_evidence_quality_requires_relevant_resolved_sources(self) -> None:
        off_topic = _source("L-openalex-offtopic", source_type="paper", quality="resolved_off_topic", database_name="OpenAlex")
        off_topic.metadata["topic_relevance_score"] = 0.03
        placeholder = _source("S-pfam-seed", source_type="database", quality="seed_placeholder", database_name="Pfam")

        check = validate_evidence_quality([off_topic, placeholder])

        self.assertFalse(check["passed"])
        self.assertEqual(check["relevant_resolved_source_count"], 0)
        self.assertEqual(check["off_topic_resolved_sources"], ["L-openalex-offtopic"])
        self.assertEqual(check["result_mode"], "incomplete_relevant_evidence")

    def test_evidence_quality_rejects_sparse_placeholder_dominated_evidence(self) -> None:
        relevant = _source("L-crossref-1", source_type="paper", quality="resolved", database_name="Crossref")
        placeholders = [
            _source(f"L-placeholder-{index}", source_type="paper", quality="seed_placeholder", database_name="PubMed")
            for index in range(6)
        ]

        check = validate_evidence_quality([relevant, *placeholders])

        self.assertFalse(check["passed"])
        self.assertEqual(check["relevant_resolved_source_count"], 1)
        self.assertEqual(check["result_mode"], "insufficient_relevant_evidence")
        self.assertIn("minimum_relevant_resolved_sources", check["readiness_blockers"])

    def test_claim_validation_rejects_off_topic_sources_as_support(self) -> None:
        off_topic = _source("L-openalex-offtopic", source_type="paper", quality="resolved_off_topic", database_name="OpenAlex")
        claim = ClaimRecord(
            claim_id="C-001",
            claim="CFTR source evidence supports the manuscript framing.",
            supporting_sources=["L-openalex-offtopic"],
        )

        check = validate_claims([claim], [off_topic])

        self.assertFalse(check["passed"])
        self.assertEqual(check["unsupported_claims"][0]["unresolved_sources"], ["L-openalex-offtopic"])

    def test_methods_validation_blocks_requested_pipeline_that_was_not_executed(self) -> None:
        sources = [_source("L-crossref-1", source_type="paper", quality="resolved", database_name="Crossref")]

        check = validate_methods(
            sources,
            [],
            execution_decision={
                "execution_mode": "literature_only",
                "needs_pipeline": False,
                "pipeline_mode": "always",
                "routing_reason": "forced_godsgate_for_general_request",
            },
        )

        self.assertFalse(check["passed"])
        self.assertIn("pipeline_requested_but_not_executed", check["readiness_blockers"])

    def test_methods_validation_blocks_seed_blast_databases_for_preprint_readiness(self) -> None:
        sources = [_source("L-crossref-1", source_type="paper", quality="resolved", database_name="Crossref")]

        check = validate_methods(
            sources,
            [],
            execution_decision={"execution_mode": "local_pipeline", "needs_pipeline": True, "analysis_subtype": "sequence", "branch": "sequence_pipeline_local"},
            capability_status={
                "blast_nt": {"metadata": {"scientific_quality": "seed", "sequence_count": 1}},
                "blast_nr": {"metadata": {"scientific_quality": "unknown", "is_tiny": True, "sequence_count": 1}},
            },
        )

        self.assertFalse(check["passed"])
        self.assertIn("blast_nt", check["non_publication_blast_databases"])
        self.assertIn("blast_nr", check["non_publication_blast_databases"])

    def test_methods_validation_accepts_remote_blast_fallback_for_sequence_readiness(self) -> None:
        sources = [_source("L-crossref-1", source_type="paper", quality="resolved", database_name="Crossref")]

        check = validate_methods(
            sources,
            [],
            execution_decision={"execution_mode": "local_pipeline", "needs_pipeline": True, "analysis_subtype": "sequence", "branch": "sequence_pipeline_local"},
            capability_status={
                "remote_blast": {"configured": True, "ready": True, "mode": "fallback"},
                "blast_nt": {"metadata": {"scientific_quality": "seed", "sequence_count": 1}},
                "blast_nr": {"metadata": {"scientific_quality": "unknown", "is_tiny": True, "sequence_count": 1}},
            },
        )

        self.assertTrue(check["passed"])
        self.assertEqual(check["non_publication_blast_databases"], [])

    def test_synthesis_novelty_passes_with_independent_resolved_sources(self) -> None:
        sources = [
            _source("L-pubmed-1", source_type="paper", quality="resolved", database_name="PubMed"),
            _source("L-europepmc-1", source_type="paper", quality="resolved", database_name="Europe PMC"),
            _source("D-uniprot-1", source_type="database", quality="resolved", database_name="UniProt"),
            _source("D-ensembl-1", source_type="database", quality="resolved", database_name="Ensembl"),
        ]

        claims = build_novelty_claims(
            "TP53 stress-response pathway synthesis",
            sources,
            novelty_mode="synthesis",
        )
        check = validate_novelty(
            claims,
            sources,
            novelty_mode="synthesis",
        )

        self.assertTrue(check["passed"])
        self.assertEqual(check["novelty_mode"], "synthesis")
        self.assertEqual(check["supported_novelty_type"], "synthesis_novelty")
        self.assertEqual(check["supported_claim_count"], 1)
        self.assertIn("testable", claims[0]["claim"].lower())

    def test_sequence_novelty_blocks_without_completed_similarity_evidence(self) -> None:
        sources = [
            _source("L-pubmed-1", source_type="paper", quality="resolved", database_name="PubMed"),
            _source("D-uniprot-1", source_type="database", quality="resolved", database_name="UniProt"),
            _source("D-ensembl-1", source_type="database", quality="resolved", database_name="Ensembl"),
        ]

        check = validate_novelty(
            [],
            sources,
            novelty_mode="sequence",
            execution_decision={"execution_mode": "local_pipeline", "branch": "sequence_pipeline_local", "analysis_subtype": "sequence"},
            analysis_summary={"mode": "local_pipeline", "top_hits": [], "errors": []},
        )

        self.assertFalse(check["passed"])
        self.assertIn("sequence_similarity_evidence_missing", check["readiness_blockers"])

    def test_results_validation_blocks_scaffold_markers_in_final_manuscript(self) -> None:
        sections = [
            SectionDraft(
                section_name="Results",
                content="## Results\n\nRequired evidence:\n- ranked_evidence\n\nMissing information or review notes:\n- Add stronger quantitative outputs.\n",
            )
        ]

        check = validate_results(sections, [], [])

        self.assertFalse(check["passed"])
        self.assertIn("Required evidence:", check["scaffold_markers"])
        self.assertIn("Missing information or review notes:", check["scaffold_markers"])

    def test_results_validation_blocks_sequence_novelty_language_without_sequence_backend(self) -> None:
        sections = [
            SectionDraft(
                section_name="Results",
                content="## Results\n\nThis previously unknown protein is absent from public databases and represents a novel sequence.",
            )
        ]

        check = validate_results(
            sections,
            [],
            [],
            execution_decision={"execution_mode": "local_pipeline", "branch": "sequence_pipeline_local", "analysis_subtype": "sequence"},
            analysis_summary={"mode": "local_pipeline", "top_hits": [], "errors": []},
        )

        self.assertFalse(check["passed"])
        self.assertIn("unsupported_sequence_novelty_language", check["readiness_blockers"])

    def test_dynamic_non_bulk_manifest_only_outputs_do_not_pass_results_or_methods(self) -> None:
        sources = [_source("L-crossref-1", source_type="paper", quality="resolved", database_name="Crossref")]
        analysis_summary = {
            "analysis_subtype": "biodiversity_assembly_annotation",
            "methods_provenance": {
                "analysis_subtype": "biodiversity_assembly_annotation",
                "input_files": {"assembly_fasta": "/tmp/assembly.fa"},
                "selected_server": "base",
                "workflow_id": "wf-assembly",
                "analysis_origin": "dynamic_workflow_manifest_only",
                "downloaded_outputs": {},
            },
            "artifacts": {"dynamic_manifest": "/tmp/dynamic_galaxy_output_manifest.json"},
        }

        methods = validate_methods(
            sources,
            [],
            execution_decision={"execution_mode": "galaxy_pipeline", "branch": "nonsequence_pipeline_biodiversity_dynamic"},
            analysis_summary=analysis_summary,
        )
        results = validate_results([SectionDraft("Results", "## Results\n\nManifest recorded.\n")], [], [], analysis_summary=analysis_summary)

        self.assertFalse(methods["passed"])
        self.assertIn("downloaded_outputs", methods["pipeline_methods_missing"])
        self.assertFalse(results["passed"])
        self.assertIn("manifest_only_dynamic_outputs", results["readiness_blockers"])

    def test_blocked_bulk_rnaseq_after_staging_does_not_report_staged_inputs_missing(self) -> None:
        sources = [_source("L-crossref-1", source_type="paper", quality="resolved", database_name="Crossref")]
        execution_decision = {
            "execution_mode": "blocked",
            "branch": "nonsequence_pipeline_bulk_rnaseq",
            "analysis_subtype": "bulk_rnaseq_count_matrix",
            "required_prerequisites": ["Galaxy server 'base' does not expose workflow 'bulk_rnaseq_count_matrix'."],
            "blocking_issues": ["Galaxy server 'base' does not expose workflow 'bulk_rnaseq_count_matrix'."],
        }
        analysis_summary = {
            "mode": "blocked_missing_prerequisites",
            "analysis_subtype": "bulk_rnaseq_count_matrix",
            "required_prerequisites": execution_decision["required_prerequisites"],
        }

        methods = validate_methods(
            sources,
            [],
            execution_decision=execution_decision,
            analysis_summary=analysis_summary,
        )
        results = validate_results(
            [SectionDraft("Results", "## Results\n\nPipeline execution was blocked before Galaxy submission.\n")],
            [],
            [],
            execution_decision=execution_decision,
            analysis_summary=analysis_summary,
        )

        self.assertFalse(methods["passed"])
        self.assertIn("pipeline_blocked_missing_prerequisites", methods["readiness_blockers"])
        self.assertEqual(methods["pipeline_methods_missing"], [])
        self.assertEqual(results["missing_analysis_artifacts"], [])

    def test_reproducibility_check_does_not_require_validation_report_before_it_is_written(self) -> None:
        with self.subTest("pre_validation_report_artifacts"):
            import tempfile
            from pathlib import Path

            with tempfile.TemporaryDirectory() as tempdir:
                root = Path(tempdir)
                (root / "evidence").mkdir()
                (root / "quality_checks").mkdir()
                (root / "state.json").write_text("{}", encoding="utf-8")
                (root / "evidence" / "sources.json").write_text("[]", encoding="utf-8")
                (root / "evidence" / "claims_matrix.json").write_text("[]", encoding="utf-8")
                (root / "evidence" / "novelty_claims.json").write_text("[]", encoding="utf-8")
                (root / "evidence" / "citation_map.json").write_text("{}", encoding="utf-8")

                check = validate_reproducibility(root)

                self.assertTrue(check["passed"])
                self.assertNotIn("validation_report", check["missing"])

    def test_finish_validation_summary_names_specific_readiness_blockers(self) -> None:
        relevant = _source("L-crossref-1", source_type="paper", quality="resolved", database_name="Crossref")
        placeholders = [
            _source(f"L-placeholder-{index}", source_type="paper", quality="seed_placeholder", database_name="PubMed")
            for index in range(6)
        ]
        evidence_check = validate_evidence_quality([relevant, *placeholders])
        methods_check = validate_methods([relevant], [], execution_decision={"execution_mode": "literature_only", "needs_pipeline": False})

        report = build_finish_validation_report(
            claim_check={"passed": True},
            citation_check={"passed": True},
            evidence_check=evidence_check,
            methods_check=methods_check,
            results_check={"passed": True},
            limitations_check={"passed": True},
            reproducibility_check={"passed": True},
            style_check={"passed": True, "drift_score": 0.0},
            converter_error=None,
        )

        self.assertFalse(report.passed)
        self.assertIn("minimum_relevant_resolved_sources", report.summary)
        self.assertIn("placeholder_dominated_evidence", report.summary)


if __name__ == "__main__":
    unittest.main()
