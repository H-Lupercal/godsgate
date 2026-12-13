from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bioagent.cli import main
from bioagent.export.run_index import build_run_index, write_run_index
from bioagent.workflow.executor import WorkflowExecutor


class RunIndexTests(unittest.TestCase):
    def test_build_run_index_enumerates_artifacts_and_counts_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            run_dir = Path(tempdir)
            _write_json(
                run_dir / "analysis" / "intent_contract.json",
                {
                    "input_value": "TP53 [Homo sapiens]",
                    "organism": "Homo sapiens",
                    "work_mode": "research_and_pipeline",
                },
            )
            _write_json(run_dir / "evidence" / "sources.json", [{"id": "s1"}, {"id": "s2"}])
            _write_json(run_dir / "evidence" / "claims_matrix.json", [{"claim": "a"}])
            _write_json(run_dir / "manuscript" / "references.json", [{"doi": "10.1/example"}])
            _write_json(run_dir / "evidence" / "facet_coverage.json", {"overall": "covered", "facets": {"mechanism": "covered"}})
            _write_json(run_dir / "quality_checks" / "submission_readiness.json", {"submission_ready": True})
            _write_json(run_dir / "analysis" / "post_run_verification_plan.json", {"current_status": "complete"})
            _write_json(
                run_dir / "analysis" / "model_evidence.json",
                [
                    {
                        "tool": "predict_protein_structure",
                        "model": "ESMFold",
                        "model_version": "v1",
                        "claim_tier": "predicted_high",
                        "provenance": {"backend": "esmfold_local", "input_hash": "sha256:abc"},
                    }
                ],
            )

            index = build_run_index(run_dir)

            artifacts = {item["name"]: item for item in index["artifacts"]}
            self.assertTrue(artifacts["sources"]["exists"])
            self.assertFalse(artifacts["workflow_decisions"]["exists"])
            self.assertEqual(index["inputs"]["input_value"], "TP53 [Homo sapiens]")
            self.assertEqual(index["status"], {"submission_ready": True, "current_status": "complete"})
            self.assertEqual(index["evidence"]["sources"], 2)
            self.assertEqual(index["evidence"]["claims"], 1)
            self.assertEqual(index["evidence"]["citations"], 1)
            self.assertEqual(index["evidence"]["facet_coverage"]["overall"], "covered")
            self.assertEqual(
                index["model_executions"][0],
                {
                    "operation": "predict_protein_structure",
                    "backend": "esmfold_local",
                    "model": "ESMFold",
                    "model_version": "v1",
                    "input_hash": "sha256:abc",
                    "state": "succeeded",
                    "remote_data": False,
                    "cached": False,
                    "claim_tier": "predicted_high",
                },
            )
            self.assertEqual(index["warnings"], [])

    def test_blocked_run_uses_verification_plan_next_actions_and_blockers(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            run_dir = Path(tempdir)
            _write_json(run_dir / "analysis" / "execution_summary.json", {"blocking_issues": ["missing_literature"]})
            _write_json(
                run_dir / "analysis" / "post_run_verification_plan.json",
                {
                    "current_status": "blocked",
                    "blocked_checks": [{"check": "citation_verification", "blocked_by": "citation_unverified"}],
                    "unblock_plan": [
                        {
                            "order": 1,
                            "blocker": "citation_unverified",
                            "fix_action": "Verify DOI metadata.",
                            "rerun_command": "bioagent verify-run RUN",
                        }
                    ],
                },
            )

            index = build_run_index(run_dir)

            self.assertEqual(index["status"]["current_status"], "blocked")
            self.assertEqual(index["blockers"], ["missing_literature", "citation_verification"])
            self.assertEqual(index["next_actions"][0]["blocker"], "citation_unverified")

    def test_write_run_index_writes_json_and_static_html(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            run_dir = Path(tempdir)
            _write_json(run_dir / "quality_checks" / "submission_readiness.json", {"submission_ready": False})
            _write_json(run_dir / "quality_checks" / "citation_errors.json", [{"status": "verified"}, {"status": "citation_unverified"}])

            paths = write_run_index(run_dir)

            index_path = Path(paths["index_json"])
            html_path = Path(paths["index_html"])
            index = json.loads(index_path.read_text(encoding="utf-8"))
            html = html_path.read_text(encoding="utf-8")
            self.assertTrue(index_path.exists())
            self.assertTrue(html_path.exists())
            self.assertEqual(index["citation_check"]["verified"], 1)
            self.assertEqual(index["citation_check"]["citation_unverified"], 1)
            self.assertIn("<table", html)
            self.assertIn("submission_readiness", html)

    def test_malformed_json_records_warning_without_crashing(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            run_dir = Path(tempdir)
            path = run_dir / "evidence" / "sources.json"
            path.parent.mkdir(parents=True)
            path.write_text("{", encoding="utf-8")

            index = build_run_index(run_dir)

            self.assertEqual(index["evidence"]["sources"], 0)
            self.assertTrue(any("Malformed JSON" in item and "sources.json" in item for item in index["warnings"]))

    def test_inspect_run_prints_readable_summary_and_builds_index(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            run_dir = Path(tempdir)
            _write_json(run_dir / "evidence" / "sources.json", [{"id": "s1"}])
            _write_json(run_dir / "analysis" / "execution_summary.json", {"blocking_issues": ["missing_literature"]})
            _write_json(
                run_dir / "analysis" / "post_run_verification_plan.json",
                {
                    "current_status": "blocked",
                    "unblock_plan": [{"order": 1, "blocker": "missing_literature", "fix_action": "Add sources."}],
                },
            )
            stdout = io.StringIO()

            with patch.object(sys, "argv", ["bioagent", "inspect-run", str(run_dir)]), contextlib.redirect_stdout(stdout):
                main()

            text = stdout.getvalue()
            self.assertIn("Run artifact index", text)
            self.assertIn("Status: blocked", text)
            self.assertIn("Artifacts:", text)
            self.assertIn("missing_literature", text)
            self.assertTrue((run_dir / "index.json").exists())
            self.assertNotIn('"sources":', text)

    def test_package_run_finalization_writes_index_fail_soft(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            run_dir = Path(tempdir)
            _write_json(run_dir / "quality_checks" / "submission_readiness.json", {"submission_ready": True})
            context = _PackageContext(run_dir)
            executor = _PackageExecutor()

            result = WorkflowExecutor._step_package_run(executor, context)  # type: ignore[arg-type]

            self.assertEqual(result["event_name"], "package_completed")
            self.assertTrue((run_dir / "index.json").exists())
            self.assertTrue((run_dir / "index.html").exists())
            self.assertIn("index_json", context.paper_outputs)


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


class _State:
    def __init__(self, output_dir: Path) -> None:
        self.output_dir = str(output_dir)
        self.context: dict[str, object] = {}


class _StateStore:
    def __init__(self, output_dir: Path) -> None:
        self.state = _State(output_dir)
        self.context: dict[str, object] = {}

    def set_context(self, key: str, value: object) -> None:
        self.context[key] = value


class _PackageContext:
    def __init__(self, output_dir: Path) -> None:
        self.state_store = _StateStore(output_dir)
        self.runtime_options: dict[str, object] = {}
        self.workflow = type("Workflow", (), {"policy": {}})()
        self.launch_context: dict[str, object] = {}
        self.paper_outputs: dict[str, object] = {}
        self.database_route_plan: list[dict[str, object]] = []
        self.database_raw_results: list[dict[str, object]] = []


class _PackageExecutor:
    def __init__(self) -> None:
        self.workflow = type("Workflow", (), {"name": "test-workflow", "policy": {}})()
        self.agent_name = "test-agent"


if __name__ == "__main__":
    unittest.main()
