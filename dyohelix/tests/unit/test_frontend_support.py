import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from protein_function_agent.models.schemas import (
    ClosestKnownMatch,
    FinalReport,
    SampleSummary,
    TraceEvent,
    now_utc,
)
from protein_function_agent.storage.repositories import InMemoryRunRepository, SQLiteRunRepository


class FrontendSupportTests(unittest.TestCase):
    def test_frontend_static_assets_are_present_and_wired(self):
        root = Path(__file__).resolve().parents[2]
        page = (root / "frontend" / "index.html").read_text(encoding="utf-8")

        self.assertIn("Godsgate Research Paper Agent", page)
        self.assertIn('/frontend/styles.css', page)
        self.assertIn('/frontend/app.js', page)
        self.assertIn("sample-tab-select", page)
        self.assertIn("submit-all-tabs", page)
        self.assertIn("cancel-run", page)
        self.assertTrue((root / "frontend" / "styles.css").is_file())
        self.assertTrue((root / "frontend" / "app.js").is_file())

    def test_in_memory_history_returns_compact_report_summary(self):
        repository = InMemoryRunRepository()
        repository.create("run-a")
        repository.store_report(_report("run-a"))

        summaries = repository.list()

        self.assertEqual(len(summaries), 1)
        self.assertEqual(summaries[0]["run_id"], "run-a")
        self.assertEqual(summaries[0]["status"], "confident_result")
        self.assertNotIn("report", summaries[0])
        self.assertEqual(summaries[0]["sample_summary"]["name"], "Insulin precursor")
        self.assertEqual(summaries[0]["closest_known_match"]["id"], "P01308")
        self.assertEqual(summaries[0]["confidence_by_kind"]["mechanistic_function"], 0.84)

    def test_in_memory_repository_deletes_individual_run(self):
        repository = InMemoryRunRepository()
        repository.create("run-a")
        repository.store_report(_report("run-a"))

        self.assertTrue(repository.delete("run-a"))
        self.assertIsNone(repository.get("run-a"))
        self.assertEqual(repository.list(), [])
        self.assertFalse(repository.delete("run-a"))

    def test_in_memory_repository_ignores_late_report_after_delete(self):
        repository = InMemoryRunRepository()
        repository.create("run-a")
        self.assertTrue(repository.delete("run-a"))

        repository.update_status("run-a", "running")
        repository.store_report(_report("run-a"))

        self.assertIsNone(repository.get("run-a"))

    def test_sqlite_history_returns_compact_report_summary(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = SQLiteRunRepository(f"{directory}/runs.sqlite3")
            repository.create("run-a")
            repository.store_report(_report("run-a"))

            summaries = repository.list()

        self.assertEqual(len(summaries), 1)
        self.assertEqual(summaries[0]["run_id"], "run-a")
        self.assertEqual(summaries[0]["sample_summary"]["resolved_type"], "protein")
        self.assertEqual(summaries[0]["closest_known_match"]["name"], "Insulin precursor")
        self.assertNotIn("report", summaries[0])

    def test_sqlite_repository_deletes_individual_run(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = SQLiteRunRepository(f"{directory}/runs.sqlite3")
            repository.create("run-a")
            repository.store_report(_report("run-a"))

            self.assertTrue(repository.delete("run-a"))
            self.assertIsNone(repository.get("run-a"))
            self.assertEqual(repository.list(), [])
            self.assertFalse(repository.delete("run-a"))

def _report(run_id: str) -> FinalReport:
    return FinalReport(
        run_id=run_id,
        status="confident_result",
        sample_summary=SampleSummary(
            input_mode="identifier",
            resolved_type="protein",
            organism="Homo sapiens",
            coding_status="coding",
            is_partial=False,
            sequence_type="protein",
            primary_id="P01308",
            name="Insulin precursor",
        ),
        closest_known_match=ClosestKnownMatch(
            name="Insulin precursor",
            id="P01308",
            summary="Reviewed human insulin precursor record.",
        ),
        hypotheses=[],
        best_hypothesis_id=None,
        best_hypothesis_by_kind={
            "family": None,
            "mechanistic_function": None,
            "organism_role": None,
        },
        confidence_by_kind={
            "family": 0.93,
            "mechanistic_function": 0.84,
            "organism_role": 0.61,
        },
        acceptance_reason="Mechanistic function met the configured threshold.",
        abstention_reason=None,
        failure_category=None,
        outcome_explanation="Mechanistic inference succeeded from curated evidence.",
        limitations=[],
        next_recommended_evidence=[],
        trace=[
            TraceEvent(
                timestamp=now_utc(),
                state="CONFIDENT_RESULT",
                event="test_report",
                summary="Synthetic report for frontend history tests.",
            )
        ],
    )


if __name__ == "__main__":
    unittest.main()
