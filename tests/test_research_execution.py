from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from bioagent.agent.hermes_inference import HermesInferenceClient
from bioagent.config import BlastSettings, Settings
from bioagent.integrations.galaxy import GalaxyClient
from bioagent.research.execution import build_capability_status, build_intent_profile, decide_execution_mode
from bioagent.research.planning import build_research_plan


class ResearchExecutionTests(unittest.TestCase):
    def test_mixed_bioinformatics_literature_workflow_defaults_to_research_and_pipeline(self) -> None:
        profile = build_intent_profile(
            "Design a bioinformatics workflow for orphan-crop panomics using public literature, "
            "pangenome evidence, structural variants, methylome evidence, and machine-learning prediction."
        )

        self.assertEqual(profile["work_mode"], "research_and_pipeline")

    def test_pure_literature_review_defaults_to_research_only(self) -> None:
        profile = build_intent_profile("Review the literature on orphan crop pangenomics and climate adaptation.")

        self.assertEqual(profile["work_mode"], "research_only")

    def test_pipeline_mode_always_is_not_downgraded_by_literature_terms(self) -> None:
        settings = Settings()
        topic = (
            "Use public literature and a bioinformatics workflow to evaluate orphan-crop pangenome, "
            "structural-variant, methylome, and machine-learning evidence for climate-adaptive traits."
        )

        decision = decide_execution_mode(
            topic,
            build_research_plan(topic),
            settings,
            runtime_options={"pipeline_mode": "always", "research_mode": "always"},
        )

        self.assertNotEqual(decision["execution_mode"], "literature_only")
        self.assertTrue(decision["needs_pipeline"])

    def test_build_capability_status_uses_hermes_readiness_probe(self) -> None:
        original = HermesInferenceClient.readiness_probe
        try:
            HermesInferenceClient.readiness_probe = lambda self: {"ok": False, "detail": "offline"}
            status = build_capability_status(Settings())
        finally:
            HermesInferenceClient.readiness_probe = original
        self.assertTrue(status["hermes_inference"]["configured"])
        self.assertFalse(status["hermes_inference"]["ready"])
        self.assertIn("servers", status["galaxy"])

    def test_build_capability_status_reports_static_galaxy_workflow_availability(self) -> None:
        settings = Settings()
        settings.galaxy_servers["base"].workflow_mappings = {
            "bulk_rnaseq_count_matrix": {
                "workflow_id": "wf-bulk",
                "description": "Bulk RNA-seq workflow",
                "input_roles": {"count_matrix": "count_matrix", "sample_sheet": "sample_sheet"},
                "output_roles": {"qc_summary": "qc_summary"},
            },
            "generic_galaxy_workflow": {"workflow_id": ""},
            "singlecell_count_matrix": {"workflow_id": "singlecell_count_matrix"},
        }

        status = build_capability_status(settings)
        base = status["galaxy"]["servers"]["base"]

        self.assertEqual(base["workflow_availability"]["bulk_rnaseq_count_matrix"]["workflow_id"], "wf-bulk")
        self.assertTrue(base["workflow_availability"]["bulk_rnaseq_count_matrix"]["configured"])
        self.assertEqual(base["workflow_availability"]["bulk_rnaseq_count_matrix"]["selection_mode"], "configured_workflow_id")
        self.assertFalse(base["workflow_availability"]["generic_galaxy_workflow"]["configured"])
        self.assertFalse(base["workflow_availability"]["singlecell_count_matrix"]["configured"])
        self.assertEqual(base["workflow_availability"]["singlecell_count_matrix"]["selection_mode"], "unconfigured")

    def test_build_capability_status_keeps_legacy_ready_but_reports_401_blocked(self) -> None:
        settings = Settings()
        settings.galaxy_servers["base"].enabled = True
        settings.galaxy_servers["base"].api_key = "bad-token"
        original = GalaxyClient.authenticated_probe
        try:
            GalaxyClient.authenticated_probe = lambda self, timeout=10.0: {  # type: ignore[method-assign]
                "server_name": "base",
                "service_reachable": True,
                "authenticated": False,
                "status_code": 401,
                "blocker": "auth_required_401",
                "detail": "Galaxy whoami failed: HTTP 401 Unauthorized",
            }
            status = build_capability_status(settings)
        finally:
            GalaxyClient.authenticated_probe = original  # type: ignore[method-assign]

        galaxy = status["galaxy"]
        base = galaxy["servers"]["base"]
        self.assertTrue(galaxy["ready"])
        self.assertFalse(galaxy["authenticated"])
        self.assertEqual(galaxy["status"], "blocked")
        self.assertEqual(galaxy["blocker"], "auth_required_401")
        self.assertTrue(base["ready"])
        self.assertTrue(base["service_reachable"])
        self.assertFalse(base["authenticated"])
        self.assertEqual(base["blocker"], "auth_required_401")

    def test_build_capability_status_reports_remote_blast_fallback(self) -> None:
        settings = Settings()
        settings.blast.remote_mode = "fallback"
        status = build_capability_status(settings)

        self.assertTrue(status["remote_blast"]["configured"])
        self.assertIn(status["remote_blast"]["mode"], {"fallback", "always"})

    def test_remote_blast_fallback_allows_sequence_pipeline_without_local_databases(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            settings = Settings(blast=BlastSettings(database_root=str(Path(tempdir) / "missing-blast"), remote_mode="fallback"))
            settings.execution_policy.scientific_tool_execution = "allow_local"

            decision = decide_execution_mode(
                "Analyze this sequence with BLAST homology evidence: MKKLLPTAAAGLLLLAAQPAMA",
                build_research_plan("remote blast sequence evidence"),
                settings,
                runtime_options={"work_mode": "research_and_pipeline", "pipeline_mode": "always", "research_mode": "always"},
            )

            self.assertEqual(decision["branch"], "sequence_pipeline_local")
            self.assertEqual(decision["execution_mode"], "local_pipeline")
            self.assertTrue(decision["executable"])
            self.assertEqual(decision["required_prerequisites"], [])

    def test_decide_execution_mode_routes_singlecell_projects_to_singlecell_server(self) -> None:
        topic = "single-cell RNA-seq count matrix marker gene analysis"
        plan = build_research_plan(topic)
        settings = Settings()
        settings.dataset_acquisition.enabled = False
        settings.galaxy_servers["base"].enabled = True
        settings.galaxy_servers["base"].api_key = "token"

        decision = decide_execution_mode(
            topic,
            plan,
            settings,
        )

        self.assertEqual(decision["route"], "nonsequence_pipeline")
        self.assertEqual(decision["branch"], "nonsequence_pipeline_singlecell")
        self.assertFalse(decision["executable"])
        self.assertEqual(decision["galaxy_server"], "base")
        self.assertEqual(decision["scientific_goal"], "singlecell")
        self.assertEqual(decision["input_type"], "count_matrix")

    def test_decide_execution_mode_routes_singlecell_projects_to_dynamic_branch_when_contract_present(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            count_matrix = Path(tempdir) / "counts.tsv"
            sample_sheet = Path(tempdir) / "samples.tsv"
            count_matrix.write_text("gene_id\tcell_1\tcell_2\nGeneA\t10\t20\n", encoding="utf-8")
            sample_sheet.write_text("sample_id\tcondition\ncell_1\tA\ncell_2\tB\n", encoding="utf-8")
            topic = "single-cell RNA-seq count matrix marker gene analysis"
            plan = build_research_plan(topic)
            settings = Settings()
            settings.galaxy_servers["base"].enabled = True
            settings.galaxy_servers["base"].api_key = "token"

            decision = decide_execution_mode(
                topic,
                plan,
                settings,
                runtime_options={"count_matrix_path": str(count_matrix), "sample_sheet_path": str(sample_sheet)},
            )

            self.assertEqual(decision["route"], "galaxy_pipeline")
            self.assertEqual(decision["branch"], "nonsequence_pipeline_singlecell_dynamic")
            self.assertEqual(decision["execution_mode"], "galaxy_pipeline")
            self.assertEqual(decision["galaxy_server"], "base")

    def test_decide_execution_mode_rejects_non_base_manual_server_override(self) -> None:
        topic = "microbiome taxonomy profiling"
        plan = build_research_plan(topic)
        settings = Settings()

        with self.assertRaises(Exception):
            decide_execution_mode(
                topic,
                plan,
                settings,
                runtime_options={"galaxy_server": "imaging"},
            )

    def test_decide_execution_mode_routes_bulk_rnaseq_count_matrix_to_executable_branch(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            count_matrix = Path(tempdir) / "counts.tsv"
            sample_sheet = Path(tempdir) / "samples.tsv"
            count_matrix.write_text("gene_id\tcontrol_1\tstress_1\nGeneA\t10\t20\nGeneB\t5\t40\n", encoding="utf-8")
            sample_sheet.write_text("sample_id\tcondition\ncontrol_1\tcontrol\nstress_1\tstress\n", encoding="utf-8")

            topic = "tomato root RNA-seq count matrix drought stress analysis"
            plan = build_research_plan(topic)
            settings = Settings()
            settings.galaxy_servers["base"].enabled = True
            settings.galaxy_servers["base"].api_key = "token"

            decision = decide_execution_mode(
                topic,
                plan,
                settings,
                runtime_options={"count_matrix_path": str(count_matrix), "sample_sheet_path": str(sample_sheet)},
            )

            self.assertEqual(decision["route"], "galaxy_pipeline")
            self.assertEqual(decision["branch"], "nonsequence_pipeline_bulk_rnaseq")
            self.assertEqual(decision["execution_mode"], "galaxy_pipeline")
            self.assertTrue(decision["executable"])
            self.assertEqual(decision["galaxy_server"], "base")
            self.assertEqual(decision["analysis_subtype"], "bulk_rnaseq_count_matrix")

    def test_workflow_word_does_not_override_bulk_rnaseq_count_matrix_subtype(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            count_matrix = Path(tempdir) / "counts.tsv"
            sample_sheet = Path(tempdir) / "samples.tsv"
            count_matrix.write_text("gene_id\tcontrol_1\tstress_1\nGeneA\t10\t20\n", encoding="utf-8")
            sample_sheet.write_text("sample_id\tcondition\ncontrol_1\tcontrol\nstress_1\tstress\n", encoding="utf-8")
            settings = Settings()
            settings.galaxy_servers["base"].enabled = True
            settings.galaxy_servers["base"].api_key = "token"

            decision = decide_execution_mode(
                "Using a small public RNA-seq count matrix or built-in example data, run the differential-expression workflow, summarize quality control, identify top differentially expressed genes, and generate a publication-style report.",
                build_research_plan("bulk RNA-seq workflow"),
                settings,
                runtime_options={
                    "work_mode": "research_and_pipeline",
                    "pipeline_mode": "always",
                    "research_mode": "always",
                    "count_matrix_path": str(count_matrix),
                    "sample_sheet_path": str(sample_sheet),
                },
            )

            self.assertEqual(decision["branch"], "nonsequence_pipeline_bulk_rnaseq")
            self.assertEqual(decision["analysis_subtype"], "bulk_rnaseq_count_matrix")

    def test_decide_execution_mode_routes_generic_dynamic_galaxy_when_role_inputs_are_present(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            fasta = Path(tempdir) / "assembly.fa"
            fasta.write_text(">contig1\nATGC\n", encoding="utf-8")
            topic = "run this published Galaxy workflow for genome annotation"
            plan = build_research_plan(topic)
            settings = Settings()
            settings.galaxy_servers["base"].enabled = True
            settings.galaxy_servers["base"].api_key = "token"

            decision = decide_execution_mode(
                topic,
                plan,
                settings,
                runtime_options={"galaxy_inputs": [f"assembly_fasta={fasta}"]},
            )

            self.assertEqual(decision["route"], "galaxy_pipeline")
            self.assertEqual(decision["branch"], "nonsequence_pipeline_dynamic_galaxy")
            self.assertEqual(decision["analysis_subtype"], "generic_galaxy_workflow")

    def test_decide_execution_mode_uses_accession_from_context_for_sequence_prompt(self) -> None:
        settings = Settings()
        settings.execution_policy.scientific_tool_execution = "allow_local"
        decision = decide_execution_mode(
            "Given the SARS-CoV-2 spike protein sequence, identify related coronavirus spike proteins using BLAST, align the top homologs, annotate domains, and summarize functional conservation.",
            build_research_plan("spike sequence analysis"),
            settings,
            runtime_options={
                "work_mode": "research_and_pipeline",
                "pipeline_mode": "always",
                "research_mode": "always",
                "context": "Use SARS-CoV-2 spike RefSeq accession YP_009724390.1 as the query sequence.",
            },
        )

        self.assertNotEqual(decision["execution_mode"], "blocked")
        self.assertEqual(decision["branch"], "sequence_pipeline_local")
        self.assertEqual(decision["query_override"], "YP_009724390.1")
        self.assertEqual(decision["routing_reason"], "context_sequence_or_accession")

    def test_context_accession_routes_even_when_prompt_says_sequence_evidence(self) -> None:
        settings = Settings()
        settings.execution_policy.scientific_tool_execution = "allow_local"

        decision = decide_execution_mode(
            "For influenza hemagglutinin, retrieve sequence evidence, run similarity search and alignment, identify conserved regions, and summarize functional implications.",
            build_research_plan("influenza hemagglutinin sequence evidence"),
            settings,
            runtime_options={
                "work_mode": "research_and_pipeline",
                "pipeline_mode": "always",
                "research_mode": "always",
                "context": "Use influenza A hemagglutinin RefSeq accession YP_009118626.1 as the query sequence.",
            },
        )

        self.assertEqual(decision["branch"], "sequence_pipeline_local")
        self.assertEqual(decision["query_override"], "YP_009118626.1")
        self.assertEqual(decision["routing_reason"], "context_sequence_or_accession")

    def test_multi_organism_gene_prompt_uses_human_reference_target(self) -> None:
        settings = Settings()
        settings.execution_policy.scientific_tool_execution = "allow_local"

        decision = decide_execution_mode(
            "Compare BRCA1 ortholog evidence across human, mouse, and zebrafish using online gene/protein databases, literature retrieval, and sequence similarity evidence.",
            build_research_plan("BRCA1 ortholog evidence"),
            settings,
            runtime_options={"work_mode": "research_and_pipeline", "pipeline_mode": "always", "research_mode": "always"},
        )

        self.assertEqual(decision["branch"], "sequence_pipeline_local")
        self.assertEqual(decision["query_override"], "BRCA1 [Homo sapiens]")

    def test_forced_gene_context_routes_to_sequence_pipeline(self) -> None:
        settings = Settings()
        settings.execution_policy.scientific_tool_execution = "allow_local"
        cases = [
            (
                "For human TP53, retrieve canonical protein and gene evidence from online databases, summarize conserved domains, identify close homologs with BLAST, and produce a reproducible evidence-backed research report.",
                "Homo sapiens TP53 canonical protein/gene evidence",
                "TP53 [Homo sapiens]",
            ),
            (
                "Retrieve Pfam/CDD/InterPro-style domain evidence for EGFR, compare it against sequence-based similarity evidence, and explain any conflicts or missing annotations.",
                "Homo sapiens EGFR domain evidence and sequence similarity evidence.",
                "EGFR [Homo sapiens]",
            ),
        ]

        for topic, context, expected_query in cases:
            with self.subTest(topic=topic):
                decision = decide_execution_mode(
                    topic,
                    build_research_plan(topic),
                    settings,
                    runtime_options={
                        "work_mode": "research_and_pipeline",
                        "pipeline_mode": "always",
                        "research_mode": "always",
                        "context": context,
                    },
                )

                self.assertEqual(decision["branch"], "sequence_pipeline_local")
                self.assertEqual(decision["query_override"], expected_query)
                self.assertEqual(decision["routing_reason"], "context_gene_or_accession")

    def test_forced_computational_prompt_without_target_blocks_with_missing_target(self) -> None:
        settings = Settings()
        topic = "Can conserved coronavirus accessory proteins be distinguished from lineage-specific ones by combining NCBI sequence retrieval, BLAST similarity, multiple alignment, domain annotation, and functional summarization?"

        decision = decide_execution_mode(
            topic,
            build_research_plan(topic),
            settings,
            runtime_options={"work_mode": "research_and_pipeline", "pipeline_mode": "always", "research_mode": "always"},
        )

        self.assertEqual(decision["execution_mode"], "blocked")
        self.assertEqual(decision["branch"], "blocked_missing_pipeline_target")
        self.assertTrue(decision["needs_pipeline"])
        self.assertIn("sequence, accession, gene target", " ".join(decision["required_prerequisites"]))

    def test_forced_generic_text_without_target_blocks_with_missing_target(self) -> None:
        settings = Settings()
        topic = (
            "Write a cautious evidence synthesis about caregiver education, nutrition support, "
            "and sleep hygiene interventions for dementia progression."
        )

        decision = decide_execution_mode(
            topic,
            build_research_plan(topic),
            settings,
            runtime_options={"work_mode": "research_and_pipeline", "pipeline_mode": "always", "research_mode": "always"},
        )

        self.assertEqual(decision["execution_mode"], "blocked")
        self.assertEqual(decision["branch"], "blocked_missing_pipeline_target")
        self.assertEqual(decision["route"], "hosted_pipeline")
        self.assertFalse(decision["executable"])
        self.assertTrue(decision["needs_pipeline"])
        self.assertIn(
            "Provide a sequence, accession, gene target, or supported non-sequence input files for forced pipeline execution.",
            decision["required_prerequisites"],
        )
        self.assertIn(decision["required_prerequisites"][0], decision["blocking_issues"])

    def test_auto_generic_text_without_target_remains_literature_only(self) -> None:
        settings = Settings()
        topic = (
            "Write a cautious evidence synthesis about caregiver education, nutrition support, "
            "and sleep hygiene interventions for dementia progression."
        )

        decision = decide_execution_mode(
            topic,
            build_research_plan(topic),
            settings,
            runtime_options={"work_mode": "research_and_pipeline", "pipeline_mode": "auto", "research_mode": "always"},
        )

        self.assertEqual(decision["execution_mode"], "literature_only")
        self.assertEqual(decision["branch"], "literature_only")
        self.assertFalse(decision["needs_pipeline"])
        self.assertEqual(decision["required_prerequisites"], [])
        self.assertEqual(decision["blocking_issues"], [])

    def test_research_only_prompt_remains_literature_only(self) -> None:
        settings = Settings()

        decision = decide_execution_mode(
            "Find literature and database evidence for whether ACE2 variation affects coronavirus host range, prioritizing resolved online sources over placeholder sources, and produce a cited research paper.",
            build_research_plan("ACE2 host range literature"),
            settings,
            runtime_options={"work_mode": "research_only", "pipeline_mode": "never", "research_mode": "always"},
        )

        self.assertEqual(decision["execution_mode"], "literature_only")
        self.assertFalse(decision["needs_pipeline"])

    def test_forced_rnaseq_pipeline_without_inputs_blocks_instead_of_literature_fallback(self) -> None:
        settings = Settings()
        settings.dataset_acquisition.enabled = False
        decision = decide_execution_mode(
            "Write a preprint-level computational paper from RNA-seq data comparing treated vs untreated samples. Require differential expression and pathway enrichment.",
            build_research_plan("RNA-seq treated untreated differential expression"),
            settings,
            runtime_options={"work_mode": "research_and_pipeline", "pipeline_mode": "always", "research_mode": "always"},
        )

        self.assertEqual(decision["execution_mode"], "blocked")
        self.assertEqual(decision["branch"], "nonsequence_pipeline_bulk_rnaseq")
        self.assertTrue(decision["needs_pipeline"])
        self.assertIn("count_matrix_path", " ".join(decision["required_prerequisites"]))
        self.assertIn("sample_sheet_path", " ".join(decision["required_prerequisites"]))

    def test_forced_rnaseq_pipeline_without_inputs_enters_data_acquisition_pending_when_enabled(self) -> None:
        settings = Settings()
        settings.galaxy_servers["base"].enabled = True
        settings.galaxy_servers["base"].api_key = "token"

        decision = decide_execution_mode(
            "Write a preprint-level computational paper from public RNA-seq data comparing treated vs untreated samples. Require differential expression and pathway enrichment.",
            build_research_plan("RNA-seq treated untreated differential expression"),
            settings,
            runtime_options={"work_mode": "research_and_pipeline", "pipeline_mode": "always", "research_mode": "always"},
        )

        self.assertEqual(decision["execution_mode"], "data_acquisition_pending")
        self.assertEqual(decision["branch"], "nonsequence_pipeline_bulk_rnaseq")
        self.assertTrue(decision["needs_pipeline"])
        self.assertTrue(decision["executable"])
        self.assertEqual(decision["required_prerequisites"], [])
        self.assertEqual(decision["data_acquisition"]["missing_input_roles"], ["count_matrix_path", "sample_sheet_path"])

    def test_geo_series_accessions_route_to_data_acquisition_not_sequence_resolution(self) -> None:
        settings = Settings()
        settings.galaxy_servers["base"].enabled = True
        settings.galaxy_servers["base"].api_key = "token"

        cases = [
            "Using GEO series GSE211491, compare WM989 melanoma cells that are drug-naive versus vemurafenib-resistant and run differential expression if count files can be bound.",
            "GSE191334",
        ]

        for topic in cases:
            with self.subTest(topic=topic):
                decision = decide_execution_mode(
                    topic,
                    build_research_plan(topic),
                    settings,
                    runtime_options={"work_mode": "research_and_pipeline", "pipeline_mode": "always", "research_mode": "always"},
                )

                self.assertEqual(decision["route"], "galaxy_pipeline")
                self.assertEqual(decision["branch"], "nonsequence_pipeline_bulk_rnaseq")
                self.assertEqual(decision["execution_mode"], "data_acquisition_pending")
                self.assertEqual(decision["input_type"], "count_matrix")
                self.assertEqual(decision["analysis_subtype"], "bulk_rnaseq_count_matrix")
                self.assertNotEqual(decision.get("routing_reason"), "topic_gene_or_accession")
                self.assertFalse(str(decision.get("query_override", "")).startswith("GSE"))

    def test_nonhuman_bracketed_organism_hint_is_preserved_for_gene_targets(self) -> None:
        settings = Settings()
        settings.execution_policy.scientific_tool_execution = "allow_local"
        cases = [
            ("For NPR1 [Arabidopsis thaliana], retrieve gene and protein evidence.", "NPR1 [Arabidopsis thaliana]"),
            ("For SUB1A [Oryza sativa], retrieve sequence and domain evidence.", "SUB1A [Oryza sativa]"),
            ("For FKS1 [Candida auris], retrieve glucan synthase sequence evidence.", "FKS1 [Candida auris]"),
        ]

        for topic, expected_query in cases:
            with self.subTest(topic=topic):
                decision = decide_execution_mode(
                    topic,
                    build_research_plan(topic),
                    settings,
                    runtime_options={"work_mode": "research_and_pipeline", "pipeline_mode": "always", "research_mode": "always"},
                )

                self.assertEqual(decision["branch"], "sequence_pipeline_local")
                self.assertEqual(decision["query_override"], expected_query)

    def test_raw_reads_prompt_enters_generic_data_acquisition_pending(self) -> None:
        settings = Settings()
        settings.galaxy_servers["base"].enabled = True
        settings.galaxy_servers["base"].api_key = "token"

        decision = decide_execution_mode(
            "Find public FASTQ reads for a drought RNA-seq experiment and run a Galaxy workflow.",
            build_research_plan("public FASTQ RNA-seq workflow"),
            settings,
            runtime_options={"work_mode": "research_and_pipeline", "pipeline_mode": "always", "research_mode": "always"},
        )

        self.assertEqual(decision["execution_mode"], "data_acquisition_pending")
        self.assertEqual(decision["branch"], "nonsequence_pipeline_dynamic_galaxy")
        self.assertEqual(decision["analysis_subtype"], "generic_galaxy_workflow")

    def test_inline_amino_acid_sequence_routes_to_sequence_pipeline(self) -> None:
        settings = Settings()
        settings.execution_policy.scientific_tool_execution = "allow_local"
        decision = decide_execution_mode(
            "Analyze this sequence as a novel antimicrobial peptide candidate with homology analysis: MKKLLPTAAAGLLLLAAQPAMA. Require BLAST evidence.",
            build_research_plan("antimicrobial peptide sequence homology analysis"),
            settings,
            runtime_options={"work_mode": "research_and_pipeline", "pipeline_mode": "always", "research_mode": "always"},
        )

        self.assertNotEqual(decision["execution_mode"], "literature_only")
        self.assertEqual(decision["branch"], "sequence_pipeline_local")
        self.assertEqual(decision["analysis_subtype"], "sequence")
        self.assertEqual(decision["query_override"], "MKKLLPTAAAGLLLLAAQPAMA")


if __name__ == "__main__":
    unittest.main()
