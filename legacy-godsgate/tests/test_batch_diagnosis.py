from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.diagnose_godsgate_batch import diagnose_batch


class BatchDiagnosisTests(unittest.TestCase):
    def test_diagnose_batch_groups_faults_not_possible_and_timeout_other(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            cases = root / "cases"
            cases.mkdir()
            rows = [
                _row(2, "BLOCKED", "pipeline_blocked_missing_prerequisites", "local_pipeline", "GSE211491", "Using GEO series GSE211491 compare drug-naive versus resistant melanoma cells."),
                _row(1, "BLOCKED", "pipeline_blocked_missing_prerequisites", "galaxy_pipeline", "GSE294016", "Using GEO series GSE294016 determine whether bulk RNA-seq evidence supports a phenotype."),
                _row(35, "RUN_FAILED", "command_timeout_300s", "local_pipeline", "CFH [Homo sapiens]", "For CFH [Homo sapiens], retrieve complement factor H sequence evidence."),
                _row(98, "REVIEW_REQUIRED", "minimum_relevant_resolved_sources", "literature_only", None, "A Galaxy workflow candidate is named expression analysis but requires proteomics mzML inputs."),
            ]
            for row in rows:
                case_dir = cases / f"{row['question_number']:03d}-case"
                row["case_dir"] = str(case_dir)
                _write_case(case_dir, row)
            (root / "batch_results.json").write_text(json.dumps(rows), encoding="utf-8")

            diagnosis = diagnose_batch(root)

        self.assertEqual(diagnosis["summary"]["total"], 4)
        self.assertEqual(diagnosis["summary"]["godsgate_fault"], 1)
        self.assertEqual(diagnosis["summary"]["not_possible_to_run"], 2)
        self.assertEqual(diagnosis["summary"]["other_timeout_or_environment"], 1)
        self.assertEqual(diagnosis["by_question"]["2"]["classification"], "godsgate_fault")
        self.assertEqual(diagnosis["by_question"]["1"]["classification"], "not_possible_to_run")
        self.assertEqual(diagnosis["by_question"]["35"]["classification"], "other_timeout_or_environment")
        self.assertEqual(diagnosis["by_question"]["98"]["classification"], "not_possible_to_run")


def _row(number: int, status: str, main_reason: str, route: str, query_override: str | None, question: str) -> dict[str, object]:
    return {
        "question_number": number,
        "question": question,
        "status": status,
        "main_reason": main_reason,
        "route": route,
        "query_override": query_override,
        "blocking_reasons": [main_reason],
        "execution_result_mode": "blocked" if status == "BLOCKED" else "completed",
        "validation_result_mode": "blocked",
    }


def _write_case(case_dir: Path, row: dict[str, object]) -> None:
    analysis = case_dir / "archived_output" / "analysis"
    evidence = case_dir / "archived_output" / "evidence"
    analysis.mkdir(parents=True)
    evidence.mkdir(parents=True)
    summary = {
        "route": row["route"],
        "query_override": row.get("query_override"),
        "blocking_issues": row.get("blocking_reasons", []),
        "execution_result_mode": row.get("execution_result_mode"),
        "validation_result_mode": row.get("validation_result_mode"),
    }
    (analysis / "execution_summary.json").write_text(json.dumps(summary), encoding="utf-8")
    (analysis / "workflow_decisions.json").write_text(json.dumps(summary), encoding="utf-8")
    (evidence / "source_diagnostics.json").write_text(
        json.dumps({"quality_counts": {"resolved": 0, "resolved_off_topic": 4, "seed_placeholder": 5}}),
        encoding="utf-8",
    )


if __name__ == "__main__":
    unittest.main()
