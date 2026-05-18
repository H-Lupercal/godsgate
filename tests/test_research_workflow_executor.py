from __future__ import annotations

from pathlib import Path
import json
import tempfile
import unittest

from bioagent.config import AlignmentSettings, BlastSettings, DomainSettings, PipelineSettings, RetrievalSettings, Settings
from bioagent.controller import AutonomousBioPipeline
from bioagent.models import SequenceRecord, SequenceType


class ResearchWorkflowExecutorTests(unittest.TestCase):
    def test_research_paper_workflow_generates_core_artifacts_without_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root="configs", default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=False),
                domains=DomainSettings(enabled=False),
                alignment=AlignmentSettings(enabled=False),
            )
            pipeline = AutonomousBioPipeline(settings)

            result = pipeline.run(
                "Resurrection plant lncRNA evidence synthesis",
                agent_name="hermes",
                workflow_path="configs/hermes_research_paper_workflow.yaml",
                runtime_options={"include_repo_export": False, "target_length": "short", "pipeline_mode": "always", "research_mode": "always"},
            )

            output_dir = Path(result["state"].output_dir)
            self.assertTrue((output_dir / "final_research_paper.md").is_file())
            self.assertTrue((output_dir / "evidence" / "sources.json").is_file())
            self.assertTrue((output_dir / "evidence" / "database_raw_results.json").is_file())
            self.assertTrue((output_dir / "evidence" / "claims_matrix.json").is_file())
            self.assertTrue((output_dir / "evidence" / "citation_map.json").is_file())
            self.assertTrue((output_dir / "evidence" / "evidence_graph.json").is_file())
            self.assertTrue((output_dir / "evidence" / "contradictions.json").is_file())
            self.assertTrue((output_dir / "quality_checks" / "final_validation_report.md").is_file())
            self.assertTrue((output_dir / "quality_checks" / "unsupported_claims.json").is_file())
            self.assertTrue((output_dir / "quality_checks" / "citation_errors.json").is_file())
            self.assertTrue((output_dir / "quality_checks" / "reproducibility_check.json").is_file())
            self.assertTrue((output_dir / "quality_checks" / "submission_readiness.json").is_file())
            self.assertTrue((output_dir / "analysis" / "workflow_decisions.json").is_file())
            self.assertTrue((output_dir / "analysis" / "execution_summary.json").is_file())
            self.assertTrue((output_dir / "environment" / "capability_status.json").is_file())
            execution_summary = json.loads((output_dir / "analysis" / "execution_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(execution_summary["pipeline_mode"], "always")
            self.assertEqual(execution_summary["research_mode"], "always")
            self.assertTrue(execution_summary["user_controlled"])
            events = (output_dir / "events.jsonl").read_text(encoding="utf-8")
            self.assertIn("research_plan_created", events)
            self.assertIn("paper_compiled", events)

    def test_research_paper_workflow_invokes_pipeline_for_sequence_like_input(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root="configs", default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=False),
                domains=DomainSettings(enabled=False),
                alignment=AlignmentSettings(enabled=False),
            )
            pipeline = AutonomousBioPipeline(settings)
            pipeline.retrieval.resolve = lambda parsed, strategy=None, sources=None: SequenceRecord(
                identifier="TESTSEQ",
                sequence="MKTAYIAKQ",
                sequence_type=SequenceType.PROTEIN,
                organism="unknown",
                source="input",
                annotations={},
                metadata={},
            )
            pipeline.run_blast = lambda sequence, sequence_type=None, program=None: []
            pipeline.annotate_domains = lambda sequence, descriptions=None: []

            result = pipeline.run(
                "MKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQ",
                agent_name="hermes",
                workflow_path="configs/hermes_research_paper_workflow.yaml",
            )

            output_dir = Path(result["state"].output_dir)
            pipeline_state = json.loads((output_dir / "analysis" / "pipeline_state.json").read_text(encoding="utf-8"))
            self.assertFalse(pipeline_state.get("skipped", False))
            self.assertEqual(pipeline_state.get("mode"), "local_pipeline")

    def test_research_paper_workflow_marks_blocked_when_pipeline_is_required_but_local_dbs_are_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root="configs", default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=True, database_root=str(Path(tempdir) / "blast")),
                domains=DomainSettings(enabled=True, pfam_database=str(Path(tempdir) / "domains" / "Pfam-A.hmm")),
                alignment=AlignmentSettings(enabled=True),
            )
            pipeline = AutonomousBioPipeline(settings)

            with self.assertRaises(RuntimeError):
                pipeline.run(
                    "MKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQ",
                    agent_name="hermes",
                    workflow_path="configs/hermes_research_paper_workflow.yaml",
                )

    def test_research_paper_workflow_records_nonsequence_branch_without_fake_blast_execution(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root="configs", default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=False),
                domains=DomainSettings(enabled=False),
                alignment=AlignmentSettings(enabled=False),
            )
            settings.galaxy_servers["singlecell"].enabled = True
            settings.galaxy_servers["singlecell"].api_key = "token"
            pipeline = AutonomousBioPipeline(settings)

            result = pipeline.run(
                "single-cell RNA-seq count matrix marker gene analysis",
                agent_name="hermes",
                workflow_path="configs/hermes_research_paper_workflow.yaml",
            )

            output_dir = Path(result["state"].output_dir)
            pipeline_state = json.loads((output_dir / "analysis" / "pipeline_state.json").read_text(encoding="utf-8"))
            execution_summary = json.loads((output_dir / "analysis" / "execution_summary.json").read_text(encoding="utf-8"))

            self.assertEqual(pipeline_state.get("mode"), "planned_not_executed")
            self.assertEqual(pipeline_state.get("branch"), "nonsequence_pipeline_singlecell")
            self.assertEqual(execution_summary.get("branch"), "nonsequence_pipeline_singlecell")
            self.assertFalse(execution_summary.get("executable"))


if __name__ == "__main__":
    unittest.main()
