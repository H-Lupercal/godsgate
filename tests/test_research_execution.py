from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from bioagent.agent.hermes_inference import HermesInferenceClient
from bioagent.config import Settings
from bioagent.research.execution import build_capability_status, decide_execution_mode
from bioagent.research.planning import build_research_plan


class ResearchExecutionTests(unittest.TestCase):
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

    def test_decide_execution_mode_routes_singlecell_projects_to_singlecell_server(self) -> None:
        topic = "single-cell RNA-seq count matrix marker gene analysis"
        plan = build_research_plan(topic)
        settings = Settings()
        settings.galaxy_servers["singlecell"].enabled = True
        settings.galaxy_servers["singlecell"].api_key = "token"

        decision = decide_execution_mode(
            topic,
            plan,
            settings,
        )

        self.assertEqual(decision["route"], "nonsequence_pipeline")
        self.assertEqual(decision["branch"], "nonsequence_pipeline_singlecell")
        self.assertFalse(decision["executable"])
        self.assertEqual(decision["galaxy_server"], "singlecell")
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
            settings.galaxy_servers["singlecell"].enabled = True
            settings.galaxy_servers["singlecell"].api_key = "token"

            decision = decide_execution_mode(
                topic,
                plan,
                settings,
                runtime_options={"count_matrix_path": str(count_matrix), "sample_sheet_path": str(sample_sheet)},
            )

            self.assertEqual(decision["route"], "galaxy_pipeline")
            self.assertEqual(decision["branch"], "nonsequence_pipeline_singlecell_dynamic")
            self.assertEqual(decision["execution_mode"], "galaxy_pipeline")
            self.assertEqual(decision["galaxy_server"], "singlecell")

    def test_decide_execution_mode_honors_manual_server_override(self) -> None:
        topic = "microbiome taxonomy profiling"
        plan = build_research_plan(topic)
        settings = Settings()
        settings.galaxy_servers["imaging"].enabled = True
        settings.galaxy_servers["imaging"].api_key = "token"

        decision = decide_execution_mode(
            topic,
            plan,
            settings,
            runtime_options={"galaxy_server": "imaging"},
        )

        self.assertEqual(decision["galaxy_server"], "imaging")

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

    def test_decide_execution_mode_routes_generic_dynamic_galaxy_when_role_inputs_are_present(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            fasta = Path(tempdir) / "assembly.fa"
            fasta.write_text(">contig1\nATGC\n", encoding="utf-8")
            topic = "run this published Galaxy workflow for genome annotation"
            plan = build_research_plan(topic)
            settings = Settings()
            settings.galaxy_servers["biodiversity_genomics"].enabled = True
            settings.galaxy_servers["biodiversity_genomics"].api_key = "token"

            decision = decide_execution_mode(
                topic,
                plan,
                settings,
                runtime_options={"galaxy_server": "biodiversity_genomics", "galaxy_inputs": [f"assembly_fasta={fasta}"]},
            )

            self.assertEqual(decision["route"], "galaxy_pipeline")
            self.assertEqual(decision["branch"], "nonsequence_pipeline_dynamic_galaxy")
            self.assertEqual(decision["analysis_subtype"], "generic_galaxy_workflow")

    def test_decide_execution_mode_uses_accession_from_context_for_sequence_prompt(self) -> None:
        settings = Settings()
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


if __name__ == "__main__":
    unittest.main()
