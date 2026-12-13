from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import json
import tempfile
import unittest

from bioagent.config import Settings
from bioagent.integrations.galaxy import GalaxyIntegrationError
from bioagent.pipeline.state import StateStore
from bioagent.workflow.executor import WorkflowContext, WorkflowExecutor


class LocalBulkRnaseqFallbackTests(unittest.TestCase):
    def test_attempt_local_bulk_rnaseq_writes_exploratory_artifacts_and_execution_summary(self) -> None:
        with tempfile.TemporaryDirectory(prefix="godsgate-local-bulk-") as tempdir:
            count_matrix, sample_sheet = _write_bulk_fixture(Path(tempdir))
            settings = Settings()
            settings.execution_policy.scientific_tool_execution = "allow_local"
            settings.dataset_acquisition.local_bulk_rnaseq_fallback = True
            context = WorkflowContext(
                raw_input="bulk RNA-seq count matrix drought stress analysis",
                agent_name="hermes",
                workflow=SimpleNamespace(),
                state_store=StateStore("bulk-rnaseq", tempdir),
                runtime_options={
                    "count_matrix_path": str(count_matrix),
                    "sample_sheet_path": str(sample_sheet),
                    "contrasts": "drought:control",
                },
                execution_decision={
                    "needs_pipeline": True,
                    "branch": "nonsequence_pipeline_bulk_rnaseq",
                    "analysis_subtype": "bulk_rnaseq_count_matrix",
                    "scientific_goal": "differential_expression",
                },
            )
            executor = WorkflowExecutor(pipeline=SimpleNamespace(settings=settings), workflow=SimpleNamespace(), agent_name="hermes")

            result = executor._attempt_local_bulk_rnaseq(context, "nonsequence_pipeline_bulk_rnaseq", "No trusted workflow")

            output_dir = Path(context.state_store.state.output_dir)
            execution_summary = json.loads((output_dir / "analysis" / "execution_summary.json").read_text(encoding="utf-8"))
            pipeline_state = json.loads((output_dir / "analysis" / "pipeline_state.json").read_text(encoding="utf-8"))
            methods = json.loads((output_dir / "analysis" / "methods_provenance.json").read_text(encoding="utf-8"))
            events = (output_dir / "events.jsonl").read_text(encoding="utf-8")
            self.assertEqual(result["mode"], "local_fallback_executed")
            self.assertEqual(context.execution_decision["execution_mode"], "local_pipeline")
            self.assertEqual(context.execution_decision["scientific_quality"], "exploratory_local")
            self.assertEqual(context.pipeline_decision, context.execution_decision)
            self.assertEqual(pipeline_state["analysis_origin"], "local_normalization_from_uploaded_inputs")
            self.assertEqual(pipeline_state["scientific_quality"], "exploratory_local")
            self.assertEqual(methods["analysis_origin"], "local_normalization_from_uploaded_inputs")
            self.assertEqual(methods["major_parameters"]["ranking_method"], "group_mean_log2_fold_change")
            self.assertEqual(execution_summary["pipeline_run_status"], "PIPELINE_EXECUTED")
            self.assertEqual(execution_summary["execution_mode"], "local_pipeline")
            self.assertTrue((output_dir / "analysis" / "qc_summary.json").is_file())
            self.assertTrue((output_dir / "analysis" / "differential_expression.json").is_file())
            self.assertIn("local_bulk_rnaseq_executed", events)

    def test_dynamic_galaxy_integration_error_runs_local_bulk_fallback_when_inputs_exist(self) -> None:
        with tempfile.TemporaryDirectory(prefix="godsgate-local-bulk-branch-") as tempdir:
            count_matrix, sample_sheet = _write_bulk_fixture(Path(tempdir))
            settings = Settings()
            settings.execution_policy.scientific_tool_execution = "allow_local"
            settings.dataset_acquisition.local_bulk_rnaseq_fallback = True
            pipeline = SimpleNamespace(settings=settings, capability_status={})

            def _raise_galaxy_error(**kwargs):
                raise GalaxyIntegrationError("No trusted workflow configured")

            pipeline.run_dynamic_galaxy_analysis = _raise_galaxy_error
            pipeline.resolve_pipeline_inputs = lambda *args, **kwargs: {"ok": False}
            context = WorkflowContext(
                raw_input="bulk RNA-seq count matrix drought stress analysis",
                agent_name="hermes",
                workflow=SimpleNamespace(),
                state_store=StateStore("bulk-rnaseq-branch", tempdir),
                runtime_options={
                    "count_matrix_path": str(count_matrix),
                    "sample_sheet_path": str(sample_sheet),
                    "contrasts": "drought:control",
                },
                execution_decision={
                    "needs_pipeline": True,
                    "executable": True,
                    "branch": "nonsequence_pipeline_bulk_rnaseq",
                    "route": "galaxy_pipeline",
                    "analysis_subtype": "bulk_rnaseq_count_matrix",
                    "scientific_goal": "differential_expression",
                    "execution_mode": "galaxy_pipeline",
                },
            )
            executor = WorkflowExecutor(pipeline=pipeline, workflow=SimpleNamespace(), agent_name="hermes")

            result = executor._run_dynamic_galaxy_pipeline_branch(context, "nonsequence_pipeline_bulk_rnaseq")

            output_dir = Path(context.state_store.state.output_dir)
            execution_summary = json.loads((output_dir / "analysis" / "execution_summary.json").read_text(encoding="utf-8"))
            pipeline_state = json.loads((output_dir / "analysis" / "pipeline_state.json").read_text(encoding="utf-8"))
            manuscript_banner = (output_dir / "analysis" / "report.md").read_text(encoding="utf-8")
            self.assertEqual(result["mode"], "local_fallback_executed")
            self.assertEqual(pipeline_state["mode"], "local_fallback_executed")
            self.assertEqual(pipeline_state["fallback_reason"], "No trusted workflow configured")
            self.assertEqual(execution_summary["pipeline_run_status"], "PIPELINE_EXECUTED")
            self.assertEqual(execution_summary["scientific_quality"], "exploratory_local")
            self.assertEqual(context.galaxy_jobs, [])
            self.assertIn("exploratory_local", manuscript_banner)

    def test_local_bulk_fallback_toggle_off_returns_none(self) -> None:
        with tempfile.TemporaryDirectory(prefix="godsgate-local-bulk-off-") as tempdir:
            count_matrix, sample_sheet = _write_bulk_fixture(Path(tempdir))
            settings = Settings()
            settings.dataset_acquisition.local_bulk_rnaseq_fallback = False
            context = WorkflowContext(
                raw_input="bulk RNA-seq count matrix drought stress analysis",
                agent_name="hermes",
                workflow=SimpleNamespace(),
                state_store=StateStore("bulk-rnaseq-off", tempdir),
                runtime_options={"count_matrix_path": str(count_matrix), "sample_sheet_path": str(sample_sheet)},
            )
            executor = WorkflowExecutor(pipeline=SimpleNamespace(settings=settings), workflow=SimpleNamespace(), agent_name="hermes")

            self.assertIsNone(executor._attempt_local_bulk_rnaseq(context, "nonsequence_pipeline_bulk_rnaseq", "disabled"))


def _write_bulk_fixture(root: Path) -> tuple[Path, Path]:
    count_matrix = root / "counts.tsv"
    sample_sheet = root / "samples.tsv"
    count_matrix.write_text(
        "gene_id\tcontrol_1\tcontrol_2\tcontrol_3\tdrought_1\tdrought_2\tdrought_3\n"
        "GeneA\t10\t11\t9\t40\t42\t39\n"
        "GeneB\t50\t48\t52\t12\t11\t13\n"
        "GeneC\t20\t19\t21\t23\t24\t22\n"
        "GeneD\t5\t4\t6\t18\t17\t20\n"
        "GeneE\t70\t71\t69\t30\t29\t31\n"
        "GeneF\t3\t4\t3\t3\t2\t4\n"
        "GeneG\t100\t98\t101\t160\t158\t162\n"
        "GeneH\t14\t15\t13\t7\t8\t6\n",
        encoding="utf-8",
    )
    sample_sheet.write_text(
        "sample_id\tcondition\n"
        "control_1\tcontrol\n"
        "control_2\tcontrol\n"
        "control_3\tcontrol\n"
        "drought_1\tdrought\n"
        "drought_2\tdrought\n"
        "drought_3\tdrought\n",
        encoding="utf-8",
    )
    return count_matrix, sample_sheet
