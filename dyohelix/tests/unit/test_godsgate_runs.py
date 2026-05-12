from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from protein_function_agent.services.godsgate_runs import GodsgateRunStore


class GodsgateRunStoreTests(unittest.TestCase):
    def test_lists_and_reads_research_runs(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            run_dir = Path(tempdir) / "run-123"
            (run_dir / "quality_checks").mkdir(parents=True)
            (run_dir / "evidence").mkdir(parents=True)
            (run_dir / "state.json").write_text(
                json.dumps(
                    {
                        "run_id": "run-123",
                        "input_value": "topic",
                        "started_at": "2026-01-01T00:00:00Z",
                        "output_dir": str(run_dir),
                        "context": {"research_plan": {"paper_type": "computational_bioinformatics_research_paper"}},
                    }
                ),
                encoding="utf-8",
            )
            (run_dir / "final_research_paper.md").write_text("# paper\n", encoding="utf-8")
            (run_dir / "quality_checks" / "final_validation_report.md").write_text("# ok\n", encoding="utf-8")
            (run_dir / "events.jsonl").write_text(json.dumps({"event": "paper_compiled"}) + "\n", encoding="utf-8")

            store = GodsgateRunStore(tempdir)
            runs = store.list_runs()
            detail = store.get_run("run-123")

            self.assertEqual(len(runs), 1)
            self.assertTrue(runs[0]["has_paper"])
            self.assertEqual(detail["state"]["run_id"], "run-123")
            self.assertEqual(store.get_events("run-123")[0]["event"], "paper_compiled")


if __name__ == "__main__":
    unittest.main()
