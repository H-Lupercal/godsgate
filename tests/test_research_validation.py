from __future__ import annotations

import unittest

from bioagent.models import BlastHit, ClaimRecord, SectionDraft, SourceRecord
from bioagent.research.claims import build_claims_matrix
from bioagent.research.evidence_contract import build_evidence_contract
from bioagent.research.planning import build_research_plan
from bioagent.research.source_quality import source_evidence_quality
from bioagent.research.source_relevance import apply_source_relevance, score_source_relevance
from bioagent.research.novelty import assess_novelty, build_novelty_claims, sequence_similarity_evidence_available
from bioagent.research.intent_contract import ManuscriptIntentContract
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
    def test_assess_novelty_labels_scope_limited_unrequested_searches(self) -> None:
        assessment = assess_novelty(
            novelty_required=False,
            answer_ready=True,
            pipeline_execution_blocked=False,
            novelty_blockers=[],
            novelty_mode="sequence",
            search_space_limited=True,
        )

        self.assertEqual(assessment["novelty_assessed"], "candidate_within_scope")
        self.assertEqual(assessment["requirements_to_establish"], [])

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

    def test_relevance_scoring_demotes_generic_homo_sapiens_metadata_when_target_gene_is_absent(self) -> None:
        source = _source("L-crossref-homo-sapiens", source_type="website", quality="resolved", database_name="Crossref")
        source.title = "Fossil evidence of the oldest Homo sapiens in Europe"
        source.metadata["abstract"] = ""
        source.metadata["evidence_snippet"] = "Crossref citation metadata for Homo sapiens."

        score = score_source_relevance("CFH Homo sapiens domain sequence evidence", source)
        apply_source_relevance("CFH Homo sapiens domain sequence evidence", [source], threshold=0.2)

        self.assertLess(score, 0.2)
        self.assertEqual(source_evidence_quality(source), "resolved_off_topic")
        self.assertEqual(source.metadata["topic_relevance_status"], "off_topic")

    def test_relevance_uses_full_evidence_contract_instead_of_reduced_query(self) -> None:
        prompt = (
            "Using online literature on plant desiccation-induced long non-coding RNAs, "
            "write a comparative review asking whether analogous lncRNAs in Dudleya setchellii "
            "could participate in chloroplast protection, abscisic-acid signaling, and stress memory."
        )
        contract = build_evidence_contract(prompt)
        source = _source("L-crossref-aba-autism", source_type="website", quality="resolved", database_name="Crossref")
        source.title = "Evidence Based ABA Interventions for Autism Across School and Home"
        source.metadata["abstract"] = "Applied behavior analysis interventions can improve learning outcomes for people with autism."
        source.metadata["relevance_query"] = "ABA evidence"

        score = score_source_relevance("ABA evidence", source, evidence_contract=contract)
        apply_source_relevance(prompt, [source], evidence_contract=contract, threshold=0.2)

        self.assertLess(score, 0.2)
        self.assertEqual(source_evidence_quality(source), "resolved_off_topic")
        self.assertEqual(source.metadata["topic_relevance_status"], "ambiguous_unresolved")
        self.assertIn("ambiguous_acronym_sources", source.metadata["readiness_blockers"])

    def test_evidence_quality_requires_topic_role_coverage_not_only_resolved_count(self) -> None:
        prompt = (
            "Do plant desiccation-induced long non-coding RNAs plausibly participate in "
            "abscisic-acid signaling and stress memory?"
        )
        contract = build_evidence_contract(prompt)
        sources = []
        for index in range(3):
            source = _source(f"L-aba-{index}", source_type="paper", quality="resolved", database_name="Europe PMC")
            source.title = "Endogenous ABA maintains shoot growth in tomato independently of water balance"
            source.metadata["abstract"] = "Abscisic acid and ethylene influence tomato shoot growth under controlled humidity."
            apply_source_relevance(prompt, [source], evidence_contract=contract)
            sources.append(source)

        check = validate_evidence_quality(sources, evidence_contract=contract)

        self.assertFalse(check["passed"])
        self.assertIn("evidence_role_coverage_missing", check["readiness_blockers"])
        self.assertIn("source_topic_facets_missing", check["readiness_blockers"])

    def test_evidence_quality_passes_when_sources_cover_required_topic_facets(self) -> None:
        prompt = "Does APOE epsilon 4 genotype increase late-onset Alzheimer disease risk?"
        contract = build_evidence_contract(prompt)
        titles = [
            "APOE epsilon4 genotype and late-onset Alzheimer disease risk",
            "Apolipoprotein E e4 allele modifies Alzheimer disease susceptibility",
            "Genetic association evidence links APOE epsilon 4 to Alzheimer dementia risk",
        ]
        sources = []
        for index, title in enumerate(titles):
            source = _source(f"L-apoe-{index}", source_type="paper", quality="resolved", database_name="PubMed")
            source.title = title
            source.metadata["abstract"] = "APOE epsilon 4 genotype is associated with increased late-onset Alzheimer disease risk."
            apply_source_relevance(prompt, [source], evidence_contract=contract)
            sources.append(source)

        check = validate_evidence_quality(sources, evidence_contract=contract)

        self.assertTrue(check["passed"])
        self.assertGreaterEqual(check["covered_evidence_role_count"], 1)

    def test_evidence_quality_ignores_placeholder_facet_flags_when_resolved_roles_cover_contract(self) -> None:
        contract = build_evidence_contract("Does PCSK9 inhibition lower LDL cholesterol?")
        contract.minimum_covered_roles = 2
        resolved = [
            _source("L-pcsk9-1", source_type="paper", quality="resolved", database_name="PubMed"),
            _source("L-pcsk9-2", source_type="paper", quality="resolved", database_name="Europe PMC"),
            _source("L-pcsk9-3", source_type="paper", quality="resolved", database_name="OpenAlex"),
        ]
        resolved[0].metadata["covered_evidence_roles"] = ["pcsk9_ldl"]
        resolved[1].metadata["covered_evidence_roles"] = ["inhibition_outcomes"]
        resolved[2].metadata["covered_evidence_roles"] = ["pcsk9_ldl", "inhibition_outcomes"]
        placeholders = [
            _source("D-ncbi-gene-wrapper", source_type="database", quality="seed_placeholder", database_name="NCBI Gene"),
            _source("D-uniprot-wrapper", source_type="database", quality="seed_placeholder", database_name="UniProt"),
        ]
        for source in placeholders:
            source.metadata["readiness_blockers"] = ["source_topic_facets_missing"]

        check = validate_evidence_quality([*resolved, *placeholders], evidence_contract=contract)

        self.assertTrue(check["passed"])
        self.assertNotIn("source_topic_facets_missing", check["readiness_blockers"])
        self.assertEqual(check["source_topic_facets_missing"], ["D-ncbi-gene-wrapper", "D-uniprot-wrapper"])

    def test_evidence_quality_keeps_placeholder_dominance_blocker_with_role_coverage(self) -> None:
        contract = build_evidence_contract("Does PCSK9 inhibition lower LDL cholesterol?")
        contract.minimum_covered_roles = 2
        resolved = [
            _source("L-pcsk9-1", source_type="paper", quality="resolved", database_name="PubMed"),
            _source("L-pcsk9-2", source_type="paper", quality="resolved", database_name="Europe PMC"),
            _source("L-pcsk9-3", source_type="paper", quality="resolved", database_name="OpenAlex"),
        ]
        resolved[0].metadata["covered_evidence_roles"] = ["pcsk9_ldl"]
        resolved[1].metadata["covered_evidence_roles"] = ["inhibition_outcomes"]
        resolved[2].metadata["covered_evidence_roles"] = ["pcsk9_ldl", "inhibition_outcomes"]
        placeholders = [
            _source(f"D-placeholder-{index}", source_type="database", quality="seed_placeholder", database_name="NCBI Gene")
            for index in range(5)
        ]
        for source in placeholders:
            source.metadata["readiness_blockers"] = ["source_topic_facets_missing"]

        check = validate_evidence_quality([*resolved, *placeholders], evidence_contract=contract)

        self.assertFalse(check["passed"])
        self.assertIn("placeholder_dominated_evidence", check["readiness_blockers"])
        self.assertNotIn("source_topic_facets_missing", check["readiness_blockers"])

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

    def test_claim_validation_requires_claim_source_topic_alignment(self) -> None:
        contract = build_evidence_contract("Summarize CFTR domain evidence in cystic fibrosis.")
        source = _source("L-apoe", source_type="paper", quality="resolved", database_name="PubMed")
        source.title = "APOE epsilon4 genotype and late-onset Alzheimer disease risk"
        source.metadata["abstract"] = "APOE epsilon 4 genotype modifies Alzheimer disease risk."
        apply_source_relevance("Summarize CFTR domain evidence in cystic fibrosis.", [source], evidence_contract=contract)
        claim = ClaimRecord(
            claim_id="C-001",
            claim="CFTR domain evidence supports cystic fibrosis mechanism framing.",
            supporting_sources=["L-apoe"],
            contradicting_sources=[],
            evidence_type="literature",
            confidence="high",
            paper_section="Results",
        )

        check = validate_claims([claim], [source], evidence_contract=contract)

        self.assertFalse(check["passed"])
        self.assertIn("claim_source_alignment_missing", check["readiness_blockers"])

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

    def test_methods_validation_blocks_remote_capability_without_completed_search(self) -> None:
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

        self.assertFalse(check["passed"])
        self.assertIn("blast_nt", check["non_publication_blast_databases"])
        self.assertIn("blast_nr", check["non_publication_blast_databases"])

    def test_methods_validation_passes_with_completed_remote_search(self) -> None:
        sources = [_source("L-crossref-1", source_type="paper", quality="resolved", database_name="Crossref")]

        check = validate_methods(
            sources,
            [],
            execution_decision={"execution_mode": "local_pipeline", "needs_pipeline": True, "analysis_subtype": "sequence", "branch": "sequence_pipeline_local"},
            analysis_summary={
                "search_provenance": [
                    {
                        "program": "blastp",
                        "database": "nr",
                        "backend": "ncbi_remote_blast",
                        "database_publication_ready": False,
                        "completed": True,
                        "hit_count": 0,
                        "error": None,
                    }
                ]
            },
            capability_status={
                "remote_blast": {"configured": True, "ready": True, "mode": "fallback"},
                "blast_nt": {"metadata": {"scientific_quality": "seed", "sequence_count": 1}},
                "blast_nr": {"metadata": {"scientific_quality": "unknown", "is_tiny": True, "sequence_count": 1}},
            },
        )

        self.assertTrue(check["passed"])
        self.assertEqual(check["non_publication_blast_databases"], [])

    def test_methods_validation_passes_with_full_local_db_search(self) -> None:
        sources = [_source("L-crossref-1", source_type="paper", quality="resolved", database_name="Crossref")]

        check = validate_methods(
            sources,
            [],
            execution_decision={"execution_mode": "local_pipeline", "needs_pipeline": True, "analysis_subtype": "sequence", "branch": "sequence_pipeline_local"},
            analysis_summary={
                "search_provenance": [
                    {
                        "program": "blastn",
                        "database": "nt",
                        "backend": "local_blast",
                        "database_publication_ready": True,
                        "completed": True,
                        "hit_count": 0,
                        "error": None,
                    }
                ]
            },
            capability_status={
                "blast_nt": {"metadata": {"scientific_quality": "seed", "sequence_count": 1}},
                "blast_nr": {"metadata": {"scientific_quality": "unknown", "is_tiny": True, "sequence_count": 1}},
            },
        )

        self.assertTrue(check["passed"])
        self.assertEqual(check["non_publication_blast_databases"], [])

    def test_methods_validation_blocks_incomplete_remote_search(self) -> None:
        sources = [_source("L-crossref-1", source_type="paper", quality="resolved", database_name="Crossref")]

        check = validate_methods(
            sources,
            [],
            execution_decision={"execution_mode": "local_pipeline", "needs_pipeline": True, "analysis_subtype": "sequence", "branch": "sequence_pipeline_local"},
            analysis_summary={
                "search_provenance": [
                    {
                        "program": "blastp",
                        "database": "nr",
                        "backend": "ncbi_remote_blast",
                        "database_publication_ready": False,
                        "completed": False,
                        "hit_count": 0,
                        "error": "timed out",
                    }
                ]
            },
            capability_status={
                "remote_blast": {"configured": True, "ready": True, "mode": "fallback"},
                "blast_nt": {"metadata": {"scientific_quality": "seed", "sequence_count": 1}},
                "blast_nr": {"metadata": {"scientific_quality": "unknown", "is_tiny": True, "sequence_count": 1}},
            },
        )

        self.assertFalse(check["passed"])
        self.assertIn("blast_nt", check["non_publication_blast_databases"])
        self.assertIn("blast_nr", check["non_publication_blast_databases"])

    def test_sequence_similarity_evidence_accepts_zero_hit_completed_remote_search(self) -> None:
        self.assertTrue(
            sequence_similarity_evidence_available(
                {
                    "search_provenance": [
                        {
                            "program": "blastp",
                            "database": "nr",
                            "backend": "ncbi_remote_blast",
                            "database_publication_ready": False,
                            "completed": True,
                            "hit_count": 0,
                            "error": None,
                        }
                    ]
                }
            )
        )

    def test_sequence_similarity_evidence_accepts_publication_grade_hit(self) -> None:
        hit = BlastHit(
            accession="NP_001",
            description="curated remote hit",
            organism="Homo sapiens",
            identity=94.0,
            coverage=91.0,
            evalue=1e-40,
            bitscore=200.0,
            source_program="blastp",
            annotations={"execution_backend": "ncbi_remote_blast"},
        )

        self.assertTrue(sequence_similarity_evidence_available({"top_hits": [hit]}))

    def test_sequence_similarity_evidence_rejects_untagged_and_placeholder_hits(self) -> None:
        untagged = {
            "accession": "LOCAL1",
            "description": "local diagnostic-panel hit",
            "organism": "Example organism",
            "annotations": {"execution_backend": "local_blast"},
        }
        placeholder = {
            "accession": "TEST_NR_001",
            "description": "seed smoke_test hit",
            "organism": "N/A",
            "annotations": {"execution_backend": "ncbi_remote_blast", "remote": True},
        }

        self.assertFalse(sequence_similarity_evidence_available({"ranked_hits": [untagged, placeholder]}))
        self.assertFalse(sequence_similarity_evidence_available({}))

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
        self.assertEqual(check["novelty_assessed"], "not_established_publication_grade")
        self.assertIn("sequence_similarity_evidence_missing", check["readiness_blockers"])
        self.assertIn(
            "Complete a publication-grade sequence similarity search against remote NCBI BLAST, an institutional full database, or a user-provided publication-ready reference database.",
            check["requirements_to_establish"],
        )

    def test_literature_review_intent_contract_disables_novelty_blocker(self) -> None:
        sources = [
            _source("L-pubmed-1", source_type="paper", quality="resolved", database_name="PubMed"),
            _source("L-europepmc-1", source_type="paper", quality="resolved", database_name="Europe PMC"),
            _source("D-clinvar-1", source_type="database", quality="resolved", database_name="ClinVar"),
        ]
        contract = ManuscriptIntentContract.from_payload(
            {
                "paper_type": "literature_review",
                "novelty_status": "established_known_topic",
                "novelty_required": False,
                "should_execute_pipeline": False,
                "required_gates": ["resolved_evidence_present", "claims_supported", "citations_valid"],
                "rationale": "Known-topic literature review.",
            }
        )

        check = validate_novelty([], sources, novelty_mode="synthesis", intent_contract=contract)

        self.assertTrue(check["passed"])
        self.assertEqual(check["supported_novelty_type"], "not_required")
        self.assertEqual(check["novelty_status"], "established_known_topic")
        self.assertEqual(check["readiness_blockers"], [])

    def test_literature_review_with_limited_search_scope_gets_candidate_label(self) -> None:
        sources = [
            _source("L-pubmed-1", source_type="paper", quality="resolved", database_name="PubMed"),
            _source("L-europepmc-1", source_type="paper", quality="resolved", database_name="Europe PMC"),
            _source("D-clinvar-1", source_type="database", quality="resolved", database_name="ClinVar"),
        ]
        contract = ManuscriptIntentContract.from_payload(
            {
                "paper_type": "literature_review",
                "novelty_status": "established_known_topic",
                "novelty_required": False,
                "should_execute_pipeline": False,
                "required_gates": ["resolved_evidence_present", "claims_supported", "citations_valid"],
                "rationale": "Known-topic literature review.",
            }
        )

        check = validate_novelty(
            [],
            sources,
            novelty_mode="synthesis",
            intent_contract=contract,
            analysis_summary={"search_space_limited": True},
        )

        self.assertTrue(check["passed"])
        self.assertEqual(check["novelty_assessed"], "candidate_within_scope")
        self.assertEqual(check["requirements_to_establish"], [])

    def test_finish_report_only_blocks_required_gates_from_contract(self) -> None:
        report = build_finish_validation_report(
            claim_check={"passed": True},
            citation_check={"passed": True},
            evidence_check={"passed": True},
            methods_check={"passed": True},
            results_check={"passed": False, "readiness_blockers": ["not_applicable_result"]},
            limitations_check={"passed": True},
            reproducibility_check={"passed": True},
            style_check={"passed": True, "drift_score": 0.0},
            novelty_check={
                "passed": False,
                "readiness_blockers": ["synthesis_novelty_claim_missing"],
                "requirements_to_establish": [
                    "Attach a synthesis_novelty claim whose supporting_sources are all resolved evidence records."
                ],
            },
            required_gates=[
                "resolved_evidence_present",
                "claims_supported",
                "citations_valid",
                "methods_complete",
                "limitations_present",
                "reproducibility_complete",
                "style_within_range",
            ],
        )

        self.assertTrue(report.passed)
        checks_by_name = {str(item["name"]): bool(item["passed"]) for item in report.checks}
        self.assertFalse(checks_by_name["results_consistent"])
        self.assertFalse(checks_by_name["novelty_supported"])

    def test_finish_report_treats_publication_failures_as_advisory_tiers(self) -> None:
        report = build_finish_validation_report(
            claim_check={"passed": True},
            citation_check={"passed": True},
            evidence_check={"passed": False, "readiness_blockers": ["minimum_relevant_resolved_sources"]},
            methods_check={"passed": False, "readiness_blockers": ["non_publication_blast_databases"]},
            results_check={"passed": False, "readiness_blockers": ["scaffold_results"]},
            limitations_check={"passed": True},
            reproducibility_check={"passed": False, "readiness_blockers": ["missing_reproducibility_bundle"]},
            style_check={"passed": True, "drift_score": 0.0},
            novelty_check={
                "passed": False,
                "readiness_blockers": ["synthesis_novelty_claim_missing"],
                "requirements_to_establish": [
                    "Attach a synthesis_novelty claim whose supporting_sources are all resolved evidence records."
                ],
            },
            intent_check={"passed": True},
            required_gates=[
                "intent_classification_complete",
                "resolved_evidence_present",
                "claims_supported",
                "citations_valid",
                "methods_complete",
                "results_consistent",
                "limitations_present",
                "reproducibility_complete",
                "style_within_range",
                "novelty_supported",
            ],
        )

        self.assertTrue(report.passed)
        self.assertTrue(report.readiness_tiers["answer_ready"])
        self.assertFalse(report.readiness_tiers["publication_grade"])
        self.assertEqual(report.readiness_tiers["novelty_assessed"], "not_established_publication_grade")
        self.assertEqual(
            report.readiness_tiers["novelty_requirements_to_establish"],
            ["Attach a synthesis_novelty claim whose supporting_sources are all resolved evidence records."],
        )
        self.assertEqual(report.readiness_tiers["hard_blocking_checks"], [])
        self.assertEqual(
            report.readiness_tiers["publication_blocking_checks"],
            [
                "resolved_evidence_present",
                "methods_complete",
                "results_consistent",
                "reproducibility_complete",
            ],
        )
        self.assertEqual(report.readiness_tiers["novelty_blocking_checks"], ["novelty_supported"])

    def test_finish_report_marks_scope_limited_paper_candidate_when_novelty_not_requested(self) -> None:
        report = build_finish_validation_report(
            claim_check={"passed": True},
            citation_check={"passed": True},
            evidence_check={"passed": False, "readiness_blockers": ["limited_search_space"]},
            methods_check={"passed": True},
            results_check={"passed": True},
            limitations_check={"passed": True},
            reproducibility_check={"passed": True},
            style_check={"passed": True, "drift_score": 0.0},
            novelty_check={"passed": True, "readiness_blockers": [], "requirements_to_establish": []},
            intent_check={"passed": True},
            required_gates=[
                "intent_classification_complete",
                "resolved_evidence_present",
                "claims_supported",
                "citations_valid",
                "methods_complete",
                "limitations_present",
                "reproducibility_complete",
                "style_within_range",
            ],
            analysis_summary={"search_space_limited": True},
        )

        self.assertTrue(report.passed)
        self.assertFalse(report.readiness_tiers["publication_grade"])
        self.assertFalse(report.readiness_tiers["novelty_required"])
        self.assertEqual(report.readiness_tiers["novelty_assessed"], "candidate_within_scope")
        self.assertEqual(report.readiness_tiers["novelty_requirements_to_establish"], [])

    def test_finish_report_blocks_intent_gate_with_specific_reason(self) -> None:
        report = build_finish_validation_report(
            claim_check={"passed": True},
            citation_check={"passed": True},
            evidence_check={"passed": True},
            methods_check={"passed": False, "readiness_blockers": ["pipeline_blocked_missing_prerequisites"]},
            results_check={"passed": True},
            limitations_check={"passed": True},
            reproducibility_check={"passed": True},
            style_check={"passed": True, "drift_score": 0.0},
            novelty_check={"passed": True},
            intent_check={
                "passed": False,
                "blocking_issues": ["hermes_required_unavailable"],
                "required_prerequisites": ["Hermes manuscript intent classification is required."],
            },
            required_gates=["intent_classification_complete"],
        )

        self.assertFalse(report.passed)
        checks_by_name = {str(item["name"]): bool(item["passed"]) for item in report.checks}
        self.assertFalse(checks_by_name["intent_classification_complete"])
        self.assertFalse(checks_by_name["methods_complete"])
        self.assertIn("hermes_required_unavailable", report.summary)
        self.assertNotIn("pipeline_blocked_missing_prerequisites", report.summary)

    def test_finish_report_blocks_claim_failure_as_answer_quality(self) -> None:
        report = build_finish_validation_report(
            claim_check={"passed": False, "readiness_blockers": ["claim_source_alignment_missing"]},
            citation_check={"passed": True},
            evidence_check={"passed": True},
            methods_check={"passed": True},
            results_check={"passed": True},
            limitations_check={"passed": True},
            reproducibility_check={"passed": True},
            style_check={"passed": True, "drift_score": 0.0},
            intent_check={"passed": True},
            required_gates=[
                "intent_classification_complete",
                "resolved_evidence_present",
                "claims_supported",
                "citations_valid",
                "methods_complete",
                "limitations_present",
                "reproducibility_complete",
                "style_within_range",
            ],
        )

        self.assertFalse(report.passed)
        self.assertFalse(report.readiness_tiers["answer_ready"])
        self.assertEqual(report.readiness_tiers["hard_blocking_checks"], ["claims_supported"])
        self.assertIn("claim_source_alignment_missing", report.summary)

    def test_finish_report_blocks_explicit_pipeline_required_failure(self) -> None:
        report = build_finish_validation_report(
            claim_check={"passed": True},
            citation_check={"passed": True},
            evidence_check={"passed": True},
            methods_check={"passed": False, "readiness_blockers": ["pipeline_blocked_missing_prerequisites"]},
            results_check={"passed": True},
            limitations_check={"passed": True},
            reproducibility_check={"passed": True},
            style_check={"passed": True, "drift_score": 0.0},
            intent_check={"passed": True},
            required_gates=[
                "intent_classification_complete",
                "resolved_evidence_present",
                "claims_supported",
                "citations_valid",
                "methods_complete",
                "limitations_present",
                "reproducibility_complete",
                "style_within_range",
            ],
        )

        self.assertFalse(report.passed)
        self.assertTrue(report.readiness_tiers["answer_ready"])
        self.assertTrue(report.readiness_tiers["pipeline_execution_blocked"])
        self.assertEqual(report.readiness_tiers["hard_blocking_reasons"], ["pipeline_blocked_missing_prerequisites"])

    def test_novel_preprint_intent_contract_keeps_novelty_blocker(self) -> None:
        sources = [
            _source("L-pubmed-1", source_type="paper", quality="resolved", database_name="PubMed"),
            _source("L-europepmc-1", source_type="paper", quality="resolved", database_name="Europe PMC"),
            _source("D-clinvar-1", source_type="database", quality="resolved", database_name="ClinVar"),
        ]
        contract = ManuscriptIntentContract.from_payload(
            {
                "paper_type": "novel_synthesis_preprint",
                "novelty_status": "unknown",
                "novelty_required": True,
                "should_execute_pipeline": False,
                "required_gates": ["resolved_evidence_present", "novelty_supported"],
                "rationale": "Novel synthesis requested.",
            }
        )

        check = validate_novelty([], sources, novelty_mode="synthesis", intent_contract=contract)

        self.assertFalse(check["passed"])
        self.assertEqual(check["novelty_assessed"], "not_established_publication_grade")
        self.assertIn("synthesis_novelty_claim_missing", check["readiness_blockers"])
        self.assertIn(
            "Attach a synthesis_novelty claim whose supporting_sources are all resolved evidence records.",
            check["requirements_to_establish"],
        )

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

        self.assertTrue(report.passed)
        self.assertTrue(report.readiness_tiers["answer_ready"])
        self.assertFalse(report.readiness_tiers["publication_grade"])
        self.assertIn("minimum_relevant_resolved_sources", report.readiness_tiers["publication_blocking_reasons"])
        self.assertIn("placeholder_dominated_evidence", report.readiness_tiers["publication_blocking_reasons"])


if __name__ == "__main__":
    unittest.main()
