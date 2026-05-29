from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.audit_godsgate_runs import audit_roots, write_markdown_report


class RunAuditTests(unittest.TestCase):
    def test_audit_detects_readiness_mismatch_and_scaffold_leak(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            run_dir = root / "run-1"
            (run_dir / "quality_checks").mkdir(parents=True)
            (run_dir / "analysis").mkdir()
            (run_dir / "state.json").write_text(json.dumps({"run_id": "run-1", "context": {"paper_outputs": {"submission_ready": True}}}), encoding="utf-8")
            (run_dir / "final_research_paper.md").write_text(
                "# Preprint Readiness Blocked\n\nRequired evidence:\n- source support\n",
                encoding="utf-8",
            )
            (run_dir / "quality_checks" / "submission_readiness.json").write_text(
                json.dumps({"submission_ready": True, "blocking_checks": [], "blocking_reasons": []}),
                encoding="utf-8",
            )
            (run_dir / "analysis" / "execution_summary.json").write_text(
                json.dumps({"preprint_ready": True, "blocking_issues": ["stale_blocker"]}),
                encoding="utf-8",
            )

            report = audit_roots([root])

            self.assertEqual(report["summary"]["run_count"], 1)
            self.assertEqual(report["issues"]["readiness_true_but_blocked_paper"]["count"], 1)
            self.assertEqual(report["issues"]["scaffold_template_text_leaked"]["count"], 1)
            self.assertEqual(report["issues"]["ready_true_with_blocking_issues"]["count"], 1)

    def test_write_markdown_report_includes_counts(self) -> None:
        report = {
            "summary": {"run_count": 1, "paper_count": 1},
            "top_blocking_checks": [["methods_complete", 2]],
            "top_blocking_reasons": [["missing input", 1]],
            "issues": {"example_issue": {"count": 1, "examples": [{"path": "outputs/run-1", "first_line": "# Paper"}]}},
        }

        with tempfile.TemporaryDirectory() as tempdir:
            output = Path(tempdir) / "report.md"
            write_markdown_report(report, output)

            text = output.read_text(encoding="utf-8")
            self.assertIn("# Godsgate Run Audit", text)
            self.assertIn("example_issue", text)
            self.assertIn("outputs/run-1", text)


if __name__ == "__main__":
    unittest.main()
