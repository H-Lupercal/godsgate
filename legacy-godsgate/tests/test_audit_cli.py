from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bioagent.cli import _normalize_argv, build_parser, main


class AuditCliTests(unittest.TestCase):
    def test_audit_cli_writes_artifacts_and_prints_histogram(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            runs = root / "runs"
            blocked = runs / "blocked-run"
            ready = runs / "ready-run"
            _write_run(blocked, submission_ready=False, blocking_reasons=["missing_literature"])
            _write_run(ready, submission_ready=True, blocking_reasons=[])
            output_md = root / "audit.md"
            output_json = root / "audit.json"
            stdout = io.StringIO()

            with patch(
                "sys.argv",
                [
                    "bioagent",
                    "audit",
                    "--root",
                    str(runs),
                    "--output-md",
                    str(output_md),
                    "--output-json",
                    str(output_json),
                ],
            ), contextlib.redirect_stdout(stdout):
                main()

            text = stdout.getvalue()
            report = json.loads(output_json.read_text(encoding="utf-8"))
            self.assertIn("Top blocking reasons", text)
            self.assertIn("missing_literature: 2", text)
            self.assertTrue(output_md.exists())
            self.assertEqual(report["summary"]["run_count"], 2)
            self.assertEqual(report["top_blocking_reasons"][0], ["missing_literature", 2])

    def test_audit_parser_registration(self) -> None:
        args = build_parser().parse_args(
            _normalize_argv(["audit", "--root", "outputs", "--output-md", "audit.md", "--output-json", "audit.json"])
        )

        self.assertEqual(args.command, "audit")
        self.assertEqual(args.roots, ["outputs"])
        self.assertEqual(args.output_md, "audit.md")
        self.assertEqual(args.output_json, "audit.json")

    def test_audit_script_entrypoint_runs_directly(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            output_md = root / "script-audit.md"
            output_json = root / "script-audit.json"
            result = subprocess.run(
                [
                    sys.executable,
                    "scripts/audit_godsgate_runs.py",
                    "--root",
                    str(root / "missing"),
                    "--output-md",
                    str(output_md),
                    "--output-json",
                    str(output_json),
                ],
                cwd=Path(__file__).resolve().parents[1],
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(output_md.exists())
            self.assertTrue(output_json.exists())


def _write_run(run_dir: Path, *, submission_ready: bool, blocking_reasons: list[str]) -> None:
    (run_dir / "quality_checks").mkdir(parents=True)
    (run_dir / "analysis").mkdir()
    (run_dir / "state.json").write_text(
        json.dumps({"run_id": run_dir.name, "context": {"research_plan": {}}}),
        encoding="utf-8",
    )
    (run_dir / "final_research_paper.md").write_text(
        "# Preprint Readiness Blocked\n" if not submission_ready else "# Ready Paper\n\n## Abstract\nDone.\n",
        encoding="utf-8",
    )
    (run_dir / "quality_checks" / "submission_readiness.json").write_text(
        json.dumps({"submission_ready": submission_ready, "blocking_checks": [], "blocking_reasons": blocking_reasons}),
        encoding="utf-8",
    )
    (run_dir / "analysis" / "execution_summary.json").write_text(
        json.dumps({"preprint_ready": submission_ready, "blocking_issues": blocking_reasons}),
        encoding="utf-8",
    )


if __name__ == "__main__":
    unittest.main()
