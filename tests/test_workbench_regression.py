from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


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


if __name__ == "__main__":
    unittest.main()
