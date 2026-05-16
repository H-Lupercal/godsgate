from __future__ import annotations

import unittest

from pathlib import Path
from tempfile import TemporaryDirectory
import json

from bioagent.debug_loop_report import extract_case_summary, load_loop_artifact, render_loop_report, summarize_loop_results


class DebugLoopReportTests(unittest.TestCase):
    def test_success_case_extracts_identifier_and_sequence_type(self) -> None:
        summary = extract_case_summary(
            {
                "name": "ok_case",
                "input": "TP53 [Homo sapiens]",
                "exit_code": 0,
                "parsed": {
                    "state": {"run_id": "tp53-run"},
                    "sequence_record": {"identifier": "NP_000537.3", "sequence_type": "PROTEIN"},
                    "inference": {"summary": "cellular tumor antigen p53 isoform a", "confidence": 0.59},
                },
            }
        )

        self.assertEqual(summary["run_id"], "tp53-run")
        self.assertEqual(summary["identifier"], "NP_000537.3")
        self.assertEqual(summary["sequence_type"], "PROTEIN")
        self.assertEqual(summary["summary"], "cellular tumor antigen p53 isoform a")
        self.assertEqual(summary["anomalies"], [])

    def test_error_case_extracts_error_and_hint(self) -> None:
        summary = extract_case_summary(
            {
                "name": "bad_case",
                "input": "ENSG_FAKE_000000001",
                "exit_code": 2,
                "parsed": {
                    "ok": False,
                    "error": "invalid id",
                    "hint": "use a valid accession",
                },
            }
        )
        self.assertEqual(summary["error"], "invalid id")
        self.assertEqual(summary["hint"], "use a valid accession")
        self.assertEqual(summary["identifier"], None)

    def test_summary_counts_anomalies_when_success_shape_is_missing_fields(self) -> None:
        aggregate = summarize_loop_results(
            [
                {"name": "broken", "input": "x", "exit_code": 0, "parsed": {"inference": {"summary": "x", "confidence": 0.2}}},
            ]
        )
        self.assertEqual(aggregate["anomaly_counts"]["missing_identifier"], 1)
        self.assertEqual(aggregate["anomaly_counts"]["missing_sequence_type"], 1)

    def test_load_loop_artifact_supports_older_stdout_json_schema(self) -> None:
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "loop_results.json"
            path.write_text(
                json.dumps(
                    [
                        {
                            "id": "older_case",
                            "query": "KRAS",
                            "exit_code": 0,
                            "stdout_json": {
                                "state": {"context": {"sequence_record": {"identifier": "ENSP1", "sequence_type": "PROTEIN"}}},
                                "inference": {"summary": "KRAS protein", "confidence": 0.59},
                            },
                        }
                    ]
                ),
                encoding="utf-8",
            )
            loaded = load_loop_artifact(path)
            summary = summarize_loop_results(loaded)
            self.assertEqual(summary["cases"][0]["identifier"], "ENSP1")
            self.assertEqual(summary["cases"][0]["sequence_type"], "PROTEIN")

    def test_load_loop_artifact_supports_baseline_summary_entries(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "baseline_summary.json").write_text(
                json.dumps(
                    [
                        {
                            "slug": "tp53_symbol",
                            "query": "TP53",
                            "exit_code": 0,
                            "run_id": "tp53-run",
                            "sequence_record": {"identifier": "NP_000537.3", "sequence_type": "PROTEIN"},
                            "inference": {"summary": "cellular tumor antigen p53 isoform a", "confidence": 0.59},
                        }
                    ]
                ),
                encoding="utf-8",
            )
            loaded = load_loop_artifact(root)
            summary = summarize_loop_results(loaded)
            self.assertEqual(summary["cases"][0]["identifier"], "NP_000537.3")
            self.assertEqual(summary["cases"][0]["summary"], "cellular tumor antigen p53 isoform a")

    def test_load_loop_artifact_prefers_richer_candidate_when_multiple_exist(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "postpatch_summary.json").write_text(
                json.dumps(
                    [
                        {
                            "slug": "sparse_case",
                            "query": "TP53",
                            "exit_code": 0,
                            "inference_summary": "p53",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            (root / "baseline_summary.json").write_text(
                json.dumps(
                    [
                        {
                            "slug": "rich_case",
                            "query": "TP53",
                            "exit_code": 0,
                            "sequence_record": {"identifier": "NP_000537.3", "sequence_type": "PROTEIN"},
                            "inference": {"summary": "cellular tumor antigen p53 isoform a", "confidence": 0.59},
                        }
                    ]
                ),
                encoding="utf-8",
            )
            loaded = load_loop_artifact(root)
            summary = summarize_loop_results(loaded)
            self.assertEqual(summary["cases"][0]["identifier"], "NP_000537.3")
            self.assertEqual(summary["anomaly_counts"], {})

    def test_render_loop_report_includes_run_fields(self) -> None:
        report = render_loop_report(
            {
                "case_count": 1,
                "exit_code_counts": {0: 1},
                "anomaly_counts": {},
                "cases": [
                    {
                        "name": "rerun_case",
                        "exit_code": 0,
                        "run_id": "nm-run",
                        "identifier": "ENSP00000333994",
                        "sequence_type": "PROTEIN",
                        "summary": "hemoglobin subunit beta",
                        "confidence": 0.54,
                        "error": None,
                        "hint": None,
                        "anomalies": [],
                    }
                ],
            },
            title="Debug Loop Summary",
            source_path="/tmp/debug-loop",
        )
        self.assertIn("Directory: `/tmp/debug-loop`", report)
        self.assertIn("run_id=nm-run", report)
        self.assertIn("identifier=ENSP00000333994", report)
        self.assertIn("seq_type=PROTEIN", report)
        self.assertIn("confidence=0.54", report)


if __name__ == "__main__":
    unittest.main()
