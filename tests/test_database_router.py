from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from bioagent.config import RetrievalSettings, Settings
from bioagent.databases import build_database_service
from bioagent.databases.router import classify_task
from bioagent.databases.connectors import build_connectors
from bioagent.models import ClaimRecord, SequenceRecord, SequenceType, SourceRecord
from bioagent.pipeline.retrieval import RetrievalOrchestrator
from bioagent.research.source_ranker import rank_sources
from bioagent.research.sources import build_database_evidence_bundle


class DatabaseRouterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = Settings()
        self.service = build_database_service(self.settings)

    def test_classifies_gene_queries(self) -> None:
        task = classify_task("TP53")
        self.assertEqual(task.biological_object, "gene")
        self.assertEqual(task.task_intent, "gene_metadata")

    def test_classifies_dataset_queries(self) -> None:
        task = classify_task("GSE123456 tomato expression dataset")
        self.assertEqual(task.biological_object, "dataset")
        self.assertEqual(task.task_intent, "expression_dataset_lookup")

    def test_classifies_ncrna_queries(self) -> None:
        task = classify_task("MALAT1 lncRNA")
        self.assertEqual(task.task_intent, "noncoding_rna_lookup")

    def test_classifies_pathway_queries(self) -> None:
        task = classify_task("TP53 pathway reactome")
        self.assertEqual(task.biological_object, "pathway")
        self.assertEqual(task.task_intent, "pathway_lookup")

    def test_classifies_orthology_queries(self) -> None:
        task = classify_task("TP53 ortholog eggNOG")
        self.assertEqual(task.task_intent, "orthology_lookup")

    def test_classifies_interaction_queries(self) -> None:
        task = classify_task("TP53 interaction network STRING")
        self.assertEqual(task.task_intent, "interaction_network_lookup")

    def test_classifies_enzyme_queries(self) -> None:
        task = classify_task("TP53 enzyme kinetics substrate")
        self.assertEqual(task.task_intent, "enzyme_function_lookup")

    def test_classifies_protease_queries(self) -> None:
        task = classify_task("caspase protease substrate")
        self.assertEqual(task.task_intent, "enzyme_function_lookup")

    def test_classifies_glyco_queries(self) -> None:
        task = classify_task("cell wall glycosyl transferase CAZy")
        self.assertEqual(task.task_intent, "enzyme_function_lookup")

    def test_classifies_genome_browser_queries(self) -> None:
        task = classify_task("TP53 locus coordinate browser UCSC")
        self.assertEqual(task.task_intent, "genome_browser_lookup")

    def test_classifies_archive_queries(self) -> None:
        task = classify_task("ENA accession archive record")
        self.assertEqual(task.task_intent, "sequence_lookup")

    def test_classifies_biocyc_queries(self) -> None:
        task = classify_task("organism-specific pathway biocyc metabolic map")
        self.assertEqual(task.task_intent, "pathway_lookup")

    def test_classifies_scop_superfamily_queries(self) -> None:
        task = classify_task("SCOP structural class fold family")
        self.assertEqual(task.task_intent, "structure_lookup")

    def test_classifies_tigrfams_queries(self) -> None:
        task = classify_task("TIGRFAM bacterial family operon-associated")
        self.assertEqual(task.task_intent, "domain_annotation")

    def test_classifies_oma_queries(self) -> None:
        task = classify_task("OMA orthologous matrix")
        self.assertEqual(task.task_intent, "orthology_lookup")

    def test_router_prefers_ncbi_gene_then_ensembl_for_gene_metadata(self) -> None:
        route = self.service.route_task("TP53")
        self.assertGreaterEqual(len(route), 3)
        self.assertEqual(route[0].connector_name, "ncbi_gene")
        self.assertEqual(route[1].connector_name, "ensembl")

    def test_router_prefers_uniprot_for_protein_function(self) -> None:
        route = self.service.route_task("protein function of P12345")
        self.assertTrue(route)
        self.assertEqual(route[0].connector_name, "uniprot")

    def test_router_prefers_blast_for_raw_sequences(self) -> None:
        route = self.service.route_task("MKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQ")
        self.assertTrue(route)
        self.assertEqual(route[0].connector_name, "ncbi_blast")

    def test_router_prefers_rfam_for_ncrna(self) -> None:
        route = self.service.route_task("MALAT1 lncRNA ncRNA")
        self.assertTrue(route)
        self.assertEqual(route[0].connector_name, "rfam")

    def test_router_prefers_reactome_then_kegg_for_pathways(self) -> None:
        route = self.service.route_task("TP53 pathway reactome kegg")
        self.assertEqual([item.connector_name for item in route[:3]], ["reactome", "kegg", "biocyc"])

    def test_router_prefers_eggnog_for_orthology(self) -> None:
        route = self.service.route_task("TP53 ortholog eggNOG")
        self.assertEqual([item.connector_name for item in route[:3]], ["orthodb", "eggnog", "oma"])

    def test_router_prefers_string_for_interactions(self) -> None:
        route = self.service.route_task("TP53 interaction network")
        self.assertEqual(route[0].connector_name, "biogrid")
        self.assertEqual(route[1].connector_name, "string")

    def test_router_prefers_geo_then_arrayexpress_for_expression(self) -> None:
        route = self.service.route_task("GSE123456 RNA-seq expression dataset")
        self.assertEqual([item.connector_name for item in route[:2]], ["geo", "arrayexpress"])

    def test_router_prefers_mirbase_for_mirna(self) -> None:
        route = self.service.route_task("miR-21 microRNA")
        self.assertEqual(route[0].connector_name, "mirbase")

    def test_router_uses_minimum_tool_budget(self) -> None:
        route = self.service.route_task("TP53 pathway reactome kegg")
        self.assertLessEqual(len(route), 3)

    def test_router_prefers_orthodb_before_eggnog(self) -> None:
        route = self.service.route_task("TP53 ortholog protein")
        self.assertEqual([item.connector_name for item in route[:3]], ["orthodb", "eggnog", "oma"])

    def test_router_prefers_brenda_for_enzyme_queries(self) -> None:
        route = self.service.route_task("enzyme kinetics substrate")
        self.assertEqual(route[0].connector_name, "brenda")

    def test_router_prefers_cazy_for_glyco_queries(self) -> None:
        route = self.service.route_task("cell wall glycosyl enzyme")
        self.assertEqual(route[0].connector_name, "cazy")

    def test_router_prefers_merops_for_protease_queries(self) -> None:
        route = self.service.route_task("protease peptidase caspase")
        self.assertEqual(route[0].connector_name, "merops")

    def test_router_places_smart_after_existing_domain_sources(self) -> None:
        route = self.service.route_task("signaling domain architecture")
        self.assertEqual([item.connector_name for item in route[:4]], ["pfam", "cdd", "prosite", "smart"])

    def test_broad_panomics_workflow_question_uses_paper_evidence_collection(self) -> None:
        query = (
            "How can a haplotype-resolved pan-genomics and multi-omics bioinformatics workflow be designed "
            "to identify structural variants, methylation, transcriptomics, GWAS, public literature, and "
            "machine-learning evidence for climate-adaptive traits, root architecture, and yield stability "
            "in orphan crops?"
        )

        task = classify_task(query)
        route = self.service.route_task(query)

        self.assertEqual(task.biological_object, "unknown")
        self.assertEqual(task.task_intent, "paper_evidence_collection")
        self.assertNotIn("pfam", [item.connector_name for item in route])
        self.assertNotIn("cdd", [item.connector_name for item in route])
        self.assertNotIn("prosite", [item.connector_name for item in route])

    def test_targeted_domain_prompt_still_uses_domain_connectors(self) -> None:
        route = self.service.route_task("EGFR Pfam domain architecture")

        self.assertEqual([item.connector_name for item in route[:3]], ["pfam", "cdd", "prosite"])

    def test_router_places_ucsc_after_ensembl_for_browser_queries(self) -> None:
        route = self.service.route_task("gene locus coordinate browser")
        self.assertEqual([item.connector_name for item in route[:2]], ["ensembl", "ucsc"])

    def test_router_keeps_phase_three_connector_budgets_small(self) -> None:
        self.assertLessEqual(len(self.service.route_task("TP53 ortholog protein")), 3)
        self.assertLessEqual(len(self.service.route_task("enzyme kinetics substrate")), 3)
        self.assertLessEqual(len(self.service.route_task("gene locus coordinate browser")), 2)

    def test_router_prefers_refseq_then_genbank_before_archive_mirrors(self) -> None:
        route = self.service.route_task("ENA accession archive record")
        self.assertEqual([item.connector_name for item in route[:3]], ["ncbi_refseq", "ncbi_genbank", "ena"])

    def test_router_prefers_cath_before_scop_and_superfamily(self) -> None:
        route = self.service.route_task("SCOP structural class fold family")
        self.assertEqual([item.connector_name for item in route[:3]], ["pdb", "cath", "scop"])

    def test_router_prefers_reactome_then_kegg_before_biocyc_for_general_pathways(self) -> None:
        route = self.service.route_task("general pathway metabolism")
        self.assertEqual([item.connector_name for item in route[:3]], ["reactome", "kegg", "biocyc"])

    def test_router_selects_biocyc_for_organism_specific_pathway_queries(self) -> None:
        route = self.service.route_task("organism-specific pathway biocyc metabolic map")
        self.assertEqual(route[0].connector_name, "biocyc")

    def test_router_prefers_orthodb_then_eggnog_before_oma(self) -> None:
        route = self.service.route_task("ortholog protein family")
        self.assertEqual([item.connector_name for item in route[:3]], ["orthodb", "eggnog", "oma"])

    def test_router_places_tigrfams_after_existing_domain_sources(self) -> None:
        route = self.service.route_task("TIGRFAM bacterial family operon-associated")
        self.assertEqual([item.connector_name for item in route[:5]], ["pfam", "cdd", "prosite", "smart", "tigrfams"])

    def test_database_bundle_preserves_raw_results_and_sources(self) -> None:
        bundle = build_database_evidence_bundle("TP53", settings=self.settings)
        self.assertTrue(bundle.source_records)
        self.assertTrue(bundle.raw_results)
        self.assertIn("ncbi_gene", bundle.planned_connectors)

    def test_database_bundle_collects_claims_for_phase_two_connectors(self) -> None:
        bundle = build_database_evidence_bundle("TP53 pathway reactome", settings=self.settings)
        self.assertTrue(bundle.claim_records)
        self.assertEqual(bundle.claim_records[0].evidence_type, "database")

    def test_source_ranker_prioritizes_curated_over_predicted(self) -> None:
        ranked = rank_sources(
            [
                SourceRecord(
                    source_id="S1",
                    url="https://example.com/trembl",
                    title="TrEMBL",
                    source_type="database",
                    database_name="UniProt TrEMBL",
                    evidence_level="predicted",
                ),
                SourceRecord(
                    source_id="S2",
                    url="https://example.com/swissprot",
                    title="Swiss-Prot",
                    source_type="database",
                    database_name="UniProt Swiss-Prot",
                    evidence_level="curated",
                ),
            ]
        )
        self.assertEqual(ranked[0].source_id, "S2")

    def test_source_ranker_prioritizes_curated_pathway_over_inferred_classification(self) -> None:
        ranked = rank_sources(
            [
                SourceRecord(
                    source_id="S1",
                    url="https://example.com/panther",
                    title="PANTHER",
                    source_type="database",
                    database_name="PANTHER",
                    evidence_level="inferred",
                ),
                SourceRecord(
                    source_id="S2",
                    url="https://example.com/reactome",
                    title="Reactome",
                    source_type="database",
                    database_name="Reactome",
                    evidence_level="curated",
                ),
            ]
        )
        self.assertEqual(ranked[0].source_id, "S2")

    def test_source_ranker_deprioritizes_predicted_interaction_vs_experimental_expression(self) -> None:
        ranked = rank_sources(
            [
                SourceRecord(
                    source_id="S1",
                    url="https://example.com/string",
                    title="STRING",
                    source_type="database",
                    database_name="STRING",
                    evidence_level="predicted",
                ),
                SourceRecord(
                    source_id="S2",
                    url="https://example.com/geo",
                    title="GEO",
                    source_type="database",
                    database_name="GEO",
                    evidence_level="experimental",
                ),
            ]
        )
        self.assertEqual(ranked[0].source_id, "S2")

    def test_source_ranker_prioritizes_biogrid_over_string(self) -> None:
        ranked = rank_sources(
            [
                SourceRecord(
                    source_id="S1",
                    url="https://example.com/string",
                    title="STRING",
                    source_type="database",
                    database_name="STRING",
                    evidence_level="predicted",
                ),
                SourceRecord(
                    source_id="S2",
                    url="https://example.com/biogrid",
                    title="BioGRID",
                    source_type="database",
                    database_name="BioGRID",
                    evidence_level="experimental",
                ),
            ]
        )
        self.assertEqual(ranked[0].source_id, "S2")

    def test_source_ranker_prioritizes_orthodb_over_eggnog(self) -> None:
        ranked = rank_sources(
            [
                SourceRecord(
                    source_id="S1",
                    url="https://example.com/eggnog",
                    title="eggNOG",
                    source_type="database",
                    database_name="eggNOG",
                    evidence_level="inferred",
                ),
                SourceRecord(
                    source_id="S2",
                    url="https://example.com/orthodb",
                    title="OrthoDB",
                    source_type="database",
                    database_name="OrthoDB",
                    evidence_level="curated",
                ),
            ]
        )
        self.assertEqual(ranked[0].source_id, "S2")

    def test_source_ranker_keeps_refseq_over_ena(self) -> None:
        ranked = rank_sources(
            [
                SourceRecord(
                    source_id="S1",
                    url="https://example.com/ena",
                    title="ENA",
                    source_type="database",
                    database_name="ENA",
                    evidence_level="reference",
                ),
                SourceRecord(
                    source_id="S2",
                    url="https://example.com/refseq",
                    title="RefSeq",
                    source_type="database",
                    database_name="RefSeq",
                    evidence_level="curated",
                ),
            ]
        )
        self.assertEqual(ranked[0].source_id, "S2")

    def test_source_ranker_keeps_cath_over_scop(self) -> None:
        ranked = rank_sources(
            [
                SourceRecord(
                    source_id="S1",
                    url="https://example.com/scop",
                    title="SCOP",
                    source_type="database",
                    database_name="SCOP",
                    evidence_level="curated",
                ),
                SourceRecord(
                    source_id="S2",
                    url="https://example.com/cath",
                    title="CATH",
                    source_type="database",
                    database_name="CATH",
                    evidence_level="curated",
                ),
            ]
        )
        self.assertEqual(ranked[0].source_id, "S2")

    def test_claim_record_supports_contradictions(self) -> None:
        claim = ClaimRecord(
            claim_id="C-1",
            claim="Evidence is mixed.",
            supporting_sources=["S-1"],
            contradicting_sources=["S-2"],
        )
        self.assertEqual(claim.contradicting_sources, ["S-2"])

    def test_phase_two_claims_can_preserve_contradictions(self) -> None:
        bundle = build_database_evidence_bundle("TP53 interaction network STRING", settings=self.settings)
        claim = bundle.claim_records[0]
        claim.contradicting_sources.append("S-manual")
        self.assertIn("S-manual", claim.contradicting_sources)

    def test_phase_three_claims_can_preserve_contradictions(self) -> None:
        bundle = build_database_evidence_bundle("enzyme kinetics substrate", settings=self.settings)
        claim = bundle.claim_records[0]
        claim.contradicting_sources.extend(["S-kegg", "S-reactome"])
        self.assertIn("S-kegg", claim.contradicting_sources)
        self.assertIn("S-reactome", claim.contradicting_sources)

    def test_phase_four_claims_can_preserve_contradictions(self) -> None:
        bundle = build_database_evidence_bundle("SCOP structural class fold family", settings=self.settings)
        claim = bundle.claim_records[1]
        claim.contradicting_sources.extend(["S-cath", "S-superfamily"])
        self.assertIn("S-cath", claim.contradicting_sources)
        self.assertIn("S-superfamily", claim.contradicting_sources)

    def test_phase_two_connectors_parse_into_normalized_records(self) -> None:
        phase_two = {
            "kegg",
            "reactome",
            "eggnog",
            "string",
            "prosite",
            "panther",
            "arrayexpress",
            "noncode",
            "mirbase",
        }
        connectors = [item for item in build_connectors(self.settings) if item.name in phase_two]
        for connector in connectors:
            result = connector.parse({"query": "TP53", "version": "test"})
            self.assertTrue(result.source_records)
            self.assertEqual(result.source_records[0].database_name, connector.database_name)
            self.assertTrue(result.raw_payloads)

    def test_phase_three_connectors_parse_into_normalized_records(self) -> None:
        phase_three = {
            "smart",
            "cath",
            "brenda",
            "cazy",
            "merops",
            "biogrid",
            "orthodb",
            "ucsc",
        }
        connectors = [item for item in build_connectors(self.settings) if item.name in phase_three]
        for connector in connectors:
            result = connector.parse({"query": "TP53", "version": "test"})
            self.assertTrue(result.source_records)
            self.assertEqual(result.source_records[0].database_name, connector.database_name)
            self.assertTrue(result.raw_payloads)
            if result.claim_records:
                self.assertTrue(result.claim_records[0].supporting_sources)

    def test_phase_four_connectors_parse_into_normalized_records(self) -> None:
        phase_four = {
            "ena",
            "ddbj",
            "scop",
            "superfamily",
            "tigrfams",
            "biocyc",
            "oma",
        }
        connectors = [item for item in build_connectors(self.settings) if item.name in phase_four]
        for connector in connectors:
            result = connector.parse({"query": "TP53", "version": "test"})
            self.assertTrue(result.source_records)
            self.assertEqual(result.source_records[0].database_name, connector.database_name)
            self.assertTrue(result.raw_payloads)
            self.assertEqual(result.source_records[0].metadata.get("fallback_tier"), getattr(connector, "fallback_tier", None))

    def test_seeded_connectors_mark_seed_payloads_as_placeholder_and_real_payloads_as_resolved(self) -> None:
        connector = self.service.registry.by_name("reactome")
        self.assertIsNotNone(connector)

        seed_result = connector.parse({"query": "TP53", "seed_only": True})
        resolved_result = connector.parse({"query": "TP53", "html_available": True, "version": "current"})

        self.assertEqual(seed_result.source_records[0].metadata["resolution_status"], "placeholder")
        self.assertEqual(seed_result.source_records[0].metadata["evidence_quality"], "seed_placeholder")
        self.assertEqual(resolved_result.source_records[0].metadata["resolution_status"], "resolved")
        self.assertEqual(resolved_result.source_records[0].metadata["evidence_quality"], "resolved")


class RetrievalRouterTests(unittest.TestCase):
    def test_retrieval_can_use_database_router_without_hitting_remote(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            settings = Settings(retrieval=RetrievalSettings(local_mirror_root=str(Path(tempdir) / "mirror")))
            orchestrator = RetrievalOrchestrator(settings=settings.retrieval, default_organism="Homo_sapiens", settings_root=settings)

            orchestrator.ncbi.fetch_gene_symbol = lambda gene_symbol, organism="Homo_sapiens": SequenceRecord(
                identifier="NP_000537.3",
                sequence="MEEPQSDPSV",
                sequence_type=SequenceType.PROTEIN,
                organism="Homo sapiens",
                source="NCBI",
                metadata={},
            )

            def _disallowed_ensembl(gene_symbol: str, organism: str = "Homo_sapiens") -> SequenceRecord:
                raise AssertionError("Ensembl should not be called when sources exclude it")

            def _disallowed_uniprot(gene_symbol: str, organism: str = "Homo_sapiens") -> SequenceRecord:
                raise AssertionError("UniProt should not be called when sources exclude it")

            orchestrator.ensembl.fetch_gene_symbol = _disallowed_ensembl  # type: ignore[method-assign]
            orchestrator.uniprot.fetch_gene_symbol = _disallowed_uniprot  # type: ignore[method-assign]

            record = orchestrator.fetch_gene_symbol("TP53", "Homo_sapiens", sources=["ncbi"])
            self.assertIsNotNone(record)
            self.assertEqual(record.source, "NCBI")
            self.assertIn("database_router", record.metadata)


if __name__ == "__main__":
    unittest.main()
