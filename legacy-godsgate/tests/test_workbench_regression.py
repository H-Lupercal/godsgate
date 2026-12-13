from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import run_godsgate_workbench


class WorkbenchRegressionTests(unittest.TestCase):
    def test_workbench_smoke_writes_summary_and_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            subprocess.run(
                [sys.executable, "scripts/run_godsgate_workbench.py", "--output-root", tempdir, "--smoke"],
                check=True,
                capture_output=True,
                text=True,
            )
            root = Path(tempdir)
            self.assertTrue((root / "WORKBENCH_SUMMARY.md").is_file())
            metadata = json.loads((root / "batch_results.json").read_text(encoding="utf-8"))
            self.assertGreaterEqual(len(metadata), 2)
            self.assertIn("completed", metadata[0])

    def test_bulk_rnaseq_case_generates_fixture_inputs_for_full_run(self) -> None:
        captured_commands: list[list[str]] = []

        def fake_run_command(case_dir: Path, label: str, argv: list[str]) -> dict[str, object]:
            captured_commands.append(argv)
            return {"label": label, "argv": argv, "exit_code": 0, "selected_output_dir_name": None}

        case = next(item for item in run_godsgate_workbench.CASES if item["slug"] == "bulk-rnaseq")
        with tempfile.TemporaryDirectory() as tempdir:
            with patch.object(run_godsgate_workbench, "_run_command", side_effect=fake_run_command):
                run_godsgate_workbench._run_case(Path(tempdir), case, smoke=False)

            self.assertEqual(len(captured_commands), 1)
            command = captured_commands[0]
            self.assertIn("--count-matrix", command)
            self.assertIn("--sample-sheet", command)
            count_matrix = Path(command[command.index("--count-matrix") + 1])
            sample_sheet = Path(command[command.index("--sample-sheet") + 1])
            self.assertTrue(count_matrix.is_file())
            self.assertTrue(sample_sheet.is_file())
            self.assertIn("gene_id", count_matrix.read_text(encoding="utf-8"))
            self.assertIn("condition", sample_sheet.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
